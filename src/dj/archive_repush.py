"""Re-push an archived playlist to every enabled music server (split out of playlist_archive.py)."""
from typing import Any, Dict, List, Optional

from core import servers
from dj.playlist_archive import archive_pushed_playlist, get_archived_playlist
import logger
import push_dispatch


def repush_archived_playlist(
    archive_id: str,
    title_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Re-pushes an archived playlist back to the enabled music servers (main first)."""
    archive = get_archived_playlist(archive_id)
    if not archive or not archive.get("tracks"):
        return {"success": False, "error": f"Archive '{archive_id}' not found or has no tracks."}

    tracks = archive.get("tracks", [])
    title = title_override or archive.get("title", "[AI] Playlist")
    summary = archive.get("summary", "")
    payload = {"title": title, "tracks": tracks, "rationale": summary}

    successful_destinations: List[str] = []
    primary_id = ""
    for server in servers.enabled_servers():
        res = push_dispatch.push_to_server(server, payload, source="archive_repush")
        if res.get("success"):
            successful_destinations.append(servers.DISPLAY_NAMES[server])
            if not primary_id:
                primary_id = str(res.get("rating_key") or res.get("playlist_id") or res.get("id") or "")
        else:
            logger.warn(f"Re-push to {servers.DISPLAY_NAMES[server]} failed: {res.get('error')}")

    if not successful_destinations:
        return {"success": False, "error": "Failed to re-push playlist to any enabled server."}

    # Update archive entry with new ID / timestamp
    archive_pushed_playlist(
        playlist_id=primary_id or archive_id,
        title=title,
        tracks=tracks,
        summary=summary,
        model=archive.get("model", ""),
        curation_provenance=archive.get("curation_provenance"),
    )

    return {
        "success": True,
        "playlist_id": primary_id,
        "title": title,
        "destinations": successful_destinations,
        "message": f"Successfully re-pushed playlist to {', '.join(successful_destinations)}.",
    }
