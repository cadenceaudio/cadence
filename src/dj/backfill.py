"""
src/dj/backfill.py
Duration-gap backfilling and shared post-selection finalization for AI DJ mixes.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from dj import flow_order, pick_guards
from dj.guardrails import resolve_artist_guardrails
from dj.sonic_bridge import apply_sonic_bridges, smooth_loudness_transitions
import library_db


def _init_backfill_tracking(
    staged_tracks: List[Dict[str, Any]],
    seen_keys: Set[int],
    seen_signatures: Set[str],
    artist_counts: Dict[str, int],
) -> Tuple[Set[Tuple[str, str]], List[str]]:
    """Syncs tracking sets and artist counts from the current staged tracks."""
    norm_titles: Set[Tuple[str, str]] = set()
    counts: Dict[str, int] = {}
    recent: List[str] = []
    for t in staged_tracks:
        rk = t.get("rating_key")
        if rk is not None:
            seen_keys.add(int(rk))
        sig = library_db.canonical_track_signature(t.get("artist") or "", t.get("title") or "")
        seen_signatures.add(sig)
        art = pick_guards._artist_name(t)
        norm_titles.add((art, pick_guards.normalize_title(t.get("title"))))
        counts[art] = counts.get(art, 0) + 1
        recent.append(art)
    artist_counts.clear()
    artist_counts.update(counts)
    return norm_titles, recent


def _can_append(
    cand: Dict[str, Any],
    seen_keys: Set[int],
    seen_signatures: Set[str],
    norm_titles: Set[Tuple[str, str]],
    artist_counts: Dict[str, int],
    recent_artists: List[str],
    max_per_artist: int,
    cooled_artists: Set[str],
    min_spacing: int,
    prof: Optional[Dict[str, Any]],
    last_track: Optional[Dict[str, Any]],
) -> bool:
    rk = cand.get("rating_key")
    if rk is None or int(rk) in seen_keys:
        return False
    dur = int(cand.get("duration_ms") or 0)
    if dur < pick_guards.MIN_DURATION_MS or dur > pick_guards.MAX_DURATION_MS:
        return False
    r = float(cand.get("user_rating") or 0.0)
    if 0 < r < 6.0:
        return False
    sig = library_db.canonical_track_signature(cand.get("artist") or "", cand.get("title") or "")
    if sig in seen_signatures:
        return False
    art = pick_guards._artist_name(cand)
    if (art, pick_guards.normalize_title(cand.get("title"))) in norm_titles:
        return False
    cap = 1 if art in cooled_artists else max_per_artist
    if artist_counts.get(art, 0) >= cap:
        return False
    if min_spacing > 0 and art in recent_artists[-min_spacing:]:
        return False
    if prof and pick_guards.is_opposed_mood(cand, prof):
        return False
    if last_track and pick_guards.is_adjacent_opposite_mood(last_track, cand):
        return False
    return True


def backfill_duration_gap(
    staged_tracks: List[Dict[str, Any]],
    total_dur_ms: int,
    target_ms: int,
    duration_minutes: int,
    candidates: List[Dict[str, Any]],
    seen_keys: Set[int],
    seen_signatures: Set[str],
    artist_counts: Dict[str, int],
    curation_mode: str = "balanced",
    flow: Optional[Any] = None,
    cooldown_artists: Optional[Set[str]] = None,
    prof: Optional[Dict[str, Any]] = None,
    fallback_candidates: Optional[List[Dict[str, Any]]] = None,
    phase: str = "flow",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Tops up playlists that undershoot target_ms from remaining candidate tracks
    while enforcing pick guards (duration bounds, dedup, artist caps, spacing, moods).
    """
    if duration_minutes < 20 or target_ms <= 0:
        return staged_tracks, total_dur_ms

    trigger_ms = max(int(target_ms * 0.96), target_ms - 120_000)
    stop_ms = max(int(target_ms * 0.98), target_ms - 60_000)
    if total_dur_ms >= trigger_ms:
        return staged_tracks, total_dur_ms

    max_artist_backfill = pick_guards.get_max_per_artist(duration_minutes, curation_mode=curation_mode)
    try:
        min_spacing = resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)["min_artist_spacing"]
    except Exception:
        min_spacing = 4
    cooled = cooldown_artists or set()

    norm_titles, recent_artists = _init_backfill_tracking(
        staged_tracks, seen_keys, seen_signatures, artist_counts
    )
    tail_idx = len(staged_tracks)
    while tail_idx > 1 and str(staged_tracks[tail_idx - 1].get("phase") or "").strip().lower() in ("outro", "cooldown"):
        tail_idx -= 1
    added_tracks: List[Dict[str, Any]] = []

    def _fill_from(pool: List[Dict[str, Any]], spacing: int, relax_mood: bool = False) -> None:
        nonlocal total_dur_ms
        if not pool or total_dur_ms >= stop_ms:
            return
        prefix = staged_tracks[:tail_idx] + added_tracks
        ordered = flow_order.backfill_order(prefix, pool, seen_keys) if flow is not None else pool
        for cand in ordered:
            if total_dur_ms >= stop_ms:
                break
            last_track = (staged_tracks[tail_idx - 1] if not added_tracks and tail_idx > 0 else (added_tracks[-1] if added_tracks else None))
            if not _can_append(
                cand, seen_keys, seen_signatures, norm_titles, artist_counts,
                recent_artists, max_artist_backfill, cooled, spacing,
                None if relax_mood else prof,
                None if relax_mood else last_track,
            ):
                continue
            rk = int(cand["rating_key"])
            sig = library_db.canonical_track_signature(cand.get("artist") or "", cand.get("title") or "")
            art = pick_guards._artist_name(cand)
            norm_t = pick_guards.normalize_title(cand.get("title"))
            seen_keys.add(rk)
            seen_signatures.add(sig)
            norm_titles.add((art, norm_t))
            artist_counts[art] = artist_counts.get(art, 0) + 1
            recent_artists.append(art)
            genres_raw = cand.get("genres") or ""
            g_list = library_db.parse_tag_list(genres_raw)[:3]
            added_tracks.append({
                "rating_key": rk,
                "title": cand["title"],
                "artist": cand["artist"],
                "album": cand.get("album", ""),
                "duration_ms": cand["duration_ms"],
                "phase": phase,
                "reason": "Extended session flow match",
                "genre": ", ".join(g_list) if g_list else "",
                "genres": genres_raw,
                "moods": cand.get("moods") or "",
                "is_sonic_bridge": False,
                "user_rating": float(cand.get("user_rating") or 0.0),
                "loudness_lufs": cand.get("loudness_lufs"),
            })
            total_dur_ms += int(cand["duration_ms"])

    _fill_from(candidates, min_spacing)
    if total_dur_ms < stop_ms and fallback_candidates:
        _fill_from(fallback_candidates, min_spacing)
    if total_dur_ms < trigger_ms and min_spacing > 0:
        _fill_from(candidates, 0)
        if total_dur_ms < trigger_ms and fallback_candidates:
            _fill_from(fallback_candidates, 0)
    if total_dur_ms < int(target_ms * 0.5):
        _fill_from(candidates, 0, relax_mood=True)
        if total_dur_ms < int(target_ms * 0.5) and fallback_candidates:
            _fill_from(fallback_candidates, 0, relax_mood=True)

    if added_tracks:
        staged_tracks = staged_tracks[:tail_idx] + added_tracks + staged_tracks[tail_idx:]
    return staged_tracks, total_dur_ms


