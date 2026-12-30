#!/usr/bin/env python3
"""
Oura Ring telemetry reader for Cadence (stress-aware curation, provider summary).
Reads oura_telemetry.json written by `--sync-oura` (or Equilibrium, read-only).
Safe and non-breaking when no file exists. Standard library only.
"""
from datetime import date
import json
import os
import time

from config import APP_SUPPORT_DIR, CACHE_DIR, CLOUD_DATA_DIR, EQUILIBRIUM_APP_SUPPORT, EQUILIBRIUM_ICLOUD

OURA_CANDIDATES = [
    os.path.join(APP_SUPPORT_DIR, "data", "oura_telemetry.json"),
    os.path.join(CACHE_DIR, "oura_telemetry.json"),
    os.path.join(CLOUD_DATA_DIR, "oura_telemetry.json"),
    os.path.join(EQUILIBRIUM_APP_SUPPORT, "data", "oura_telemetry.json"),
    os.path.join(EQUILIBRIUM_ICLOUD, "data", "oura_telemetry.json"),
]


def resolve_newest_existing_file(candidates):
    """
    Returns (path, mtime, tier_label) of the newest existing candidate file,
    ensuring we pick whichever location has the freshest modification timestamp.
    """
    existing = [p for p in candidates if p and os.path.exists(p)]
    if not existing:
        return None, 0, "none"
    existing.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    best = existing[0]
    mtime = os.path.getmtime(best)
    if "com~apple~CloudDocs" in best:
        tier = "iCloud Drive"
    elif "Application Support" in best:
        tier = "Application Support"
    else:
        tier = "Local Repo"
    return best, mtime, tier


def load_oura_telemetry():
    """
    Loads latest Oura Ring telemetry (readiness score, sleep score, sleep architecture, temp deviation, HRV, RHR)
    from oura_telemetry.json if present and fresh (< 36 hours).
    """
    path, mtime, tier = resolve_newest_existing_file(OURA_CANDIDATES)
    if not path:
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        latest = dict(data.get("latest") or {})
        if not latest:
            return None

        age_hours = (time.time() - mtime) / 3600.0 if mtime else 0.0
        history = data.get("history", [])
        averages_7d = data.get("averages_7d", {}) or {}

        # Backfill overnight vitals from latest history record if partial
        sleep_arch = latest.get("sleep_architecture") or {}
        if history and isinstance(history, list):
            for prev in reversed(history):
                if not sleep_arch and prev.get("sleep_architecture"):
                    sleep_arch = prev.get("sleep_architecture") or {}
                if latest.get("hrv_rmssd_ms") is None and prev.get("hrv_rmssd_ms") is not None:
                    latest["hrv_rmssd_ms"] = prev.get("hrv_rmssd_ms")
                if latest.get("lowest_heart_rate_bpm") is None and prev.get("lowest_heart_rate_bpm") is not None:
                    latest["lowest_heart_rate_bpm"] = prev.get("lowest_heart_rate_bpm")
                if sleep_arch and latest.get("hrv_rmssd_ms") is not None:
                    break

        r_score = latest.get("readiness_score")
        s_score = latest.get("sleep_score")
        temp_dev = latest.get("temperature_deviation_c")
        r_contribs = latest.get("readiness_contributors", {}) or {}
        is_today = latest.get("day") == date.today().isoformat()
        w_time = sleep_arch.get("wake_time") if is_today else None
        s_start = sleep_arch.get("sleep_start") if is_today else None

        return {
            "available": True,
            "day": latest.get("day"),
            "email": (data.get("personal_info") or {}).get("email"),
            "source_file": path,
            "source_tier": tier,
            "source_age_hours": round(age_hours, 1),
            "wake_time": w_time,
            "sleep_start": s_start,
            "readiness_score": r_score,
            "sleep_score": s_score,
            "temp_deviation_c": temp_dev,
            "hrv_rmssd_ms": latest.get("hrv_rmssd_ms"),
            "lowest_heart_rate_bpm": latest.get("lowest_heart_rate_bpm"),
            "baseline_hrv_ms": averages_7d.get("hrv_rmssd_ms"),
            "baseline_rhr_bpm": averages_7d.get("lowest_heart_rate_bpm"),
            "total_sleep_hours": sleep_arch.get("total_sleep_hours"),
            "deep_sleep_hours": sleep_arch.get("deep_sleep_hours"),
            "rem_sleep_hours": sleep_arch.get("rem_sleep_hours"),
            "light_sleep_hours": sleep_arch.get("light_sleep_hours"),
            "efficiency_pct": sleep_arch.get("efficiency_pct"),
            "hrv_balance": r_contribs.get("hrv_balance"),
            "recovery_index": r_contribs.get("recovery_index"),
            "resilience_level": latest.get("resilience_level"),
            "spo2_pct": latest.get("spo2_pct"),
            "stress_day": latest.get("stress_day"),
            "stress_summary": latest.get("stress_summary"),
            "stress_high_min": latest.get("stress_high_min"),
            "recovery_high_min": latest.get("recovery_high_min"),
            "exercise_minutes": latest.get("exercise_minutes"),
            "active_calories": latest.get("active_calories"),
            "high_activity_time_seconds": latest.get("high_activity_time_seconds"),
            "medium_activity_time_seconds": latest.get("medium_activity_time_seconds"),
            "low_activity_time_seconds": latest.get("low_activity_time_seconds"),
            "workouts": latest.get("workouts", []),
            "baseline_exercise_minutes": averages_7d.get("exercise_minutes"),
            "baseline_active_calories": averages_7d.get("active_calories"),
            "is_stale": age_hours > 36.0,
        }
    except Exception:
        return None
