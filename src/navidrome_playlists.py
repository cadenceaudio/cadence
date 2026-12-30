"""Navidrome playlist operations (list, tracks, delete, push, staged push, prune).

Split out of navidrome_client.py; everything is re-exported from navidrome_client (import navidrome_client, not navidrome_playlists, to avoid the cycle).
Helpers are called as `nc.<name>` so patches on `navidrome_client.<name>` keep working.
"""
from __future__ import annotations

from config import get_config, reload_config
from core import in_place_push, playlist_classes, playlist_registry
from datetime import datetime
from typing import Any, Dict, List, Optional
import config
import json
import os
import re

import navidrome_client as nc


def get_navidrome_playlists(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieves all playlists from Navidrome."""
    if base_url is None and username is None and password is None:
        reload_config()
    ok, resp, err = nc._send_subsonic_request(
        "getPlaylists",
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return {"success": False, "error": err or "Failed to list playlists", "playlists": []}

    pl_list = resp.get("playlists", {}).get("playlist", [])
    if isinstance(pl_list, dict):
        pl_list = [pl_list]

    return {"success": True, "playlists": pl_list}


def get_navidrome_playlist_tracks(
    playlist_id: str,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieves all tracks for a specific Navidrome playlist via Subsonic getPlaylist API."""
    ok, resp, err = nc._send_subsonic_request(
        "getPlaylist",
        params={"id": playlist_id},
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return {"success": False, "error": err or "Failed to get playlist", "tracks": []}

    pl_data = resp.get("playlist", {})
    entry = pl_data.get("entry", [])
    if isinstance(entry, dict):
        entry = [entry]

    tracks = []
    for it in entry:
        tracks.append({
            "id": it.get("id"),
            "title": it.get("title", ""),
            "artist": it.get("artist", ""),
            "album": it.get("album", ""),
            "duration_ms": int(it.get("duration", 0)) * 1000,
            "track": it.get("track"),
            "year": it.get("year"),
        })

    return {
        "success": True,
        "name": pl_data.get("name", ""),
        "comment": pl_data.get("comment", ""),
        "tracks": tracks,
    }


def delete_navidrome_playlist(
    playlist_id: str,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Deletes a playlist from Navidrome by ID."""
    if base_url is None and username is None and password is None:
        reload_config()
    ok, resp, err = nc._send_subsonic_request(
        "deletePlaylist",
        params={"id": playlist_id},
        base_url=base_url,
        username=username,
        password=password,
    )
    if ok:
        playlist_registry.forget("navidrome", playlist_id)
        nc.logger.info(f"Deleted Navidrome playlist (id: {playlist_id})")
    else:
        nc.logger.warning(f"Failed to delete Navidrome playlist (id: {playlist_id}): {err}")
    return {"success": ok, "error": err}


def resolve_navidrome_playlist_web_url(playlist_id: Optional[str] = None, base_url: Optional[str] = None) -> str:
    """
    Returns the direct Navidrome SPA web URL to view a playlist's tracks.
    Navidrome's SPA requires the '/show' suffix (e.g., /app/#/playlist/{id}/show)
    to display the playlist tracklist details view rather than the edit metadata form.
    """
    server_url = nc._get_base_url(base_url)
    if not playlist_id:
        return f"{server_url}/app/#/playlists"
    return f"{server_url}/app/#/playlist/{playlist_id}/show"


def _parse_subsonic_iso_timestamp(val: Any) -> float:
    """Parses Subsonic ISO-8601 date string to Unix epoch seconds."""
    if not val or not isinstance(val, str):
        return 0.0
    try:
        clean = val.replace("Z", "+00:00")
        if "." in clean:
            prefix, rest = clean.split(".", 1)
            match = re.search(r"([+-]\d{2}:\d{2})", rest)
            tz_str = match.group(1) if match else "+00:00"
            frac = re.sub(r"[+-]\d{2}:\d{2}", "", rest)[:6]
            clean = f"{prefix}.{frac}{tz_str}"
        return datetime.fromisoformat(clean).timestamp()
    except Exception:
        return 0.0


def list_navidrome_pulse_playlists(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Lists all playlists on Navidrome created by Cadence ([Cadence...], [Pulse...], [AI], or [Smart]).
    Returns in the standard ActiveAIPlaylistItem wire schema.
    """
    raw_res = nc.get_navidrome_playlists(base_url=base_url, username=username, password=password)
    if not raw_res.get("success"):
        return raw_res

    playlists = []
    for pl in raw_res.get("playlists", []):
        name = pl.get("name", "")
        comment = pl.get("comment", "")
        if (
            name.startswith("[Continuum")
            or name.startswith("[Cadence")
            or name.startswith("[Pulse")
            or name.startswith("[AI]")
            or name.startswith("[Smart]")
            or "[ai]" in name.lower()
            or "pulse" in comment.lower()
            or "cadence" in comment.lower()
            or "continuum" in comment.lower()
        ):
            pl_id = str(pl.get("id", ""))
            duration_s = int(pl.get("duration", 0) or 0)
            created_s = nc._parse_subsonic_iso_timestamp(pl.get("created"))
            changed_s = nc._parse_subsonic_iso_timestamp(pl.get("changed")) or created_s
            playlists.append({
                "rating_key": pl_id,
                "title": name,
                "track_count": int(pl.get("songCount", 0) or 0),
                "duration_ms": duration_s * 1000,
                "summary": comment,
                "added_at": created_s,
                "updated_at": changed_s,
                "web_url": nc.resolve_navidrome_playlist_web_url(pl_id, base_url=base_url),
                "source": "navidrome",
            })
    return {"success": True, "playlists": playlists}


def push_playlist_to_navidrome(
    title: str,
    tracks: List[Dict[str, Any]],
    comment: str = "",
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    registry_meta: Optional[Dict[str, Any]] = None,
    archive: bool = True,
) -> Dict[str, Any]:
    """
    Creates or updates a playlist on Navidrome with the given tracks.
    If a playlist with the exact same title already exists, it removes it first to avoid duplicates.
    """
    reload_config()
    title = playlist_classes.normalize_title(title)
    b_url = nc._get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")

    song_ids = nc.resolve_tracks_to_navidrome(
        tracks=tracks,
        base_url=b_url,
        username=user,
        password=pw,
    )

    if not song_ids:
        return {
            "success": False,
            "error": f"None of the {len(tracks)} tracks could be resolved to Navidrome song IDs. (Library scan may still be in progress).",
            "matched_count": 0,
            "total_count": len(tracks),
        }

    # Snapshot existing playlists before creation so old slots are only removed after create/update succeeds.
    prior_playlists = []
    try:
        existing_res = nc.get_navidrome_playlists(base_url=b_url, username=user, password=pw)
        if existing_res.get("success"):
            prior_playlists = existing_res.get("playlists", [])
    except Exception:
        pass

    clean_t = title.strip()
    matching_prior = []
    for pl in prior_playlists:
        cur_n = (pl.get("name") or "").strip()
        is_match = (
            cur_n.lower() == clean_t.lower()
            or playlist_classes.canonical_match_key(cur_n) == playlist_classes.canonical_match_key(clean_t)
        )
        if not is_match:
            if playlist_classes.is_continuous(clean_t) and playlist_classes.is_continuous(cur_n):
                is_match = True
            elif (clean_t.startswith("[Pulse Daily]") or clean_t.startswith("[Cadence] - Daily") or clean_t.startswith("[Continuum] - Daily")) and (
                cur_n.startswith("[Pulse Daily]") or cur_n.startswith("[Cadence] - Daily") or cur_n.startswith("[Continuum] - Daily")
            ):
                parts = clean_t.split("•")
                if len(parts) > 1:
                    day_part = parts[-1].strip().lower()
                    if cur_n.lower().endswith(f"• {day_part}") or cur_n.lower().endswith(f" {day_part}"):
                        is_match = True
        if is_match and pl.get("id"):
            matching_prior.append(pl)

    clean_comment = (comment or "").strip()
    updated_in_place = False
    pl_id = None
    ok = False
    err = None

    if matching_prior and in_place_push.is_in_place_eligible(title, registry_meta):
        target_id = str(matching_prior[0]["id"])
        in_place_res = in_place_push.update_navidrome_playlist_in_place(
            nc=nc,
            target_id=target_id,
            clean_title=clean_t,
            song_ids=song_ids,
            comment=clean_comment,
            base_url=b_url,
            username=user,
            password=pw,
        )
        if in_place_res:
            pl_id = target_id
            ok = True
            updated_in_place = True

    if not ok:
        # Create playlist via /rest/createPlaylist (Navidrome ignores `comment` on createPlaylist,
        # so apply the full description immediately afterward via /rest/updatePlaylist).
        params: Dict[str, Any] = {"name": title, "songId": song_ids}
        ok, resp, err = nc._send_subsonic_request(
            "createPlaylist",
            params=params,
            base_url=b_url,
            username=user,
            password=pw,
        )
        if ok:
            pl_meta = resp.get("playlist", {})
            pl_id = pl_meta.get("id")
            if clean_comment and pl_id:
                upd_ok, _upd_resp, upd_err = nc._send_subsonic_request(
                    "updatePlaylist",
                    params={"playlistId": str(pl_id), "comment": clean_comment},
                    base_url=b_url,
                    username=user,
                    password=pw,
                    method="POST",
                )
                if not upd_ok and "HTTP 405" in str(upd_err or "") and len(clean_comment) <= 1800:
                    upd_ok, _upd_resp, upd_err = nc._send_subsonic_request(
                        "updatePlaylist",
                        params={"playlistId": str(pl_id), "comment": clean_comment},
                        base_url=b_url,
                        username=user,
                        password=pw,
                    )
                if not upd_ok:
                    nc.logger.warning(f"Navidrome playlist '{title}' created (id: {pl_id}) but description update failed: {upd_err}")

    if ok:
        for pl in matching_prior:
            old_id = pl.get("id")
            if old_id and str(old_id) != str(pl_id):
                try:
                    nc.delete_navidrome_playlist(old_id, base_url=b_url, username=user, password=pw)
                except Exception:
                    pass
        nc.logger.info(f"Navidrome playlist '{title}' created with {len(song_ids)} tracks (id: {pl_id})")
        playlist_registry.record("navidrome", pl_id, title, **(registry_meta or {}))
        if pl_id and archive:
            try:
                from dj.playlist_archive import archive_pushed_playlist
                archive_pushed_playlist(
                    playlist_id=str(pl_id),
                    title=title,
                    tracks=tracks,
                    summary=comment or "",
                    model="",
                )
            except Exception:
                pass
        return {
            "success": True,
            "playlist_id": pl_id,
            "title": title,
            "matched_tracks": len(song_ids),
            "total_tracks": len(tracks),
            "web_url": nc.resolve_navidrome_playlist_web_url(str(pl_id or ""), base_url=b_url),
            "updated_in_place": updated_in_place,
        }
    else:
        return {
            "success": False,
            "error": err or "Failed to create Navidrome playlist",
            "matched_tracks": len(song_ids),
            "total_tracks": len(tracks),
        }


def push_staged_playlist_to_navidrome(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Reads data/pending_playlist.json and pushes it to Navidrome."""
    pending_path = config.PENDING_PLAYLIST_JSON
    if not os.path.exists(pending_path):
        return {"success": False, "error": f"No staged playlist found in {pending_path}"}

    try:
        with open(pending_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        title = data.get("title", "[Pulse AI] - Playlist")
        tracks = data.get("tracks", [])
        comment = data.get("rationale", "")
        curation_prov = data.get("curation_provenance")
        model_name = data.get("model", "")
        res = nc.push_playlist_to_navidrome(
            title=title,
            tracks=tracks,
            comment=comment,
            base_url=base_url,
            username=username,
            password=password,
            archive=False,
        )
        if res.get("success") and res.get("playlist_id"):
            try:
                from dj.history import record_used_tracks
                if tracks:
                    record_used_tracks(tracks)
            except Exception:
                pass
            try:
                from dj.playlist_archive import archive_pushed_playlist
                archive_pushed_playlist(
                    playlist_id=str(res["playlist_id"]),
                    title=title,
                    tracks=tracks,
                    summary=comment or "",
                    model=model_name,
                    curation_provenance=curation_prov,
                )
            except Exception:
                pass
            try:
                from pulse.retention import prune_non_daily_ai_playlists
                prune_non_daily_ai_playlists()
            except Exception:
                pass
        return res
    except Exception as e:
        return {"success": False, "error": str(e)}


def prune_navidrome_daily_playlists(
    keep_count: int = 5,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[str]:
    """
    Enforces rolling daily pulse cleanup for older [Pulse Daily] playlists in Navidrome.
    Keeps the newest `keep_count` daily playlists and deletes the rest.
    """
    deleted_titles: List[str] = []
    try:
        res = nc.get_navidrome_playlists(base_url=base_url, username=username, password=password)
        if not res.get("success"):
            return deleted_titles

        window = int(keep_count)
        to_remove = playlist_classes.rotation_victims(
            res.get("playlists", []),
            lambda x: playlist_registry.kind_of("navidrome", x.get("id"), x.get("name", "")),
            lambda x: str(x.get("created") or x.get("changed") or ""),
            window,
            slot_of=lambda x: playlist_registry.continuous_slot_of("navidrome", x.get("id"), x.get("name", "")),
        )
        if to_remove:
            for pl in to_remove:
                pl_id = pl.get("id")
                pl_name = pl.get("name")
                del_res = nc.delete_navidrome_playlist(pl_id, base_url=base_url, username=username, password=password)
                if del_res.get("success"):
                    deleted_titles.append(pl_name)
    except Exception as e:
        nc.logger.debug(f"Navidrome daily prune notice: {e}")

    return deleted_titles


def rename_navidrome_playlist(
    playlist_id: str,
    new_name: str,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Renames an existing Navidrome playlist in place and updates playlist_registry."""
    clean_id = str(playlist_id or "").strip()
    clean_name = (new_name or "").strip()
    if not clean_id or not clean_name:
        return {"success": False, "error": "playlist_id and new_name are required"}
    b_url = nc._get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")
    ok, _resp, err = nc._send_subsonic_request(
        "updatePlaylist",
        params={"playlistId": clean_id, "name": clean_name},
        base_url=b_url,
        username=user,
        password=pw,
        method="POST",
    )
    if not ok and "HTTP 405" in str(err or ""):
        ok, _resp, err = nc._send_subsonic_request(
            "updatePlaylist",
            params={"playlistId": clean_id, "name": clean_name},
            base_url=b_url,
            username=user,
            password=pw,
        )
    if ok:
        playlist_registry.record("navidrome", clean_id, clean_name)
        return {"success": True, "playlist_id": clean_id, "title": clean_name}
    return {"success": False, "error": err or "Failed to rename Navidrome playlist"}
