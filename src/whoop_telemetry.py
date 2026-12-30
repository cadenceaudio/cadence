#!/usr/bin/env python3
"""
WHOOP 4.0 telemetry reader for Cadence (stress-aware curation, provider summary).
Reads whoop_telemetry.json written by `--sync-whoop` (or Equilibrium, read-only).
Safe and non-breaking when no file exists. Standard library only.
"""
from datetime import date, datetime
import json
import os
import time
from typing import Optional, Dict, Any, Tuple, List

import config

from config import (
    APP_SUPPORT_DIR,
    CACHE_DIR,
    CLOUD_DATA_DIR,
    EQUILIBRIUM_APP_SUPPORT,
    EQUILIBRIUM_ICLOUD,
)

WHOOP_CANDIDATES: List[str] = [
    os.path.join(APP_SUPPORT_DIR, "data", "whoop_telemetry.json"),
    os.path.join(CACHE_DIR, "whoop_telemetry.json"),
    os.path.join(CLOUD_DATA_DIR, "whoop_telemetry.json"),
    os.path.join(EQUILIBRIUM_APP_SUPPORT, "data", "whoop_telemetry.json"),
    os.path.join(EQUILIBRIUM_ICLOUD, "data", "whoop_telemetry.json"),
]


def resolve_newest_existing_file(candidates: List[str]) -> Tuple[Optional[str], float, str]:
    """
    Returns (path, mtime, tier_label) of the newest existing candidate file,
    ensuring we pick whichever location has the freshest modification timestamp.
    """
    existing = [p for p in candidates if p and os.path.exists(p)]
    if not existing:
        return None, 0.0, "none"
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


def load_whoop_telemetry() -> Optional[Dict[str, Any]]:
    """
    Loads latest WHOOP telemetry (recovery score, day strain, sleep, vitals)
    from whoop_telemetry.json if present. Standard library only.
    """
    path, mtime, tier = resolve_newest_existing_file(WHOOP_CANDIDATES)
    if not path:
        return None

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        latest = dict(data.get("latest") or {})
        if not latest:
            return None

        age_hours = (time.time() - mtime) / 3600.0 if mtime else 0.0
        fetched_at = float(data.get("fetched_at", mtime))
        profile = data.get("profile") or {}

        return {
            "available": True,
            "day": latest.get("day"),
            "updated_at": latest.get("updated_at"),
            "user_id": profile.get("user_id"),
            "email": profile.get("email"),
            "athlete_name": f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip() or None,
            "source_file": path,
            "source_tier": tier,
            "source_age_hours": round(age_hours, 2),
            "fetched_at": fetched_at,
            "recovery_score": latest.get("recovery_score"),
            "resting_heart_rate": latest.get("resting_heart_rate"),
            "hrv_rmssd_ms": latest.get("hrv_rmssd_ms"),
            "spo2_pct": latest.get("spo2_pct"),
            "skin_temp_c": latest.get("skin_temp_c"),
            "day_strain": latest.get("day_strain"),
            "average_heart_rate": latest.get("average_heart_rate"),
            "max_heart_rate": latest.get("max_heart_rate"),
            "kilojoules": latest.get("kilojoules"),
            "step_count": latest.get("step_count"),
            "sleep_performance_pct": latest.get("sleep_performance_pct"),
            "respiratory_rate": latest.get("respiratory_rate"),
            "total_sleep_hours": latest.get("total_sleep_hours"),
            "workouts": data.get("history", {}).get("workout", []) if isinstance(data.get("history"), dict) else [],
            "is_stale": age_hours > 36.0,
        }
    except Exception:
        return None


def _parse_iso(raw: Any) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    try:
        dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone().replace(tzinfo=None)
        return dt
    except Exception:
        return None


