"""Jellyfin side of Hevy routine playlists: listing/merge, upsert and delete (split out of hevy_playlists/hevy_bridge)."""
import re
from typing import Any, Dict, List, Optional

import jellyfin_playlists as jp


def _norm(title: str) -> str:
    return re.sub(r"[^\w]", "", (title or "").lower())


def merge_playlists(ai_pls: List[Dict[str, Any]]) -> None:
    """Folds the user's Jellyfin Cadence playlists into ``ai_pls`` (title-matched), in place."""
    try:
        res = jp.list_jellyfin_pulse_playlists()
    except Exception:
        return
    if not res.get("success"):
        return
    for pl in res.get("playlists", []):
        match = next((e for e in ai_pls if _norm(e.get("title")) == _norm(pl.get("title"))), None)
        if match is None:
            match = dict(pl)
            match["destinations"] = []
            ai_pls.append(match)
        if "jellyfin" not in match["destinations"]:
            match["destinations"].append("jellyfin")
        match["jellyfin_id"] = pl.get("rating_key")
        match["jellyfin_web_url"] = pl.get("web_url", "")
        if not match.get("web_url"):
            match["web_url"] = pl.get("web_url", "")


def upsert(title: str, tracks: List[Dict[str, Any]], comment: str, routine_id: str) -> Dict[str, Any]:
    return jp.push_playlist_to_jellyfin(
        registry_meta={"source": "hevy", "routine_id": routine_id}, title=title, tracks=tracks, comment=comment,
    )


def delete_matching(target_title: str, routine_title: Optional[str]) -> bool:
    """Deletes the first Jellyfin playlist matching the routine's playlist title. True when one was deleted."""
    res = jp.list_jellyfin_pulse_playlists()
    if not res.get("success"):
        return False
    import re
    norm_rt = re.sub(r"[^\w]", "", (routine_title or "").lower())
    for pl in res.get("playlists", []):
        curr = (pl.get("title") or "").strip()
        pl_norm = re.sub(r"[^\w]", "", (curr.split(" - ", 1)[-1] if " - " in curr else curr).lower())
        if (target_title and curr.lower() == target_title.lower()) or (norm_rt and pl_norm == norm_rt):
            pid = str(pl.get("rating_key") or "")
            if pid and jp.delete_jellyfin_playlist(pid).get("success"):
                return True
    return False
