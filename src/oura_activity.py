#!/usr/bin/env python3
"""
src/oura_activity.py
Oura Ring v2 daily activity and workout session processing for Cadence.
Captures exercise minutes (high + medium activity time) and workout sessions
to determine living workout alignment and 'trained today' status when readiness
CSVs have not yet updated. Standard library only.
"""
from datetime import date, datetime, timedelta, timezone
import json
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import config
from config import APP_SUPPORT_DIR, CACHE_DIR, CLOUD_DATA_DIR, EQUILIBRIUM_APP_SUPPORT, EQUILIBRIUM_ICLOUD, log_app

OURA_CANDIDATES = [
    os.path.join(APP_SUPPORT_DIR, "data", "oura_telemetry.json"),
    os.path.join(CACHE_DIR, "oura_telemetry.json"),
    os.path.join(CLOUD_DATA_DIR, "oura_telemetry.json"),
    os.path.join(EQUILIBRIUM_APP_SUPPORT, "data", "oura_telemetry.json"),
    os.path.join(EQUILIBRIUM_ICLOUD, "data", "oura_telemetry.json"),
]


def fetch_activity_data(client, params: Dict[str, str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Safely queries Oura API v2 'daily_activity' and 'workout' endpoints for the given date window.
    Degrades gracefully to empty lists if endpoints are unavailable or unpermitted.
    """
    activity_resp: List[Dict[str, Any]] = []
    try:
        activity_resp = client._request("daily_activity", params).get("data", [])
    except Exception as e:
        log_app("DEBUG", f"Oura daily_activity query omitted/failed: {e}", category="OURA")

    workout_resp: List[Dict[str, Any]] = []
    try:
        workout_resp = client._request("workout", params).get("data", [])
    except Exception as e:
        log_app("DEBUG", f"Oura workout query omitted/failed: {e}", category="OURA")

    return activity_resp, workout_resp


def parse_iso_datetime(dt_str: Optional[str]) -> Optional[datetime]:
    """Parses an ISO 8601 string into a local naive datetime for accurate recency comparisons."""
    if not dt_str or not isinstance(dt_str, str):
        return None
    raw = dt_str.strip()
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            return dt.astimezone().replace(tzinfo=None)
        return dt
    except Exception:
        return None


def merge_activity_into_days(
    days_map: Dict[str, Dict[str, Any]],
    activity_resp: Optional[List[Dict[str, Any]]] = None,
    workout_resp: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """
    Normalizes Oura v2 daily_activity and workout collections into days_map.
    Calculates exercise minutes from moderate (medium) + vigorous (high) activity seconds,
    and aggregates workout sessions per day.
    """
    # 1. Map daily activity metrics
    for act in (activity_resp or []):
        day = act.get("day")
        if not day:
            continue
        if day not in days_map:
            days_map[day] = {"day": day}

        high_sec = act.get("high_activity_time") or 0
        med_sec = act.get("medium_activity_time") or 0
        low_sec = act.get("low_activity_time") or 0
        exercise_mins = round((high_sec + med_sec) / 60.0)

        days_map[day]["activity_score"] = act.get("score")
        days_map[day]["active_calories"] = act.get("active_calories")
        days_map[day]["high_activity_time_seconds"] = high_sec
        days_map[day]["medium_activity_time_seconds"] = med_sec
        days_map[day]["low_activity_time_seconds"] = low_sec
        days_map[day]["exercise_minutes"] = exercise_mins
        days_map[day]["steps"] = act.get("steps")

    # 2. Map discrete workout sessions
    for w in (workout_resp or []):
        st_raw = str(w.get("start_datetime") or "").strip()
        et_raw = str(w.get("end_datetime") or "").strip()
        day = w.get("day")
        if not day and len(st_raw) >= 10:
            day = st_raw[:10]
        if not day:
            continue
        if day not in days_map:
            days_map[day] = {"day": day}

        if "workouts" not in days_map[day]:
            days_map[day]["workouts"] = []

        dur_mins = None
        st_dt = parse_iso_datetime(st_raw)
        et_dt = parse_iso_datetime(et_raw)
        if st_dt and et_dt and et_dt >= st_dt:
            dur_mins = max(1, round((et_dt - st_dt).total_seconds() / 60.0))

        days_map[day]["workouts"].append({
            "id": w.get("id"),
            "activity": w.get("activity") or "workout",
            "start_datetime": st_raw,
            "end_datetime": et_raw,
            "duration_minutes": dur_mins,
            "calories": w.get("calories"),
            "intensity": w.get("intensity"),
            "label": w.get("label"),
            "source": w.get("source"),
        })

    # 3. Reconcile exercise minutes if daily_activity was missing or zero but workouts exist
    for day, d_data in days_map.items():
        w_list = d_data.get("workouts") or []
        if w_list:
            total_w_mins = sum(wk.get("duration_minutes") or 0 for wk in w_list)
            curr_ex = d_data.get("exercise_minutes") or 0
            if total_w_mins > curr_ex:
                d_data["exercise_minutes"] = total_w_mins


def compute_7d_baselines(history_7d: List[Dict[str, Any]]) -> Dict[str, Optional[float]]:
    """Calculates 7-day rolling averages across readiness, sleep, vitals, and activity."""
    readiness_vals = [d["readiness_score"] for d in history_7d if d.get("readiness_score") is not None]
    sleep_vals = [d["sleep_score"] for d in history_7d if d.get("sleep_score") is not None]
    hrv_vals = [d["hrv_rmssd_ms"] for d in history_7d if d.get("hrv_rmssd_ms") is not None]
    rhr_vals = [d["lowest_heart_rate_bpm"] for d in history_7d if d.get("lowest_heart_rate_bpm") is not None]
    temp_vals = [d["temperature_deviation_c"] for d in history_7d if d.get("temperature_deviation_c") is not None]
    spo2_vals = [d["spo2_pct"] for d in history_7d if d.get("spo2_pct") is not None]
    ex_vals = [d["exercise_minutes"] for d in history_7d if d.get("exercise_minutes") is not None]

    return {
        "readiness_score": round(sum(readiness_vals) / len(readiness_vals), 1) if readiness_vals else None,
        "sleep_score": round(sum(sleep_vals) / len(sleep_vals), 1) if sleep_vals else None,
        "hrv_rmssd_ms": round(sum(hrv_vals) / len(hrv_vals), 1) if hrv_vals else None,
        "lowest_heart_rate_bpm": round(sum(rhr_vals) / len(rhr_vals), 1) if rhr_vals else None,
        "temperature_deviation_c": round(sum(temp_vals) / len(temp_vals), 2) if temp_vals else None,
        "spo2_pct": round(sum(spo2_vals) / len(spo2_vals), 1) if spo2_vals else None,
        "exercise_minutes": round(sum(ex_vals) / len(ex_vals), 1) if ex_vals else None,
    }


def load_raw_oura_payload() -> Optional[Dict[str, Any]]:
    """Loads the freshest oura_telemetry.json payload from candidate paths."""
    candidates = [p for p in OURA_CANDIDATES if p and os.path.exists(p)]
    if not candidates:
        return None
    candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    try:
        with open(candidates[0], "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def get_oura_day_entry(target_date: date, payload: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Returns the Oura telemetry entry for the given calendar date from latest or history."""
    data = payload if payload is not None else load_raw_oura_payload()
    if not data or not isinstance(data, dict):
        return None

    target_str = target_date.isoformat()
    latest = data.get("latest") or {}
    if latest.get("day") == target_str:
        return latest

    for item in reversed(data.get("history") or []):
        if item.get("day") == target_str:
            return item

    return None


def get_oura_workout_alignment(
    dt: Optional[datetime] = None,
    payload: Optional[Dict[str, Any]] = None,
    threshold_minutes: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Inspects Oura telemetry for today's workout recency and alignment.
    Returns completed alignment dict when the user trained today (via discrete workouts
    or exercise minutes exceeding the threshold), or None.
    """
    now = dt or datetime.now()
    now_date = now.date()
    entry = get_oura_day_entry(now_date, payload=payload)
    if not entry:
        return None

    threshold = threshold_minutes
    if threshold is None:
        try:
            threshold = int(config.get_config("OURA_EXERCISE_MINUTES_THRESHOLD", "20") or 20)
        except Exception:
            threshold = 20

    workouts = entry.get("workouts") or []
    exercise_mins = entry.get("exercise_minutes") or 0

    if not workouts and exercise_mins < threshold:
        return None

    # Case 1: Discrete workout sessions logged or auto-detected in Oura
    if workouts:
        best_w = None
        best_st = None
        best_et = None
        for w in workouts:
            st = parse_iso_datetime(w.get("start_datetime"))
            et = parse_iso_datetime(w.get("end_datetime")) or st
            if st and (best_st is None or st > best_st):
                best_w = w
                best_st = st
                best_et = et

        act_raw = (best_w.get("activity") if best_w else None) or "Workout"
        act_title = act_raw.replace("_", " ").title()
        dur = (best_w.get("duration_minutes") if best_w else None) or exercise_mins or 30

        time_str = best_st.strftime("%-I:%M %p") if best_st else None
        title = f"Trained today, {time_str}" if time_str else "Trained today"
        sub = f"{act_title} • {dur}m • Via Oura"

        last_epoch = int(best_et.timestamp()) if best_et else int(now.timestamp())
        mins_ago = max(0, int((now - best_et).total_seconds() / 60)) if best_et else None

        return {
            "status": "completed",
            "is_trained_today": True,
            "title": title,
            "routine_title": act_title,
            "duration_minutes": dur,
            "subtitle": sub,
            "icon": "checkmark.circle.fill",
            "tint": "green",
            "last_trained_at": last_epoch,
            "days_since_trained": 0,
            "minutes_since_workout": mins_ago,
            "source": "oura",
        }

    # Case 2: Accumulated moderate-to-vigorous exercise minutes >= threshold
    return {
        "status": "completed",
        "is_trained_today": True,
        "title": "Trained today",
        "routine_title": None,
        "duration_minutes": exercise_mins,
        "subtitle": f"{exercise_mins}m exercise • Via Oura",
        "icon": "checkmark.circle.fill",
        "tint": "green",
        "last_trained_at": int(now.timestamp()),
        "days_since_trained": 0,
        "minutes_since_workout": None,
        "source": "oura",
    }


def get_oura_past_workout_alignment(
    dt: Optional[datetime] = None,
    payload: Optional[Dict[str, Any]] = None,
    threshold_minutes: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """
    Finds the newest prior training day in Oura history (before today)
    to serve as a fallback 'Last trained: Yesterday' status.
    """
    now = dt or datetime.now()
    now_date = now.date()
    data = payload if payload is not None else load_raw_oura_payload()
    if not data or not isinstance(data, dict):
        return None

    threshold = threshold_minutes
    if threshold is None:
        try:
            threshold = int(config.get_config("OURA_EXERCISE_MINUTES_THRESHOLD", "20") or 20)
        except Exception:
            threshold = 20

    history = list(data.get("history") or [])
    latest = data.get("latest") or {}
    if latest and latest not in history:
        history.append(latest)

    best_entry = None
    best_date = None
    for entry in history:
        day_raw = entry.get("day")
        if not day_raw:
            continue
        try:
            d_obj = date.fromisoformat(day_raw)
        except Exception:
            continue
        if d_obj >= now_date:
            continue
        workouts = entry.get("workouts") or []
        ex_mins = entry.get("exercise_minutes") or 0
        if workouts or ex_mins >= threshold:
            if best_date is None or d_obj > best_date:
                best_date = d_obj
                best_entry = entry

    if not best_entry or not best_date:
        return None

    days_since = (now_date - best_date).days
    day_str = "Yesterday" if days_since == 1 else (best_date.strftime("%a") if days_since < 7 else best_date.strftime("%b %-d"))

    workouts = best_entry.get("workouts") or []
    act_title = None
    dur = best_entry.get("exercise_minutes") or 0
    last_epoch = None
    time_str = None

    if workouts:
        best_w = workouts[-1]
        act_raw = best_w.get("activity") or "Workout"
        act_title = act_raw.replace("_", " ").title()
        dur = best_w.get("duration_minutes") or dur or 30
        st = parse_iso_datetime(best_w.get("start_datetime"))
        et = parse_iso_datetime(best_w.get("end_datetime")) or st
        if st:
            time_str = st.strftime("%-I:%M %p")
        if et:
            last_epoch = int(et.timestamp())

    title = f"Last trained: {day_str}, {time_str}" if time_str else f"Last trained: {day_str}"
    sub = f"{act_title} • {dur}m • Via Oura" if act_title else f"{dur}m exercise • Via Oura"

    return {
        "status": "last_trained",
        "is_trained_today": False,
        "title": title,
        "routine_title": act_title,
        "duration_minutes": dur,
        "subtitle": sub,
        "icon": "dumbbell.fill",
        "tint": "secondary",
        "last_trained_at": last_epoch,
        "days_since_trained": days_since,
        "minutes_since_workout": None,
        "source": "oura",
    }
