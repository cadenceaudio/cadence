"""
src/navidrome_client.py
Robust client for Navidrome and Subsonic-compatible music servers.
Zero external dependencies: uses Python standard library hashlib, secrets, urllib.

Capabilities:
  - Subsonic 1.16+ Token + Salt MD5 authentication
  - Ping & health connectivity diagnostics
  - Fast track search and ID resolution with local caching (navidrome_uri_cache.json)
  - Playlist creation, updating, deletion, and retrieval
  - Rolling retention pruner for [Pulse Daily] playlists
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime
from core import http_compat as requests
from core import tls_policy
from core.atomic_io import atomic_write_json
from typing import Any, Dict, List, Optional, Tuple

import config
import library_db_streams
import library_server_ids
import navidrome_stats
from config import (
    APP_SUPPORT_CACHE_DIR,
    get_config,
    reload_config,
)
import logger as central_logger

logger = central_logger.get_logger("navidrome_client", category="NAVIDROME")

NAVIDROME_CACHE_FILE = os.path.join(APP_SUPPORT_CACHE_DIR, "navidrome_uri_cache.json")


def _get_auth_params(
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, str]:
    """Generates Subsonic 1.16+ compliant authentication parameters."""
    u = username if username is not None else get_config("NAVIDROME_USER", "")
    p = password if password is not None else get_config("NAVIDROME_PASSWORD", "")
    salt = secrets.token_hex(6)
    token = hashlib.md5((p + salt).encode("utf-8")).hexdigest()
    return {
        "u": u,
        "t": token,
        "s": salt,
        "v": "1.16.1",
        "c": "Cadence",
        "f": "json",
    }


def _get_base_url(base_url: Optional[str] = None) -> str:
    """Resolves and strips trailing slashes from the Navidrome base URL."""
    raw = base_url or get_config("NAVIDROME_URL", "")
    return (raw or "").rstrip("/")


def _send_subsonic_request(
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    timeout: float = 6.0,
    method: str = "GET",
) -> Tuple[bool, Dict[str, Any], Optional[str]]:
    """
    Dispatches a request to Navidrome / Subsonic REST endpoint.
    Returns (success, response_dict, error_message).
    """
    b_url = _get_base_url(base_url)
    if not b_url:
        return False, {}, "Navidrome URL is not configured."

    auth_params = _get_auth_params(username=username, password=password)
    param_pairs: List[Tuple[str, str]] = []
    if params:
        for k, v in params.items():
            if isinstance(v, list):
                for item in v:
                    param_pairs.append((k, str(item)))
            else:
                param_pairs.append((k, str(v)))

    clean_endpoint = endpoint.lstrip("/")
    if not clean_endpoint.endswith(".view"):
        clean_endpoint = f"{clean_endpoint}.view"

    http_method = (method or "GET").upper()
    headers = {"User-Agent": "Cadence/1.1.0", "Accept": "application/json"}
    req_data: Optional[bytes] = None
    if http_method == "POST":
        full_url = f"{b_url}/rest/{clean_endpoint}?{urllib.parse.urlencode(auth_params)}"
        req_data = urllib.parse.urlencode(param_pairs).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    else:
        query_str = urllib.parse.urlencode(list(auth_params.items()) + param_pairs)
        full_url = f"{b_url}/rest/{clean_endpoint}?{query_str}"

    req = urllib.request.Request(full_url, data=req_data, headers=headers, method=http_method)

    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw) if raw else {}
            sub_resp = data.get("subsonic-response", {})
            status = sub_resp.get("status")
            if status == "ok":
                return True, sub_resp, None
            else:
                err = sub_resp.get("error", {})
                err_msg = err.get("message", f"Subsonic error code {err.get('code')}")
                return False, sub_resp, err_msg
    except urllib.error.HTTPError as e:
        return False, {}, f"HTTP {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        err_str = str(e.reason) if hasattr(e, "reason") else str(e)
        if "Connection refused" in err_str:
            return False, {}, f"Connection refused at {b_url}. Is Navidrome running?"
        return False, {}, f"Network error connecting to Navidrome: {err_str}"
    except Exception as e:
        return False, {}, f"Unexpected Navidrome communication error: {str(e)}"


def check_navidrome_health(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    timeout: float = 1.0,
) -> Dict[str, Any]:
    """
    Tests connectivity and authentication with Navidrome via /rest/ping.view.
    Returns structured status dictionary.
    """
    reload_config()
    b_url = _get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")
    enabled = get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")

    if not b_url:
        return {
            "success": False,
            "status": "unconfigured",
            "message": "Navidrome URL is not configured.",
            "server_version": None,
        }

    start = time.monotonic()
    ok, resp, err = _send_subsonic_request(
        "ping",
        base_url=b_url,
        username=user,
        password=pw,
        timeout=timeout,
    )
    latency_ms = round((time.monotonic() - start) * 1000)

    if ok:
        version = resp.get("serverVersion", resp.get("version", "unknown"))
        return {
            "success": True,
            "status": "ok",
            "enabled": enabled,
            "latency_ms": latency_ms,
            "server_version": version,
            "type": resp.get("type", "navidrome"),
            "open_subsonic": resp.get("openSubsonic", False),
            "message": f"Connected to Navidrome v{version} ({latency_ms}ms)",
        }
    else:
        return {
            "success": False,
            "status": "error",
            "enabled": enabled,
            "latency_ms": latency_ms,
            "message": err or "Failed to authenticate with Navidrome.",
        }


# --- Track Resolution & Caching ---

def _load_track_cache() -> Dict[str, str]:
    """Loads cached (artist::title) -> navidrome_song_id map from disk."""
    if os.path.exists(NAVIDROME_CACHE_FILE):
        try:
            with open(NAVIDROME_CACHE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}


def _save_track_cache(cache: Dict[str, str]) -> None:
    """Persists track cache to disk."""
    try:
        atomic_write_json(NAVIDROME_CACHE_FILE, cache)
    except Exception:
        pass


def resolve_navidrome_song_id(
    artist: str,
    title: str,
    album: str = "",
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    cache: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    """
    Resolves an (artist, title) pair to a Navidrome songId via local cache or /rest/search3.
    """
    clean_art = (artist or "").strip().lower()
    clean_tit = (title or "").strip().lower()
    if not clean_tit:
        return None

    cache_key = f"{clean_art}::{clean_tit}"
    track_cache = cache if cache is not None else _load_track_cache()
    if cache_key in track_cache:
        return track_cache[cache_key]

    # Query Navidrome search3
    search_q = title.strip()
    ok, resp, err = _send_subsonic_request(
        "search3",
        params={"query": search_q, "songCount": 10, "artistCount": 0, "albumCount": 0},
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return None

    songs = resp.get("searchResult3", {}).get("song", [])
    if isinstance(songs, dict):
        songs = [songs]
    if not songs:
        return None

    # Exact or fuzzy match on artist
    best_id = None
    for s in songs:
        s_art = s.get("artist", "").strip().lower()
        s_tit = s.get("title", "").strip().lower()
        if s_tit == clean_tit and (not clean_art or clean_art in s_art or s_art in clean_art):
            best_id = s.get("id")
            break

    # Fallback to close title match only if artist also matches (or no artist supplied)
    if not best_id and songs:
        for s in songs:
            s_art = s.get("artist", "").strip().lower()
            s_tit = s.get("title", "").strip().lower()
            if (clean_tit in s_tit or s_tit in clean_tit) and (not clean_art or clean_art in s_art or s_art in clean_art):
                best_id = s.get("id")
                break

    if best_id:
        track_cache[cache_key] = best_id
        if cache is None:
            _save_track_cache(track_cache)
        return best_id

    return None


def _normalize_search_term(val: str) -> str:
    """Strips featuring artists, remaster tags, diacritics, and punctuation for robust music matching."""
    if not val:
        return ""
    import unicodedata
    norm = unicodedata.normalize("NFKD", val).encode("ASCII", "ignore").decode("utf-8").lower()
    norm = re.sub(r"\s*[\(\[]?(?:feat\.?|ft\.?|featuring)\s+[^\)\]]+[\)\]]?", "", norm)
    norm = re.sub(r"\s*[\(\[](?:remaster(?:ed)?|deluxe|expanded|anniversary|mono|stereo|bonus track)[^\)\]]*[\)\]]", "", norm)
    norm = re.sub(r"[^\w\s]", "", norm)
    return " ".join(norm.split())


def resolve_navidrome_song_info(
    artist: str,
    title: str,
    file_path: Optional[str] = None,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Resolves a track to full Navidrome song metadata using a 3-tier matcher:
    1. Deterministic filename / relative path match (if file_path provided).
    2. Exact title & artist match.
    3. Normalized fuzzy title & artist match (stripping feat, remasters, diacritics).
    Returns a dict with 'id', 'userRating', 'starred', 'path', 'artist', 'title', 'match_method' or None.
    """
    clean_art = (artist or "").strip().lower()
    clean_tit = (title or "").strip().lower()
    if not clean_tit:
        return None

    # Query with increased limit (50) to avoid common title collisions
    ok, resp, err = _send_subsonic_request(
        "search3",
        params={"query": title.strip(), "songCount": 50, "artistCount": 0, "albumCount": 0},
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return None

    songs = resp.get("searchResult3", {}).get("song", [])
    if not songs:
        # Fallback search with combined artist + title query
        combined_q = f"{artist.strip()} {title.strip()}"
        ok_comb, resp_comb, _ = _send_subsonic_request(
            "search3",
            params={"query": combined_q, "songCount": 30, "artistCount": 0, "albumCount": 0},
            base_url=base_url,
            username=username,
            password=password,
        )
        if ok_comb:
            songs = resp_comb.get("searchResult3", {}).get("song", [])

    if not songs:
        return None

    # Tier 1: Relative File Path / Filename Match (Deterministic ground truth)
    if file_path:
        target_filename = os.path.basename(file_path).lower()
        parent_dir = os.path.basename(os.path.dirname(file_path)).lower()
        for s in songs:
            s_path = (s.get("path") or "").lower()
            if s_path.endswith(target_filename):
                if not parent_dir or parent_dir in s_path:
                    return {
                        "id": s.get("id"),
                        "userRating": s.get("userRating"),
                        "starred": bool(s.get("starred")),
                        "path": s.get("path"),
                        "artist": s.get("artist"),
                        "title": s.get("title"),
                        "match_method": "file_path",
                    }

    # Tier 2: Exact String Match
    best_song = None
    for s in songs:
        s_art = s.get("artist", "").strip().lower()
        s_tit = s.get("title", "").strip().lower()
        if s_tit == clean_tit and (not clean_art or clean_art in s_art or s_art in clean_art):
            best_song = s
            best_song["match_method"] = "exact_metadata"
            break

    # Tier 3: Normalized Fuzzy Match (Strip feat, remaster, punctuation)
    if not best_song:
        norm_tit = _normalize_search_term(clean_tit)
        norm_art = _normalize_search_term(clean_art)
        for s in songs:
            s_norm_tit = _normalize_search_term(s.get("title", ""))
            s_norm_art = _normalize_search_term(s.get("artist", ""))
            if norm_tit and s_norm_tit and (norm_tit == s_norm_tit or norm_tit in s_norm_tit or s_norm_tit in norm_tit):
                if not norm_art or not s_norm_art or norm_art in s_norm_art or s_norm_art in norm_art:
                    best_song = s
                    best_song["match_method"] = "fuzzy_normalized"
                    break

    if best_song:
        return {
            "id": best_song.get("id"),
            "userRating": best_song.get("userRating"),
            "starred": bool(best_song.get("starred")),
            "path": best_song.get("path"),
            "artist": best_song.get("artist"),
            "title": best_song.get("title"),
            "match_method": best_song.get("match_method", "metadata"),
        }
    return None


def resolve_tracks_to_navidrome(
    tracks: List[Dict[str, Any]],
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[str]:
    """
    Resolves a list of track dicts to Navidrome songIds.
    Persists updated cache in a single atomic batch.
    """
    cache = _load_track_cache()
    song_ids: List[str] = []
    initial_len = len(cache)

    for t in tracks:
        art = t.get("artist", "")
        tit = t.get("title", "")
        alb = t.get("album", "")
        sid = resolve_navidrome_song_id(
            artist=art,
            title=tit,
            album=alb,
            base_url=base_url,
            username=username,
            password=password,
            cache=cache,
        )
        if sid and sid not in song_ids:
            song_ids.append(sid)

    if len(cache) > initial_len:
        _save_track_cache(cache)

    return song_ids


# --- Subsonic Similar Songs & Sonic Proximity ---

def get_similar_songs(
    song_id: str,
    count: int = 10,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Queries Subsonic getSimilarSongs2 (falling back to getSimilarSongs)
    for songs sonically and acoustically similar to song_id.
    """
    if not song_id:
        return []
    try:
        ok, res, _ = _send_subsonic_request(
            "getSimilarSongs2",
            {"id": str(song_id), "count": count},
            base_url=base_url,
            username=username,
            password=password,
        )
        if ok and isinstance(res, dict):
            songs = res.get("similarSongs2", {}).get("song", [])
            if songs:
                return songs if isinstance(songs, list) else [songs]

        # Fallback to getSimilarSongs
        ok_v1, res_v1, _ = _send_subsonic_request(
            "getSimilarSongs",
            {"id": str(song_id), "count": count},
            base_url=base_url,
            username=username,
            password=password,
        )
        if ok_v1 and isinstance(res_v1, dict):
            songs = res_v1.get("similarSongs", {}).get("song", [])
            if songs:
                return songs if isinstance(songs, list) else [songs]
    except Exception as exc:
        logger.debug("Navidrome getSimilarSongs failed for %s: %s", song_id, exc)
    return []


def get_sonically_similar_tracks(
    seed_title: str,
    seed_artist: str,
    limit: int = 5,
    navidrome_id: Optional[str] = None,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Resolves the seed track on Navidrome and queries Subsonic similarity,
    returning normalized track dictionaries.
    """
    target_id = navidrome_id
    if not target_id:
        target_id = resolve_navidrome_song_id(
            artist=seed_artist,
            title=seed_title,
            base_url=base_url,
            username=username,
            password=password,
        )
    if not target_id:
        return []

    raw_songs = get_similar_songs(
        song_id=target_id,
        count=max(limit * 2, 10),
        base_url=base_url,
        username=username,
        password=password,
    )
    results = []
    for s in raw_songs:
        if isinstance(s, dict) and s.get("id"):
            results.append({
                "id": str(s["id"]),
                "title": s.get("title", ""),
                "artist": s.get("artist", ""),
                "album": s.get("album", ""),
                "duration": int(s.get("duration", 0)),
                "genre": s.get("genre", ""),
                "bpm": int(s.get("bpm", 0)) if str(s.get("bpm", "")).isdigit() else 0,
            })
            if len(results) >= limit:
                break
    return results


# --- Playlist Management ---


def get_navidrome_artists(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[str]:
    """
    Fetches all artist names indexed in Navidrome via getArtists.view.
    Returns empty list if Navidrome is unreachable or unconfigured.
    """
    ok, data, _ = _send_subsonic_request(
        "getArtists",
        base_url=base_url,
        username=username,
        password=password,
        timeout=4.0,
    )
    if not ok:
        return []
    names = []
    for idx in data.get("artists", {}).get("index", []):
        for art in idx.get("artist", []):
            name = (art.get("name") or "").strip()
            if name:
                names.append(name)
    return names


_NAVIDROME_JWT_CACHE: Dict[str, Tuple[str, float]] = {}


def get_navidrome_jwt_token(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Optional[str]:
    """Retrieves or reuses a cached JWT authentication token from Navidrome via /auth/login."""
    b_url = _get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")
    if not b_url or not user or not pw:
        return None

    cache_key = f"{b_url}_{user}"
    cached = _NAVIDROME_JWT_CACHE.get(cache_key)
    if cached:
        tok, exp = cached
        if time.time() < exp - 60:
            return tok

    try:
        resp = requests.post(f"{b_url}/auth/login", json={"username": user, "password": pw}, timeout=5.0)
        if resp.status_code == 200:
            tok = resp.json().get("token")
            if tok:
                _NAVIDROME_JWT_CACHE[cache_key] = (tok, time.time() + 3600)
                return tok
    except Exception as e:
        logger.debug(f"Navidrome /auth/login notice: {e}")
    return None


def get_all_navidrome_songs(
    batch_size: int = 5000,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches all tracks from Navidrome via paginated REST API (/api/song in batches).
    Returns a list of dicts with id, path, title, artist, album, rating, starred, updatedAt.
    """
    b_url = _get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")

    jwt = get_navidrome_jwt_token(base_url=b_url, username=user, password=pw)
    if not jwt:
        return []

    headers = {"x-nd-authorization": f"Bearer {jwt}"}
    all_songs: List[Dict[str, Any]] = []
    start = 0

    while True:
        try:
            res = requests.get(
                f"{b_url}/api/song",
                headers=headers,
                params={"_start": start, "_end": start + batch_size},
                timeout=20.0,
            )
            if res.status_code != 200:
                break
            items = res.json()
            if not items or not isinstance(items, list):
                break
            all_songs.extend(items)
            if len(items) < batch_size:
                break
            start += batch_size
        except Exception as e:
            logger.debug(f"Error paging Navidrome /api/song at offset {start}: {e}")
            break

    return all_songs


def get_navidrome_library_stats(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Retrieves complete library telemetry from Navidrome via Subsonic REST API
    and local annotation store.
    """
    return navidrome_stats.get_navidrome_library_stats(
        base_url=base_url,
        username=username,
        password=password,
    )


def navidrome_id_to_rating_key(sid: str) -> int:
    """
    Deterministically maps a Navidrome string ID to a positive 64-bit integer
    in the 2B+ range to fit SQLite's INTEGER PRIMARY KEY without colliding with Plex ratingKeys.
    """
    crc = zlib.crc32(str(sid).encode("utf-8")) & 0x3FFFFFFF
    return 2_000_000_000 + crc


def sync_navidrome_library(
    force_full: bool = False,
    batch_size: int = 2000,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Synchronizes the full Navidrome music library into the local SQLite catalog.
    Maps Navidrome song attributes (artist, album, year, genre, playCount, rating, starred)
    into the standard 'tracks' SQLite table for Crate Digger and Smart DJ curation.
    """
    import library_db
    from config import NAVIDROME_DB_PATH

    target_db = db_path or NAVIDROME_DB_PATH
    library_db.init_db(db_path=target_db)

    b_url = _get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")

    jwt = get_navidrome_jwt_token(base_url=b_url, username=user, password=pw)
    if not jwt:
        return {"success": False, "error": f"Failed to authenticate with Navidrome at {b_url}"}

    headers = {"x-nd-authorization": f"Bearer {jwt}"}
    watermark_info = library_db.get_sync_watermark("navidrome_library", db_path=target_db)
    last_sync_epoch = 0 if force_full else watermark_info.get("last_sync_epoch", 0)
    is_full = (last_sync_epoch == 0)

    total_ingested = 0
    start_offset = 0
    cur_epoch = int(time.time())

    try:
        while True:
            end_offset = start_offset + batch_size
            url = f"{b_url}/api/song?_start={start_offset}&_end={end_offset}"
            res = requests.get(url, headers=headers, timeout=20.0)
            if res.status_code != 200:
                logger.error(f"Navidrome /api/song returned status {res.status_code}: {res.text[:200]}")
                break

            items = res.json()
            if not items:
                break

            batch_to_upsert = []
            server_ids_batch = []
            for s in items:
                sid = s.get("id")
                if not sid:
                    continue

                # Artist resolution
                art = (s.get("artist") or "").strip()
                if not art and s.get("participants") and s["participants"].get("artist"):
                    art = (s["participants"]["artist"][0].get("name") or "").strip()

                title = (s.get("title") or "").strip()
                if not title:
                    continue

                album = (s.get("album") or "").strip()
                yr = s.get("year") or s.get("releaseYear") or s.get("originalYear") or 0
                dur_sec = s.get("duration") or 0.0
                dur_ms = int(dur_sec * 1000)

                # Genres
                g_list = []
                for g_entry in s.get("genres", []):
                    if isinstance(g_entry, dict) and g_entry.get("name"):
                        g_list.append(g_entry["name"])
                    elif isinstance(g_entry, str):
                        g_list.append(g_entry)
                if not g_list and s.get("genre"):
                    g_list = [g.strip() for g in str(s["genre"]).split("/") if g.strip()]
                genres_str = "; ".join(g_list)

                # Rating mapping (1..5 star scaled to 2..10 Plex-compatible scale)
                raw_rating = s.get("rating")
                user_rating = round(float(raw_rating) * 2.0, 1) if raw_rating and float(raw_rating) > 0 else 0.0

                play_count = int(s.get("playCount") or 0)
                is_starred = 1 if s.get("starred") else 0
                rk = navidrome_id_to_rating_key(sid)
                try:
                    raw_bpm = int(float(s.get("bpm") or 0))
                except (TypeError, ValueError):
                    raw_bpm = 0
                clean_bpm = float(raw_bpm) if 40 <= raw_bpm <= 240 else None

                batch_to_upsert.append({
                    "rating_key": rk,
                    "title": title,
                    "artist": art,
                    "album": album,
                    "year": int(yr) if yr else 0,
                    "duration_ms": dur_ms,
                    "genres": genres_str,
                    "moods": "",
                    "styles": "",
                    "user_rating": user_rating,
                    "view_count": play_count,
                    "last_viewed_at": library_db_streams.iso_to_epoch(s.get("played")),
                    "added_at": library_db_streams.iso_to_epoch(s.get("created")),
                    "is_favorite": is_starred,
                    "has_sonic": 0,
                    "is_live": 0,
                    "is_holiday": 0,
                    "original_year": int(s.get("originalYear") or yr or 0),
                    "release_format": "Album",
                    "studio": "",
                    "country": "",
                    "album_critic_rating": 0.0,
                    "skip_count": 0,
                    "bpm": clean_bpm,
                    "bpm_source": "navidrome_tag" if clean_bpm is not None else None,
                })
                server_ids_batch.append((rk, "navidrome", str(sid), str(s.get("coverArt") or sid)))

            if batch_to_upsert:
                library_db.upsert_tracks_batch(batch_to_upsert, db_path=target_db)
                library_server_ids.set_server_ids_batch(server_ids_batch, db_path=target_db)
                total_ingested += len(batch_to_upsert)

            if len(items) < batch_size:
                break
            start_offset += batch_size

        if is_full:
            library_db.rebuild_fts_index(db_path=target_db)

        library_db.update_sync_watermark(
            section_id="navidrome_library",
            last_sync_epoch=cur_epoch,
            is_full=is_full,
            total_tracks=total_ingested,
            db_path=target_db,
        )

        stats = library_db.get_library_stats(db_path=target_db)
        return {
            "success": True,
            "incremental": not is_full,
            "tracks_updated": total_ingested,
            "stats": stats,
            "db_path": target_db,
        }
    except Exception as e:
        logger.error(f"Error during Navidrome library sync: {e}", exc_info=True)
        return {"success": False, "error": str(e)}

# Re-exported from navidrome_playlists.py so `navidrome_client.<name>` keeps working (bottom import on purpose: navidrome_playlists imports this module).
from navidrome_playlists import (  # noqa: E402
    get_navidrome_playlists,
    get_navidrome_playlist_tracks,
    delete_navidrome_playlist,
    resolve_navidrome_playlist_web_url,
    _parse_subsonic_iso_timestamp,
    list_navidrome_pulse_playlists,
    push_playlist_to_navidrome,
    push_staged_playlist_to_navidrome,
    prune_navidrome_daily_playlists,
    rename_navidrome_playlist,
)

# Re-exported from navidrome_ratings.py so `navidrome_client.<name>` keeps working (bottom import on purpose: navidrome_ratings imports this module).
from navidrome_ratings import (  # noqa: E402
    set_navidrome_track_rating,
    star_navidrome_track,
    get_navidrome_rated_tracks,
    get_navidrome_starred_tracks,
)
