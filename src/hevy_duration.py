"""src/hevy_duration.py — Realistic Hevy workout duration estimation & mix-padding math."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, List, Optional

from config import (
    DEFAULT_HEVY_DURATION_MIN_BUFFER_MINUTES,
    get_hevy_duration_padding_pct,
)

MINUTES_REGEX = re.compile(r"(\d+)\s*min(?:ute)?s?\b", re.IGNORECASE)

# Per-set working duration (~40-45s controlled time-under-tension + ~10-15s unrack/setup/re-rack/logging)
WORK_SECONDS_PER_SET = 55
# Fallback rest when rest_seconds is omitted, invalid, or < 30s
DEFAULT_REST_SECONDS = 90
# Per-exercise overhead for station changes, bench/pin/cable adjustments, loading plates, feeler reps
EXERCISE_TRANSITION_SECONDS = 90


def _estimate_duration(
    title: str,
    exercises: List[Any],
    start_time: Any = None,
    end_time: Any = None,
    default: int = 45,
) -> int:
    """Estimates workout duration (minutes) from logged timestamps, title hint, or set/rest/transition structure."""
    if start_time and end_time:
        try:
            s_dt = datetime.fromisoformat(str(start_time).replace("Z", "+00:00"))
            e_dt = datetime.fromisoformat(str(end_time).replace("Z", "+00:00"))
            diff = int(round((e_dt - s_dt).total_seconds() / 60.0))
            if 5 <= diff <= 180:
                return diff
        except Exception:
            pass

    m = MINUTES_REGEX.search(title)
    if m:
        return max(15, min(180, int(m.group(1))))

    total_sets = 0
    total_work_sec = 0
    total_rest_sec = 0
    num_exercises = 0

    for ex in exercises:
        if isinstance(ex, dict):
            sets = ex.get("sets", [])
            if isinstance(sets, list):
                num_sets = len(sets)
                ex_work = 0
                for s in sets:
                    dur_sec = 0
                    if isinstance(s, dict) and s.get("duration_seconds") is not None:
                        try:
                            dur_sec = int(s["duration_seconds"])
                        except (TypeError, ValueError):
                            dur_sec = 0
                    ex_work += max(WORK_SECONDS_PER_SET, dur_sec + 10) if dur_sec > 0 else WORK_SECONDS_PER_SET
            else:
                num_sets = 3
                ex_work = 3 * WORK_SECONDS_PER_SET

            if num_sets > 0:
                total_sets += num_sets
                total_work_sec += ex_work
                num_exercises += 1
                try:
                    rv = int(ex.get("rest_seconds")) if ex.get("rest_seconds") is not None else 0
                except (TypeError, ValueError):
                    rv = 0
                rest_sec = rv if rv >= 30 else DEFAULT_REST_SECONDS
                total_rest_sec += num_sets * rest_sec
        elif isinstance(ex, str) and ex.strip():
            total_sets += 3
            num_exercises += 1
            total_work_sec += 3 * WORK_SECONDS_PER_SET
            total_rest_sec += 3 * DEFAULT_REST_SECONDS

    if total_sets > 0:
        total_sec = total_work_sec + total_rest_sec + (num_exercises * EXERCISE_TRANSITION_SECONDS)
        return max(15, min(120, round(total_sec / 60)))

    return default


def calculate_padded_workout_duration(
    base_minutes: int,
    padding_pct: Optional[int] = None,
    min_floor_minutes: int = DEFAULT_HEVY_DURATION_MIN_BUFFER_MINUTES,
    max_cap_minutes: int = 120,
) -> int:
    """
    Computes padded mix duration with proportional scaling (default 30%) and minimum safety floor:
    Padded = clamp(round(Base * (1 + pct / 100)), Base + min_floor, max_cap)
    If padding_pct <= 0: returns exact base_minutes without floor.
    """
    if padding_pct is None:
        padding_pct = get_hevy_duration_padding_pct()
    base = max(10, int(base_minutes or 45))
    if padding_pct <= 0:
        return min(max_cap_minutes, base)

    scaled = int(round(base * (1.0 + (padding_pct / 100.0))))
    floored = max(scaled, base + min_floor_minutes)
    return min(max_cap_minutes, floored)
