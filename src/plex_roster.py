"""src/plex_roster.py — which managed Plex playlists to recycle when the roster cap is hit."""
from __future__ import annotations

from typing import Any, Dict, List

from core import playlist_classes


def is_daily_title(title: str) -> bool:
    return playlist_classes.is_daily_pulse(title)


def roster_victims(playlists: List[Dict[str, Any]], limit: int) -> List[Dict[str, Any]]:
    """Oldest non-daily playlists to delete so one more can be created within `limit`.

    The daily Continuous/rolling mix is never counted or recycled by the cap.
    """
    managed = [p for p in playlists if not is_daily_title(p.get("title", ""))]
    if len(managed) < limit:
        return []
    managed.sort(key=lambda p: p.get("updated_at", 0))
    return managed[: len(managed) - limit + 1]
