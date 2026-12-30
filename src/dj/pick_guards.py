"""
src/dj/pick_guards.py
Deterministic post-pick guards and nearest-sonic-neighbour repair for Daily Cadence curation.
Enforces: 1. Opposed moods, 2. Duplicate song editions, 3. Duration bounds (90s-8m),
4. Artist cap & spacing, 5. Adjacent opposite moods, 6. Style-family budget per movement.
"""
from __future__ import annotations

import collections
import logging
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import config
from dj import flow_order, pool_rank, sonic_graph
import library_db

logger = logging.getLogger(__name__)

MIN_DURATION_MS: int = 90_000   # 1 min 30 s
MAX_DURATION_MS: int = 480_000  # 8 min 0 s
MIN_ARTIST_SPACING: int = 4     # tracks between repeats of same artist in long mixes

_EDITION_RE = re.compile(
    r"(?:\s*[\(\[\{]\s*(?:"
    r"long\s+version|extended(?:\s+mix|\s+version|\s+edit)?|"
    r"remix(?:ed)?|dub(?:\s+edit|\s+mix|\s+version)?|"
    r"12(?:\s*in|\s*inch|\")(?:\s+mix|\s+version|\s+edit)?|"
    r"7(?:\s*in|\s*inch|\")(?:\s+mix|\s+version|\s+edit)?|"
    r"remaster(?:ed)?(?:\s*\d{2,4})?|live(?:\s+at[^\)\]\}]*)?|"
    r"radio\s+edit|album\s+version|single\s+version|original\s+mix|"
    r"instrumental|acoustic(?:\s+version)?|bonus\s+track|mono|stereo|deluxe(?:\s+edition)?"
    r")\s*[\)\]\}])|"
    r"(?:\s*[-–—]\s*(?:"
    r"long\s+version|extended(?:\s+mix|\s+version|\s+edit)?|"
    r"remix(?:ed)?|dub(?:\s+edit|\s+mix|\s+version)?|"
    r"12(?:\s*in|\s*inch|\")(?:\s+mix|\s+version|\s+edit)?|"
    r"7(?:\s*in|\s*inch|\")(?:\s+mix|\s+version|\s+edit)?|"
    r"(?:\d{2,4}\s+)?remaster(?:ed)?|remaster(?:ed)?(?:\s*\d{2,4})?|live(?:\s+at[^\)\-\]]*)?|"
    r"radio\s+edit|album\s+version|single\s+version|original\s+mix|"
    r"instrumental|acoustic(?:\s+version)?|deluxe(?:\s+edition)?"
    r").*$)",
    re.IGNORECASE,
)
_PUNCT_RE = re.compile(r"[^\w\s]")
LAST_RUN: Dict[str, Any] = {}


def normalize_title(title: Optional[str]) -> str:
    """Normalizes track title by stripping edition/version tags, punctuation, and whitespace."""
    if not title:
        return ""
    t = _EDITION_RE.sub("", str(title)).lower()
    t = re.sub(r"\s*[\(\[\{][^\)\]\}]*[\)\]\}]", "", t)
    t = _PUNCT_RE.sub(" ", t)
    return " ".join(t.split())


def _artist_name(track: Dict[str, Any]) -> str:
    raw = str(track.get("artist") or "").strip()
    return library_db.normalize_artist_name(raw) or raw.lower()


def _track_moods(track: Dict[str, Any]) -> Set[str]:
    return {m.strip().lower() for m in library_db.parse_tag_list(track.get("moods")) if m and m.strip()}


def _track_family(track: Dict[str, Any]) -> str:
    specific = flow_order._specific(track)
    if specific:
        return sorted(specific)[0]
    styles = flow_order._style_tags(track)
    return sorted(styles)[0] if styles else "unknown"


