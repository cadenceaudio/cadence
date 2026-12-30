"""
src/pulse/classifier.py
Context-to-Vibe Archetype Classifier for Daily Pulse.
Synthesizes environmental weather, biometric readiness, Hevy routine context,
and circadian patterns into one of the 12 balanced Vibe Archetypes.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from pulse import weather_trend as weather_trend_mod
from pulse.vibe_archetypes import VIBE_ARCHETYPES, VibeArchetype, get_vibe_archetype

def classify_vibe_archetype(
    weather: Optional[Dict[str, Any]] = None,
    readiness: Optional[Dict[str, Any]] = None,
    hevy_routine_title: Optional[str] = None,
    dt: Optional[datetime] = None,
    daypart: Optional[str] = None,
) -> VibeArchetype:
    """Deterministically evaluates contextual signals to select the optimal VibeArchetype."""
    return classify_vibe_archetype_with_reason(weather, readiness, hevy_routine_title, dt, daypart=daypart)[0]


def classify_vibe_archetype_with_reason(
    weather: Optional[Dict[str, Any]] = None,
    readiness: Optional[Dict[str, Any]] = None,
    hevy_routine_title: Optional[str] = None,
    dt: Optional[datetime] = None,
    weather_trend: Optional[Dict[str, Any]] = None,
    daypart: Optional[str] = None,
) -> Tuple[VibeArchetype, str]:
    """Same rules as `classify_vibe_archetype`, plus a plain-English reason for the pick."""
    def _pick(key: str, idx: int, reason: str) -> Tuple[VibeArchetype, str]:
        return (get_vibe_archetype(key) or VIBE_ARCHETYPES[idx]), reason

    now = dt or datetime.now()
    hour = now.hour
    day_name = now.strftime("%A")

    if daypart:
        dp = str(daypart).strip().lower().replace("pre_morning", "morning")
    else:
        from pulse.living import get_active_circadian_phase
        try:
            active_phase = get_active_circadian_phase(dt)
            dp = "morning" if active_phase == "pre_morning" else active_phase
        except Exception:
            dp = "morning" if hour < 12 else ("afternoon" if hour < 18 else "evening")

    w = weather or {}
    temp_f = float(w.get("temp_f", 65.0))
    condition = str(w.get("condition", "Clear")).lower()

    bio = readiness or {}
    readiness_tier = str(bio.get("readiness") or "normal").upper()
    sleep_hours = bio.get("sleep_hours")
    if sleep_hours is not None:
        try:
            sleep_hours = float(sleep_hours)
        except (ValueError, TypeError):
            sleep_hours = None

    oura = bio.get("oura") or {}
    temp_dev = oura.get("temp_deviation_c")
    if temp_dev is None and "temp_deviation_c" in bio:
        temp_dev = bio.get("temp_deviation_c")

    # 1. Nocturnal Late Hours (8:30 PM - 4:59 AM)
    if dp in ("night", "nocturnal") or (not daypart and (hour >= 21 or hour < 5)):
        return _pick("late_night_chill", 5, "Late hours (after 9 PM or before 5 AM)")

    # 2. Recovery / Low Autonomic State / High Sleep Debt
    # Borderline short sleep (5.0-5.8h) with NORMAL readiness keeps morning gentle while letting afternoon/evening lift.
    severe_sleep = sleep_hours is not None and sleep_hours < (5.0 if readiness_tier != "RECOVERY" else 5.8)
    morning_short_sleep = sleep_hours is not None and sleep_hours < 5.8 and dp == "morning"
    if readiness_tier == "RECOVERY" or severe_sleep or morning_short_sleep or (temp_dev is not None and temp_dev >= 0.4):
        return _pick("low_tide_recovery", 9, "Recovery readiness, short sleep or elevated temperature")

    # 3. Strength / Cardio Routine Scheduled for Today
    if hevy_routine_title:
        r_lower = hevy_routine_title.lower()
        if any(k in r_lower for k in ("heavy", "strength", "squat", "deadlift", "bench", "press", "iron", "power")):
            return _pick("heavy_iron", 1, f"Strength routine scheduled ({hevy_routine_title})")
        if any(k in r_lower for k in ("run", "running", "cardio", "tempo", "cycling", "sprint")):
            return _pick("cadence_tempo", 0, f"Cardio routine scheduled ({hevy_routine_title})")
        return _pick("kinetic_ignition", 2, f"Workout scheduled today ({hevy_routine_title})")

    # 4. Circadian Day-of-Week Anchors (a logged workout no longer forces a calm mood; readiness decides)
    if day_name == "Sunday":  # rotates weekly and shifts cleanly across morning -> afternoon -> evening
        sunday_map = {
            "morning": ("quiet_sanctuary", "ambient_horizon", "morning_momentum"),
            "afternoon": ("flow_state_focus", "golden_hour", "daylight_groove", "deep_synthesis"),
            "evening": ("analog_warmth", "neon_drift", "dream_drift", "late_night_chill"),
        }
        choices = sunday_map.get(dp, sunday_map["evening"])
        sunday_key = choices[now.isocalendar()[1] % len(choices)]
        return _pick(sunday_key, 11, f"Sunday {dp} rotation (varies week to week)")

    if day_name == "Monday" and dp == "morning":
        return _pick("morning_momentum", 10, "Monday morning")

    if day_name == "Friday" and dp == "afternoon":
        return _pick("golden_hour", 4, "Friday afternoon")

    # 5. Peak Autonomic Readiness (High HRV / Low RHR)
    yday = now.timetuple().tm_yday
    if readiness_tier == "HIGH":
        if dp == "morning":
            return _pick("kinetic_ignition", 2, "High readiness in the morning")
        if dp == "afternoon":
            hi_key = ("steady_stride", "daylight_groove", "golden_hour")[yday % 3]
            return _pick(hi_key, 4, "High readiness in the afternoon")
        # Evening high readiness falls through to Weather + Evening rotation so wind-down is respected.

    # 6. Weather-Influenced Context (omitted when weather is missing)
    if weather and weather.get("available", True) and weather.get("temp_f") is not None and weather.get("status") != "missing":
        is_rain_or_overcast = any(k in condition for k in ("rain", "drizzle", "thunderstorm", "overcast", "fog"))
        trend = weather_trend or {}
        snap = weather_trend_mod.is_cold_snap(temp_f, trend.get("baseline_f")) and "analog_warmth" not in trend.get("blocked", ())
        if is_rain_or_overcast:
            if snap and temp_f < 50:
                return _pick("analog_warmth", 3, "Cold, wet weather")
            return _pick("flow_state_focus", 8, "Overcast or rainy weather")

        if snap and temp_f < 55:
            return _pick("analog_warmth", 3, f"Cold snap ({int(temp_f)}°F, well below the recent average)")

    # 7. Time of Day Defaults (rotate Tue-Sat defaults subtly by day of year so steady weeks vary)
    if dp == "morning":
        if hour < 9:
            m_early = ("ambient_horizon", "morning_momentum", "quiet_sanctuary")[yday % 3]
            return _pick(m_early, 6, "Early morning rotation")
        m_key = ("deep_synthesis", "flow_state_focus", "daylight_groove")[yday % 3]
        return _pick(m_key, 7, "Late-morning rotation")
    if dp == "afternoon":
        a_key = ("daylight_groove", "golden_hour", "deep_synthesis", "quiet_sanctuary")[yday % 4]
        return _pick(a_key, 4, "Afternoon rotation")

    e_key = ("neon_drift", "late_night_chill", "analog_warmth", "dream_drift")[yday % 4]
    return _pick(e_key, 5, "Evening rotation")
