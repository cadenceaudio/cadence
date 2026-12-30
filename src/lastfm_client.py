"""
src/lastfm_client.py
High-throughput, resilient client for Last.fm API.
Provides:
  1. Token bucket rate limiter at 10.0 req/sec (100ms interval) with burst capacity of 10.
  2. Adaptive backoff on HTTP 429 and Last.fm error code 29.
  3. Two-tier SQLite cache (30-day TTL for global similarity graphs, 15-min TTL for user scrobbles).
  4. Core methods: test_connection, get_similar_artists, get_similar_tracks,
     get_user_recent_tracks, and get_user_top_artists.
Zero third-party dependencies: uses standard library urllib, sqlite3, threading, and json.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import config
from config import APP_SUPPORT_CACHE_DIR, get_config
import lastfm_errors
import logger as central_logger

logger = central_logger.get_logger("lastfm", category="LASTFM")

LASTFM_API_BASE_URL = "https://ws.audioscrobbler.com/2.0/"
CACHE_DB_PATH = os.path.join(APP_SUPPORT_CACHE_DIR, "lastfm_cache.sqlite")

# TTL Configurations
GRAPH_TTL_SECONDS = 30 * 86400  # 30 days for global artist/track similarity
USER_TTL_SECONDS = 15 * 60      # 15 minutes for user recent tracks and top artists

# Rate Limiter State
DEFAULT_RPS = 10.0

class TokenBucketRateLimiter:
    """Thread-safe Token Bucket rate limiter with burst capability."""
    def __init__(self, rate_per_sec: float = DEFAULT_RPS, burst_capacity: float = 10.0):
        self.rate_per_sec = rate_per_sec
        self.burst_capacity = burst_capacity
        self.tokens = burst_capacity
        self.last_refill = time.time()
        self.lock = threading.Lock()
        self.throttle_until = 0.0

    def refill(self) -> None:
        now = time.time()
        effective_rps = 5.0 if now < self.throttle_until else self.rate_per_sec
        elapsed = now - self.last_refill
        self.tokens = min(self.burst_capacity, self.tokens + elapsed * effective_rps)
        self.last_refill = now

    def acquire(self) -> None:
        while True:
            with self.lock:
                self.refill()
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                sleep_time = (1.0 - self.tokens) / (self.rate_per_sec or 10.0)
            time.sleep(max(0.005, min(sleep_time, 0.15)))

    def trigger_backoff(self, cooldown_seconds: float = 60.0) -> None:
        with self.lock:
            self.throttle_until = time.time() + cooldown_seconds
            self.tokens = 0.0

_default_rate_limiter = TokenBucketRateLimiter(rate_per_sec=DEFAULT_RPS, burst_capacity=10.0)

def _acquire_rate_limit_token() -> None:
    _default_rate_limiter.acquire()

def _trigger_adaptive_backoff() -> None:
    logger.warning("[LASTFM] Rate limit / 429 encountered: backing off for 1.5s, throttling to 5 req/s for 60s")
    _default_rate_limiter.trigger_backoff(cooldown_seconds=60.0)
    time.sleep(1.5)


# Cache Management
_cache_db_lock = threading.Lock()


def _get_cache_conn() -> sqlite3.Connection:
    os.makedirs(APP_SUPPORT_CACHE_DIR, exist_ok=True)
    conn = sqlite3.connect(CACHE_DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS lastfm_cache (
            cache_key TEXT PRIMARY KEY,
            response_json TEXT NOT NULL,
            expires_at REAL NOT NULL,
            created_at REAL NOT NULL
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lfm_expires ON lastfm_cache(expires_at);")
    conn.commit()
    return conn


def _get_from_cache(cache_key: str) -> Optional[Dict[str, Any]]:
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            cursor = conn.execute(
                "SELECT response_json, expires_at FROM lastfm_cache WHERE cache_key = ?;",
                (cache_key,),
            )
            row = cursor.fetchone()
            if row:
                resp_json, expires_at = row
                if expires_at > time.time():
                    return json.loads(resp_json)
                # Expired: clean up
                conn.execute("DELETE FROM lastfm_cache WHERE cache_key = ?;", (cache_key,))
                conn.commit()
    except Exception as e:
        logger.debug(f"[LASTFM] Cache read error for {cache_key}: {e}")
    return None


def _save_to_cache(cache_key: str, data: Dict[str, Any], ttl_seconds: float) -> None:
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            now = time.time()
            conn.execute(
                """
                INSERT OR REPLACE INTO lastfm_cache (cache_key, response_json, expires_at, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (cache_key, json.dumps(data), now + ttl_seconds, now),
            )
            conn.commit()
    except Exception as e:
        logger.debug(f"[LASTFM] Cache write error for {cache_key}: {e}")