def get_max_per_artist(duration_minutes: int, curation_mode: str = "balanced") -> int:
    raw = config.get_config("MAX_PER_ARTIST_IN_MIX", "")
    if raw and str(raw).strip().isdigit():
        return max(1, int(raw))
    try:
        from dj.guardrails import resolve_artist_guardrails
        return int(resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)["max_per_artist"])
    except Exception:
        return 2 if duration_minutes >= 90 else 1


def get_min_artist_spacing(duration_minutes: int, curation_mode: str = "balanced") -> int:
    try:
        from dj.guardrails import resolve_artist_guardrails
        return int(resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)["min_artist_spacing"])
    except Exception:
        return MIN_ARTIST_SPACING


def is_opposed_mood(track: Dict[str, Any], prof: Dict[str, Any]) -> bool:
    opposed = prof.get("opposed", set())
    if not opposed:
        return False
    return bool(_track_moods(track) & opposed)


def is_adjacent_opposite_mood(t1: Dict[str, Any], t2: Dict[str, Any]) -> bool:
    m1 = _track_moods(t1)
    m2 = _track_moods(t2)
    calm_opposed = pool_rank._CALM_OPPOSED
    energetic_opposed = pool_rank._ENERGETIC_OPPOSED
    return bool((m1 & calm_opposed and m2 & energetic_opposed) or (m1 & energetic_opposed and m2 & calm_opposed))


def find_violations(
    tracks: List[Dict[str, Any]],
    prof: Dict[str, Any],
    duration_minutes: int,
    cooldown_artists: Optional[Set[str]] = None,
    curation_mode: str = "balanced",
) -> List[Tuple[int, str, str]]:
    """
    Scans tracks for violations.
    Returns list of (index, guard_name, details).
    """
    violations, _ = _scan_violations(
        tracks, prof, duration_minutes, cooldown_artists=cooldown_artists, curation_mode=curation_mode
    )
    return violations


