"""In-place playlist title migration for Navibeat-safe 2-level folder formatting."""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, List, Optional

import hevy_bridge
import jellyfin_playlists
import navidrome_client
import plex_client
from core import playlist_classes, servers


def _fetch_server_playlists(server: str) -> Dict[str, Any]:
    if server == "plex":
        return plex_client.list_ai_playlists()
    if server == "navidrome":
        return navidrome_client.list_navidrome_pulse_playlists()
    if server == "jellyfin":
        return jellyfin_playlists.list_jellyfin_pulse_playlists()
    return {"success": False, "error": f"Unknown server: {server}", "playlists": []}


def _rename_on_server(server: str, playlist_id: str, new_title: str) -> Dict[str, Any]:
    if server == "plex":
        return plex_client.rename_plex_playlist(playlist_id, new_title)
    if server == "navidrome":
        return navidrome_client.rename_navidrome_playlist(playlist_id, new_title)
    if server == "jellyfin":
        return jellyfin_playlists.rename_jellyfin_playlist(playlist_id, new_title)
    return {"success": False, "error": f"Unknown server: {server}"}


def _update_hevy_snapshots(renamed_map: Dict[str, str], snapshot_path: Optional[str] = None) -> int:
    """Update cached `playlist_title` values in hevy_routine_snapshots.json atomically."""
    if not renamed_map:
        return 0
    target_path = snapshot_path or hevy_bridge.HEVY_SNAPSHOTS_FILE
    snapshots = hevy_bridge.load_routine_snapshots(target_path)
    if not snapshots:
        return 0
    updated = 0
    for snap in snapshots.values():
        if not isinstance(snap, dict):
            continue
        cur = (snap.get("playlist_title") or "").strip()
        if cur and cur.lower() in renamed_map:
            new_t = renamed_map[cur.lower()]
            if new_t != cur:
                snap["playlist_title"] = new_t
                updated += 1
    if not updated:
        return 0
    d = os.path.dirname(os.path.abspath(target_path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".snap_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(snapshots, f, indent=2, ensure_ascii=False)
        os.replace(tmp, target_path)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return updated


def normalize_server_playlists(
    dry_run: bool = False,
    servers_filter: Optional[List[str]] = None,
    snapshot_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Rename existing Cadence playlists on enabled servers to Navibeat-safe titles.

    Skips collisions (when the target title already exists on the same server), leaves non-Cadence
    playlists untouched, and updates matching Hevy snapshot titles when `dry_run` is False.
    """
    target_servers = list(servers_filter) if servers_filter is not None else list(servers.enabled_servers())
    changes: List[Dict[str, str]] = []
    skipped_collisions: List[Dict[str, str]] = []
    errors: List[Dict[str, str]] = []
    renamed_map: Dict[str, str] = {}

    for sv in target_servers:
        res = _fetch_server_playlists(sv)
        if not res.get("success"):
            errors.append({"server": sv, "error": str(res.get("error") or "Failed to list playlists")})
            continue
        pls = res.get("playlists") or []
        existing_lower = {(pl.get("title") or "").strip().lower() for pl in pls if (pl.get("title") or "").strip()}

        for pl in pls:
            pid = str(pl.get("rating_key") or pl.get("id") or "").strip()
            old_title = (pl.get("title") or "").strip()
            if not pid or not old_title.startswith("["):
                continue
            new_title = playlist_classes.normalize_title(old_title)
            if new_title == old_title:
                continue
            if new_title.lower() != old_title.lower() and new_title.lower() in existing_lower:
                skipped_collisions.append({"server": sv, "id": pid, "old_title": old_title, "new_title": new_title})
                continue

            if dry_run:
                changes.append({"server": sv, "id": pid, "old_title": old_title, "new_title": new_title, "status": "planned"})
                existing_lower.add(new_title.lower())
                continue

            rn = _rename_on_server(sv, pid, new_title)
            if rn.get("success"):
                changes.append({"server": sv, "id": pid, "old_title": old_title, "new_title": new_title, "status": "renamed"})
                existing_lower.discard(old_title.lower())
                existing_lower.add(new_title.lower())
                renamed_map[old_title.lower()] = new_title
            else:
                errors.append({"server": sv, "id": pid, "old_title": old_title, "error": str(rn.get("error") or "Rename failed")})

    snapshots_updated = 0 if dry_run else _update_hevy_snapshots(renamed_map, snapshot_path=snapshot_path)
    return {
        "success": len(errors) == 0,
        "dry_run": bool(dry_run),
        "servers": target_servers,
        "planned_count": len(changes) if dry_run else 0,
        "renamed_count": 0 if dry_run else len(changes),
        "snapshots_updated": snapshots_updated,
        "changes": changes,
        "skipped_collisions": skipped_collisions,
        "errors": errors,
    }
