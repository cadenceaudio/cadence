"""src/pulse/signals.py
Unified signal snapshot and fallback chains for Daily Pulse curation:
1. Readiness: live Oura / WHOOP -> Equilibrium CSV -> unconfigured telemetry fallback -> Apple Health CSV -> missing.
2. Workout: Hevy workout today -> Oura exercise/workout -> WHOOP workout/strain -> readiness CSV -> missing.
3. Weather: Open-Meteo live -> cached < 3h (stale) -> missing (no fake 68°F).
4. Listening: play_ledger organic plays -> Last.fm chart -> missing.
"""
from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import config
import live_readiness
import logger as central_logger
import oura_client as local_oura_client
import oura_telemetry as local_oura
from pulse._compat import resolve_hook
import readiness as local_readiness
import whoop_client as local_whoop_client
import whoop_telemetry as local_whoop

logger = central_logger.get_logger("pulse_signals", category="SIGNALS")


def _sig(name: str, value: Any, source: str, age_s: float, status: str) -> Dict[str, Any]:
    return {"name": name, "value": value, "source": source, "age_s": age_s, "status": status}


def _readiness_chain(now_dt: datetime) -> Dict[str, Any]:
    """Readiness fallback: configured Oura/WHOOP -> Equilibrium CSV -> telemetry fallback -> Apple Health CSV -> missing."""
    return live_readiness.resolve_readiness_signal(
        now_dt,
        readiness_mod=resolve_hook("readiness", local_readiness),
        oura_mod=resolve_hook("oura_telemetry", local_oura),
        whoop_mod=resolve_hook("whoop_telemetry", local_whoop),
        oura_client_mod=resolve_hook("oura_client", local_oura_client),
        whoop_client_mod=resolve_hook("whoop_client", local_whoop_client),
        cfg_fn=resolve_hook("get_config", config.get_config),
    )


