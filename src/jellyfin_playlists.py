"""Jellyfin playlist operations (list, tracks, delete, push, staged push, daily prune).

Counterpart of navidrome_playlists.py. Helpers are called as ``jc.<name>`` so patches on
``jellyfin_client.<name>`` keep working in tests.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import config
from config import get_config, reload_config
from core import in_place_push, playlist_classes, playlist_registry
import jellyfin_client as jc

SERVER = "jellyfin"


def _to_epoch(value: Any) -> float:
    """Jellyfin dates are ISO-8601 with 7 fractional digits and a trailing Z."""
    if not value or not isinstance(value, str):
        return 0.0
    try:
        head, _, frac = value.rstrip("Z").partition(".")
        stamp = f"{head}.{frac[:6]}" if frac else head
        return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def get_jellyfin_playlists(user: Optional[str] = None, base_url: Optional[str] = None, api_key: Optional[str] = None) -> Dict[str, Any]:
    user_id, err = jc.resolve_user_id(user, base_url, api_key)
    if not user_id:
        return {"success": False, "error": err, "playlists": []}
    ok, data, err = jc.jellyfin_request(
        "GET", "/Items",
        params={"userId": user_id, "IncludeItemTypes": "Playlist", "Recursive": "true",
                "Fields": "DateCreated,DateLastSaved,ChildCount,Overview"},
        base_url=base_url, api_key=api_key,
    )
    if not ok:
        return {"success": False, "error": err or "Failed to list playlists", "playlists": []}
    return {"success": True, "playlists": (data or {}).get("Items") or []}


def get_jellyfin_playlist_tracks(playlist_id: str, user: Optional[str] = None, base_url: Optional[str] = None, api_key: Optional[str] = None) -> Dict[str, Any]:
    user_id, err = jc.resolve_user_id(user, base_url, api_key)
    if not user_id:
        return {"success": False, "error": err, "tracks": []}
    ok, data, err = jc.jellyfin_request(
        "GET", f"/Playlists/{playlist_id}/Items", params={"userId": user_id, "Fields": "Genres"},
        base_url=base_url, api_key=api_key,
    )
    if not ok:
        return {"success": False, "error": err or "Failed to get playlist", "tracks": []}
    tracks = []
    for item in (data or {}).get("Items") or []:
        row = jc.item_to_track_row(item)
        if row:
            row["jellyfin_id"] = item.get("Id")
            tracks.append(row)
    return {"success": True, "tracks": tracks}


def delete_jellyfin_playlist(playlist_id: str, base_url: Optional[str] = None, api_key: Optional[str] = None) -> Dict[str, Any]:
    ok, _data, err = jc.jellyfin_request("DELETE", f"/Items/{playlist_id}", base_url=base_url, api_key=api_key)
    if ok:
        playlist_registry.forget(SERVER, playlist_id)
    return {"success": ok, "error": err}


def _is_same_slot(wanted: str, existing: str) -> bool:
    """Same exact title, or the same continuous / dated-daily slot under an older name."""
    if existing.lower() == wanted.lower() or playlist_classes.canonical_match_key(existing) == playlist_classes.canonical_match_key(wanted):
        return True
    continuous = ("[Continuum]", "[Continuum] - Flow", "[Cadence]", "[Cadence] - Continuous")
    if wanted in continuous and existing in continuous:
        return True
    daily = ("[Pulse Daily]", "[Cadence] - Daily", "[Continuum] - Daily")
    if wanted.startswith(daily) and existing.startswith(daily):
        parts = wanted.split("•")
        if len(parts) > 1:
            day = parts[-1].strip().lower()
            return existing.lower().endswith(f"• {day}") or existing.lower().endswith(f" {day}")
    return False


def rename_jellyfin_playlist(
    playlist_id: str,
    new_title: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Renames an existing Jellyfin playlist in place and updates playlist_registry."""
    clean_id = str(playlist_id or "").strip()
    clean_title = (new_title or "").strip()
    if not clean_id or not clean_title:
        return {"success": False, "error": "playlist_id and new_title are required"}
    ok, _data, err = jc.jellyfin_request(
        "POST",
        f"/Playlists/{clean_id}",
        body={"Name": clean_title},
        base_url=base_url,
        api_key=api_key,
        timeout=15.0,
    )
    if ok:
        playlist_registry.record(SERVER, clean_id, clean_title)
        return {"success": True, "playlist_id": clean_id, "title": clean_title}
    return {"success": False, "error": err or "Failed to rename Jellyfin playlist"}


