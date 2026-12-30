"""Explicit user ratings (up / ok / down) for Daily Cadence mixes.

Persists ratings on `daily_pulse_history.json` entries and folds them idempotently into
`pulse_outcomes.json` (`method|<id>|<daypart>` and `arch|<archetype>|<daypart>|<wk>`) so
Daily Rotate learns listener preferences per daypart even from occasional feedback.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from core.atomic_io import atomic_write_json
from dj import method_rotation, playlist_rating_store
from pulse import history as pulse_history, outcomes as pulse_outcomes

VALID_RATINGS: Dict[str, float] = {
    "up": 1.0,
    "ok": 0.25,
    "down": -1.0,
}
EXPLICIT_RATING_WEIGHT = 5.0

_METHOD_LABEL_TO_ID: Dict[str, str] = {
    "context archetype": "context_archetype",
    "circadian mirror": "circadian_mirror",
    "picks hybrid": "picks_hybrid",
    "sonic drift": "sonic_drift",
    "bass showcase": "bass_showcase",
}


def _load_history(history_file: Optional[Path] = None) -> List[Dict[str, Any]]:
    if history_file is None:
        return pulse_history.load_daily_pulse_entries()
    path = Path(history_file)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data["entries"]
    except (OSError, ValueError):
        pass
    return []


def _save_history(entries: List[Dict[str, Any]], history_file: Optional[Path] = None) -> None:
    if history_file is None:
        pulse_history.save_daily_pulse_entries(entries)
        return
    path = Path(history_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, entries[-pulse_history.MAX_DAILY_PULSE_ENTRIES:])


def _load_outcomes(outcomes_file: Optional[Path] = None) -> Dict[str, Any]:
    if outcomes_file is None:
        return pulse_outcomes.load_outcomes()
    path = Path(outcomes_file)
    if not path.exists():
        return {"version": 1, "buckets": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("buckets"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "buckets": {}}


def _save_outcomes(data: Dict[str, Any], outcomes_file: Optional[Path] = None) -> None:
    if outcomes_file is None:
        pulse_outcomes.save_outcomes(data)
        return
    path = Path(outcomes_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, data)


def _infer_method_from_summary(summary: str) -> str:
    for line in str(summary or "").splitlines():
        if line.strip().startswith("• Method:"):
            rest = line.split("• Method:", 1)[1].strip()
            head = rest.split("—", 1)[0].split("(", 1)[0].strip().lower()
            if head in _METHOD_LABEL_TO_ID:
                return _METHOD_LABEL_TO_ID[head]
    return ""


def _adjust_bucket(
    buckets: Dict[str, Dict[str, float]],
    key: str,
    delta_sum: float,
    delta_weight: float,
    now: float,
) -> None:
    b = buckets.get(key) or {"sum": 0.0, "weight": 0.0, "t": now}
    f = pulse_outcomes._decay(now - float(b.get("t", now)))
    new_weight = max(0.0, float(b.get("weight", 0.0)) * f + delta_weight)
    if new_weight <= 1e-6:
        buckets.pop(key, None)
        return
    new_sum = float(b.get("sum", 0.0)) * f + delta_sum
    buckets[key] = {"sum": new_sum, "weight": new_weight, "t": now}


def rate_daily_pulse_entry(
    entry_id: str,
    rating: Optional[str],
    history_file: Optional[Path] = None,
    outcomes_file: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Sets or clears an explicit mix rating (`up`, `ok`, `down`, or `clear`/None)."""
    target_id = str(entry_id or "").strip()
    if not target_id:
        return {"success": False, "error": "Missing entry_id"}

    raw = str(rating or "").strip().lower()
    if raw in ("", "clear", "none", "null"):
        normalized: Optional[str] = None
    elif raw in VALID_RATINGS:
        normalized = raw
    else:
        return {"success": False, "error": f"Invalid mix rating '{rating}'; expected up, ok, down, or clear"}

    entries = _load_history(history_file)
    entry = next((e for e in entries if str(e.get("id") or "") == target_id), None)
    if entry is None:
        return {"success": False, "error": f"Daily Cadence history entry '{target_id}' not found"}

    now_ts = float(now if now is not None else datetime.now(timezone.utc).timestamp())
    ts_raw = str(entry.get("timestamp") or "")
    try:
        when = datetime.fromisoformat(ts_raw.replace("Z", "+00:00")).astimezone() if ts_raw else datetime.fromtimestamp(now_ts)
    except ValueError:
        when = datetime.fromtimestamp(now_ts)

    pc = entry.get("pulse_context") if isinstance(entry.get("pulse_context"), dict) else {}
    daypart = str(pc.get("daypart") or method_rotation.current_daypart(when))
    method_id = str(pc.get("pulse_method") or _infer_method_from_summary(entry.get("summary", "")))
    archetype = str(entry.get("archetype") or "")
    wk = pulse_outcomes.weekday_group(when)

    bucket_keys: List[str] = []
    if method_id:
        bucket_keys.append(f"method|{method_id}|{daypart}")
    if archetype:
        bucket_keys.append(f"arch|{archetype}|{daypart}|{wk}")

    outcomes_data = _load_outcomes(outcomes_file)
    buckets = outcomes_data.setdefault("buckets", {})

    prev = entry.get("user_rating_applied")
    if isinstance(prev, dict) and prev.get("weight"):
        old_weight = float(prev.get("weight", 0.0))
        old_score = float(prev.get("score", 0.0))
        old_t = float(prev.get("t", now_ts))
        f_old = pulse_outcomes._decay(now_ts - old_t)
        for key in bucket_keys:
            _adjust_bucket(buckets, key, -(old_score * old_weight * f_old), -(old_weight * f_old), now_ts)

    if normalized is not None:
        score = VALID_RATINGS[normalized]
        weight = EXPLICIT_RATING_WEIGHT
        for key in bucket_keys:
            _adjust_bucket(buckets, key, score * weight, weight, now_ts)
        entry["user_rating"] = normalized
        entry["user_rating_at"] = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()
        entry["user_rating_applied"] = {"score": score, "weight": weight, "t": now_ts}
    else:
        entry.pop("user_rating", None)
        entry.pop("user_rating_at", None)
        entry.pop("user_rating_applied", None)

    _save_outcomes(outcomes_data, outcomes_file)
    _save_history(entries, history_file)

    return {
        "success": True,
        "id": target_id,
        "user_rating": normalized,
        "method": method_id,
        "daypart": daypart,
    }


