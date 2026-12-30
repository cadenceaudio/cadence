"""
src/dj/archive_labels.py
Display-only labels for Generation Archive entries.

Continuous mixes keep one literal server title ("[Cadence] - Continuous") that every
Morning/Afternoon/Evening shift updates in place. The archive stores the literal title
(it is the `_title_<slug>.json` lookup key) and derives a stage suffix for display.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from core import playlist_classes
from pulse import living

CONTINUOUS_TITLE = "[Continuum] - Flow"
_LEGACY_CONTINUOUS_TITLES = ("[Cadence] - Continuous", "[Continuum] - Flow")
_STAGES = ("morning", "afternoon", "evening")


def cycle_stage_for(title: str, pushed_at_iso: str = "", explicit: Optional[str] = None) -> Optional[str]:
    """Returns 'morning'|'afternoon'|'evening' for Flow/Continuous mixes, else None."""
    clean = (title or "").strip()
    shift_stage = playlist_classes.continuous_slot(clean)
    if shift_stage in _STAGES:
        return shift_stage
    if clean not in _LEGACY_CONTINUOUS_TITLES:
        return None
    if explicit in _STAGES:
        return explicit
    try:
        dt = datetime.fromisoformat((pushed_at_iso or "").replace("Z", "+00:00"))
        local = dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt
    except (ValueError, TypeError):
        return None
    phase = living.get_active_circadian_phase(local)
    return phase if phase in _STAGES else "morning"


def display_title(title: str, stage: Optional[str]) -> str:
    """'[Cadence] - Continuous · Afternoon' for staged Continuous mixes; otherwise unchanged."""
    if not stage:
        return title
    if playlist_classes.continuous_slot(title) in _STAGES:
        return title
    return f"{title} · {stage.capitalize()}"
