"""
src/jellyfin_client.py
Client for Jellyfin media servers (stdlib only, via core.http_compat).

Auth is an API key (Dashboard > API Keys) plus the name of the Jellyfin user Cadence
acts as; the user id is resolved through GET /Users and cached for the process.
Mirrors navidrome_client: its own SQLite catalog (JELLYFIN_DB_PATH), its own
artist/title -> item id cache, and result dicts shaped {"success": bool, ...}.
Playlist operations live in jellyfin_playlists.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

import config
from config import get_config
from core import http_compat as requests
import library_server_ids
import logger as central_logger

logger = central_logger.get_logger("jellyfin_client", category="JELLYFIN")

JELLYFIN_RATING_KEY_OFFSET = 10_000_000_000_000
SYNC_SECTION_ID = "jellyfin_library"
_AUDIO_FIELDS = "Genres,DateCreated"
_USER_ID_CACHE: Dict[Tuple[str, str], str] = {}


def _base_url(base_url: Optional[str] = None) -> str:
    return (base_url if base_url is not None else get_config("JELLYFIN_URL", "")).strip().rstrip("/")


def _api_key(api_key: Optional[str] = None) -> str:
    return (api_key if api_key is not None else get_config("JELLYFIN_API_KEY", "")).strip()


def _headers(api_key: str) -> Dict[str, str]:
    auth = f'MediaBrowser Client="Cadence", Device="Mac", DeviceId="cadence", Version="1.0", Token="{api_key}"'
    return {"Accept": "application/json", "X-Emby-Token": api_key, "Authorization": auth, "User-Agent": "Cadence/1.0"}


def jellyfin_request(
    method: str,
    path: str,
    params: Optional[Dict[str, Any]] = None,
    body: Optional[Any] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: float = 15.0,
) -> Tuple[bool, Any, str]:
    """Returns (ok, parsed_json_or_None, error). Network failures are reported, not raised."""
    url_base = _base_url(base_url)
    if not url_base:
        return False, None, "Jellyfin URL is not configured"
    try:
        resp = requests.request(
            method, f"{url_base}{path}", headers=_headers(_api_key(api_key)),
            params=params, json=body, timeout=timeout,
        )
    except OSError as exc:
        return False, None, f"Cannot reach Jellyfin at {url_base}: {exc}"
    if resp.status_code in (401, 403):
        return False, None, "Jellyfin rejected the API key (HTTP %d)" % resp.status_code
    if resp.status_code >= 400:
        return False, None, f"Jellyfin returned HTTP {resp.status_code}: {resp.text[:200]}"
    if not resp.content:
        return True, {}, ""
    try:
        return True, resp.json(), ""
    except ValueError:
        return True, {}, ""


def resolve_user_id(
    user: Optional[str] = None, base_url: Optional[str] = None, api_key: Optional[str] = None,
) -> Tuple[str, str]:
    """Returns (user_id, error). Picks the named user, or the only/first user if no name is set."""
    name = (user if user is not None else get_config("JELLYFIN_USER", "")).strip()
    cache_key = (_base_url(base_url), name.lower())
    if cache_key in _USER_ID_CACHE:
        return _USER_ID_CACHE[cache_key], ""
    ok, users, err = jellyfin_request("GET", "/Users", base_url=base_url, api_key=api_key)
    if not ok:
        return "", err
    users = users if isinstance(users, list) else []
    match = next((u for u in users if name and (u.get("Name") or "").lower() == name.lower()), None)
    if match is None and not name and users:
        match = users[0]
    if match is None:
        return "", f"Jellyfin user '{name}' not found" if name else "Jellyfin has no users"
    _USER_ID_CACHE[cache_key] = match["Id"]
    return match["Id"], ""


def test_connection(
    base_url: Optional[str] = None, api_key: Optional[str] = None, user: Optional[str] = None,
) -> Dict[str, Any]:
    """Public reachability check, then an authenticated user + library check."""
    ok, info, err = jellyfin_request("GET", "/System/Info/Public", base_url=base_url, api_key=api_key, timeout=6.0)
    if not ok:
        return {"success": False, "error": err}
    if not _api_key(api_key):
        return {"success": False, "error": "Jellyfin API key is not set",
                "server_name": info.get("ServerName", ""), "version": info.get("Version", "")}
    user_id, err = resolve_user_id(user, base_url, api_key)
    if not user_id:
        return {"success": False, "error": err, "server_name": info.get("ServerName", "")}
    ok, items, err = jellyfin_request(
        "GET", "/Items",
        params={"userId": user_id, "IncludeItemTypes": "Audio", "Recursive": "true", "Limit": 0},
        base_url=base_url, api_key=api_key,
    )
    if not ok:
        return {"success": False, "error": err}
    return {
        "success": True,
        "server_name": info.get("ServerName", ""),
        "version": info.get("Version", ""),
        "user_id": user_id,
        "track_count": int((items or {}).get("TotalRecordCount") or 0),
    }


def check_jellyfin_health(base_url: Optional[str] = None, api_key: Optional[str] = None, user: Optional[str] = None) -> Dict[str, Any]:
    """Diagnostics probe: reachability + latency, then API key and user. Never raises."""
    if not (_base_url(base_url) and _api_key(api_key)):
        return {"success": False, "configured": False, "message": "Jellyfin URL or API key not configured."}
    start = time.monotonic()
    ok, info, err = jellyfin_request("GET", "/System/Info/Public", base_url=base_url, api_key=api_key, timeout=5.0)
    latency = round((time.monotonic() - start) * 1000)
    if not ok:
        return {"success": False, "configured": True, "message": err}
    user_id, err = resolve_user_id(user, base_url, api_key)
    if not user_id:
        return {"success": False, "configured": True, "message": err, "version": info.get("Version", "")}
    return {"success": True, "configured": True, "latency_ms": latency, "version": info.get("Version", ""),
            "server_name": info.get("ServerName", "")}


def jellyfin_id_to_rating_key(item_id: str) -> int:
    """Deterministic integer key for a Jellyfin GUID, in a range disjoint from Plex and Navidrome keys."""
    digest = hashlib.blake2b(str(item_id).lower().replace("-", "").encode("utf-8"), digest_size=6).digest()
    return JELLYFIN_RATING_KEY_OFFSET + int.from_bytes(digest, "big")


def is_jellyfin_id(value: str) -> bool:
    """Jellyfin item ids are 32 hex chars; Plex ids are digits and Navidrome ids are 22-char strings."""
    return bool(re.fullmatch(r"[0-9a-f]{32}", (value or "").replace("-", ""), re.IGNORECASE))


def jellyfin_web_url(item_id: str, base_url: Optional[str] = None) -> str:
    base = _base_url(base_url)
    return f"{base}/web/index.html#!/details?id={item_id}" if base and item_id else ""


# --- Library ---

def _iso_utc(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def iter_audio_items(
    user_id: str, batch_size: int = 500, modified_since: int = 0,
    base_url: Optional[str] = None, api_key: Optional[str] = None,
) -> Iterator[Tuple[List[Dict[str, Any]], int]]:
    """Yields (items, total) pages of Audio items, optionally only those saved since an epoch."""
    start = 0
    while True:
        params = {
            "userId": user_id, "IncludeItemTypes": "Audio", "Recursive": "true",
            "Fields": _AUDIO_FIELDS, "StartIndex": start, "Limit": batch_size,
            "SortBy": "DateCreated", "SortOrder": "Ascending",
        }
        if modified_since:
            params["MinDateLastSaved"] = _iso_utc(modified_since)
        ok, data, err = jellyfin_request("GET", "/Items", params=params, base_url=base_url, api_key=api_key, timeout=30.0)
        if not ok:
            raise RuntimeError(err)
        items = (data or {}).get("Items") or []
        total = int((data or {}).get("TotalRecordCount") or 0)
        if not items:
            return
        yield items, total
        start += len(items)
        if start >= total:
            return


def _iso_to_epoch(raw: Any) -> int:
    if not raw:
        return 0
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int(dt.timestamp()))
    except (TypeError, ValueError):
        return 0


def item_to_track_row(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Maps a Jellyfin Audio item into the shared 'tracks' row schema (ratings stay unset)."""
    item_id, title = item.get("Id"), (item.get("Name") or "").strip()
    if not item_id or not title:
        return None
    artists = item.get("Artists") or []
    artist = (artists[0] if artists else item.get("AlbumArtist") or "").strip()
    year = int(item.get("ProductionYear") or 0)
    user_data = item.get("UserData") or {}
    return {
        "rating_key": jellyfin_id_to_rating_key(item_id),
        "title": title,
        "artist": artist,
        "album": (item.get("Album") or "").strip(),
        "year": year,
        "duration_ms": int((item.get("RunTimeTicks") or 0) / 10_000),
        "genres": "; ".join(g for g in (item.get("Genres") or []) if g),
        "moods": "",
        "styles": "",
        "user_rating": 0.0,
        "view_count": int(user_data.get("PlayCount") or 0),
        "last_viewed_at": _iso_to_epoch(user_data.get("LastPlayedDate")),
        "added_at": _iso_to_epoch(item.get("DateCreated")),
        "is_favorite": 1 if user_data.get("IsFavorite") else 0,
        "has_sonic": 0,
        "is_live": 0,
        "is_holiday": 0,
        "original_year": year,
        "release_format": "Album",
        "studio": "",
        "country": "",
        "album_critic_rating": 0.0,
        "skip_count": 0,
    }


