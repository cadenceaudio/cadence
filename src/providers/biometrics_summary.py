#!/usr/bin/env python3
"""
Biometric & Fitness Provider Telemetry Summaries for Cadence.
Extracts live highlights of what data is currently pulled and how it is used
across Oura Ring, WHOOP Strap, Hevy, and Readiness Files (CSV / Equilibrium).
Standard library only: zero external dependencies.
"""
from datetime import date
import os
import time
from typing import Dict, Any, List, Optional

import config
import oura_telemetry
import whoop_telemetry


def format_relative_sync_age(age_hours: Optional[float], day_str: Optional[str] = None) -> str:
    """Formats relative age (e.g. 'Updated 14m ago', 'Day 2026-11-06 • Updated 2.1h ago')."""
    if age_hours is None or age_hours < 0:
        return "Not yet synced"
    if age_hours < (1.0 / 60.0):
        rel = "Updated just now"
    elif age_hours < 1.0:
        rel = f"Updated {max(1, int(round(age_hours * 60)))}m ago"
    elif age_hours < 24.0:
        rel = f"Updated {age_hours:.1f}h ago"
    else:
        rel = f"Cached ({int(age_hours / 24)}d old)"
    return f"Day {day_str} • {rel}" if day_str else rel


def sleep_window_label(ctx: Optional[Dict[str, Any]]) -> Optional[str]:
    """'Yesterday 22:40 → Today 05:43' from the CSV sleep pair (dates inferred from the times)."""
    if not ctx or not ctx.get("sleep_start") or not ctx.get("wake_time"):
        return None
    today = date.today()

    def day(iso: Optional[str]) -> str:
        try:
            delta = (today - date.fromisoformat(iso or "")).days
        except ValueError:
            return ""
        return {0: "Today", 1: "Yesterday"}.get(delta, iso or "")

    start_day, wake_day = day(ctx.get("sleep_start_date")), day(ctx.get("wake_date"))
    return f"{start_day} {ctx['sleep_start']} → {wake_day} {ctx['wake_time']}".replace("  ", " ").strip()


def relative_day(iso: Any) -> Optional[str]:
    try:
        delta = (date.today() - date.fromisoformat(str(iso))).days
    except ValueError:
        return None
    return {0: "Today", 1: "Yesterday"}.get(delta, str(iso))


def fmt_minutes(minutes: Any) -> str:
    m = int(minutes)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def stress_label(ctx: Dict[str, Any]) -> Optional[str]:
    """'Yesterday: Stressful • 3h 05m high / 40m recovery' from Oura daily_stress."""
    summ, high, rec = ctx.get("stress_summary"), ctx.get("stress_high_min"), ctx.get("recovery_high_min")
    parts = [
        str(summ).capitalize() if summ else None,
        f"{fmt_minutes(high)} high" if isinstance(high, (int, float)) else None,
        f"{fmt_minutes(rec)} recovery" if isinstance(rec, (int, float)) else None,
    ]
    parts = [p for p in parts if p]
    if not parts:
        return None
    head = parts[0] if summ else ""
    rest = " / ".join(parts[1:] if summ else parts)
    body = " • ".join(x for x in (head, rest) if x)
    when = relative_day(ctx.get("stress_day"))
    return f"{when}: {body}" if when else body


def get_readiness_csv_summary() -> Dict[str, Any]:
    import readiness
    ctx = readiness.resolve()
    has_sources = bool(readiness.discover_sources(readiness.readiness_folder()))
    status = "connected" if (ctx is not None) else ("configured" if has_sources else "disabled")
    
    score = ctx.get("readiness_score") if ctx else None
    tier = str(ctx.get("readiness", "normal")).capitalize() if ctx else "Unknown"
    source_name = str(ctx.get("source_name", "None")).capitalize() if ctx else "None"
    source_file = os.path.basename(ctx.get("source_file", "")) if ctx else ""
    sleep_hours = ctx.get("sleep_hours") if ctx else None
    age_hours = ctx.get("source_age_hours") if ctx else None
    
    score_str = f"{int(score)}/100" if score is not None else "No score"
    headline = f"Readiness: {score_str} ({tier}) • Source: {source_name}"
    
    samples = [
        {"label": "Readiness Score", "value": f"{score_str} ({tier})"},
        {"label": "Source Identity", "value": f"{source_name} ({source_file or 'CSV'})"},
    ]
    if sleep_hours is not None:
        samples.append({"label": "Sleep Duration", "value": f"{sleep_hours:.1f} hours"})
    window = sleep_window_label(ctx)
    if window:
        samples.append({"label": "Sleep Window", "value": window})

    return {
        "provider_id": "readiness_csv",
        "display_name": "Readiness Files (CSV)",
        "category": "biometrics",
        "status": status,
        "headline": headline,
        "active_usage": "Daily Pulse master physiological anchor for energy tier, BPM scaling, and archetype selection.",
        "sample_highlights": samples,
        "freshness": f"{source_name} • {format_relative_sync_age(age_hours)}" if ctx else "No recent files",
    }


