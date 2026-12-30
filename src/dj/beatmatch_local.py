"""
src/dj/beatmatch_local.py
Zero-LLM deterministic DJ Beatmatch playlist builder and offline LLM-outage failover.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Set, Tuple

from core import playlist_classes
from dj import candidates as dj_candidates
from dj import guardrails as dj_guardrails
from dj import sonic_graph, tempo_flow
import hevy_bridge
import library_bpm
import library_db
from state.models import StagedPlaylistEnvelope
from state.repository import StateRepository


def _pair_cost(a: Dict[str, Any], b: Dict[str, Any], use_sonic: bool) -> float:
    weights: List[Tuple[float, float]] = []
    bd = tempo_flow.bpm_distance(a.get("bpm"), b.get("bpm"))
    if bd is not None:
        weights.append((0.40, bd))
    cd = tempo_flow.camelot_distance(a.get("camelot_key"), b.get("camelot_key"))
    if cd is not None:
        weights.append((0.20, cd))
    if use_sonic:
        sd = sonic_graph.distance(int(a["rating_key"]), int(b["rating_key"]))
        if sd is not None:
            weights.append((0.25, sd))
    la, lb = a.get("loudness_lufs"), b.get("loudness_lufs")
    if la is not None and lb is not None:
        weights.append((0.15, min(1.0, abs(float(la) - float(lb)) / 8.0)))
    if not weights:
        return 0.5
    return sum(w * v for w, v in weights) / sum(w for w, _ in weights)


def _sequence_chain(
    pool: List[Dict[str, Any]],
    target_ms: int,
    fit_method: str,
    lo: float,
    hi: float,
    is_ramp: bool,
    duration_minutes: int,
    curation_mode: str,
) -> List[Dict[str, Any]]:
    try:
        gr = dj_guardrails.resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)
        max_art, min_gap = gr["max_per_artist"], gr["min_artist_spacing"]
    except Exception:
        max_art, min_gap = (1 if duration_minutes <= 60 else 2), 4

    use_sonic = False
    if sonic_graph.enabled():
        keys = [int(t["rating_key"]) for t in pool[:100] if t.get("rating_key")]
        try:
            sonic_graph.prefetch(keys, budget_s=4.0)
            use_sonic = any(sonic_graph.neighbors(k, fetch=False) for k in keys[:5])
        except Exception:
            use_sonic = False

    def eligible(cand: Dict[str, Any], art_cnt: Dict[str, int], recent: List[str]) -> bool:
        art = library_db.normalize_artist_name(cand.get("artist") or "")
        if art_cnt.get(art, 0) >= max_art:
            return False
        return not (min_gap > 0 and art in recent[-min_gap:])

    anchor_pool = [t for t in pool if t.get("bpm") and lo <= float(t["bpm"]) <= hi] or [t for t in pool if t.get("bpm")] or pool
    if is_ramp or fit_method == "pyramid_ramp":
        anchor = min(anchor_pool[:25], key=lambda t: float(t.get("bpm") or 120.0))
    else:
        mid_bpm = (lo + hi) / 2.0
        anchor = min(anchor_pool[:25], key=lambda t: abs(float(t.get("bpm") or mid_bpm) - mid_bpm))

    chosen = [anchor]
    used_keys = {int(anchor["rating_key"])}
    art_cnt = {library_db.normalize_artist_name(anchor.get("artist") or ""): 1}
    recent = [library_db.normalize_artist_name(anchor.get("artist") or "")]
    dur_ms = int(anchor.get("duration_ms") or 210000)

    while dur_ms < target_ms:
        avail = [t for t in pool if int(t["rating_key"]) not in used_keys and eligible(t, art_cnt, recent)]
        if not avail:
            break
        cur = chosen[-1]
        if is_ramp or fit_method == "pyramid_ramp":
            cur_b = float(cur.get("bpm") or lo)
            stepped = [t for t in avail if t.get("bpm") and cur_b - 1.0 <= float(t["bpm"]) <= cur_b + 9.5]
            pick_pool = stepped or avail
            nxt = min(pick_pool, key=lambda t: _pair_cost(cur, t, use_sonic) + (0.0 if not t.get("bpm") else abs(float(t["bpm"]) - (cur_b + 2.5)) / 25.0))
        elif fit_method == "interval_wave":
            want_high = (len(chosen) % 3) != 0
            w_pool = [t for t in avail if t.get("bpm") and ((float(t["bpm"]) >= 126.0) if want_high else (float(t["bpm"]) < 126.0))] or avail
            nxt = min(w_pool, key=lambda t: _pair_cost(cur, t, use_sonic))
        else:
            tight = [t for t in avail if (tempo_flow.effective_bpm_delta(cur.get("bpm"), t.get("bpm")) or (99,))[0] <= 6.0]
            nxt = min(tight or avail, key=lambda t: _pair_cost(cur, t, use_sonic))
        chosen.append(nxt)
        used_keys.add(int(nxt["rating_key"]))
        art = library_db.normalize_artist_name(nxt.get("artist") or "")
        art_cnt[art] = art_cnt.get(art, 0) + 1
        recent.append(art)
        dur_ms += int(nxt.get("duration_ms") or 210000)

    return chosen


def generate_deterministic_beatmatch(
    prompt: str,
    duration_minutes: int = 45,
    curation_mode: str = "balanced",
    routine_title: Optional[str] = None,
    curation_method: str = "beatmatch_local",
    exclude_keys: Optional[Set[int]] = None,
    exclude_signatures: Optional[Set[str]] = None,
    exclude_artists: Optional[Set[str]] = None,
    fallback_reason: Optional[str] = None,
    persist_staged: bool = False,
) -> Optional[Dict[str, Any]]:
    start_t = time.time()
    tax = dj_candidates.extract_musical_taxonomy_from_prompt(prompt or "")
    kw = tax.get("clean_keywords") or dj_candidates.extract_prompt_keywords(prompt or "")
    pool = library_db.query_candidate_pool(
        keywords=kw, moods=tax.get("moods"), genres=tax.get("genres"), styles=tax.get("styles"),
        seed_artists=tax.get("seed_artists"), pool_limit=500, curation_mode=curation_mode,
        exclude_keys=exclude_keys, exclude_signatures=exclude_signatures, exclude_artists=exclude_artists,
    )
    if len(pool) < 30:
        pool = library_db.query_candidate_pool(
            keywords=[], pool_limit=400, curation_mode=curation_mode,
            exclude_keys=exclude_keys, exclude_signatures=exclude_signatures, exclude_artists=exclude_artists,
        )
    if not pool:
        return None
    library_bpm.lazy_hydrate_candidates_deezer(pool, max_items=15, budget_s=2.5)
    cov = tempo_flow.evaluate_pool_coverage(pool)
    if cov["tier"] == "fallback":
        return None

    cm = str(curation_method or "")
    fit_m = "pyramid_ramp" if "pyramid" in cm else ("interval_wave" if "interval" in cm else ("deload_flow" if "deload" in cm else "plateau"))
    eff_mode = "strict" if cm in ("beatmatch_local", "beatmatch_relay") else tempo_flow.align_mode()
    biased_pool, corridor_note = tempo_flow.apply_corridor_bias(
        pool, mode=eff_mode, prompt=prompt, fit_method=fit_m, curation_method=cm,
    )
    lo, hi, spec = tempo_flow.infer_corridor(prompt, fit_m, tempo_flow.target_preset(), biased_pool)
    tracks_raw = _sequence_chain(biased_pool[:250], duration_minutes * 60000, fit_m, lo, hi, bool(spec.get("ramp")), duration_minutes, curation_mode)
    if not tracks_raw:
        return None

    staged: List[Dict[str, Any]] = []
    for idx, t in enumerate(tracks_raw):
        bpm_txt = f"{round(float(t['bpm']))} BPM" if t.get("bpm") else ""
        key_txt = str(t.get("camelot_key") or "")
        badge = " · ".join(filter(bool, [bpm_txt, key_txt]))
        staged.append({
            "rating_key": int(t["rating_key"]),
            "title": t["title"],
            "artist": t["artist"],
            "album": t.get("album", ""),
            "duration_ms": int(t.get("duration_ms") or 210000),
            "phase": "warmup" if idx == 0 else "flow",
            "reason": f"Beatmatch ({badge})" if badge else "Sonic Flow",
            "genres": t.get("genres") or "",
            "moods": t.get("moods") or "",
            "is_sonic_bridge": False,
            "user_rating": float(t.get("user_rating") or 0.0),
            "loudness_lufs": t.get("loudness_lufs"),
            "bpm": t.get("bpm"),
            "camelot_key": t.get("camelot_key"),
        })

    tsum = tempo_flow.transition_summary(staged)
    total_mins = round(sum(t["duration_ms"] for t in staged) / 60000.0, 1)
    title = hevy_bridge.format_hevy_playlist_title(routine_title, engine_prefix="Continuum Fit") if routine_title else playlist_classes.normalize_title("[Continuum AI] - DJ Beatmatch Mix")
    stats_line = f"Avg Δ{tsum['avg_bpm_delta']} BPM" if tsum.get("avg_bpm_delta") is not None else "BPM Flow"
    if tsum.get("harmonic_pct") is not None:
        stats_line += f" • {tsum['harmonic_pct']}% harmonic"
    rationale = f"• Curated by Local DJ Beatmatch ({stats_line})\n• {corridor_note or spec.get('label', 'Tempo Corridor')}"
    if fallback_reason:
        rationale = f"• Fallback: Local Deterministic Beatmatch ({fallback_reason})\n{rationale}"

    payload = {
        "title": title, "playlist_title": title, "routine_title": routine_title,
        "rationale": rationale, "dj_rationale": rationale,
        "target_duration_minutes": duration_minutes, "duration_minutes": total_mins,
        "track_count": len(staged), "created_at": int(time.time()),
        "generation_time_sec": round(time.time() - start_t, 2),
        "engine": "smart_local", "model": "beatmatch_local", "provider": "smart_local",
        "tracks": staged, "transition_summary": tsum, "coverage_notice": cov.get("notice") or "",
    }
    if persist_staged:
        StateRepository().save_staged_playlist(StagedPlaylistEnvelope.from_dict(payload))
    return {"success": True, **payload}


def try_local_beatmatch_fallback(
    prompt: str,
    duration_minutes: int = 45,
    curation_mode: str = "balanced",
    curation_method: Optional[str] = None,
    exclude_keys: Optional[Set[int]] = None,
    exclude_signatures: Optional[Set[str]] = None,
    exclude_artists: Optional[Set[str]] = None,
    routine_title: Optional[str] = None,
    fallback_reason: Optional[str] = None,
    persist_staged: bool = True,
) -> Optional[Dict[str, Any]]:
    cm = str(curation_method or "").strip().lower()
    if cm in ("beatmatch_local", "beatmatch_relay"):
        return generate_deterministic_beatmatch(
            prompt=prompt, duration_minutes=duration_minutes, curation_mode=curation_mode,
            routine_title=routine_title, curation_method=cm, exclude_keys=exclude_keys,
            exclude_signatures=exclude_signatures, exclude_artists=exclude_artists,
            fallback_reason=fallback_reason, persist_staged=persist_staged,
        )
    if tempo_flow.align_mode() == "off":
        return None
    tax = dj_candidates.extract_musical_taxonomy_from_prompt(prompt or "")
    origin = "cadence_fit" if routine_title else ""
    if tempo_flow.align_mode() == "auto" and not tempo_flow.is_beat_driven_context(prompt=prompt, taxonomy=tax, origin=origin, curation_method=cm):
        return None
    return generate_deterministic_beatmatch(
        prompt=prompt, duration_minutes=duration_minutes, curation_mode=curation_mode,
        routine_title=routine_title, curation_method=cm or "auto_beatmatch",
        exclude_keys=exclude_keys, exclude_signatures=exclude_signatures, exclude_artists=exclude_artists,
        fallback_reason=fallback_reason, persist_staged=persist_staged,
    )