def _scan_violations(
    tracks: List[Dict[str, Any]],
    prof: Dict[str, Any],
    duration_minutes: int,
    cooldown_artists: Optional[Set[str]] = None,
    curation_mode: str = "balanced",
) -> Tuple[List[Tuple[int, str, str]], Dict[int, Set[str]]]:
    """Scans tracks for violations and tracks allowed style families per movement index."""
    violations: List[Tuple[int, str, str]] = []
    allowed_families_by_idx: Dict[int, Set[str]] = {}
    max_per_artist = get_max_per_artist(duration_minutes, curation_mode=curation_mode)
    min_spacing = get_min_artist_spacing(duration_minutes, curation_mode=curation_mode)
    min_spacing = get_min_artist_spacing(duration_minutes, curation_mode=curation_mode)
    cooled = cooldown_artists or set()

    seen_titles: Dict[Tuple[str, str], int] = {}
    artist_positions: Dict[str, List[int]] = collections.defaultdict(list)

    # 1. Per-track checks (mood opposition, duplicates, duration, artist caps)
    for i, t in enumerate(tracks):
        art = _artist_name(t)
        norm_t = normalize_title(t.get("title"))
        key = (art, norm_t)

        # Guard 1: Opposed moods
        if is_opposed_mood(t, prof):
            violations.append((i, "opposed_mood", f"Opposed mood in {t.get('moods')}"))
            continue

        # Guard 2: Same song twice
        if key in seen_titles:
            orig_idx = seen_titles[key]
            violations.append((i, "duplicate_song", f"Duplicate of track {orig_idx + 1} '{t.get('title')}'"))
            continue
        seen_titles[key] = i

        # Guard 3: Duration bounds
        dur = int(t.get("duration_ms") or 0)
        if dur > 0 and (dur < MIN_DURATION_MS or dur > MAX_DURATION_MS):
            violations.append((i, "duration_bounds", f"Duration {round(dur / 1000)}s outside [90s, 480s]"))
            continue

        # Guard 4: Artist cap & spacing
        artist_cap = 1 if art in cooled else max_per_artist
        positions = artist_positions[art]
        if len(positions) >= artist_cap:
            violations.append((i, "artist_cap", f"Artist '{t.get('artist')}' exceeds cap of {artist_cap}"))
            continue
        if min_spacing > 0 and positions and (i - positions[-1]) < (min_spacing + 1):
            violations.append((i, "artist_spacing", f"Artist '{t.get('artist')}' repeats too closely (gap {i - positions[-1] - 1})"))
            continue
        artist_positions[art].append(i)

    # Guard 5: Adjacent opposite moods
    flagged_indices = {v[0] for v in violations}
    for i in range(len(tracks) - 1):
        if i in flagged_indices or (i + 1) in flagged_indices:
            continue
        if is_adjacent_opposite_mood(tracks[i], tracks[i + 1]):
            # Flag the second track if it's less aligned with profile
            target_moods = prof.get("moods", set())
            m1_fit = len(_track_moods(tracks[i]) & target_moods)
            m2_fit = len(_track_moods(tracks[i + 1]) & target_moods)
            offending = (i + 1) if m2_fit <= m1_fit else i
            if offending not in flagged_indices:
                violations.append((offending, "adjacent_opposite_mood", "Jarring energy/mood jump with neighbor"))
                flagged_indices.add(offending)

    # Guard 6: Style-family budget per movement (max 2 distinct families per movement)
    by_movement: Dict[str, List[int]] = collections.defaultdict(list)
    for i, t in enumerate(tracks):
        phase = str(t.get("phase") or "phase").lower()
        by_movement[phase].append(i)

    # Partition uniform or oversized phases into macro movements (e.g. 4 quarters)
    # so continuous multi-hour mixes are not falsely squeezed into 2 families across 50+ tracks.
    movement_windows: List[Tuple[str, List[int]]] = []
    for phase, idxs in by_movement.items():
        if len(idxs) >= 12:
            n_chunks = max(2, min(5, round(len(idxs) / 10)))
            chunk_size = len(idxs) / n_chunks
            for c in range(n_chunks):
                c_start = int(c * chunk_size)
                c_end = int((c + 1) * chunk_size) if c < n_chunks - 1 else len(idxs)
                sub = idxs[c_start:c_end]
                if sub:
                    movement_windows.append((f"{phase}_quarter_{c + 1}", sub))
        else:
            movement_windows.append((phase, idxs))

    for phase, idxs in movement_windows:
        family_counts: collections.Counter = collections.Counter()
        idx_by_fam: Dict[str, List[int]] = collections.defaultdict(list)
        for idx in idxs:
            if idx in flagged_indices:
                continue
            fam = _track_family(tracks[idx])
            family_counts[fam] += 1
            idx_by_fam[fam].append(idx)

        if len(family_counts) > 2:
            top_two = {fam for fam, _ in family_counts.most_common(2)}
            for fam, count in family_counts.items():
                if fam not in top_two:
                    for idx in idx_by_fam[fam]:
                        if idx not in flagged_indices:
                            violations.append((idx, "style_family_budget", f"Family '{fam}' exceeds 2-family budget for movement '{phase}'"))
                            allowed_families_by_idx[idx] = top_two
                            flagged_indices.add(idx)

    violations.sort(key=lambda v: v[0])
    return violations, allowed_families_by_idx


def _is_candidate_eligible(
    cand: Dict[str, Any],
    idx: int,
    current_tracks: List[Dict[str, Any]],
    prof: Dict[str, Any],
    max_per_artist: int,
    cooled_artists: Set[str],
    min_spacing: int = MIN_ARTIST_SPACING,
) -> bool:
    rk = int(cand.get("rating_key") or 0)
    if any(int(t.get("rating_key") or 0) == rk for t in current_tracks):
        return False

    art = _artist_name(cand)
    norm_t = normalize_title(cand.get("title"))
    for i, t in enumerate(current_tracks):
        if i != idx and _artist_name(t) == art and normalize_title(t.get("title")) == norm_t:
            return False

    dur = int(cand.get("duration_ms") or 0)
    if dur > 0 and (dur < MIN_DURATION_MS or dur > MAX_DURATION_MS):
        return False

    if is_opposed_mood(cand, prof):
        return False

    artist_cap = 1 if art in cooled_artists else max_per_artist
    existing_indices = [i for i, t in enumerate(current_tracks) if i != idx and _artist_name(t) == art]
    if len(existing_indices) >= artist_cap:
        return False
    if min_spacing > 0 and existing_indices and any(abs(idx - ex) < (min_spacing + 1) for ex in existing_indices):
        return False

    if idx > 0 and idx - 1 < len(current_tracks):
        if is_adjacent_opposite_mood(current_tracks[idx - 1], cand):
            return False
    if idx + 1 < len(current_tracks):
        if is_adjacent_opposite_mood(cand, current_tracks[idx + 1]):
            return False

    return True


