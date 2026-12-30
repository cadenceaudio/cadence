"""
src/pulse/context.py
Living environmental, biometric, and circadian context aggregator for Daily Pulse.
Synthesizes weather, Equilibrium readiness, Oura/Health vitals, and day-of-week personality into tailored prompts.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from config import EXCLUDED_GENRES, get_config
import config
from core import edition, playlist_classes
from core.circadian import (  # noqa: F401
    CIRCADIAN_READINESS_LABELS,
    parse_wake_dt,
    resolve_circadian_biometric_profile,
)
import oura_telemetry
import readiness
from pulse._compat import resolve_hook
from pulse import outcomes
from pulse.history import get_daily_pulse_history
from pulse.living import get_active_circadian_phase
from pulse.vibe_archetypes import VIBE_ARCHETYPES
from pulse import listening_cues, weather_trend
from pulse.classifier import classify_vibe_archetype, classify_vibe_archetype_with_reason
from pulse.retention import PREFIX_CADENCE_DAILY
from pulse.vibe_archetypes import VibeArchetype
from pulse.stress import stress_clause
import weather_context

SELECTION_NOTE = ("Selection note: the archetype and atmosphere describe mood and texture, not a genre list; "
                  "when the candidate catalog is split into movements or palettes draw smoothly across them rather than rigid blocks, "
                  "building 3 or 4 cohesive movements; keep adjacent tracks close in mood and sonic character with at most "
                  "two sub-genre families per movement and eras within about 15 years, never place a track next to one "
                  "with an opposite mood, and describe the playlist by the tracks you actually chose.")

# Fixed time-of-day cue so the curator's copy and pacing match the actual daypart.
DAYPART_PROMPT_LINES = {
    "morning": "Time of day: Morning session — describe and pace it as a morning.",
    "afternoon": "Time of day: Afternoon session — describe and pace it as an afternoon.",
    "evening": "Time of day: Evening session — describe and pace it as an evening, not an afternoon.",
    "night": "Time of day: Late-night session — describe and pace it as late night.",
}

_DAYPART_DISALLOWED_SWAPS = {
    "morning": frozenset({"golden_hour", "late_night_chill", "neon_drift"}),
    "evening": frozenset({"golden_hour", "morning_momentum"}),
}

_DAYPART_ROTATION_FALLBACKS = {
    "morning": ("ambient_horizon", "morning_momentum", "quiet_sanctuary", "deep_synthesis"),
    "afternoon": ("daylight_groove", "golden_hour", "deep_synthesis", "quiet_sanctuary"),
    "evening": ("neon_drift", "late_night_chill", "analog_warmth", "dream_drift"),
}


def _anti_repeat_alternate(archetype: VibeArchetype, daypart: str, dt: datetime) -> Optional[VibeArchetype]:
    """Steps to a daypart-appropriate alternate if the previous shift (<18h ago) used the same archetype."""
    if archetype.key == "low_tide_recovery":
        return None
    recent = get_daily_pulse_history(limit=1)
    if not recent:
        return None
    prev = recent[0]
    if str(prev.get("archetype") or "").strip().lower() != archetype.name.lower():
        return None
    ts_raw = str(prev.get("timestamp") or "").strip()
    if not ts_raw:
        return None
    prev_dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
    ref_dt = dt
    if prev_dt.tzinfo is not None and ref_dt.tzinfo is None:
        ref_dt = ref_dt.replace(tzinfo=timezone.utc)
    elif prev_dt.tzinfo is None and ref_dt.tzinfo is not None:
        prev_dt = prev_dt.replace(tzinfo=timezone.utc)
    if abs((ref_dt - prev_dt).total_seconds()) > 18 * 3600:
        return None
    pool_keys = _DAYPART_ROTATION_FALLBACKS.get(daypart, _DAYPART_ROTATION_FALLBACKS["afternoon"])
    candidates = [k for k in pool_keys if k != archetype.key]
    if not candidates:
        return None
    pick_key = candidates[dt.timetuple().tm_yday % len(candidates)]
    return next((a for a in VIBE_ARCHETYPES if a.key == pick_key), None)

WEEKDAY_VIBES = {
    "Monday": "Fresh momentum, intentional focus, and invigorating clarity to conquer the week",
    "Tuesday": "Deep rhythmic flow, productive focus, and steady driving energy",
    "Wednesday": "Mid-week groove, engaging melodies, and uplifting harmonies to carry through hump day",
    "Thursday": "Anticipatory energy, warm forward momentum, and vibrant soundscapes",
    "Friday": "Celebratory, upbeat anthems, infectious rhythm sections, and good vibes heading into the weekend",
    "Saturday": "Expansive, soulful, vibrant discoveries, and timeless weekend anthems",
    "Sunday": "Reflective, restorative, warm resonance, and comforting harmonic journey",
}

def get_day_of_week_label(dt: Optional[datetime] = None) -> str:
    """Returns the day-of-week name (e.g. 'Monday', 'Sunday')."""
    d = dt or datetime.now()
    return d.strftime("%A")

def compose_daily_pulse_prompt(
    dt: Optional[datetime] = None,
    phase: Optional[str] = None,
    previous_signals: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Synthesizes health metrics, weather, season, day of week and daypart into a tailored prompt.
    `phase` (a Living Pulse daypart) overrides the clock-based daypart when given.
    `previous_signals` enables state delta diffing between shifts.
    Returns structured context dictionary containing prompt, title, weather, and readiness.
    """
    from pulse import signals
    cfg_fn = resolve_hook("get_config", get_config)
    readiness_mod = resolve_hook("readiness", readiness)
    oura_mod = resolve_hook("oura_telemetry", oura_telemetry)
    w_context = resolve_hook("weather_context", weather_context)

    d = dt or datetime.now()
    day_name = d.strftime("%A")
    date_str = d.strftime("%b %d, %Y")
    active_phase = phase or get_active_circadian_phase(d)
    shift_daypart = "morning" if active_phase == "pre_morning" else active_phase

    # Build unified signal snapshot
    snapshot = signals.build_signal_snapshot(d, daypart=shift_daypart)
    signals_map = {s["name"]: s for s in snapshot}

    # 1. Environmental Weather Context (omitted if missing)
    weather_sig = signals_map.get("weather", {})
    weather = weather_sig.get("value") if weather_sig.get("status") in ("live", "stale") else None
    temp_str = f"{weather.get('temp_f', 65)}°F ({weather.get('condition', 'Clear')})" if weather else ""
    season_str = weather.get("season", "Autumn") if weather else "Autumn"
    weather_vibe = weather.get("vibe_hint", "") if weather else ""

    # 2. Living Biometric Readiness Context (Honors ENABLE_DAILY_PULSE_BIOMETRICS)
    use_biometrics = cfg_fn("ENABLE_DAILY_PULSE_BIOMETRICS", "true").lower() in ("true", "1", "yes")
    readiness_sig = signals_map.get("readiness", {})
    bio = readiness_sig.get("value") if (use_biometrics and readiness_sig.get("status") in ("live", "stale", "fallback")) else None
    stress_aware = use_biometrics and cfg_fn("ENABLE_STRESS_AWARE_CURATION", "false").lower() in ("true", "1", "yes")
    readiness_tier, bio_summary, trained_today, sleep_hours, oura_info = "NORMAL", "", False, None, None

    if bio and bio.get("available"):
        readiness_tier = (bio.get("readiness") or "normal").upper()
        trained_today = bool(bio.get("trained_today"))
        sleep_hours = bio.get("sleep_hours")
        oura_info = bio.get("oura")
        is_synthetic = bool(bio.get("readiness_is_synthetic"))
        parts = []
        if bio.get("hrv_ms"): parts.append(f"HRV {int(round(float(bio['hrv_ms'])))}ms")
        if bio.get("rhr_bpm"): parts.append(f"RHR {int(round(float(bio['rhr_bpm'])))}bpm")
        if oura_info and oura_info.get("readiness_score") is not None:
            parts.append(f"{'Eq' if is_synthetic else 'Oura'} Readiness {oura_info['readiness_score']}")
        elif bio.get("readiness_score") is not None:
            src_lbl = "Eq" if is_synthetic else (bio.get("source_label") or "Eq")
            parts.append(f"{src_lbl} Readiness {int(round(float(bio['readiness_score'])))}")
        if trained_today: parts.append("Trained Today")
        bio_summary = f"{readiness_tier} Readiness ({', '.join(parts)})" if parts else f"{readiness_tier} Readiness"

    # 2b. Workout Alignment from Hevy / Readiness
    workout_sig = signals_map.get("workout", {})
    workout_alignment = workout_sig.get("value") if workout_sig.get("status") in ("live", "fallback") else None
    minutes_since_workout = None
    if workout_alignment:
        if workout_alignment.get("is_trained_today"):
            trained_today = True
            if isinstance(bio, dict):
                bio["trained_today"] = True
            if bio_summary and "Trained Today" not in bio_summary:
                bio_summary = (bio_summary[:-1] + ", Trained Today)") if bio_summary.endswith(")") else f"{bio_summary} (Trained Today)"
        minutes_since_workout = workout_alignment.get("minutes_since_workout")

    # 3. Classify Context into Symmetrical 4x4 Vibe Archetype
    try:
        trend = weather_trend.trend_for(float(weather.get("temp_f", 65.0)), d) if (weather and weather.get("temp_f") is not None) else None
    except Exception:  # noqa: BLE001 - the trend only refines the weather rule
        trend = None
    archetype, archetype_reason = classify_vibe_archetype_with_reason(
        weather=weather,
        readiness=bio,
        hevy_routine_title=None,
        dt=d,
        weather_trend=trend,
        daypart=shift_daypart,
    )
    if archetype_reason.startswith(("Cold snap", "Cold, wet")):
        try:
            weather_trend.record_pick(archetype.key, d.date())
        except Exception:  # noqa: BLE001
            pass
    try:  # learned preferences may swap in a same-category alternative (<= 10% nudge)
        part = phase or get_active_circadian_phase(d)
        dp_norm = "morning" if part == "pre_morning" else part
        disallowed = _DAYPART_DISALLOWED_SWAPS.get(dp_norm, frozenset())
        alts = [
            a for a in VIBE_ARCHETYPES
            if a.category == archetype.category and a.key != archetype.key and a.key not in disallowed
        ]
        picked = outcomes.choose_archetype(archetype, alts, dp_norm, d)
        if picked.key != archetype.key:
            archetype_reason += f"; swapped from {archetype.name} by learned listening outcomes"
            archetype = picked
    except Exception:  # noqa: BLE001 - outcomes are optional
        pass
    try:  # avoid repeating the exact same archetype on consecutive shifts within 18h
        dp_for_guard = shift_daypart or ("morning" if (phase or get_active_circadian_phase(d)) == "pre_morning" else (phase or get_active_circadian_phase(d)))
        stepped = _anti_repeat_alternate(archetype, dp_for_guard, d)
        if stepped and stepped.key != archetype.key:
            archetype = stepped
            archetype_reason += "; varied from previous shift"
    except Exception:  # noqa: BLE001 - history guard is best-effort
        pass

    # 4. Day of Week Personality (let non-recovery Sunday afternoons lift out of restorative morning calm)
    day_vibe = WEEKDAY_VIBES.get(day_name, "Engaging daily musical journey")
    if day_name == "Sunday" and shift_daypart == "afternoon" and readiness_tier != "RECOVERY":
        day_vibe = "Warm, unhurried, melodic focus and easy afternoon momentum"

    # 4b. Recent listening cues
    listening_sig = signals_map.get("listening", {})
    external_momentum_artists: list[str] = listening_sig.get("value", []) if listening_sig.get("status") in ("live", "fallback") else []

    # Compute dynamic circadian biometric profile
    wake_dt = None
    if bio and bio.get("source_age_days", 0) == 0 and bio.get("wake_time"):
        wake_dt = parse_wake_dt(bio["wake_time"], d)
        bio["minutes_since_workout"] = minutes_since_workout

    bio_profile = resolve_circadian_biometric_profile(
        readiness_level=readiness_tier if bio else "NORMAL",
        dt=d,
        trained_today=trained_today,
        minutes_since_workout=minutes_since_workout,
        wake_dt=wake_dt,
        daypart=shift_daypart,
    )

    # Synthesize Prompt
    athlete_intro = f" for {config.ATHLETE_NAME}" if getattr(config, "ATHLETE_NAME", "").strip() else ""
    prompt_lines = [
        f"Daily Soundtrack{athlete_intro} for {day_name} ({date_str}).",
        DAYPART_PROMPT_LINES[bio_profile["circadian_phase"]],
    ]
    if weather and weather_vibe:
        prompt_lines.append(f"Atmosphere: {weather_vibe}.")
    prompt_lines.extend([
        f"Vibe Archetype: {archetype.name} — {archetype.prompt_modifier}",
        f"Day Mood: {day_vibe}.",
        SELECTION_NOTE,
    ])
    if external_momentum_artists:
        artists_preview = ", ".join(external_momentum_artists[:4])
        prompt_lines.append(f"Recent listening context (organic taste profile, do not over-index or force into the mix; affinities from {artists_preview}).")
    if bio and bio.get("available") and use_biometrics and edition.allow_biometrics_in_llm_prompt():
        # Privacy rule: the LLM sees only a fixed-rule energy target, never HRV, heart rate, sleep or temperature values.
        # Neutral by design: readiness (the energy target) decides intensity; a workout alone must not
        # force slow music. Only a workout that ended under 90 minutes ago asks for a gentle opening.
        post_workout_clause = ""
        if trained_today:
            post_workout_clause = " Athlete has trained today; let the energy target set the intensity."
            if minutes_since_workout is not None and 0 <= minutes_since_workout <= 90:
                post_workout_clause += " The workout just ended, so ease in gently before the arc builds."
        elif workout_alignment and workout_alignment.get("days_since_trained") == 1 and readiness_tier != "HIGH":
            post_workout_clause = " Athlete completed a workout yesterday; keep dynamic transitions smooth and inviting."
        # Fixed-phrase modifiers from the readiness rules (booleans only, no values).
        if bio.get("low_sleep") and (readiness_tier == "RECOVERY" or shift_daypart != "afternoon"):
            post_workout_clause += " Favor low-cognitive-load, focus-friendly textures."
        if stress_aware:
            post_workout_clause += stress_clause(oura_mod.load_oura_telemetry(), bio, readiness_tier)
        if bio.get("rested_days") and readiness_tier != "RECOVERY":
            post_workout_clause += " Well rested after several days off — welcome extra drive and momentum."
        # Fixed-phrase Equilibrium intent & baseline cues (never numeric vitals).
        chip = str(bio.get("recommended_chip") or "").strip().lower()
        if chip in ("recover", "recovery", "rest", "off"):
            post_workout_clause += " Training intent favors restorative, low-strain flow."
        elif chip in ("autoregulate", "moderate", "deload", "mobility", "light", "active_recovery", "technique") or "deload" in chip or "mobility" in chip:
            post_workout_clause += " Training intent favors controlled, steady pacing."
        elif (chip in ("push", "train", "lift", "strength", "cardio", "conditioning") or chip.startswith("gym_")) and readiness_tier != "RECOVERY":
            post_workout_clause += " Training intent favors high-drive momentum."
        hrv_now, hrv_avg = bio.get("hrv_ms"), bio.get("hrv_ms_7d_avg")
        rhr_now, rhr_avg = bio.get("rhr_bpm"), bio.get("resting_hr_7d_avg")
        try:
            if hrv_now is not None and hrv_avg is not None and float(hrv_avg) > 0 and float(hrv_now) >= float(hrv_avg) * 1.15 and readiness_tier != "RECOVERY" and not bio.get("low_sleep"):
                post_workout_clause += " Autonomic rebound supports vibrant rhythmic lift."
            elif rhr_now is not None and rhr_avg is not None and float(rhr_now) >= float(rhr_avg) + 4.0 and readiness_tier != "HIGH":
                post_workout_clause += " Elevated baseline strain favors smoother dynamic transitions."
        except (TypeError, ValueError):
            pass
        eff_pct = bio.get("sleep_efficiency_pct")
        try:
            if eff_pct is not None and float(eff_pct) < 75.0 and "low-cognitive-load" not in post_workout_clause:
                post_workout_clause += " Fragmented sleep favors gentle focus-friendly pacing."
        except (TypeError, ValueError):
            pass
        target_labels = {"HIGH": "high — uplifting tempo and an elevated groove ceiling", "RECOVERY": "restorative — warm, smooth acoustic textures and lower sonic abrasion"}
        lbl = target_labels.get(readiness_tier, "balanced — progressive listening arc")
        prompt_lines.append(f"Energy target: {lbl}.{post_workout_clause}")
    elif trained_today:
        post_workout_clause = "Athlete has trained today."
        if minutes_since_workout is not None and 0 <= minutes_since_workout <= 90:
            post_workout_clause += " The workout just ended, so ease in gently before the arc builds."
        prompt_lines.append(post_workout_clause)

    if EXCLUDED_GENRES:
        prompt_lines.append(f"Strict exclusions: Absolutely no {', '.join(EXCLUDED_GENRES)}.")

    # Signals summary line
    signals_summary = signals.format_signals_summary(
        snapshot,
        include_biometrics=edition.allow_biometrics_in_llm_prompt(),
    )
    prompt_lines.append(signals_summary)

    # State delta diffing between shifts
    if previous_signals:
        try:
            from pulse.shift_feedback import compute_signals_delta
            deltas = compute_signals_delta(previous_signals, snapshot)
            if deltas:
                prompt_lines.append(f"Shift context updates: {'; '.join(deltas)}.")
        except Exception:
            pass

    full_prompt = " ".join(prompt_lines)
    lifecycle_model = (cfg_fn("CADENCE_LIFECYCLE_MODEL", "evergreen") or "evergreen").strip().lower()
    if lifecycle_model == "rolling":
        playlist_title = f"{PREFIX_CADENCE_DAILY}{day_name}"
    else:
        title_phase = phase or get_active_circadian_phase(d)
        playlist_title = playlist_classes.continuous_title_for(lifecycle_model, title_phase)

    return {
        "title": playlist_title,
        "athlete_name": getattr(config, "ATHLETE_NAME", ""),
        "day_name": day_name,
        "date_str": date_str,
        "prompt": full_prompt,
        "weather": weather,
        "readiness": bio,
        "readiness_tier": readiness_tier if bio else None,
        "readiness_summary": bio_summary,
        "daypart": bio_profile["circadian_phase"],
        "biometric_profile": bio_profile,
        "curation_mode_source": signals_summary,
        "signals": snapshot,
        "signals_summary": signals_summary,
        "workout_alignment": workout_alignment,
        "trained_today": trained_today,
        "external_momentum": external_momentum_artists,
        "lastfm_momentum": external_momentum_artists,
        "excluded_genres": list(EXCLUDED_GENRES),  # also in the prompt text, but the search must not parse it
        "archetype": archetype.name,
        "archetype_key": archetype.key,
        "archetype_reason": archetype_reason,
        "archetype_category": archetype.category,
    }