def _workout_chain(now_dt: datetime, readiness_ctx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Workout fallback: Hevy workout today -> Oura exercise/workout -> WHOOP workout/strain -> readiness CSV -> missing."""
    from pulse._compat import resolve_hook
    import hevy_alignment as local_hevy_align

    hevy_align_mod = resolve_hook("hevy_alignment", local_hevy_align)
    try:
        align = hevy_align_mod.get_today_workout_alignment(dt=now_dt, readiness_ctx=readiness_ctx)
        if align and align.get("is_trained_today"):
            src = str(align.get("source") or ("hevy" if align.get("routine_title") else "readiness_csv"))
            mins = align.get("minutes_since_workout") or 0
            is_live = src in ("hevy", "oura", "whoop", "equilibrium_bridge")
            return _sig("workout", align, src, float(mins * 60), "live" if is_live else "fallback")
    except Exception as e:
        logger.debug(f"[SIGNALS] Workout alignment check failed: {e}")

    if readiness_ctx and readiness_ctx.get("trained_today"):
        val = {"is_trained_today": True, "title": "Trained today", "source": "readiness_csv", "status": "completed", "minutes_since_workout": None}
        return _sig("workout", val, "readiness_csv", 0.0, "fallback")

    return _sig("workout", None, "none", 0.0, "missing")


def _weather_chain(daypart: Optional[str] = None, city_query: Optional[str] = None) -> Dict[str, Any]:
    """Weather fallback: Open-Meteo live -> cached < 3h (stale) -> missing (no fake 68°F)."""
    from pulse._compat import resolve_hook
    import weather_context as local_weather

    weather_mod = resolve_hook("weather_context", local_weather)
    now = int(time.time())

    try:
        try:
            w = weather_mod.get_current_weather(city_query=city_query, max_age_seconds=1800, daypart=daypart)
        except TypeError:
            w = weather_mod.get_current_weather()
        if w and w.get("available", True) and w.get("temp_f") is not None and w.get("status") != "missing":
            fetched_at = int(w.get("fetched_at") or now)
            age_s = float(now - fetched_at)
            status = "stale" if (w.get("status") == "stale" or age_s > 1800) else "live"
            src = "cached" if status == "stale" else "live"
            return _sig("weather", w, src, age_s, status)
    except Exception as e:
        logger.debug(f"[SIGNALS] Weather fetch failed: {e}")

    return _sig("weather", None, "none", 0.0, "missing")


def _listening_chain(now_dt: datetime) -> Dict[str, Any]:
    """Listening fallback: play_ledger organic plays -> Last.fm / ListenBrainz chart -> missing."""
    from pulse import listening_cues
    ts = now_dt.timestamp()

    try:
        plays = listening_cues.ledger_plays(ts)
        if plays:
            cues = [a for a, _, _ in listening_cues.score_plays(plays, ts)[:4]]
            if cues:
                return _sig("listening", cues, "play_ledger", 0.0, "live")
    except Exception as e:
        logger.debug(f"[SIGNALS] Ledger organic plays check failed: {e}")

    try:
        charts = listening_cues.chart_artists(config.get_config, config)
        if charts:
            return _sig("listening", charts[:4], "lastfm_chart" if config.lastfm_enabled() else "listenbrainz_chart", 0.0, "fallback")
    except Exception as e:
        logger.debug(f"[SIGNALS] Chart artists fallback failed: {e}")

    return _sig("listening", [], "none", 0.0, "missing")


def format_signals_summary(snapshot: List[Dict[str, Any]], include_biometrics: bool = True) -> str:
    """Summarizes signal snapshot: 'Signals: readiness (Oura, fallback), weather live, workout none, listening live'"""
    by_name = {sig.get("name"): sig for sig in snapshot}
    items = []

    r = by_name.get("readiness") if include_biometrics else None
    if r:
        st, src = r.get("status", "missing"), r.get("source", "none")
        if st == "live":
            items.append("readiness live")
        elif st == "fallback":
            lbl = "Oura" if src == "oura" else ("WHOOP" if src == "whoop" else ("Apple Health" if "apple" in src else src))
            items.append(f"readiness ({lbl}, fallback)")
        elif st == "stale":
            items.append(f"readiness ({src}, stale)")
        else:
            items.append("readiness none")

    w = by_name.get("weather")
    if w:
        st = w.get("status", "missing")
        items.append("weather live" if st == "live" else ("weather cached" if st == "stale" else "weather none"))

    wk = by_name.get("workout")
    if wk:
        st, src = wk.get("status", "missing"), wk.get("source", "none")
        if st in ("live", "fallback") and wk.get("value"):
            if src == "hevy":
                lbl = "Hevy"
            elif src == "oura" and include_biometrics:
                lbl = "Oura"
            elif src == "whoop" and include_biometrics:
                lbl = "WHOOP"
            elif src == "equilibrium_bridge" and include_biometrics:
                lbl = "Equilibrium"
            elif "readiness" in src and include_biometrics:
                lbl = "Readiness"
            else:
                lbl = "recent training" if not include_biometrics else src
            items.append(f"workout ({lbl})")
        else:
            items.append("workout none")

    l = by_name.get("listening")
    if l:
        st = l.get("status", "missing")
        items.append("listening live" if st == "live" else ("listening (chart fallback)" if st == "fallback" else "listening none"))

    return "Signals: " + ", ".join(items) if items else "Signals: none"


def build_signal_snapshot(
    now_dt: Optional[datetime] = None,
    daypart: Optional[str] = None,
    city_query: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Builds the unified day/shift signal snapshot across readiness, workout, weather, and listening chains."""
    dt = now_dt or datetime.now()
    readiness_sig = _readiness_chain(dt)
    workout_sig = _workout_chain(dt, readiness_ctx=readiness_sig.get("value"))
    weather_sig = _weather_chain(daypart=daypart, city_query=city_query)
    listening_sig = _listening_chain(dt)
    return [readiness_sig, workout_sig, weather_sig, listening_sig]