def repair_track(
    idx: int,
    tracks: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    prof: Dict[str, Any],
    max_per_artist: int,
    cooled_artists: Set[str],
    guard: Optional[str] = None,
    details: Optional[str] = None,
    allowed_families: Optional[Set[str]] = None,
    min_spacing: int = MIN_ARTIST_SPACING,
) -> Optional[Dict[str, Any]]:
    prev_track = tracks[idx - 1] if idx > 0 else (tracks[idx + 1] if len(tracks) > 1 else None)
    best_cand = None
    best_dist = 999.0

    for cand in candidates:
        if allowed_families and _track_family(cand) not in allowed_families:
            continue
        if not _is_candidate_eligible(cand, idx, tracks, prof, max_per_artist, cooled_artists, min_spacing=min_spacing):
            continue
        if prev_track is not None:
            dist = flow_order.pair_distance(prev_track, cand)
        else:
            dist = 0.5
        if dist < best_dist:
            best_dist = dist
            best_cand = cand
            if dist < 0.1:
                break

    if best_cand is None:
        return None

    repaired = dict(best_cand)
    repaired["phase"] = tracks[idx].get("phase", "main")
    repaired["is_sonic_bridge"] = False
    reason = f"Pick guard repair ({guard}): {details}" if guard and details else (f"Pick guard repair ({guard})" if guard else "Pick guard repair")
    repaired["replacement_reason"] = reason
    repaired["reason"] = reason
    return repaired


