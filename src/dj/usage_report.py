"""
src/dj/usage_report.py
AI usage payload for the Mac app: the ledger summary plus the measured provider scorecard.
"""
from __future__ import annotations

from typing import Any, Dict

from config import AI_MODEL, ANTHROPIC_MODEL, OPENAI_MODEL, get_config
from dj.ledger import get_ai_usage_summary
from dj.providers import provider_scorecard
from dj.shootout_history import get_shootout_telemetry


def ai_usage_payload() -> Dict[str, Any]:
    """Ledger summary with `provider_scorecard` (cost, speed, shootout wins per provider)."""
    summary = get_ai_usage_summary()
    try:
        telemetry = get_shootout_telemetry(limit=0)
    except Exception:
        telemetry = {}
    selected = {
        "gemini": get_config("AI_MODEL", AI_MODEL),
        "openai": get_config("OPENAI_MODEL", OPENAI_MODEL),
        "anthropic": get_config("ANTHROPIC_MODEL", ANTHROPIC_MODEL),
        "local": get_config("LOCAL_LLM_MODEL", ""),
    }
    summary["provider_scorecard"] = provider_scorecard(summary, telemetry, selected)
    return summary