def get_oura_summary() -> Dict[str, Any]:
    oura_ctx = oura_telemetry.load_oura_telemetry() or {}
    oura_cfg = config.get_oura_config()
    has_token = bool(config.get_oura_token() or oura_cfg.get("refresh_token") or oura_ctx)
    status = "connected" if has_token else "disabled"
    score, sleep_score = oura_ctx.get("readiness_score"), oura_ctx.get("sleep_score")
    hrv = oura_ctx.get("hrv_rmssd_ms") if oura_ctx.get("hrv_rmssd_ms") is not None else oura_ctx.get("hrv_rmssd")
    rhr, temp_dev = oura_ctx.get("lowest_heart_rate_bpm"), oura_ctx.get("temp_deviation_c")
    sleep_hours, res_lvl, spo2 = oura_ctx.get("total_sleep_hours"), oura_ctx.get("resilience_level"), oura_ctx.get("spo2_pct")
    parts = [p for p in [
        f"Readiness {int(score)}" if score is not None else None,
        f"Sleep {int(sleep_score)}{f' ({sleep_hours:.1f}h)' if sleep_hours else ''}" if sleep_score is not None else None,
        f"HRV {int(hrv)}ms" if hrv is not None else None,
        f"RHR {int(rhr)} bpm" if rhr is not None else None,
        f"Temp {temp_dev:+.1f}°C" if (temp_dev is not None and abs(temp_dev) >= 0.1) else None,
    ] if p]
    headline = " • ".join(parts) if parts else "Oura Cloud API v2 ready"
    samples = []
    if score is not None:
        samples.append({"label": "Readiness Score", "value": f"{int(score)} / 100"})
    if sleep_score is not None:
        samples.append({"label": "Sleep Score", "value": f"{int(sleep_score)} / 100{f' ({sleep_hours:.1f}h)' if sleep_hours else ''}"})
    if hrv is not None:
        rhr_str = f" • {int(rhr)} bpm RHR" if rhr is not None else ""
        samples.append({"label": "Nocturnal Vitals", "value": f"{int(hrv)} ms rMSSD{rhr_str}"})
    ex_min = oura_ctx.get("exercise_minutes")
    act_cal = oura_ctx.get("active_calories")
    if ex_min is not None or act_cal is not None:
        act_parts = []
        if ex_min is not None:
            act_parts.append(f"{int(ex_min)}m active")
        if act_cal is not None:
            act_parts.append(f"{int(act_cal)} kcal")
        w_list = oura_ctx.get("workouts") or []
        if w_list:
            act_parts.append(f"{len(w_list)} workout{'s' if len(w_list) > 1 else ''}")
        samples.append({"label": "Activity & Exercise", "value": " • ".join(act_parts)})
    if temp_dev is not None:
        samples.append({"label": "Skin Temp", "value": f"{temp_dev:+.2f}°C"})
    if res_lvl or spo2:
        r_str = str(res_lvl).capitalize() if res_lvl else ""
        s_str = f"{spo2:.1f}% SpO2" if spo2 else ""
        samples.append({"label": "Resilience & SpO2", "value": " • ".join(x for x in (r_str, s_str) if x)})
    sl = stress_label(oura_ctx)
    if sl:
        samples.append({"label": "Daytime Stress", "value": sl})
    if not samples:
        samples.append({"label": "Status", "value": "Awaiting Oura sync"})
    day_str = oura_ctx.get("day") or ""
    age_h = oura_ctx.get("source_age_hours")
    freshness = format_relative_sync_age(age_h, day_str) if (day_str and age_h is not None) else ("Synced via Oura Cloud API v2" if has_token else "Disabled")
    return {
        "provider_id": "oura",
        "display_name": "Oura Ring v2",
        "category": "biometrics",
        "status": status,
        "headline": headline,
        "active_usage": "Calibrates morning energy level, sleep staging, and tempo curve for Daily Pulse.",
        "sample_highlights": samples,
        "freshness": freshness,
    }


