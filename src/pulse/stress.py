"""Stress-aware Daily Pulse modifier (opt-in via ENABLE_STRESS_AWARE_CURATION).

Yesterday's Oura daily_stress total softens the energy target, but only when sleep was not
already great: good sleep cancels the carry-over. Returns a fixed phrase (privacy rule: the
LLM never sees raw values).
"""
from datetime import date
from typing import Any, Dict, Optional

GOOD_SLEEP_SCORE = 80
GOOD_SLEEP_HOURS = 7.5
STRESS_CLAUSE = " Yesterday was stressful and sleep was not restorative — favor calming, low-abrasion textures."


def _sleep_is_good(bio: Dict[str, Any]) -> Optional[bool]:
    """True/False when sleep quality is known from any provider, None when unknown."""
    if bio.get("low_sleep"):
        return False
    score = bio.get("sleep_score")
    if score is None:
        score = (bio.get("oura") or {}).get("sleep_score")
    if isinstance(score, (int, float)):
        return score >= GOOD_SLEEP_SCORE
    hours = bio.get("sleep_hours")
    if isinstance(hours, (int, float)):
        return hours >= GOOD_SLEEP_HOURS
    return None


def _recent(stress_day: Any, today: date) -> bool:
    try:
        return 0 <= (today - date.fromisoformat(str(stress_day))).days <= 1
    except ValueError:
        return False


def stress_clause(stress: Optional[Dict[str, Any]], bio: Dict[str, Any], readiness_tier: str,
                  today: Optional[date] = None) -> str:
    """Prompt clause ('' when it should not apply)."""
    if not stress or str(stress.get("stress_summary") or "").lower() != "stressful":
        return ""
    if not _recent(stress.get("stress_day"), today or date.today()):
        return ""
    if readiness_tier == "RECOVERY" or _sleep_is_good(bio) is True:
        return ""
    return STRESS_CLAUSE