def push_playlist_to_jellyfin(
    title: str, tracks: List[Dict[str, Any]], comment: str = "", base_url: Optional[str] = None,
    api_key: Optional[str] = None, user: Optional[str] = None, registry_meta: Optional[Dict[str, Any]] = None,
    archive: bool = True, record_history: bool = True,
) -> Dict[str, Any]:
    """Creates a playlist on Jellyfin, replacing one with the same title or daily/continuous slot."""
    reload_config()
    title = playlist_classes.normalize_title(title)
    b_url = jc._base_url(base_url)
    user_id, err = jc.resolve_user_id(user, b_url, api_key)
    if not user_id:
        return {"success": False, "error": err, "matched_tracks": 0, "total_tracks": len(tracks)}

    item_ids = jc.resolve_tracks_to_jellyfin(tracks, base_url=b_url, api_key=api_key, user=user)
    if not item_ids:
        return {
            "success": False,
            "error": f"None of the {len(tracks)} tracks could be resolved to Jellyfin items. (Library scan may still be in progress).",
            "matched_tracks": 0, "total_tracks": len(tracks),
        }

    existing = get_jellyfin_playlists(user, b_url, api_key)
    same_slot = [
        pl for pl in (existing.get("playlists", []) if existing.get("success") else [])
        if pl.get("Id") and _is_same_slot(title.strip(), (pl.get("Name") or "").strip())
    ]

    pl_id = None
    updated_in_place = False
    if same_slot and in_place_push.is_in_place_eligible(title, registry_meta):
        target_id = str(same_slot[0]["Id"])
        if in_place_push.update_jellyfin_playlist_in_place(
            jc=jc, target_id=target_id, title=title, item_ids=item_ids,
            user_id=user_id, base_url=b_url, api_key=api_key,
        ):
            pl_id = target_id
            updated_in_place = True

    if not pl_id:
        ok, data, err = jc.jellyfin_request(
            "POST", "/Playlists",
            body={"Name": title, "Ids": item_ids, "UserId": user_id, "MediaType": "Audio"},
            base_url=b_url, api_key=api_key, timeout=30.0,
        )
        if not ok:
            return {"success": False, "error": err or "Failed to create Jellyfin playlist",
                    "matched_tracks": len(item_ids), "total_tracks": len(tracks)}
        pl_id = (data or {}).get("Id")

    for pl in same_slot:
        if str(pl["Id"]) != str(pl_id):
            delete_jellyfin_playlist(pl["Id"], b_url, api_key)
    playlist_registry.record(SERVER, pl_id, title, **(registry_meta or {}))
    if pl_id:
        if record_history:
            try:
                from dj.history import record_used_tracks
                if tracks:
                    record_used_tracks(tracks)
            except Exception:
                pass
        if archive:
            try:
                from dj.playlist_archive import archive_pushed_playlist
                archive_pushed_playlist(playlist_id=str(pl_id), title=title, tracks=tracks, summary=comment or "", model="")
            except Exception:
                pass
    return {
        "success": True, "playlist_id": pl_id, "title": title, "matched_tracks": len(item_ids),
        "total_tracks": len(tracks), "web_url": jc.jellyfin_web_url(str(pl_id or ""), b_url),
        "updated_in_place": updated_in_place,
    }


def push_staged_playlist_to_jellyfin(base_url: Optional[str] = None, api_key: Optional[str] = None, user: Optional[str] = None) -> Dict[str, Any]:
    """Reads the pending playlist file and pushes it to Jellyfin."""
    pending = config.PENDING_PLAYLIST_JSON
    if not os.path.exists(pending):
        return {"success": False, "error": f"No staged playlist found in {pending}"}
    try:
        with open(pending, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return push_playlist_to_jellyfin(
            title=data.get("title", "[Pulse AI] - Playlist"), tracks=data.get("tracks", []),
            comment=data.get("rationale", ""), base_url=base_url, api_key=api_key, user=user,
        )
    except (OSError, ValueError) as exc:
        return {"success": False, "error": str(exc)}


def list_jellyfin_pulse_playlists(user: Optional[str] = None, base_url: Optional[str] = None, api_key: Optional[str] = None) -> Dict[str, Any]:
    """Cadence-created playlists in the standard ActiveAIPlaylistItem wire schema."""
    raw = get_jellyfin_playlists(user, base_url, api_key)
    if not raw.get("success"):
        return raw
    out = []
    for pl in raw["playlists"]:
        name = pl.get("Name") or ""
        overview = (pl.get("Overview") or "").lower()
        if not (name.startswith(("[Continuum", "[Cadence", "[Pulse", "[AI]", "[Smart]")) or "[ai]" in name.lower()
                or "pulse" in overview or "cadence" in overview):
            continue
        pl_id = str(pl.get("Id", ""))
        created = _to_epoch(pl.get("DateCreated"))
        out.append({
            "rating_key": pl_id, "title": name, "track_count": int(pl.get("ChildCount") or 0),
            "duration_ms": int((pl.get("RunTimeTicks") or 0) / 10_000), "summary": pl.get("Overview") or "",
            "added_at": created, "updated_at": created,
            "web_url": jc.jellyfin_web_url(pl_id, base_url), "source": SERVER,
        })
    return {"success": True, "playlists": out}


def prune_jellyfin_daily_playlists(keep_count: int = 5, user: Optional[str] = None, base_url: Optional[str] = None, api_key: Optional[str] = None) -> List[str]:
    """Rolling cleanup: keeps the newest ``keep_count`` daily playlists, deletes the rest."""
    deleted: List[str] = []
    res = get_jellyfin_playlists(user, base_url, api_key)
    if not res.get("success"):
        return deleted
    victims = playlist_classes.rotation_victims(
        res["playlists"],
        lambda x: playlist_registry.kind_of(SERVER, x.get("Id"), x.get("Name", "")),
        lambda x: str(x.get("DateCreated") or ""),
        int(keep_count),
        slot_of=lambda x: playlist_registry.continuous_slot_of(SERVER, x.get("Id"), x.get("Name", "")),
    )
    for pl in victims or []:
        if delete_jellyfin_playlist(pl["Id"], base_url, api_key).get("success"):
            deleted.append(pl.get("Name"))
    return deleted