def get_whoop_workout_alignment(
    dt: Optional[datetime] = None,
    payload: Optional[Dict[str, Any]] = None,
    strain_threshold: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Inspects WHOOP telemetry for today's workout recency and alignment.
    Returns completed alignment dict when the user trained today (via discrete workouts
    or day strain >= threshold, default 10.0), or None.
    """
    now = dt or datetime.now()
    now_date = now.date()
    data = payload if payload is not None else load_whoop_telemetry()
    if not data or not data.get("available") or data.get("is_stale"):
        return None

    day_str = str(data.get("day") or "")
    if day_str != now_date.isoformat():
        return None

    workouts = data.get("workouts") or []
    thresh = strain_threshold if strain_threshold is not None else float(config.get_config("WHOOP_STRAIN_THRESHOLD", "10.0") or 10.0)
    strain = data.get("day_strain")

    # 1. Discrete workout records
    if workouts:
        best_w = None
        best_st = None
        best_et = None
        for w in workouts:
            st = _parse_iso(w.get("start") or w.get("start_datetime"))
            et = _parse_iso(w.get("end") or w.get("end_datetime")) or st
            if st and st.date() == now_date and (best_st is None or st > best_st):
                best_w = w
                best_st = st
                best_et = et

        if best_w and best_st:
            dur = 45
            if best_et and best_st:
                dur = max(10, int((best_et - best_st).total_seconds() / 60))
            sport = str(best_w.get("sport_name") or best_w.get("activity") or "Workout").replace("_", " ").title()
            time_str = best_st.strftime("%-I:%M %p")
            last_epoch = int(best_et.timestamp() if best_et else best_st.timestamp())
            mins_ago = max(0, int((now - (best_et or best_st)).total_seconds() / 60))

            return {
                "status": "completed",
                "is_trained_today": True,
                "title": f"Trained today, {time_str}",
                "routine_title": sport,
                "duration_minutes": dur,
                "subtitle": f"{sport} • {dur}m • Via WHOOP",
                "icon": "checkmark.circle.fill",
                "tint": "green",
                "last_trained_at": last_epoch,
                "days_since_trained": 0,
                "minutes_since_workout": mins_ago,
                "source": "whoop",
            }

    # 2. Daily physiological strain >= threshold (10.0+ indicates athletic training load)
    if strain is not None and strain >= thresh:
        return {
            "status": "completed",
            "is_trained_today": True,
            "title": "Trained today",
            "routine_title": None,
            "duration_minutes": 45,
            "subtitle": f"Strain {strain:.1f} • Via WHOOP",
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": int(now.timestamp()),
            "days_since_trained": 0,
            "minutes_since_workout": None,
            "source": "whoop",
        }

    return None


def get_whoop_past_workout_alignment(
    dt: Optional[datetime] = None,
    payload: Optional[Dict[str, Any]] = None,
    strain_threshold: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """Finds newest prior workout in WHOOP history (before today)."""
    now = dt or datetime.now()
    now_date = now.date()
    data = payload if payload is not None else load_whoop_telemetry()
    if not data or not data.get("available"):
        return None

    day_str = str(data.get("day") or "")
    if not day_str:
        return None

    try:
        target_date = datetime.strptime(day_str, "%Y-%m-%d").date()
    except ValueError:
        return None

    days_since = (now_date - target_date).days
    if days_since <= 0:
        return None

    thresh = strain_threshold if strain_threshold is not None else float(config.get_config("WHOOP_STRAIN_THRESHOLD", "10.0") or 10.0)
    strain = data.get("day_strain")
    has_workouts = bool(data.get("workouts"))

    if (strain is not None and strain >= thresh) or has_workouts:
        day_lbl = "Yesterday" if days_since == 1 else f"{days_since}d ago"
        sub = f"Strain {strain:.1f} • Via WHOOP" if strain is not None else "Via WHOOP"
        return {
            "status": "last_trained",
            "is_trained_today": False,
            "title": f"Last trained: {day_lbl}",
            "routine_title": None,
            "duration_minutes": 45,
            "subtitle": sub,
            "icon": "dumbbell.fill",
            "tint": "secondary",
            "last_trained_at": None,
            "days_since_trained": days_since,
            "minutes_since_workout": None,
            "source": "whoop",
        }

    return None
