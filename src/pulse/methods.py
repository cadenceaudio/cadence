"""
src/pulse/methods.py
Daily Cadence curation methods and multi-method rotation:
  context_archetype - Weather + readiness + workout + daypart classifier (Default)
  circadian_mirror  - Mirrors organic plays from play_events around this wall-clock hour (+/- 2h)
  picks_hybrid      - Anchors on the #1 matching Cadence Pick genre for today's conditions
  sonic_drift       - Anchors on CLAP texture + an organic favorite and drifts by sonic similarity
  rotate            - Rotates across ready methods via daily_pulse_method_history.json
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from typing import Any, Dict, List, Optional, Tuple

import config
from config import APP_SUPPORT_STATE_DIR, get_config
from core.atomic_io import atomic_write_json
from dj.curation_methods import VALID_DAILY_METHODS
from logger import get_logger
from pulse import living as pulse_living, outcomes as pulse_outcomes

logger = get_logger("pulse_methods", category="PULSE")

PULSE_METHOD_STATE_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "daily_pulse_method_history.json")
DAILY_ROTATION_ORDER: Tuple[str, ...] = (
    "context_archetype",
    "circadian_mirror",
    "picks_hybrid",
    "sonic_drift",
    "bass_showcase",
)


def _load_history(path: str = PULSE_METHOD_STATE_FILE) -> List[str]:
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


def record_pulse_method_used(resolved: str, path: str = PULSE_METHOD_STATE_FILE) -> None:
    if not resolved:
        return
    recent = _load_history(path)
    recent.append(resolved)
    atomic_write_json(path, {"recent": recent[-16:]})


def resolve_pulse_method(
    explicit: Optional[str] = None,
    now_dt: Optional[datetime] = None,
    state_path: str = PULSE_METHOD_STATE_FILE,
) -> Tuple[str, str, str, Dict[str, Any]]:
    """
    Returns `(configured_method, resolved_method, reason, prefetched_signals)`.
    Degrades seamlessly when circadian play history or picks are thin.
    """
    raw = (explicit or get_config("DAILY_PULSE_METHOD", getattr(config, "DAILY_PULSE_METHOD", "context_archetype")) or "context_archetype")
    cfg_method = str(raw).strip().lower()
    if cfg_method not in VALID_DAILY_METHODS:
        cfg_method = "context_archetype"

    dt = now_dt or datetime.now()
    prefetched: Dict[str, Any] = {}

    if cfg_method != "rotate":
        if cfg_method == "circadian_mirror":
            prof = _safe_circadian(dt.hour)
            prefetched["circadian"] = prof
            if prof.get("play_count", 0) < 3:
                return cfg_method, "context_archetype", "Fewer than 3 organic plays around this hour; fell back to Context Archetype", prefetched
            return cfg_method, "circadian_mirror", f"Matched {prof['play_count']} organic plays around {dt.strftime('%-I %p')}", prefetched
        return cfg_method, cfg_method, f"Daily Method: {cfg_method}", prefetched

    recent = _load_history(state_path)
    last = recent[-1] if recent else None
    eligible: List[str] = []
    for cand in DAILY_ROTATION_ORDER:
        if cand == "circadian_mirror":
            prof = _safe_circadian(dt.hour)
            prefetched["circadian"] = prof
            if prof.get("play_count", 0) < 3:
                continue
        eligible.append(cand)
    if not eligible:
        return cfg_method, "context_archetype", "Smart Rotate -> Context Archetype", prefetched

    raw_phase = pulse_living.get_active_circadian_phase(dt)
    daypart = "morning" if raw_phase == "pre_morning" else raw_phase
    picked, _scores, reason = pulse_outcomes.pick_weighted_method(eligible, recent, daypart=daypart, now=dt.timestamp())
    if picked == "circadian_mirror" and prefetched.get("circadian"):
        reason = f"Smart Rotate -> Circadian Mirror ({prefetched['circadian']['play_count']} plays near {dt.strftime('%-I %p')})"
    elif picked == eligible[0] and len(eligible) == 1 and picked != last:
        reason = f"Smart Rotate -> {picked} (after {last or 'start'})"
    return cfg_method, picked, reason, prefetched


def _safe_circadian(hour: int) -> Dict[str, Any]:
    try:
        from dj import signal_mining
        return signal_mining.circadian_profile(target_hour=hour, window_hours=2, days=60)
    except Exception as exc:
        logger.debug(f"[PULSE_METHODS] Circadian query failed: {exc}")
        return {"play_count": 0}


def apply_daily_method(
    ctx: Dict[str, Any],
    summary: Dict[str, Any],
    now_dt: datetime,
    resolved_method: str,
    configured_method: str,
    reason: str,
    prefetched: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Mutates `ctx` prompt & `summary["pulse_context"]` metadata for the chosen Daily method and returns:
    `{"seed_pool_keys": list|None, "seed_pool_genre": str|None, "engine_method": str|None}`.
    """
    pc = dict(summary.get("pulse_context") or {})
    pc["pulse_method"] = resolved_method
    pc["pulse_method_configured"] = configured_method
    pc["pulse_method_reason"] = reason
    summary["pulse_context"] = pc

    result: Dict[str, Any] = {
        "seed_pool_keys": None,
        "seed_pool_genre": None,
        "engine_method": "adaptive",
    }

    if resolved_method == "circadian_mirror":
        prof = (prefetched or {}).get("circadian") or _safe_circadian(now_dt.hour)
        artists = prof.get("top_artists") or []
        genres = prof.get("top_genres") or []
        moods = prof.get("top_moods") or []
        seeds = prof.get("seed_rating_keys") or []
        if artists or genres:
            line = (
                f"Circadian habit mirror ({prof.get('play_count', 0)} organic plays around {now_dt.strftime('%-I %p')}): "
                f"lean into tones like {', '.join((genres + moods)[:5])}"
                + (f" and artists like {', '.join(artists[:5])}." if artists else ".")
                + " Pacing: open on recognizable favorites from this listening window, build through "
                "complementary deep cuts with smooth transitions, and settle cleanly into the closing mood."
            )
            ctx["prompt"] = f"{ctx['prompt']} {line}"
        if seeds:
            result["seed_pool_keys"] = list(seeds[:12])
            result["seed_pool_genre"] = genres[0] if genres else None

    elif resolved_method == "picks_hybrid":
        try:
            import genre_picks
            w = ctx.get("weather") or {}
            bio = ctx.get("readiness") or {}
            p_ctx = genre_picks.build_context(weather=w, readiness=bio, now=now_dt)
            picks_res = genre_picks.build_picks(ctx=p_ctx, count=5, now=now_dt, record=False) or {}
            scored = picks_res.get("picks") or []
            # Prefer top non-wildcard genre when available
            chosen = next(
                (g for g in scored if "wildcard" not in str(g.get("reason") or "").lower()),
                scored[0] if scored else None,
            )
            if chosen:
                g_name = chosen.get("genre") or chosen.get("name") or ""
                if g_name:
                    tracks = (chosen.get("tracks") or [])[:25]
                    keys = [int(t["rating_key"]) for t in tracks if t.get("rating_key")]
                    if keys:
                        result["seed_pool_keys"] = keys
                        result["seed_pool_genre"] = g_name
                    ctx["prompt"] = (
                        f"{ctx['prompt']} Pick-of-the-Day anchor: weave '{g_name}' as today's core lane "
                        f"while keeping transitions smooth."
                    )
                    pc["pulse_method_reason"] = f"Pick-of-the-Day Hybrid anchored on '{g_name}'"
        except Exception as exc:
            logger.debug(f"[PULSE_METHODS] Picks hybrid fallback: {exc}")

    elif resolved_method == "sonic_drift":
        prof = (prefetched or {}).get("circadian") or _safe_circadian(now_dt.hour)
        seeds = prof.get("seed_rating_keys") or []
        if seeds:
            result["seed_pool_keys"] = list(seeds[:4])
        result["engine_method"] = "sonic_chain"
        ctx["prompt"] = (
            f"{ctx['prompt']} Sonic Drift: prioritize close track-to-track sonic continuity and "
            "drift organically from the anchor textures."
        )

    elif resolved_method == "bass_showcase":
        result["engine_method"] = "bass_showcase"
        cue = (
            "focus on deep sub-bass extension, trip-hop rumble, and warm acoustic/upright bass dynamics."
            if now_dt.hour >= 17 or now_dt.hour < 6
            else "blend tight mid-bass punch, articulated funk/electronic basslines, and wide dynamic headroom."
        )
        ctx["prompt"] = f"{ctx['prompt']} Bass Showcase: {cue}"
        if configured_method != "rotate":
            pc["pulse_method_reason"] = "Bass Showcase (Sub + Punch + Dynamics)"

    return result