def apply(
    staged_tracks: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    prof: Dict[str, Any],
    coh: Optional[Any] = None,
    duration_minutes: int = 45,
    cooldown_artists: Optional[Set[str]] = None,
    curation_mode: str = "balanced",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Applies post-pick guards to staged_tracks. Repairs violations using nearest sonic neighbours
    from candidates; drops unrepairable tracks. Returns (repaired_tracks, total_duration_ms).
    """
    tracks = [dict(t) for t in staged_tracks]
    cooled = cooldown_artists or set()
    max_per_artist = get_max_per_artist(duration_minutes, curation_mode=curation_mode)
    min_spacing = get_min_artist_spacing(duration_minutes, curation_mode=curation_mode)

    violations_log: collections.Counter = collections.Counter()
    repairs_log: List[Dict[str, str]] = []
    drops_log: List[Dict[str, str]] = []

    # Iterate until clean or capped iterations
    max_passes = 3
    for _ in range(max_passes):
        violations, allowed_families_by_idx = _scan_violations(
            tracks, prof, duration_minutes, cooldown_artists=cooled, curation_mode=curation_mode
        )
        if not violations:
            break

        # Process violations in reverse index order so index shifts on drops don't corrupt indices
        for idx, guard, details in reversed(violations):
            violations_log[guard] += 1
            old_name = f"{tracks[idx].get('artist')} - {tracks[idx].get('title')}"
            replacement = repair_track(
                idx,
                tracks,
                candidates,
                prof,
                max_per_artist,
                cooled,
                guard=guard,
                details=details,
                allowed_families=allowed_families_by_idx.get(idx) if guard == "style_family_budget" else None,
                min_spacing=min_spacing,
            )
            if replacement is not None:
                new_name = f"{replacement.get('artist')} - {replacement.get('title')}"
                tracks[idx] = replacement
                repairs_log.append({"guard": guard, "old": old_name, "new": new_name, "reason": replacement.get("replacement_reason", "")})
            else:
                tracks.pop(idx)
                drops_log.append({"guard": guard, "old": old_name})

    total_dur_ms = sum(int(t.get("duration_ms") or 0) for t in tracks)

    LAST_RUN.clear()
    LAST_RUN.update({
        "violations_count": sum(violations_log.values()),
        "repaired_count": len(repairs_log),
        "dropped_count": len(drops_log),
        "violations_by_guard": dict(violations_log),
        "repairs": repairs_log,
        "drops": drops_log,
    })
    return tracks, total_dur_ms


def apply_post_bridge(
    staged_tracks: List[Dict[str, Any]],
    duration_minutes: int = 45,
    cooldown_artists: Optional[Set[str]] = None,
    curation_mode: str = "balanced",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Lightweight final pass after sonic bridges and duration backfills to enforce
    artist caps and duplicate title guards. Drops any violating bridge/backfill tracks.
    """
    tracks = [dict(t) for t in staged_tracks]
    cooled = cooldown_artists or set()
    max_per_artist = get_max_per_artist(duration_minutes, curation_mode=curation_mode)
    min_spacing = get_min_artist_spacing(duration_minutes, curation_mode=curation_mode)

    seen_titles: Dict[Tuple[str, str], int] = {}
    artist_counts: collections.Counter = collections.Counter()
    clean_tracks: List[Dict[str, Any]] = []

    drops = 0
    for t in tracks:
        art = _artist_name(t)
        norm_t = normalize_title(t.get("title"))
        key = (art, norm_t)

        cap = 1 if art in cooled else max_per_artist
        if artist_counts[art] >= cap or key in seen_titles:
            drops += 1
            continue

        seen_titles[key] = len(clean_tracks)
        artist_counts[art] += 1
        clean_tracks.append(t)

    total_dur_ms = sum(int(t.get("duration_ms") or 0) for t in clean_tracks)
    if drops > 0 and LAST_RUN:
        LAST_RUN["dropped_count"] = LAST_RUN.get("dropped_count", 0) + drops
    return clean_tracks, total_dur_ms


def record_provenance(ledger: Any) -> None:
    """Records pick guards provenance into ledger if active."""
    if not LAST_RUN or not hasattr(ledger, "record_module"):
        return
    count = LAST_RUN.get("violations_count", 0)
    repairs = LAST_RUN.get("repaired_count", 0)
    drops = LAST_RUN.get("dropped_count", 0)

    if count == 0:
        ledger.record_module(
            module_id="pick_guards",
            display_name="Curation Integrity Guards",
            category="integrity",
            status="nominal",
            input_summary="Verified mood opposition, artist caps, durations, and duplicate signatures.",
            output_summary="All tracks passed integrity guards with 0 violations.",
            data_returned="Integrity check: 0 violations detected across moods, artists, durations, and styles.",
        )
        return

    v_parts = [f"{k}: {v}" for k, v in LAST_RUN.get("violations_by_guard", {}).items()]
    summary = f"Repaired {repairs} and dropped {drops} tracks across {count} guard violations ({', '.join(v_parts)})."
    details = [summary]
    for r in LAST_RUN.get("repairs", []):
        details.append(f"• [{r.get('guard')}] Replaced '{r.get('old')}' with '{r.get('new')}'")
    for d in LAST_RUN.get("drops", []):
        details.append(f"• [{d.get('guard')}] Dropped '{d.get('old')}'")

    ledger.record_module(
        module_id="pick_guards",
        display_name="Curation Integrity Guards",
        category="integrity",
        status="active",
        input_summary="Enforced mood opposition, artist spacing, durations, and duplicate signatures.",
        output_summary=summary,
        data_returned="\n".join(details),
    )