def get_whoop_summary() -> Dict[str, Any]:
    import whoop_client
    client = whoop_client.WhoopClient()
    configured = client.is_configured()
    status = "connected" if configured else "disabled"
    
    data = whoop_telemetry.load_whoop_telemetry() if configured else None
    samples = []
    if data and data.get("recovery_score") is not None:
        rec = data["recovery_score"]
        tier = "Green" if rec >= 67 else ("Yellow" if rec >= 33 else "Red")
        strain = data.get("day_strain")
        hrv = data.get("hrv_rmssd_ms")
        rhr = data.get("resting_heart_rate")
        spo2 = data.get("spo2_pct")
        stemp = data.get("skin_temp_c")
        sleep_p = data.get("sleep_performance_pct")
        sleep_h = data.get("total_sleep_hours")
        
        parts = [
            f"Recovery {int(rec)}%",
            f"Strain {strain:.1f}" if strain is not None else None,
            f"HRV {int(hrv)}ms" if hrv is not None else None,
            f"RHR {int(rhr)} bpm" if rhr is not None else None,
        ]
        headline = " • ".join(p for p in parts if p)
        samples.append({"label": "Recovery Score", "value": f"{int(rec)}% ({tier})"})
        if strain is not None:
            samples.append({"label": "Day Strain", "value": f"{strain:.1f} / 21.0"})
        if hrv is not None or rhr is not None:
            vitals = []
            if hrv is not None:
                vitals.append(f"{int(hrv)} ms HRV")
            if rhr is not None:
                vitals.append(f"{int(rhr)} bpm RHR")
            samples.append({"label": "Nocturnal Vitals", "value": " • ".join(vitals)})
        if sleep_p is not None or sleep_h is not None:
            dur = f" ({sleep_h:.1f}h)" if sleep_h is not None else ""
            samples.append({"label": "Sleep Performance", "value": f"{int(sleep_p)}%{dur}" if sleep_p is not None else f"{sleep_h:.1f}h"})
        if spo2 is not None or stemp is not None:
            extra = []
            if spo2 is not None:
                extra.append(f"{spo2:.1f}% SpO2")
            if stemp is not None:
                extra.append(f"{stemp:+.1f}°C")
            samples.append({"label": "Resilience & Temp", "value": " • ".join(extra)})
        freshness = format_relative_sync_age(data.get("source_age_hours"), data.get("day"))
    elif configured:
        samples.append({"label": "OAuth Status", "value": "Authorized"})
        samples.append({"label": "Telemetry", "value": "Click 'Sync Now' to pull live vitals"})
        headline = "WHOOP 4.0 Strap • Connected (Awaiting sync)"
        freshness = "Awaiting initial sync"
    else:
        samples.append({"label": "Status", "value": "OAuth authorization required"})
        headline = "WHOOP 4.0 Strap • Client ID & OAuth Required"
        freshness = "Not configured"
        
    return {
        "provider_id": "whoop",
        "display_name": "WHOOP 4.0 Strap",
        "category": "biometrics",
        "status": status,
        "headline": headline,
        "active_usage": "Real-time physiological strain and circadian phase scaling (flow vs momentum vs downtempo).",
        "sample_highlights": samples,
        "freshness": freshness,
    }


def get_hevy_summary() -> Dict[str, Any]:
    import hevy_bridge
    info = hevy_bridge.get_hevy_api_key_info()
    configured = info.get("configured", False)
    status = "connected" if configured else "disabled"
    
    routines = hevy_bridge.get_all_hevy_routines() if configured else []
    routine_count = len(routines)
    
    samples = [
        {"label": "Active Routines", "value": f"{routine_count} routine{'s' if routine_count != 1 else ''}"},
    ]
    
    sample_names = [r.get("name") or r.get("title") for r in routines if r.get("name") or r.get("title")]
    if sample_names:
        samples.append({"label": "Routine Catalog", "value": ", ".join(sample_names[:3])})
        
    alignment = hevy_bridge.get_today_workout_alignment() if configured else {}
    if alignment.get("routine_name"):
        samples.append({"label": "Target Routine", "value": str(alignment.get("routine_name"))})
        if alignment.get("estimated_duration_min"):
            samples.append({"label": "Est. Duration", "value": f"{alignment.get('estimated_duration_min')} min"})
            
    headline = f"{routine_count} active routine{'s' if routine_count != 1 else ''} • Cadence Fit pacing ready" if configured else "Personal API Key required"
    
    cache_file = getattr(hevy_bridge, "HEVY_CACHE_FILE", None) or os.path.join(config.CACHE_DIR, "hevy_routines_cache.json")
    if os.path.isfile(cache_file):
        age_h = (time.time() - os.path.getmtime(cache_file)) / 3600.0
        freshness = format_relative_sync_age(age_h)
    elif configured:
        freshness = "Not yet synced"
    else:
        freshness = "API Key required"

    return {
        "provider_id": "hevy",
        "display_name": "Hevy Strength Tracker",
        "category": "fitness",
        "status": status,
        "headline": headline,
        "active_usage": "Workout routine duration matching, muscle fatigue targeting, and acoustic pacing in Cadence Fit.",
        "sample_highlights": samples,
        "freshness": freshness,
    }
