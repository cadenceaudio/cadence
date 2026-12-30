"""
src/dj/method_rotation.py
Standalone outcome-weighted method rotation and circadian daypart resolver.
Lives under `dj/` (no `pulse` package dependency) so both `hevy_methods` and
`pulse.methods` can import it at module top without triggering a circular import
through `pulse.__init__ -> pulse.orchestrator -> dj.engine -> hevy_bridge`.
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import config
from config import APP_SUPPORT_STATE_DIR, get_config
from core.atomic_io import atomic_write_json

OUTCOMES_FILE = Path(APP_SUPPORT_STATE_DIR) / "pulse_outcomes.json"
AI_METHOD_STATE_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "ai_curation_method_history.json")
HALF_LIFE_DAYS = 30.0


def load_recent_methods(path: str) -> List[str]:
    if not path or not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("recent"), list):
            return [str(x) for x in data["recent"] if str(x)]
    except (OSError, ValueError):
        pass
    return []


def record_method_used(resolved: str, path: str, keep: int = 16) -> None:
    if not resolved or not path:
        return
    recent = load_recent_methods(path)
    recent.append(resolved)
    atomic_write_json(path, {"recent": recent[-keep:]})


def _active_outcomes_path(outcomes_file: Optional[Path] = None) -> Path:
    """Honors an explicitly patched `pulse.outcomes.OUTCOMES_FILE` when loaded."""
    if outcomes_file is not None:
        return Path(outcomes_file)
    po = sys.modules.get("pulse.outcomes")
    if po is not None and getattr(po, "OUTCOMES_FILE", None) is not None:
        return Path(po.OUTCOMES_FILE)
    return Path(OUTCOMES_FILE)


def load_outcomes_buckets(outcomes_file: Optional[Path] = None) -> Dict[str, Any]:
    path = _active_outcomes_path(outcomes_file)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("buckets"), dict):
            return data["buckets"]
    except (OSError, ValueError):
        pass
    return {}


def score_bucket(b: Optional[Dict[str, Any]], now: float) -> float:
    if not b or not b.get("weight"):
        return 0.0
    age_days = max(0.0, (now - float(b.get("t") or now)) / 86400.0)
    decayed_w = float(b["weight"]) * math.exp(-math.log(2) * age_days / HALF_LIFE_DAYS)
    decayed_s = float(b.get("sum") or 0.0) * math.exp(-math.log(2) * age_days / HALF_LIFE_DAYS)
    return decayed_s / max(1e-9, decayed_w)


def _parse_hhmm(raw: str, default: str) -> Tuple[int, int]:
    try:
        parts = (raw or default).strip().split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return (h, m)
    except Exception:
        parts = default.split(":")
        return (int(parts[0]), int(parts[1]))


def current_daypart(dt: Optional[datetime] = None) -> str:
    """Returns 'morning', 'afternoon', or 'evening' using configured circadian boundaries."""
    now_t = (dt or datetime.now()).time()
    aft_on = (get_config("ENABLE_PULSE_AFTERNOON", "true") or "true").strip().lower() in ("true", "1", "yes")
    eve_on = (get_config("ENABLE_PULSE_EVENING", "true") or "true").strip().lower() in ("true", "1", "yes")
    phases = [
        ("morning", _parse_hhmm(get_config("DAILY_PULSE_TIME", config.DEFAULT_MORNING_TIME), config.DEFAULT_MORNING_TIME), True),
        ("afternoon", _parse_hhmm(get_config("PULSE_AFTERNOON_TIME", config.DEFAULT_AFTERNOON_TIME), config.DEFAULT_AFTERNOON_TIME), aft_on),
        ("evening", _parse_hhmm(get_config("PULSE_EVENING_TIME", config.DEFAULT_EVENING_TIME), config.DEFAULT_EVENING_TIME), eve_on),
    ]
    active = "morning"
    for name, (h, m), enabled in phases:
        if enabled and now_t >= dtime(h, m):
            active = name
    return active


def get_method_scores(
    method_ids: Sequence[str],
    daypart: Optional[str] = None,
    now: Optional[float] = None,
    outcomes_file: Optional[Path] = None,
) -> Dict[str, float]:
    """Returns decayed learned score per curation method id (daypart-specific when present, else all-daypart average)."""
    now_ts = now or time.time()
    buckets = load_outcomes_buckets(outcomes_file)
    scores: Dict[str, float] = {}
    for m in method_ids:
        if daypart:
            exact = buckets.get(f"method|{m}|{daypart}")
            if exact:
                scores[m] = round(score_bucket(exact, now_ts), 4)
                continue
        matching = [v for k, v in buckets.items() if k.startswith(f"method|{m}|")]
        if not matching:
            scores[m] = 0.0
        else:
            vals = [score_bucket(b, now_ts) for b in matching]
            scores[m] = round(sum(vals) / len(vals), 4)
    return scores


def pick_weighted_method(
    candidates: Sequence[str],
    recent: Sequence[str],
    daypart: Optional[str] = None,
    now: Optional[float] = None,
    outcomes_file: Optional[Path] = None,
) -> Tuple[str, Dict[str, float], str]:
    """Selects next method weighted by learned outcome scores, never repeating back-to-back.
    Exact ties / zero history preserve round-robin order starting right after `recent[-1]`."""
    cands = [c for c in candidates if c]
    if not cands:
        return "", {}, "No eligible methods"
    last = recent[-1] if recent else None
    if last in cands:
        start = (cands.index(last) + 1) % len(cands)
        ordered = [cands[(start + i) % len(cands)] for i in range(len(cands))]
    else:
        ordered = list(cands)
    pool = [m for m in ordered if m != last] if len(ordered) > 1 and last in ordered else ordered
    scores = get_method_scores(pool, daypart=daypart, now=now, outcomes_file=outcomes_file)
    if all(abs(scores.get(m, 0.0)) < 0.01 for m in pool):
        picked = pool[0]
        return picked, scores, f"Smart Rotate -> {picked} (after {last or 'start'})"
    window = list(recent[-3:])
    best_idx = max(range(len(pool)), key=lambda i: (scores[pool[i]] - 0.08 * window.count(pool[i]), -i))
    picked = pool[best_idx]
    return picked, scores, f"Smart Rotate -> {picked} (outcome {scores[picked]:+.2f})"
