"""Jellyfin pieces of the list / delete playlist commands (kept out of cli_playlists.py for size)."""
from typing import Any, Callable, Dict, List

import jellyfin_client
import jellyfin_playlists
import logger

is_jellyfin_id = jellyfin_client.is_jellyfin_id


def fetch_playlists() -> List[Dict[str, Any]]:
    try:
        res = jellyfin_playlists.list_jellyfin_pulse_playlists()
        return res.get("playlists", []) if res.get("success") else []
    except Exception as exc:
        logger.warn(f"Failed to fetch Jellyfin playlists: {exc}")
        return []


def merge_into(unified: Dict[str, Dict[str, Any]], playlists: List[Dict[str, Any]], norm: Callable[[str], str]) -> None:
    """Folds Jellyfin playlists into the title-keyed unified list."""
    for pl in playlists:
        key = norm(pl.get("title", "").strip())
        if not key:
            continue
        entry = unified.get(key)
        if entry is None:
            entry = dict(pl)
            entry["destinations"] = []
            unified[key] = entry
        if "jellyfin" not in entry["destinations"]:
            entry["destinations"].append("jellyfin")
        entry["jellyfin_id"] = pl.get("rating_key")
        entry["jellyfin_web_url"] = pl.get("web_url", "")
        if not entry.get("summary") and pl.get("summary"):
            entry["summary"] = pl["summary"]
        if pl.get("updated_at"):
            entry["updated_at"] = max(entry.get("updated_at", 0) or 0, pl["updated_at"] or 0)


def delete_one(target_id: str, target_title: str, active: List[Dict[str, Any]] = None) -> bool:
    """Deletes by id (when it looks like a Jellyfin id) or by exact title. True when something was deleted."""
    try:
        if is_jellyfin_id(target_id) and jellyfin_playlists.delete_jellyfin_playlist(target_id).get("success"):
            return True
        if target_title:
            pool = active if active is not None else fetch_playlists()
            for pl in pool:
                if pl.get("title", "").strip().lower() == target_title.strip().lower():
                    pid = str(pl.get("rating_key") or "")
                    if pid and jellyfin_playlists.delete_jellyfin_playlist(pid).get("success"):
                        return True
    except Exception as exc:
        logger.warn(f"Jellyfin deletion attempt exception: {exc}")
    return False
