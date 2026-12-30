"""Familiar-vs-new balance for the Daily Pulse candidate pool.

Shifts the base tier weights (Favorites, Mid-catalog, Forgotten gems, Unplayed) by context:
low readiness -> more favorites, high readiness -> more unplayed, late night -> familiar.
Learned feedback (pulse/outcomes.py) nudges the unplayed share by at most +/-10 points.
Every shift carries a plain-English reason.
"""
from typing import Any, Dict, List, Optional, Tuple

import library_db  # import library_db first (library_taxonomy has a cycle with it)

CURATION_TIER_WEIGHTS = library_db.CURATION_TIER_WEIGHTS

MAX_FEEDBACK_SHIFT = 0.10


def _shift(w: List[float], src: int, dst: int, amount: float) -> float:
    moved = min(amount, w[src])
    w[src] -= moved
    w[dst] += moved
    return moved


def resolve_tier_weights(
    base_mode: str,
    readiness: Optional[str],
    daypart: Optional[str],
    feedback: Optional[Dict[str, Any]] = None,
) -> Tuple[Tuple[float, float, float, float], List[str]]:
    """Returns ((fav, mid, gems, unplayed) summing to 1.0, reasons)."""
    base = CURATION_TIER_WEIGHTS.get((base_mode or "balanced").lower(), CURATION_TIER_WEIGHTS["balanced"])
    w = [float(x) for x in base]
    reasons: List[str] = []
    tier = (readiness or "normal").strip().lower()
    part = (daypart or "").strip().lower()

    if tier in ("recovery", "low"):
        moved = _shift(w, 3, 0, 0.10) + _shift(w, 2, 0, 0.05)
        if moved:
            reasons.append(f"Low readiness: +{round(moved * 100)} pts familiar favorites for an easy listen")
    elif tier == "high":
        moved = _shift(w, 0, 3, 0.08)
        if moved:
            reasons.append(f"High readiness: +{round(moved * 100)} pts unplayed music, you have energy for new things")
    if part in ("night", "late_night", "latenight"):
        moved = _shift(w, 3, 0, 0.08)
        if moved:
            reasons.append(f"Late night: +{round(moved * 100)} pts familiar tracks")

    if feedback:
        bias = max(-MAX_FEEDBACK_SHIFT, min(MAX_FEEDBACK_SHIFT, float(feedback.get("unplayed_bias", 0.0) or 0.0)))
        if bias > 0:
            moved = _shift(w, 0, 3, bias)
        elif bias < 0:
            moved = -_shift(w, 3, 0, -bias)
        else:
            moved = 0.0
        if moved:
            kind = "more new music" if moved > 0 else "more familiar music"
            reasons.append(f"Learned from past mixes: {kind} ({round(moved * 100):+d} pts)")

    total = sum(w) or 1.0
    return tuple(round(x / total, 4) for x in w), reasons  # type: ignore[return-value]
