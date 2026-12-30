"""In-place playlist update helpers for Plex, Navidrome, and Jellyfin with safe fallback."""
from typing import Any, Callable, Dict, List, Optional
import json
import urllib.parse

from config import get_config
from core import playlist_classes


def in_place_updates_enabled() -> bool:
    """True unless IN_PLACE_PLAYLIST_UPDATES is explicitly disabled."""
    raw = str(get_config("IN_PLACE_PLAYLIST_UPDATES", "true") or "true").strip().lower()
    return raw not in ("false", "0", "no", "off")


def is_in_place_eligible(title: str, registry_meta: Optional[Dict[str, Any]] = None) -> bool:
    """True for recurring/continuous slots where preserving server playlist IDs is desirable."""
    if not in_place_updates_enabled():
        return False
    meta_kind = str((registry_meta or {}).get("kind") or "").strip().lower()
    if meta_kind in ("continuous", "daily", "picks", "mix", "mixes", "fit"):
        return True
    clean = playlist_classes.normalize_title(title or "")
    return (
        playlist_classes.is_daily_pulse(clean)
        or playlist_classes.is_cadence_pick(clean)
        or playlist_classes.is_personal_mix(clean)
        or clean.startswith(("[Continuum Fit]", "[Cadence Fit]"))
    )


def update_plex_playlist_in_place(
    *,
    base_url: str,
    token: str,
    target_rk: str,
    clean_title: str,
    item_uri: str,
    summary: str = "",
    headers: Optional[Dict[str, str]] = None,
    send_fn: Optional[Callable[..., Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Clears and repopulates a Plex playlist in place; returns metadata dict or None on failure."""
    if not target_rk or not send_fn:
        return None
    b_url = base_url.rstrip("/")
    hdrs = headers or {}
    try:
        # 1. Clear existing items
        send_fn(
            f"{b_url}/playlists/{target_rk}/items",
            headers=hdrs,
            method="DELETE",
            data=b"",
            timeout=15,
            max_retries=1,
            base_url=b_url,
        )
        # 2. Add new items in order
        add_query = urllib.parse.urlencode({"uri": item_uri})
        resp_bytes, effective_b_url = send_fn(
            f"{b_url}/playlists/{target_rk}/items?{add_query}",
            headers=hdrs,
            method="PUT",
            data=b"",
            timeout=15,
            max_retries=1,
            base_url=b_url,
        )
        data = json.loads(resp_bytes.decode("utf-8"))
        meta = data.get("MediaContainer", {}).get("Metadata", [])
        if not meta or str(meta[0].get("leafCount", "0")) == "0":
            return None

        # 3. Update title and summary
        meta_params: Dict[str, str] = {"title": clean_title}
        if summary and summary.strip():
            meta_params["summary"] = summary.strip()
        put_query = urllib.parse.urlencode(meta_params)
        send_fn(
            f"{effective_b_url}/playlists/{target_rk}?{put_query}",
            headers=hdrs,
            method="PUT",
            data=b"",
            timeout=10,
            max_retries=1,
            base_url=effective_b_url,
        )
        return {"rating_key": str(target_rk), "effective_base_url": effective_b_url}
    except Exception:
        return None


def update_navidrome_playlist_in_place(
    *,
    nc: Any,
    target_id: str,
    clean_title: str,
    song_ids: List[str],
    comment: str = "",
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Replaces tracks on an existing Navidrome playlist via Subsonic createPlaylist(playlistId=...)."""
    if not target_id or not song_ids:
        return None
    ok, _resp, _err = nc._send_subsonic_request(
        "createPlaylist",
        params={"playlistId": str(target_id), "songId": song_ids},
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return None

    upd_params: Dict[str, Any] = {"playlistId": str(target_id), "name": clean_title}
    clean_comment = (comment or "").strip()
    if clean_comment:
        upd_params["comment"] = clean_comment
    upd_ok, _upd_resp, upd_err = nc._send_subsonic_request(
        "updatePlaylist",
        params=upd_params,
        base_url=base_url,
        username=username,
        password=password,
        method="POST",
    )
    if not upd_ok and "HTTP 405" in str(upd_err or "") and len(clean_comment) <= 1800:
        upd_ok, _upd_resp, upd_err = nc._send_subsonic_request(
            "updatePlaylist",
            params=upd_params,
            base_url=base_url,
            username=username,
            password=password,
        )
    if not upd_ok:
        nc.logger.warning(f"Navidrome playlist '{clean_title}' updated in place (id: {target_id}) but metadata update failed: {upd_err}")
    return {"playlist_id": str(target_id), "updated_in_place": True}


def update_jellyfin_playlist_in_place(
    *,
    jc: Any,
    target_id: str,
    title: str,
    item_ids: List[str],
    user_id: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Replaces tracks and title on an existing Jellyfin playlist; returns dict or None on failure."""
    if not target_id or not item_ids or not user_id:
        return None
    ok_get, cur_data, _err = jc.jellyfin_request(
        "GET",
        f"/Playlists/{target_id}/Items",
        params={"UserId": user_id},
        base_url=base_url,
        api_key=api_key,
        timeout=20.0,
    )
    if not ok_get:
        return None
    existing_entries = [
        str(it.get("PlaylistItemId") or it.get("Id") or "")
        for it in (cur_data or {}).get("Items", [])
        if it.get("PlaylistItemId") or it.get("Id")
    ]
    if existing_entries:
        ok_del, _, _ = jc.jellyfin_request(
            "DELETE",
            f"/Playlists/{target_id}/Items",
            params={"EntryIds": ",".join(existing_entries)},
            base_url=base_url,
            api_key=api_key,
            timeout=20.0,
        )
        if not ok_del:
            return None
    ok_add, _, _ = jc.jellyfin_request(
        "POST",
        f"/Playlists/{target_id}/Items",
        params={"Ids": ",".join(item_ids), "UserId": user_id},
        base_url=base_url,
        api_key=api_key,
        timeout=30.0,
    )
    if not ok_add:
        return None
    jc.jellyfin_request(
        "POST",
        f"/Playlists/{target_id}",
        body={"Name": title, "Ids": item_ids, "UserId": user_id},
        base_url=base_url,
        api_key=api_key,
        timeout=20.0,
    )
    return {"playlist_id": str(target_id), "updated_in_place": True}