def _get_cached_response(endpoint: str, params: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    sorted_items = sorted([(k, str(v).strip().lower()) for k, v in params.items() if k != "api_key"])
    cache_key = f"endpoint={endpoint}&" + "&".join(f"{k}={v}" for k, v in sorted_items)
    return _get_from_cache(cache_key)


def _set_cached_response(endpoint: str, params: Dict[str, Any], data: Dict[str, Any], ttl_seconds: float) -> None:
    sorted_items = sorted([(k, str(v).strip().lower()) for k, v in params.items() if k != "api_key"])
    cache_key = f"endpoint={endpoint}&" + "&".join(f"{k}={v}" for k, v in sorted_items)
    _save_to_cache(cache_key, data, ttl_seconds)


def clear_cached_scrobbles() -> int:
    """Purges user scrobble and top artist caches from lastfm_cache.sqlite."""
    deleted_count = 0
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            cursor = conn.execute(
                "DELETE FROM lastfm_cache WHERE cache_key LIKE '%method=user.%' OR cache_key LIKE '%endpoint=user.%';"
            )
            deleted_count = cursor.rowcount
            conn.commit()
    except Exception as e:
        logger.debug(f"[LASTFM] Failed to purge cached scrobbles: {e}")
    return deleted_count


def _get_api_key(api_key: Optional[str] = None) -> str:
    if api_key:
        return api_key.strip()
    # Check config/environ first, then vault
    key = get_config("LASTFM_API_KEY", "")
    if not key:
        try:
            from core.credential_vault import vault
            key = vault.get_credential("LASTFM_API_KEY") or ""
        except Exception:
            pass
    return (key or "").strip()


def _get_username(username: Optional[str] = None) -> str:
    if username is not None:
        return username.strip()
    u = get_config("LASTFM_USERNAME", "")
    if not u:
        try:
            from core.credential_vault import vault
            u = vault.get_credential("LASTFM_USERNAME") or ""
        except Exception:
            pass
    return (u or "").strip()


def _send_lastfm_request(params: Dict[str, Any], cache_ttl: float = GRAPH_TTL_SECONDS) -> Dict[str, Any]:
    """
    Executes a Last.fm REST GET query with 10 req/s token bucket limiting,
    aggressive SQLite caching, and error handling.
    """
    api_key = _get_api_key(params.get("api_key"))
    if not api_key:
        return {"success": False, "error": "LASTFM_API_KEY is not configured"}

    request_params = dict(params)
    request_params["api_key"] = api_key
    request_params["format"] = "json"

    # Construct deterministic cache key
    sorted_items = sorted([(k, str(v).strip().lower()) for k, v in request_params.items() if k != "api_key"])
    cache_key = "&".join(f"{k}={v}" for k, v in sorted_items)

    if cache_ttl > 0:
        cached = _get_from_cache(cache_key)
        if cached is not None:
            return {"success": True, "cached": True, "data": cached}

    _acquire_rate_limit_token()

    url = f"{LASTFM_API_BASE_URL}?{urllib.parse.urlencode(request_params)}"
    headers = {"User-Agent": "Cadence/1.4.0 (Autonomous Music Intelligence; github.com/cadence-audio/cadence)", "Accept": "application/json"}
    req = urllib.request.Request(url, headers=headers, method="GET")
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                # Last.fm API errors are returned in JSON even on HTTP 200
                if "error" in data:
                    err_code = data.get("error")
                    err_msg = data.get("message", "Last.fm API error")
                    if err_code == 29:  # Rate limit exceeded
                        _trigger_adaptive_backoff()
                        if attempt == 0:
                            continue
                    lastfm_errors.record_last_error(err_code, err_msg)
                    return {"success": False, "error": f"[{err_code}] {err_msg}", "code": err_code}
                lastfm_errors.clear_last_error()
                if cache_ttl > 0:
                    _save_to_cache(cache_key, data, ttl_seconds=cache_ttl)
                return {"success": True, "cached": False, "data": data}
        except urllib.error.HTTPError as he:
            if he.code == 429:
                _trigger_adaptive_backoff()
                if attempt == 0:
                    continue
            try:
                err_text = he.read().decode("utf-8")
            except Exception:
                err_text = ""
            err_code, err_msg = lastfm_errors.parse_http_error_payload(err_text)
            lastfm_errors.record_last_error(err_code, err_msg or f"HTTP {he.code}: {he.reason}", http_status=he.code)
            err_str = f"[{err_code}] {err_msg}" if err_code else f"HTTP {he.code}: {he.reason} - {err_text}"
            return {"success": False, "error": err_str, "http_status": he.code, "code": err_code}
        except Exception as exc:
            return {"success": False, "error": str(exc)}
    return {"success": False, "error": "Request failed after retry"}


# Public Client API

def test_connection(api_key: Optional[str] = None, username: Optional[str] = None) -> Dict[str, Any]:
    """
    Validates Last.fm connectivity and API credentials.
    If username is provided, verifies both the API key and the user account.
    """
    key = _get_api_key(api_key)
    if not key:
        return {"success": False, "status": "unconfigured", "error": "No Last.fm API Key provided"}

    # 1. Test generic API key validity via artist.getSimilar (live check, no cache)
    res = _send_lastfm_request({"method": "artist.getSimilar", "artist": "Radiohead", "limit": 2, "api_key": key}, cache_ttl=0)
    if not res.get("success"):
        status, msg = lastfm_errors.classify_error(res.get("code"), res.get("http_status"), res.get("error", ""))
        return {"success": False, "status": status, "code": res.get("code"), "message": msg, "error": msg}

    result: Dict[str, Any] = {
        "success": True,
        "status": "healthy",
        "message": "Last.fm API Key verified successfully.",
        "api_key_valid": True,
    }

    # 2. Test username if provided (live check, no cache)
    u = _get_username(username)
    if u:
        user_res = _send_lastfm_request({"method": "user.getInfo", "user": u, "api_key": key}, cache_ttl=0)
        if user_res.get("success"):
            user_data = user_res.get("data", {}).get("user", {})
            result["username"] = u
            result["user_verified"] = True
            result["playcount"] = int(user_data.get("playcount", 0))
            result["registered"] = user_data.get("registered", {}).get("#text", "")
            result["user_url"] = user_data.get("url", "")
            result["message"] = f"Verified Last.fm API Key and user account @{u} ({result['playcount']:,} total scrobbles)."
        else:
            result["user_verified"] = False
            result["user_error"] = user_res.get("error")
            result["message"] = f"API key valid, but user '{u}' could not be verified: {user_res.get('error')}"

    if result.get("success"):
        logger.info(result.get("message", "Last.fm connected successfully."))
    return result


def get_similar_artists(artist: str, limit: int = 15, api_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Retrieves culturally/collaboratively similar artists from Last.fm's crowd graph.
    Returns normalized dictionaries: [{'name': '...', 'match_score': 0.89, 'mbid': '...'}]
    """
    if not artist or not artist.strip():
        return []

    req_params: Dict[str, Any] = {
        "method": "artist.getSimilar",
        "artist": artist.strip(),
        "limit": max(limit * 2, 20),
        "autocorrect": 1,
    }
    if api_key:
        req_params["api_key"] = api_key

    res = _send_lastfm_request(req_params, cache_ttl=GRAPH_TTL_SECONDS)

    if not res.get("success"):
        return []

    similar_nodes = res.get("data", {}).get("similarartists", {}).get("artist", [])
    if isinstance(similar_nodes, dict):
        similar_nodes = [similar_nodes]

    results = []
    for node in similar_nodes:
        name = node.get("name", "").strip()
        if not name:
            continue
        try:
            match_score = float(node.get("match", 0.0))
        except (ValueError, TypeError):
            match_score = 0.0

        results.append({
            "name": name,
            "artist": name,
            "match_score": match_score,
            "mbid": node.get("mbid", ""),
            "url": node.get("url", ""),
        })
        if len(results) >= limit:
            break

    if results:
        logger.info(f"Last.fm: Retrieved {len(results)} crowd-graph similar artists for '{artist.strip()}'.")
    return results


def get_similar_tracks(artist: str, track: str, limit: int = 25, api_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Retrieves similar tracks using Last.fm's collaborative co-occurrence matrix.
    Returns: [{'title': '...', 'artist': '...', 'match_score': 0.92, 'duration_s': 240, 'mbid': '...'}]
    """
    if not artist or not track:
        return []

    req_params: Dict[str, Any] = {
        "method": "track.getSimilar",
        "artist": artist.strip(),
        "track": track.strip(),
        "limit": max(limit * 2, 30),
        "autocorrect": 1,
    }
    if api_key:
        req_params["api_key"] = api_key

    res = _send_lastfm_request(req_params, cache_ttl=GRAPH_TTL_SECONDS)

    if not res.get("success"):
        return []

    sim_tracks = res.get("data", {}).get("similartracks", {}).get("track", [])
    if isinstance(sim_tracks, dict):
        sim_tracks = [sim_tracks]

    results = []
    for node in sim_tracks:
        t_name = node.get("name", "").strip()
        art_node = node.get("artist", {})
        art_name = art_node.get("name", "").strip() if isinstance(art_node, dict) else str(art_node).strip()
        if not t_name or not art_name:
            continue

        try:
            match_score = float(node.get("match", 0.0))
        except (ValueError, TypeError):
            match_score = 0.0

        try:
            dur_s = int(node.get("duration", 0) or 0)
        except (ValueError, TypeError):
            dur_s = 0

        results.append({
            "title": t_name,
            "artist": art_name,
            "match_score": match_score,
            "duration_s": dur_s,
            "mbid": node.get("mbid", ""),
            "url": node.get("url", ""),
        })
        if len(results) >= limit:
            break

    if results:
        logger.info(f"Last.fm: Retrieved {len(results)} crowd-graph similar tracks for '{artist.strip()} - {track.strip()}'.")
    return results


def get_user_recent_tracks(username: Optional[str] = None, limit: int = 50, api_key: Optional[str] = None, use_cache: bool = True) -> List[Dict[str, Any]]:
    """
    Fetches the user's most recent scrobbles across all clients with UTC timestamps.
    Returns: [{'title': '...', 'artist': '...', 'album': '...', 'uts': 1730500000, 'is_now_playing': False}]
    """
    u = _get_username(username)
    if not u:
        return []

    req_params: Dict[str, Any] = {
        "method": "user.getRecentTracks",
        "user": u,
        "limit": min(max(limit, 10), 200),
        "extended": 0,
    }
    if api_key:
        req_params["api_key"] = api_key

    res = _send_lastfm_request(req_params, cache_ttl=USER_TTL_SECONDS if use_cache else 0)

    if not res.get("success"):
        logger.warning(f"Last.fm recent tracks failed for @{u}: {res.get('error', 'unknown error')}")
        return []

    track_nodes = res.get("data", {}).get("recenttracks", {}).get("track", [])
    if isinstance(track_nodes, dict):
        track_nodes = [track_nodes]

    results = []
    for node in track_nodes:
        t_name = node.get("name", "").strip()
        art_node = node.get("artist", {})
        art_name = art_node.get("#text", "").strip() if isinstance(art_node, dict) else str(art_node).strip()
        album_node = node.get("album", {})
        album_name = album_node.get("#text", "").strip() if isinstance(album_node, dict) else str(album_node).strip()

        if not t_name or not art_name:
            continue

        # Handle 'nowplaying' live scrobble attribute
        attr = node.get("@attr", {})
        now_playing = str(attr.get("nowplaying", "")).lower() == "true"
        if now_playing:
            continue

        date_node = node.get("date", {})
        try:
            uts = int(date_node.get("uts", 0) or 0)
        except (ValueError, TypeError):
            uts = 0

        results.append({
            "title": t_name,
            "artist": art_name,
            "album": album_name,
            "uts": uts,
            "timestamp": uts,
            "is_now_playing": False,
            "mbid": node.get("mbid", ""),
            "url": node.get("url", ""),
        })
        if len(results) >= limit:
            break

    if results:
        logger.info(f"Last.fm: Retrieved {len(results)} recent scrobbles for user @{u}.")
    return results


def get_user_top_artists(username: Optional[str] = None, period: str = "7day", limit: int = 20, api_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Fetches the user's top artists over a specified window ('7day', '1month', '3month', '6month', '12month', 'overall').
    Useful for detecting active external listening momentum and current obsessions.
    Returns: [{'artist': '...', 'playcount': 42, 'rank': 1, 'mbid': '...'}]
    """
    u = _get_username(username)
    if not u:
        return []

    valid_periods = {"7day", "1month", "3month", "6month", "12month", "overall"}
    safe_period = period if period in valid_periods else "7day"

    req_params: Dict[str, Any] = {
        "method": "user.getTopArtists",
        "user": u,
        "period": safe_period,
        "limit": min(max(limit, 5), 100),
    }
    if api_key:
        req_params["api_key"] = api_key

    res = _send_lastfm_request(req_params, cache_ttl=USER_TTL_SECONDS)

    if not res.get("success"):
        return []

    artist_nodes = res.get("data", {}).get("topartists", {}).get("artist", [])
    if isinstance(artist_nodes, dict):
        artist_nodes = [artist_nodes]

    results = []
    for node in artist_nodes:
        name = node.get("name", "").strip()
        if not name:
            continue

        try:
            playcount = int(node.get("playcount", 0) or 0)
        except (ValueError, TypeError):
            playcount = 0

        try:
            rank = int(node.get("@attr", {}).get("rank", 0) or 0)
        except (ValueError, TypeError):
            rank = len(results) + 1

        results.append({
            "artist": name,
            "playcount": playcount,
            "rank": rank,
            "mbid": node.get("mbid", ""),
            "url": node.get("url", ""),
        })
        if len(results) >= limit:
            break

    if results:
        logger.info(f"Last.fm: Retrieved {len(results)} top artists for user @{u} ({safe_period}).")
    return results
