"""
src/hevy_methods.py
Cadence Fit curation methods & rotation:
  auto_routine   - Inspects routine title/exercises, readiness, and same-day load
  plateau        - Sustained peak drive from warmup through the final track
  interval_wave  - Alternating peak surge blocks and active-recovery grooves
  pyramid_ramp   - Gradual energy climb saving top energy + 4★+ anthems for the final third
  deload_flow    - Smooth rhythmic groove with gentler dynamics; avoids harsh compressed spikes
  fast_relay     - Zero-LLM offline mix built from Fit genres, Sonic Graph, and energy bounds
  rotate         - Cycles Plateau -> Interval Wave -> Pyramid Ramp (safety-guarded on Recovery)
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from typing import Any, Dict, List, Optional, Tuple

import config
from config import APP_SUPPORT_STATE_DIR, get_config
from core.atomic_io import atomic_write_json
from dj import method_rotation, tempo_flow
from dj.curation_methods import VALID_FIT_METHODS
from logger import get_logger
import smart_dj
import wearable_sync

logger = get_logger("hevy_methods", category="FIT")

FIT_METHOD_STATE_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "cadence_fit_method_history.json")
ROTATION_ORDER: Tuple[str, ...] = ("plateau", "interval_wave", "pyramid_ramp")

_DELOAD_KWS = ("deload", "post-op", "post op", "mobility", "stretch", "recovery", "rehab", "yoga")
_INTERVAL_KWS = ("hiit", "interval", "circuit", "tabata", "core", "abs", "conditioning", "metcon", "sprint", "superset")
_PYRAMID_KWS = ("strength", "heavy", "power", "barbell", "squat", "deadlift", "bench", "hypertrophy", "upper", "lower")


def _load_rotation_history(path: str = FIT_METHOD_STATE_FILE) -> List[str]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("recent"), list):
            return [str(x) for x in data["recent"] if str(x)]
    except (OSError, ValueError):
        pass
    return []


def record_fit_method_used(resolved: str, path: str = FIT_METHOD_STATE_FILE) -> None:
    if resolved not in ROTATION_ORDER and resolved != "deload_flow":
        return
    recent = _load_rotation_history(path)
    recent.append(resolved)
    atomic_write_json(path, {"recent": recent[-12:]})


def resolve_fit_method(
    routine: Optional[Dict[str, Any]] = None,
    readiness_tier: Optional[str] = None,
    same_day_trained: bool = False,
    day_strain: Optional[float] = None,
    explicit: Optional[str] = None,
    state_path: str = FIT_METHOD_STATE_FILE,
) -> Tuple[str, str, str]:
    """Returns `(configured_method, resolved_method, reason)`."""
    raw = (explicit or get_config("CADENCE_FIT_METHOD", getattr(config, "CADENCE_FIT_METHOD", "auto_routine")) or "auto_routine")
    cfg_method = str(raw).strip().lower()
    if cfg_method not in VALID_FIT_METHODS:
        cfg_method = "auto_routine"

    title_low = str((routine or {}).get("title") or "").strip().lower()
    r_clean = str(readiness_tier or "").strip().lower()
    is_recovery = r_clean in ("recovery", "low") or any(kw in title_low for kw in _DELOAD_KWS)

    if cfg_method == "rotate":
        if is_recovery:
            return cfg_method, "deload_flow", "Rotation safety override: recovery readiness or deload routine"
        recent = _load_rotation_history(state_path)
        daypart = method_rotation.current_daypart()
        nxt, _scores, reason = method_rotation.pick_weighted_method(ROTATION_ORDER, recent, daypart=daypart)
        return cfg_method, nxt, reason

    if cfg_method == "auto_routine":
        if is_recovery:
            return cfg_method, "deload_flow", "Detected recovery readiness or deload/mobility routine"
        if same_day_trained and (day_strain is not None and float(day_strain) >= 12.0):
            return cfg_method, "interval_wave", "Second session today with elevated strain -> rhythmic wave pacing"
        if any(kw in title_low for kw in _INTERVAL_KWS):
            return cfg_method, "interval_wave", "Matched HIIT/circuit/core profile"
        if any(kw in title_low for kw in _PYRAMID_KWS):
            return cfg_method, "pyramid_ramp", "Matched heavy strength/hypertrophy profile"
        return cfg_method, "plateau", "Default sustained workout plateau"

    return cfg_method, cfg_method, f"Explicitly selected Fit method '{cfg_method}'"


def fit_method_prompt_directive(resolved_method: str, same_day_second: bool = False) -> str:
    extra = " Acute note: athlete already logged training earlier today — keep rhythms locked without frantic overload." if same_day_second else ""
    table = {
        "plateau": "Fit Method (SUSTAINED PLATEAU): After a 1-2 track warmup, lock into steady driving tempo and maintain high working energy all the way through the last song." + extra,
        "interval_wave": "Fit Method (INTERVAL / WAVE SURGE): Alternate 2 high-intensity surge tracks with 1 controlled rhythmic groove track across the main body to pace work/rest waves." + extra,
        "pyramid_ramp": "Fit Method (PROGRESSIVE PYRAMID RAMP): Build intensity progressively across thirds and place your hardest-driving, highest-rated lifting anthems in the final 25-30% finisher." + extra,
        "deload_flow": "Fit Method (DELOAD & MOBILITY FLOW): Maintain smooth, uplifting rhythmic momentum at moderate intensity (~0.45-0.70 energy); avoid harsh compressed dissonance or abrasive peaks." + extra,
        "fast_relay": "Fit Method (FAST GYM RELAY): High-cohesion offline sonic relay built from local catalog ratings and energy." + extra,
        "beatmatch_relay": "Fit Method (DJ BEATMATCH): Zero-LLM BPM corridor and Camelot harmonic beatmatch tailored to your workout routine." + extra,
    }
    return table.get(resolved_method, "")


def fit_ai_curation_method(resolved_method: str) -> Optional[str]:
    """Maps a Fit method onto the shared `dj.engine` strategy when a specific engine bias helps."""
    if resolved_method == "deload_flow":
        return "flow_instrumental"
    if resolved_method == "interval_wave":
        return "sonic_chain"
    return None


def _track_energy(track: Dict[str, Any]) -> float:
    e = track.get("acoustic_energy_score")
    if e is None:
        return 0.55
    try:
        return float(e)
    except (TypeError, ValueError):
        return 0.55


def apply_fit_pacing(tracks: List[Dict[str, Any]], resolved_method: str) -> List[Dict[str, Any]]:
    """
    Applies light deterministic pacing adjustments to generated tracks for `pyramid_ramp`
    and `interval_wave`, keeping leading warmup and trailing cooldown tracks intact.
    """
    if len(tracks) < 5 or resolved_method not in ("pyramid_ramp", "interval_wave"):
        return tracks

    lead_end = 1
    while lead_end < len(tracks) and str(tracks[lead_end].get("phase") or "").lower() == "warmup":
        lead_end += 1
    tail_start = len(tracks)
    while tail_start > lead_end and str(tracks[tail_start - 1].get("phase") or "").lower() == "cooldown":
        tail_start -= 1
    head = list(tracks[:lead_end])
    middle = list(tracks[lead_end:tail_start])
    tail = list(tracks[tail_start:])
    if len(middle) < 3:
        return tracks

    has_bpm = sum(1 for t in middle if t.get("bpm")) >= max(3, len(middle) // 2) and tempo_flow.align_mode() != "off"
    if resolved_method == "pyramid_ramp":
        middle_sorted = sorted(
            middle,
            key=lambda t: (
                round(float(t["bpm"]) / 3.0) if (has_bpm and t.get("bpm")) else round(_track_energy(t), 2),
                round(_track_energy(t), 2),
                1 if float(t.get("user_rating") or 0) >= 8.0 else 0,
            ),
        )
        return head + middle_sorted + tail

    # interval_wave: interleave high energy peaks with moderate energy grooves (2:1)
    ordered = sorted(
        middle,
        key=lambda t: (float(t["bpm"]) if (has_bpm and t.get("bpm")) else 0.0, _track_energy(t)),
        reverse=True,
    )
    split = max(1, (len(ordered) * 2) // 3)
    peaks = ordered[:split]
    grooves = list(reversed(ordered[split:]))
    waved: List[Dict[str, Any]] = []
    pi = gi = 0
    while pi < len(peaks) or gi < len(grooves):
        for _ in range(2):
            if pi < len(peaks):
                waved.append(peaks[pi])
                pi += 1
        if gi < len(grooves):
            waved.append(grooves[gi])
            gi += 1
    return head + waved + tail


def generate_fast_relay(
    clean_title: str,
    target_duration: int,
    prompt: str,
    cooldown_artists: List[str],
    reason: str,
    method: str = "fast_relay",
) -> Dict[str, Any]:
    """Zero-LLM offline workout relay using `smart_dj` / `beatmatch_local` + Fit provenance module."""
    curated = smart_dj.generate_workout_playlist(
        duration_minutes=target_duration,
        prompt=prompt,
        routine_title=clean_title,
        exclude_artists=cooldown_artists,
        curation_method=method,
    )
    tracks = curated.get("tracks", [])
    rks = [t.get("rating_key") for t in tracks if t.get("rating_key")]
    is_bm = method == "beatmatch_relay"
    prov = {
        "sonic_engine": "beatmatch_relay" if is_bm else "fast_relay",
        "sonic_label": "DJ Beatmatch (Offline)" if is_bm else "Fast Gym Relay (Offline)",
        "sonic_status": "local",
        "sonic_summary": f"Zero-LLM {'beatmatch' if is_bm else 'relay'}: {reason}",
        "bridges_count": 0,
        "audiomuse_bridges": 0,
        "plex_bridges": 0,
        "volume_matched": False,
        "modules": [
            {
                "module_id": "curation_method",
                "display_name": f"Curation Method ({'DJ Beatmatch' if is_bm else 'Fast Gym Relay'})",
                "category": "strategy",
                "status": "active",
                "input_summary": f"Routine '{clean_title}' ({target_duration}m)",
                "output_summary": "Offline BPM, Camelot & sonic graph sequencing without cloud LLM latency." if is_bm else "Offline heuristic + sonic graph sequencing without cloud LLM latency.",
                "data_returned": reason,
                "metrics": [{"label": "Tracks", "value": str(len(tracks))}],
            }
        ],
    }
    return {
        "tracks": tracks,
        "rks": rks,
        "rationale": curated.get("dj_rationale") or f"{'DJ Beatmatch' if is_bm else 'Fast Gym Relay'} mix for {clean_title}.",
        "curation_provenance": prov,
    }


def resolve_fit_snapshot(
    routine: Dict[str, Any],
    prompt: str,
    explicit_method: Optional[str] = None,
    force_refresh: bool = True,
) -> Dict[str, Any]:
    """Extracts readiness tier, same-day workout strain, resolves the Fit method, and enriches `prompt`."""
    if force_refresh:
        wearable_sync.ensure_fresh_wearables(force=True, include_hevy=True)
    readiness_tier = None
    same_day_trained = False
    day_strain = None
    try:
        from pulse.signals import build_signal_snapshot
        snap = {s.get("name"): s for s in build_signal_snapshot()}
        bio = snap.get("readiness")
        bio_val = (bio.get("value") or {}) if (bio and bio.get("status") in ("live", "fallback")) else {}
        if bio_val:
            readiness_tier = bio_val.get("tier") or bio_val.get("readiness")
        wk = snap.get("workout")
        if wk and wk.get("status") in ("live", "fallback"):
            wk_val = wk.get("value") or {}
            same_day_trained = bool(wk_val.get("is_trained_today"))
            day_strain = wk_val.get("strain") if wk_val.get("strain") is not None else bio_val.get("strain")
        else:
            day_strain = bio_val.get("strain")
    except Exception:
        pass

    cfg_m, res_m, reason = resolve_fit_method(
        routine=routine,
        readiness_tier=readiness_tier,
        same_day_trained=same_day_trained,
        day_strain=day_strain,
        explicit=explicit_method,
    )
    directive = fit_method_prompt_directive(res_m, same_day_second=same_day_trained)
    enriched_prompt = f"{prompt} {directive}".strip() if directive else prompt
    return {
        "readiness_tier": readiness_tier,
        "same_day_trained": same_day_trained,
        "configured_method": cfg_m,
        "resolved_method": res_m,
        "reason": reason,
        "prompt": enriched_prompt,
        "ai_method": fit_ai_curation_method(res_m),
    }


def attach_fit_method_provenance(prov: Any, fit_info: Dict[str, Any]) -> Any:
    if not isinstance(prov, dict):
        return prov
    res_m = fit_info.get("resolved_method") or "plateau"
    cfg_m = fit_info.get("configured_method") or res_m
    prov["fit_method"] = res_m
    prov["fit_method_configured"] = cfg_m
    mods = prov.setdefault("modules", [])
    if not any(m.get("module_id") == "fit_method" for m in mods):
        mods.insert(0, {
            "module_id": "fit_method",
            "display_name": f"Fit Method ({res_m.replace('_', ' ').title()})",
            "category": "strategy",
            "status": "active",
            "input_summary": f"Configured Fit Method: {cfg_m}",
            "output_summary": str(fit_info.get("reason") or res_m),
            "data_returned": f"Configured={cfg_m} • Resolved={res_m}",
        })
    return prov