def sync_jellyfin_library(
    force_full: bool = False, batch_size: int = 500, base_url: Optional[str] = None,
    api_key: Optional[str] = None, user: Optional[str] = None, db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Syncs the user's Jellyfin audio library into the local SQLite catalog."""
    import library_db

    target_db = db_path or config.JELLYFIN_DB_PATH
    library_db.init_db(db_path=target_db)
    user_id, err = resolve_user_id(user, base_url, api_key)
    if not user_id:
        return {"success": False, "error": err}

    last_epoch = 0 if force_full else library_db.get_sync_watermark(SYNC_SECTION_ID, db_path=target_db).get("last_sync_epoch", 0)
    is_full = last_epoch == 0
    started = int(time.time())
    ingested = 0
    try:
        for items, _total in iter_audio_items(user_id, batch_size, last_epoch, base_url, api_key):
            item_pairs = [(i, item_to_track_row(i)) for i in items]
            valid_pairs = [(i, r) for i, r in item_pairs if r]
            if valid_pairs:
                rows = [r for _, r in valid_pairs]
                library_db.upsert_tracks_batch(rows, db_path=target_db)
                server_ids_batch = [(r["rating_key"], "jellyfin", str(i.get("Id")), str(i.get("Id"))) for i, r in valid_pairs if i.get("Id")]
                library_server_ids.set_server_ids_batch(server_ids_batch, db_path=target_db)
                ingested += len(rows)
    except RuntimeError as exc:
        return {"success": False, "error": str(exc)}

    if is_full:
        library_db.rebuild_fts_index(db_path=target_db)
    library_db.update_sync_watermark(
        section_id=SYNC_SECTION_ID, last_sync_epoch=started, is_full=is_full,
        total_tracks=ingested, db_path=target_db,
    )
    return {"success": True, "incremental": not is_full, "tracks_updated": ingested,
            "stats": library_db.get_library_stats(db_path=target_db), "db_path": target_db}


# --- Track resolution (artist/title -> Jellyfin item id) ---

def _norm(val: str) -> str:
    text = unicodedata.normalize("NFKD", val or "").encode("ASCII", "ignore").decode("utf-8").lower()
    text = re.sub(r"\s*[\(\[]?(?:feat\.?|ft\.?|featuring)\s+[^\)\]]+[\)\]]?", "", text)
    return " ".join(re.sub(r"[^\w\s]", "", text).split())


def _cache_path() -> str:
    return config.JELLYFIN_URI_CACHE_JSON


def _load_cache() -> Dict[str, str]:
    try:
        with open(_cache_path(), "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_cache(cache: Dict[str, str]) -> None:
    path = _cache_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)
    os.replace(tmp, path)


def resolve_jellyfin_item_id(
    artist: str, title: str, user_id: str, cache: Dict[str, str],
    base_url: Optional[str] = None, api_key: Optional[str] = None,
) -> Optional[str]:
    clean_title = _norm(title)
    if not clean_title:
        return None
    clean_artist = _norm(artist)
    key = f"{clean_artist}::{clean_title}"
    if key in cache:
        return cache[key]
    ok, data, _err = jellyfin_request(
        "GET", "/Items",
        params={"userId": user_id, "IncludeItemTypes": "Audio", "Recursive": "true",
                "searchTerm": title.strip(), "Limit": 20},
        base_url=base_url, api_key=api_key,
    )
    if not ok:
        return None
    best = None
    for item in (data or {}).get("Items") or []:
        if _norm(item.get("Name", "")) != clean_title:
            continue
        names = [_norm(a) for a in (item.get("Artists") or [])] + [_norm(item.get("AlbumArtist", ""))]
        if not clean_artist or any(n and (clean_artist in n or n in clean_artist) for n in names):
            best = item.get("Id")
            break
    if best:
        cache[key] = best
    return best


def resolve_tracks_to_jellyfin(
    tracks: List[Dict[str, Any]], base_url: Optional[str] = None,
    api_key: Optional[str] = None, user: Optional[str] = None,
) -> List[str]:
    """Resolves staged track dicts to Jellyfin item ids (order kept, duplicates dropped)."""
    user_id, _err = resolve_user_id(user, base_url, api_key)
    if not user_id:
        return []
    cache = _load_cache()
    before = len(cache)
    ids: List[str] = []
    for t in tracks:
        item_id = resolve_jellyfin_item_id(t.get("artist", ""), t.get("title", ""), user_id, cache, base_url, api_key)
        if item_id and item_id not in ids:
            ids.append(item_id)
    if len(cache) > before:
        _save_cache(cache)
    return ids
