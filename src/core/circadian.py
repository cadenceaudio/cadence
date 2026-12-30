"""
src/core/circadian.py
Shared circadian daypart & biometric readiness label mapper (zero circular dependencies).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional

import config

CIRCADIAN_READINESS_LABELS = {
    "high": {
        "morning": "High-Energy Morning",
        "afternoon": "Sustained Peak Flow",
        "evening": "Vibrant Golden Hour",
        "night": "Elevated Late Night",
    },
    "normal": {
        "morning": "Morning Momentum",
        "afternoon": "Balanced Energy Flow",
        "evening": "Analog Warmth",
        "night": "Late Night Chill",
    },
    "low": {
        "morning": "Gentle Awakening",
        "afternoon": "Restorative Focus",
        "evening": "Quiet Sanctuary",
        "night": "Deep Restorative Drift",
    },
}


def parse_wake_dt(wake_time: Optional[str], ref_dt: Optional[datetime] = None) -> Optional[datetime]:
    """
    Parses a local 'HH:MM' string onto ref_dt.date() and clamps the wake time to [04:00, 12:00]
    to prevent afternoon naps or anomalies from breaking the day's circadian rhythm.
    """
    if not wake_time:
        return None
    ref = ref_dt or datetime.now()
    try:
        parts = str(wake_time).strip().split(":")
        if len(parts) == 2:
            h, m = int(parts[0]), int(parts[1])
            if 0 <= h <= 23 and 0 <= m <= 59:
                total_mins = h * 60 + m
                clamped_mins = max(4 * 60, min(12 * 60, total_mins))
                c_h, c_m = divmod(clamped_mins, 60)
                return ref.replace(hour=c_h, minute=c_m, second=0, microsecond=0)
    except Exception:
        pass
    return None


def resolve_circadian_biometric_profile(
    readiness_level: str = "normal",
    daypart: Optional[str] = None,
    dt: Optional[datetime] = None,
    trained_today: bool = False,
    minutes_since_workout: Optional[int] = None,
    day_strain: Optional[float] = None,
    wake_dt: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Dynamically maps readiness tier across circadian dayparts (morning, afternoon,
    evening, night) with intra-day adjustments for acute post-workout and strain.
    When wake_dt is provided, morning and afternoon phases anchor to wake time.
    """
    now = dt or datetime.now()
    hour = now.hour

    if not daypart:
        effective_wake = wake_dt
        if effective_wake is None and getattr(config, "BASELINE_WAKE_TIME", None):
            effective_wake = parse_wake_dt(config.BASELINE_WAKE_TIME, now)

        if effective_wake is not None:
            w_time = parse_wake_dt(effective_wake.strftime("%H:%M"), now) or effective_wake
            w_afternoon = w_time.replace(hour=w_time.hour + 5) if w_time.hour + 5 < 24 else w_time
            bedtime_hour = 22
            baseline_bed = getattr(config, "BASELINE_BEDTIME", None)
            if baseline_bed:
                try:
                    b_parts = baseline_bed.strip().split(":")
                    if len(b_parts) == 2 and 0 <= int(b_parts[0]) <= 23:
                        bedtime_hour = int(b_parts[0])
                except Exception:
                    pass

            past_bedtime = (hour >= bedtime_hour) if bedtime_hour >= w_time.hour else (bedtime_hour <= hour < w_time.hour)
            if now < w_time or past_bedtime:
                resolved_daypart = "night"
            elif w_time <= now < w_afternoon:
                resolved_daypart = "morning"
            elif hour < 18:
                resolved_daypart = "afternoon"
            elif 18 <= hour < (bedtime_hour if bedtime_hour >= 18 else 24):
                resolved_daypart = "evening"
            else:
                resolved_daypart = "night"
        else:
            if 5 <= hour < 12:
                resolved_daypart = "morning"
            elif 12 <= hour < 18:
                resolved_daypart = "afternoon"
            elif 18 <= hour < 22:
                resolved_daypart = "evening"
            else:
                resolved_daypart = "night"
    else:
        d_lower = str(daypart).lower()
        if d_lower in ("pre_morning", "night"):
            resolved_daypart = "night"
        elif d_lower in ("morning", "afternoon", "evening"):
            resolved_daypart = d_lower
        else:
            resolved_daypart = "morning"

    r_key = (readiness_level or "normal").lower()
    if r_key in ("recovery", "low"):
        r_tier = "low"
    elif r_key == "high":
        r_tier = "high"
    else:
        r_tier = "normal"

    base_label = CIRCADIAN_READINESS_LABELS[r_tier].get(resolved_daypart, "Balanced Energy Flow")
    modifiers = []

    if minutes_since_workout is not None and 0 <= minutes_since_workout <= 90:
        base_label = f"Post-Workout Decompression ({base_label})"
        modifiers.append("acute_post_workout")
    elif trained_today and resolved_daypart in ("afternoon", "evening"):
        modifiers.append("trained_today_cooldown")

    if day_strain is not None and day_strain >= 70.0 and resolved_daypart in ("evening", "night"):
        if r_tier == "high":
            base_label = "Earned Sunset Groove" if resolved_daypart == "evening" else "High-Output Unwind"
        modifiers.append("high_day_strain")

    return {
        "label": base_label,
        "readiness_tier": r_tier,
        "circadian_phase": resolved_daypart,
        "intraday_modifiers": modifiers,
    }