_METHOD_SUMMARY_ORDER: Tuple[Tuple[str, str], ...] = (
    ("context_archetype", "Context Archetype"),
    ("circadian_mirror", "Circadian Mirror"),
    ("picks_hybrid", "Picks Hybrid"),
    ("sonic_drift", "Sonic Drift"),
    ("bass_showcase", "Bass Showcase"),
)


def get_mix_ratings_summary(
    history_file: Optional[Path] = None,
    outcomes_file: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Returns cumulative Up/OK/Down tallies and 30-day decayed per-daypart method scores."""
    now_ts = float(now if now is not None else datetime.now(timezone.utc).timestamp())
    entries = _load_history(history_file)
    buckets = _load_outcomes(outcomes_file).get("buckets") or {}

    tallies: Dict[str, Dict[str, int]] = {
        mid: {"up": 0, "ok": 0, "down": 0} for mid, _ in _METHOD_SUMMARY_ORDER
    }
    total_up = total_ok = total_down = 0
    for entry in entries:
        r = str(entry.get("user_rating") or "").strip().lower()
        if r not in VALID_RATINGS:
            continue
        if r == "up":
            total_up += 1
        elif r == "ok":
            total_ok += 1
        elif r == "down":
            total_down += 1
        pc = entry.get("pulse_context") if isinstance(entry.get("pulse_context"), dict) else {}
        mid = str(pc.get("pulse_method") or _infer_method_from_summary(entry.get("summary", ""))).strip().lower()
        if mid in tallies:
            tallies[mid][r] += 1

    methods: List[Dict[str, Any]] = []
    for mid, label in _METHOD_SUMMARY_ORDER:
        scores: Dict[str, float] = {}
        present_vals: List[float] = []
        for dp in ("morning", "afternoon", "evening"):
            b = buckets.get(f"method|{mid}|{dp}")
            val = round(method_rotation.score_bucket(b, now_ts), 4)
            scores[dp] = val
            if b and float(b.get("weight") or 0.0) > 1e-6:
                present_vals.append(val)
        overall = round(sum(present_vals) / len(present_vals), 4) if present_vals else 0.0
        t = tallies[mid]
        methods.append({
            "id": mid,
            "label": label,
            "up": t["up"],
            "ok": t["ok"],
            "down": t["down"],
            "scores": scores,
            "overall_score": overall,
        })

    total_rated = total_up + total_ok + total_down
    has_learned = total_rated > 0 or any(
        isinstance(b, dict) and float(b.get("weight") or 0.0) > 1e-6
        for b in buckets.values()
    )
    return {
        "half_life_days": int(pulse_outcomes.HALF_LIFE_DAYS),
        "total_rated": total_rated,
        "total_up": total_up,
        "total_ok": total_ok,
        "total_down": total_down,
        "has_learned_data": has_learned,
        "methods": methods,
    }


def reset_mix_ratings(
    history_file: Optional[Path] = None,
    outcomes_file: Optional[Path] = None,
    ratings_file: Optional[Path] = None,
) -> Dict[str, Any]:
    """Resets learned outcome buckets (`pulse_outcomes.json`) and clears saved mix ratings while keeping history rows."""
    _save_outcomes({"version": 1, "buckets": {}}, outcomes_file)

    entries = _load_history(history_file)
    cleared = 0
    pulse_pids: List[str] = []
    for entry in entries:
        pid = str(entry.get("playlist_id") or "").strip()
        if pid:
            pulse_pids.append(pid)
        had = any(k in entry for k in ("user_rating", "user_rating_at", "user_rating_applied"))
        entry.pop("user_rating", None)
        entry.pop("user_rating_at", None)
        entry.pop("user_rating_applied", None)
        if had:
            cleared += 1
    _save_history(entries, history_file)
    if history_file is None or ratings_file is not None:
        playlist_rating_store.clear_ratings_for_ids(pulse_pids, ratings_file=ratings_file)

    return {
        "success": True,
        "cleared_ratings": cleared,
        "message": "Learned mix ratings and outcome weights reset.",
    }
