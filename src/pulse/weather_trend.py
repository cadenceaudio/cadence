"""Cold snaps, not cold: keeps the weather from picking the same archetype every chilly day.

A fixed "under 48 F means Analog Warmth" rule would win on most November-March mornings. Here the classifier is told
the trailing average temperature (so only a real drop counts) and which archetypes weather may not pick right now
(no repeat within 3 days, at most 2 per week). State: `weather_trend.json` (daily temps, recent weather picks).
"""
import json
import os
import re
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from config import APP_SUPPORT_STATE_DIR

TREND_FILE = Path(APP_SUPPORT_STATE_DIR) / "weather_trend.json"
BASELINE_DAYS = 10
MIN_BASELINE_DAYS = 3
SNAP_DROP_F = 8.0          # degrees below the trailing average that counts as a cold snap
ABSOLUTE_COLD_F = 38.0     # with no baseline yet, only genuinely cold weather counts
NO_REPEAT_DAYS = 3
MAX_PER_WEEK = 2
KEEP_DAYS = 30
_TEMP_RE = re.compile(r"\((\d{1,3})\s*°F")


def _load() -> Dict[str, Any]:
    try:
        with open(TREND_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            data.setdefault("temps", {})
            data.setdefault("picks", [])
            return data
    except (OSError, ValueError):
        pass
    return {"temps": {}, "picks": []}


def _save(data: Dict[str, Any]) -> None:
    TREND_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(TREND_FILE.parent), prefix=".weather_trend.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, TREND_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _history_temps() -> Dict[str, float]:
    """Daily temperatures recovered from pushed mixes, so a fresh install has a baseline after a few days of history."""
    try:
        from pulse.history import load_daily_pulse_entries
        entries = load_daily_pulse_entries()
    except Exception:  # noqa: BLE001 - best effort
        return {}
    by_day: Dict[str, List[float]] = {}
    for e in entries:
        m = _TEMP_RE.search(str(e.get("summary") or ""))
        if m and e.get("timestamp"):
            by_day.setdefault(str(e["timestamp"])[:10], []).append(float(m.group(1)))
    return {d: sum(v) / len(v) for d, v in by_day.items()}


def record_temp(temp_f: float, day: Optional[date] = None) -> None:
    """Remember today's temperature (running mean over the day's observations)."""
    ref_day = day or date.today()
    key = ref_day.isoformat()
    data = _load()
    prev = data["temps"].get(key)
    data["temps"][key] = {"mean": float(temp_f), "n": 1} if not prev else {
        "mean": (prev["mean"] * prev["n"] + float(temp_f)) / (prev["n"] + 1), "n": prev["n"] + 1}
    cutoff = (ref_day - timedelta(days=KEEP_DAYS)).isoformat()
    data["temps"] = {k: v for k, v in data["temps"].items() if k >= cutoff}
    data["picks"] = [p for p in data["picks"] if p.get("date", "") >= cutoff]
    _save(data)


def baseline_f(day: Optional[date] = None) -> Optional[float]:
    """Mean temperature of the previous 10 days (today excluded); None with fewer than 3 days of data."""
    today = day or date.today()
    temps = {k: float(v["mean"]) for k, v in _load()["temps"].items()}
    for k, v in _history_temps().items():
        temps.setdefault(k, v)
    lo, hi = (today - timedelta(days=BASELINE_DAYS)).isoformat(), today.isoformat()
    vals = [v for k, v in temps.items() if lo <= k < hi]
    return sum(vals) / len(vals) if len(vals) >= MIN_BASELINE_DAYS else None


def is_cold_snap(temp_f: float, baseline: Optional[float]) -> bool:
    if baseline is None:
        return temp_f < ABSOLUTE_COLD_F
    return temp_f <= baseline - SNAP_DROP_F


def blocked_archetypes(day: Optional[date] = None) -> Set[str]:
    """Archetypes weather may not pick today: used in the last 3 days, or twice in the last 7."""
    today = day or date.today()
    picks = _load()["picks"]
    out: Set[str] = set()
    for key in {p.get("key") for p in picks}:
        days = []
        for p in picks:
            try:
                days.append((today - date.fromisoformat(p["date"])).days) if p.get("key") == key else None
            except (KeyError, ValueError):
                continue
        if 0 in days:  # already today's weather pick: later mixes the same day keep it
            continue
        if any(1 <= d < NO_REPEAT_DAYS for d in days) or len({d for d in days if 1 <= d < 7}) >= MAX_PER_WEEK:
            out.add(str(key))
    return out


def record_pick(key: str, day: Optional[date] = None) -> None:
    data = _load()
    d = (day or date.today()).isoformat()
    if not any(p.get("date") == d and p.get("key") == key for p in data["picks"]):
        data["picks"].append({"date": d, "key": key})
        _save(data)


def trend_for(temp_f: float, dt: Optional[datetime] = None) -> Dict[str, Any]:
    """Classifier input: {"baseline_f", "blocked"}; also records today's temperature."""
    day = (dt or datetime.now()).date()
    base = baseline_f(day)
    try:
        record_temp(temp_f, day)
    except OSError:
        pass
    return {"baseline_f": base, "blocked": blocked_archetypes(day)}