def finalize_staged_tracks(
    staged_tracks: List[Dict[str, Any]],
    total_dur_ms: int,
    candidates: List[Dict[str, Any]],
    ranked_pool: List[Dict[str, Any]],
    target_prof: Dict[str, Any],
    coh: Any,
    target_ms: int,
    duration_minutes: int,
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    soft_cooldown_artists: Set[str],
    curation_mode: str,
    effective_bridge_mode: str,
    origin: str,
    is_workout: bool = False,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Runs post-pick guards, sonic bridges, post-bridge cleanup, duration backfill,
    and loudness smoothing in an invariant-preserving order.
    """
    staged_tracks, total_dur_ms = pick_guards.apply(
        staged_tracks,
        candidates,
        target_prof,
        coh=coh,
        duration_minutes=duration_minutes,
        cooldown_artists=soft_cooldown_artists,
        curation_mode=curation_mode,
    )

    seen_keys = set(hard_exclude_keys) | {int(t["rating_key"]) for t in staged_tracks if t.get("rating_key") is not None}
    seen_signatures = set(hard_exclude_sigs) | {
        library_db.canonical_track_signature(t.get("artist") or "", t.get("title") or "")
        for t in staged_tracks
    }
    allowed_cand_keys = {int(c["rating_key"]) for c in candidates if str(c.get("rating_key", "")).isdigit()}

    staged_tracks, total_dur_ms = apply_sonic_bridges(
        staged_tracks,
        total_dur_ms,
        target_ms,
        seen_keys,
        seen_signatures,
        curation_mode=curation_mode,
        allowed_candidate_keys=allowed_cand_keys,
        sonic_bridge_mode=effective_bridge_mode,
        flow=coh.flow_plan,
        origin=origin,
    )

    staged_tracks, total_dur_ms = pick_guards.apply_post_bridge(
        staged_tracks,
        duration_minutes=duration_minutes,
        cooldown_artists=soft_cooldown_artists,
        curation_mode=curation_mode,
    )

    seen_keys = set(hard_exclude_keys)
    seen_signatures = set(hard_exclude_sigs)
    artist_counts: Dict[str, int] = {}
    staged_tracks, total_dur_ms = backfill_duration_gap(
        staged_tracks,
        total_dur_ms,
        target_ms,
        duration_minutes,
        candidates,
        seen_keys,
        seen_signatures,
        artist_counts,
        curation_mode=curation_mode,
        flow=coh.flow_plan,
        cooldown_artists=soft_cooldown_artists,
        prof=target_prof,
        fallback_candidates=ranked_pool,
        phase="peak" if is_workout else "flow",
    )

    staged_tracks = smooth_loudness_transitions(staged_tracks, reorder=False)
    return staged_tracks, total_dur_ms
