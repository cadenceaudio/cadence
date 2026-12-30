"""Structured exercise and set parsing for Hevy routines."""
from typing import Any, Dict, List, Tuple


def structure_hevy_exercises(raw_exercises: List[Any]) -> Tuple[List[str], List[Dict[str, Any]]]:
    """
    Parses raw Hevy routine exercise objects into:
      1. A list of clean exercise title strings.
      2. A list of structured exercise dictionaries with sets, lbs, reps, supersets, and rest intervals.
    """
    ex_titles: List[str] = []
    structured: List[Dict[str, Any]] = []

    for ex_idx, ex in enumerate(raw_exercises):
        if not isinstance(ex, dict):
            continue
        title = (ex.get("title") or ex.get("name") or "").strip()
        if not title:
            continue
        ex_titles.append(title)

        sets_data = []
        for s_idx, s in enumerate(ex.get("sets", [])):
            if not isinstance(s, dict):
                continue
            w_kg = s.get("weight_kg")
            w_lbs = round(w_kg * 2.20462, 1) if w_kg is not None else None
            sets_data.append({
                "index": int(s.get("index", s_idx)),
                "type": str(s.get("type") or "normal"),
                "weight_kg": float(w_kg) if w_kg is not None else None,
                "weight_lbs": float(w_lbs) if w_lbs is not None else None,
                "reps": int(s["reps"]) if s.get("reps") is not None else None,
                "duration_seconds": int(s["duration_seconds"]) if s.get("duration_seconds") is not None else None,
                "distance_meters": float(s["distance_meters"]) if s.get("distance_meters") is not None else None,
            })

        structured.append({
            "index": int(ex.get("index", ex_idx)),
            "title": title,
            "notes": str(ex.get("notes") or "").strip(),
            "superset_id": int(ex["superset_id"]) if ex.get("superset_id") is not None else None,
            "rest_seconds": int(ex.get("rest_seconds") or 0),
            "sets": sets_data,
        })

    return ex_titles, structured
