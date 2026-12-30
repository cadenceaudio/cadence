"""
src/listenbrainz_client.py
High-throughput, resilient client for the ListenBrainz API (v1).
Provides:
  1. Token bucket rate limiter at 5.0 req/sec (public default) with burst capacity of 5,
     dynamically increasing to 10.0 req/sec when authenticated with user token.
  2. Adaptive backoff on HTTP 429 and rate limit headers (X-RateLimit-Remaining).
  3. Two-tier SQLite cache (30-day TTL for static graph/recommendations, 15-min TTL for user listens/stats).
  4. Core methods:
     - test_connection(username, token): validates token if provided or tests username reachability.
     - get_user_listens(username, count, max_ts): fetches recent scrobbled listens with MBID metadata.
     - get_user_top_artists(username, range, count): fetches top listened artists and MBIDs.
     - get_user_feedback(username, score): fetches loved (+1) or hated (-1) recordings with MBIDs.
     - get_cf_recording_recommendations(username, count): collaborative filtering recommendations.
     - clear_cached_listens(): purges transient user listening caches.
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
from core import tls_policy
import listenbrainz_fallback
import logger as central_logger

logger = central_logger.get_logger("listenbrainz", category="LISTENBRAINZ")

LISTENBRAINZ_API_BASE_URL = "https://api.listenbrainz.org/1/"
CACHE_DB_PATH = os.path.join(APP_SUPPORT_CACHE_DIR, "listenbrainz_cache.sqlite")

# TTL Configurations
GRAPH_TTL_SECONDS = 30 * 86400  # 30 days for recommendations
USER_TTL_SECONDS = 15 * 60      # 15 minutes for user listens, feedback, and top stats

# Default Rate Limits
# ListenBrainz enforces a 30 req / 10s sliding window (~3.0 RPS sustained).
# We calibrate to 2.8 RPS sustained with a small burst capacity (3.0) to strictly prevent 429s.
PUBLIC_RPS = 2.0
AUTH_RPS = 2.8
USER_AGENT = "Cadence/1.6.0 (https://github.com/cadence-audio/cadence)"


class TokenBucketRateLimiter:
    """Thread-safe Token Bucket rate limiter with burst capability."""
    def __init__(self, rate_per_sec: float = PUBLIC_RPS, burst_capacity: float = 5.0):
        self.rate_per_sec = rate_per_sec
        self.burst_capacity = burst_capacity
        self.tokens = burst_capacity
        self.last_refill = time.time()
        self.lock = threading.Lock()
        self.throttle_until = 0.0

    def set_rate(self, rate_per_sec: float, burst_capacity: float) -> None:
        with self.lock:
            self.rate_per_sec = rate_per_sec
            self.burst_capacity = burst_capacity
            self.tokens = min(self.tokens, burst_capacity)

    def refill(self) -> None:
        now = time.time()
        effective_rps = 2.0 if now < self.throttle_until else self.rate_per_sec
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
                sleep_time = (1.0 - self.tokens) / (self.rate_per_sec or 5.0)
            time.sleep(max(0.01, min(sleep_time, 0.25)))

    def trigger_backoff(self, cooldown_seconds: float = 60.0) -> None:
        with self.lock:
            self.throttle_until = time.time() + cooldown_seconds
            self.tokens = 0.0


_default_rate_limiter = TokenBucketRateLimiter(rate_per_sec=PUBLIC_RPS, burst_capacity=3.0)


def _get_configured_token(explicit_token: Optional[str] = None) -> str:
    """Resolves ListenBrainz user token from explicit arg, credential vault, or config."""
    if explicit_token is not None:
        return explicit_token.strip()
    try:
        from core.credential_vault import vault
        tok = vault.get_credential("LISTENBRAINZ_USER_TOKEN")
        if tok:
            return tok.strip()
    except Exception:
        pass
    return (
        getattr(config, "LISTENBRAINZ_USER_TOKEN", "")
        or get_config("LISTENBRAINZ_USER_TOKEN", "")
    ).strip()


def _get_configured_username(explicit_username: Optional[str] = None) -> str:
    """Resolves ListenBrainz username from explicit arg, credential vault, or config."""
    if explicit_username is not None:
        return explicit_username.strip()
    try:
        from core.credential_vault import vault
        user = vault.get_credential("LISTENBRAINZ_USERNAME")
        if user:
            return user.strip()
    except Exception:
        pass
    return (
        getattr(config, "LISTENBRAINZ_USERNAME", "")
        or get_config("LISTENBRAINZ_USERNAME", "")
    ).strip()


# Cache Management
_cache_db_lock = threading.Lock()


def _get_cache_conn() -> sqlite3.Connection:
    os.makedirs(APP_SUPPORT_CACHE_DIR, exist_ok=True)
    conn = sqlite3.connect(CACHE_DB_PATH, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS listenbrainz_cache (
            cache_key TEXT PRIMARY KEY,
            response_json TEXT NOT NULL,
            expires_at REAL NOT NULL,
            created_at REAL NOT NULL
        );
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_lb_expires ON listenbrainz_cache(expires_at);")
    conn.commit()
    return conn


def _get_from_cache(cache_key: str, allow_expired: bool = False) -> Optional[Dict[str, Any]]:
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            cursor = conn.execute(
                "SELECT response_json, expires_at FROM listenbrainz_cache WHERE cache_key = ?;",
                (cache_key,),
            )
            row = cursor.fetchone()
            if row:
                resp_json, expires_at = row
                if allow_expired or expires_at > time.time():
                    return json.loads(resp_json)
    except Exception as e:
        logger.debug(f"[LISTENBRAINZ] Cache read error for {cache_key}: {e}")
    return None


def _save_to_cache(cache_key: str, data: Dict[str, Any], ttl_seconds: float) -> None:
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            now = time.time()
            conn.execute(
                """
                INSERT OR REPLACE INTO listenbrainz_cache (cache_key, response_json, expires_at, created_at)
                VALUES (?, ?, ?, ?);
                """,
                (cache_key, json.dumps(data), now + ttl_seconds, now),
            )
            conn.commit()
    except Exception as e:
        logger.debug(f"[LISTENBRAINZ] Cache write error for {cache_key}: {e}")


def clear_cached_listens() -> int:
    """Purges all user listen, stat, and feedback records from cache."""
    try:
        with _cache_db_lock:
            conn = _get_cache_conn()
            cur = conn.execute(
                "DELETE FROM listenbrainz_cache WHERE cache_key LIKE '%endpoint=user/%' "
                "OR cache_key LIKE '%endpoint=stats/%' OR cache_key LIKE '%endpoint=feedback/%' "
                "OR cache_key LIKE 'host=%';"
            )
            count = cur.rowcount
            conn.commit()
            return count
    except Exception as e:
        logger.warning(f"[LISTENBRAINZ] Failed to clear scrobble cache: {e}")
        return 0


def _send_lb_request(
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    user_token: Optional[str] = None,
    cache_ttl: float = USER_TTL_SECONDS,
    max_retries: int = 2,
    base_url: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes an HTTP GET against ListenBrainz API with token bucket rate limiting,
    adaptive backoff on 429, and local SQLite TTL caching.
    """
    token = _get_configured_token(user_token)
    if token:
        _default_rate_limiter.set_rate(AUTH_RPS, 3.0)
    else:
        _default_rate_limiter.set_rate(PUBLIC_RPS, 2.0)

    resolved_base = listenbrainz_fallback.get_primary_server_url(base_url)
    clean_endpoint = endpoint.lstrip("/")
    query_str = urllib.parse.urlencode(params) if params else ""
    cache_key = f"{listenbrainz_fallback.host_cache_prefix(resolved_base)}|endpoint={clean_endpoint}&{query_str}"

    if cache_ttl > 0:
        cached = _get_from_cache(cache_key)
        if cached is not None:
            return {"success": True, "cached": True, "data": cached}

    url = f"{resolved_base}{clean_endpoint}"
    if query_str:
        url += f"?{query_str}"

    req_headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    if token:
        req_headers["Authorization"] = f"Token {token}"

    req = urllib.request.Request(url, headers=req_headers)

    for attempt in range(max_retries + 1):
        _default_rate_limiter.acquire()
        try:
            start_time = time.time()
            with tls_policy.urlopen(req, timeout=8.0, allow_self_signed=listenbrainz_fallback.is_custom_primary_url(resolved_base)) as resp:
                elapsed_ms = int((time.time() - start_time) * 1000)
                # Check rate limit headers if present
                rem_header = resp.headers.get("X-RateLimit-Remaining")
                reset_in_header = resp.headers.get("X-RateLimit-Reset-In")
                if rem_header and rem_header.isdigit():
                    remaining = int(rem_header)
                    reset_in = float(reset_in_header) if reset_in_header else 1.0
                    # If remaining capacity is critically low (<= 2 requests left in window),
                    # preemptively pause so the 10-second window resets before next dispatch
                    if remaining <= 2:
                        pause_sec = max(0.5, reset_in + 0.2)
                        logger.debug(f"[LISTENBRAINZ] Rate limit capacity near exhaustion (remaining={remaining}). Preemptively backing off for {pause_sec:.2f}s.")
                        _default_rate_limiter.trigger_backoff(cooldown_seconds=pause_sec)

                data = json.loads(resp.read().decode("utf-8"))
                if cache_ttl > 0:
                    _save_to_cache(cache_key, data, cache_ttl)
                return {"success": True, "cached": False, "data": data, "latency_ms": elapsed_ms}

        except urllib.error.HTTPError as http_err:
            if http_err.code == 429:
                reset_in_val = 10.0
                try:
                    reset_hdr = http_err.headers.get("X-RateLimit-Reset-In")
                    if reset_hdr:
                        reset_in_val = float(reset_hdr) + 0.5
                except Exception:
                    pass
                logger.warning(f"[LISTENBRAINZ] Rate limited (429) on {url}, cooling down for {reset_in_val:.1f}s...")
                _default_rate_limiter.trigger_backoff(cooldown_seconds=reset_in_val)
                if attempt < max_retries:
                    time.sleep(reset_in_val)
                    continue
                return {"success": False, "status": "rate_limited", "error": "Rate limit exceeded (HTTP 429)"}
            elif http_err.code == 404:
                return {"success": False, "status": "not_found", "error": f"Resource not found: {clean_endpoint}"}
            elif http_err.code == 401:
                return {"success": False, "status": "unauthorized", "error": "ListenBrainz user token invalid or expired"}
            else:
                raw_err = ""
                try:
                    raw_err = http_err.read().decode("utf-8")
                except Exception:
                    pass
                return {"success": False, "status": f"http_{http_err.code}", "error": f"HTTP {http_err.code}: {raw_err or http_err.reason}"}

        except (urllib.error.URLError, TimeoutError, OSError) as net_err:
            if attempt < max_retries:
                time.sleep(1.0 * (attempt + 1))
                continue
            return {"success": False, "status": "network_error", "error": str(net_err)}
        except json.JSONDecodeError as json_err:
            return {"success": False, "status": "invalid_json", "error": f"Failed to parse response: {json_err}"}
        except Exception as e:
            return {"success": False, "status": "error", "error": str(e)}

    return {"success": False, "status": "failed", "error": "Max retries exceeded"}


# Public Interface Methods

def test_connection(
    username: Optional[str] = None,
    user_token: Optional[str] = None,
    server_url: Optional[str] = None,
    backup_url: Optional[str] = None,
    backup_username: Optional[str] = None,
    backup_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Tests primary ListenBrainz connectivity and optional backup mirror status."""
    tok = _get_configured_token(user_token)
    user = _get_configured_username(username)
    resolved_base = listenbrainz_fallback.get_primary_server_url(server_url)
    b_url, _, _ = listenbrainz_fallback.get_backup_config(backup_url, backup_username, backup_token)
    backup_res = listenbrainz_fallback.test_backup_connection(backup_url, backup_username, backup_token) if b_url else None

    result: Dict[str, Any]
    if listenbrainz_fallback.is_custom_primary_url(resolved_base):
        result = listenbrainz_fallback.test_custom_primary_connection(resolved_base, user, tok)
    elif tok:
        req = urllib.request.Request(
            f"{resolved_base}validate-token",
            headers={"User-Agent": USER_AGENT, "Authorization": f"Token {tok}"},
        )
        try:
            start_t = time.time()
            with tls_policy.urlopen(req, timeout=6.0, allow_self_signed=listenbrainz_fallback.is_custom_primary_url(resolved_base)) as resp:
                elapsed_ms = int((time.time() - start_t) * 1000)
                data = json.loads(resp.read().decode("utf-8"))
                if data.get("valid"):
                    user_name = data.get("user_name", user)
                    msg = f"Authenticated as {user_name} (MBID feedback & token rate limits active)"
                    logger.info(f"ListenBrainz: {msg}")
                    result = {"success": True, "status": "healthy", "authenticated": True, "username": user_name, "latency_ms": elapsed_ms, "message": msg}
                else:
                    result = {"success": False, "status": "invalid_token", "authenticated": False, "latency_ms": elapsed_ms, "message": data.get("message", "User token is invalid.")}
        except Exception as e:
            result = {"success": False, "status": "error", "message": f"Token validation failed: {e}"}
    elif user:
        res = _send_lb_request(f"user/{urllib.parse.quote(user)}/listens", params={"count": 1}, cache_ttl=0, base_url=resolved_base)
        if res.get("success"):
            msg = f"Connected to public profile '{user}' (Tier 1 Read-Only)"
            logger.info(f"ListenBrainz: {msg}")
            result = {"success": True, "status": "healthy", "authenticated": False, "username": user, "latency_ms": res.get("latency_ms", 0), "message": msg}
        else:
            result = {"success": False, "status": res.get("status", "error"), "message": f"Failed to access ListenBrainz profile '{user}': {res.get('error')}"}
    else:
        result = {"success": False, "status": "unconfigured", "authenticated": False, "message": "ListenBrainz username or token not configured."}

    if backup_res is not None:
        result["backup"] = backup_res
        if not result.get("success") and backup_res.get("success"):
            result["fallback_ready"] = True
            result["message"] = f"{result['message']} — Backup ready: {backup_res['message']}"
    return result


def _parse_lb_listens(data: Dict[str, Any], provider_source: str = "listenbrainz") -> List[Dict[str, Any]]:
    listens = (data or {}).get("payload", {}).get("listens", [])
    results: List[Dict[str, Any]] = []
    for item in listens:
        meta = item.get("track_metadata", {})
        title = meta.get("track_name", "").strip()
        artist = meta.get("artist_name", "").strip()
        album = meta.get("release_name", "").strip()
        listened_at = int(item.get("listened_at", 0) or 0)
        info = meta.get("additional_info", {}) or {}
        if title and artist:
            results.append({
                "title": title, "artist": artist, "album": album, "uts": listened_at,
                "mbid": info.get("recording_mbid", "") or "",
                "artist_mbids": info.get("artist_mbids", []) or [],
                "release_mbid": info.get("release_mbid", "") or "",
                "provider": "listenbrainz", "provider_source": provider_source,
            })
    return results


def _parse_lb_top_artists(data: Dict[str, Any], count: int, provider_source: str = "listenbrainz") -> List[Dict[str, Any]]:
    artists = (data or {}).get("payload", {}).get("artists", [])
    results = []
    for idx, item in enumerate(artists, start=1):
        name = item.get("artist_name", "").strip()
        if not name:
            continue
        results.append({
            "artist": name, "playcount": int(item.get("listen_count", 0) or 0),
            "rank": idx, "mbid": item.get("artist_mbid", "") or "", "provider_source": provider_source,
        })
        if len(results) >= count:
            break
    return results


def get_user_listens(
    username: Optional[str] = None,
    count: int = 50,
    max_ts: Optional[int] = None,
    min_ts: Optional[int] = None,
    user_token: Optional[str] = None,
    use_cache: bool = True,
    server_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Fetches recent scrobbles via Primary -> Backup Mirror (Koito / custom LB) -> Local cache/Plex."""
    u = _get_configured_username(username)
    b_url, _, _ = listenbrainz_fallback.get_backup_config()
    resolved_base = listenbrainz_fallback.get_primary_server_url(server_url)
    custom_primary = listenbrainz_fallback.is_custom_primary_url(resolved_base)
    if not u and not b_url and not custom_primary:
        return []

    params: Dict[str, Any] = {"count": min(max(count, 1), 100)}
    if max_ts is not None:
        params["max_ts"] = int(max_ts)
    if min_ts is not None:
        params["min_ts"] = int(min_ts)

    endpoint = f"user/{urllib.parse.quote(u)}/listens" if u else ""
    primary_source = "listenbrainz"
    if custom_primary:
        primary_ok, primary_rows, primary_source, p_err = listenbrainz_fallback.fetch_server_listens(
            resolved_base, u, _get_configured_token(user_token), count=count, max_ts=max_ts, min_ts=min_ts,
            send_lb_fn=_send_lb_request, normalize_lb_fn=_parse_lb_listens, role="primary",
        )
        res = {"status": "healthy" if primary_ok else "error", "error": p_err}
    else:
        res = (
            _send_lb_request(endpoint, params=params, user_token=user_token,
                             cache_ttl=USER_TTL_SECONDS if use_cache else 0, base_url=resolved_base)
            if endpoint else {"success": False, "status": "unconfigured", "error": "No primary username"}
        )
        primary_ok = bool(res.get("success"))
        primary_rows = _parse_lb_listens(res.get("data", {})) if primary_ok else []
    if not primary_ok and (endpoint or custom_primary):
        logger.warning(f"ListenBrainz listens failed for '{u or resolved_base}': {res.get('error', 'unknown error')}")

    stale_key = f"{listenbrainz_fallback.host_cache_prefix(resolved_base)}|endpoint={endpoint}&{urllib.parse.urlencode(params)}" if endpoint else ""
    results = listenbrainz_fallback.resolve_listens_cascade(
        primary_ok=primary_ok, primary_listens=primary_rows,
        primary_status=str(res.get("status") or ""), primary_error=str(res.get("error") or ""),
        primary_url=resolved_base, username=u, count=count, max_ts=max_ts, min_ts=min_ts,
        send_lb_fn=_send_lb_request, normalize_lb_fn=_parse_lb_listens,
        stale_cache_fn=(lambda: _parse_lb_listens(_get_from_cache(stale_key, allow_expired=True) or {}, "local_cache")) if stale_key else None,
        allow_local_fallback=use_cache,
        primary_source=primary_source,
    )
    if results:
        logger.info(f"ListenBrainz: Ingested {len(results)} scrobbles ({results[0].get('provider_source', 'listenbrainz')}).")
    return results


def get_user_top_artists(
    username: Optional[str] = None,
    time_range: str = "this_week",
    count: int = 20,
    user_token: Optional[str] = None,
    server_url: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Fetches top artists over a window, cascading to backup mirror if primary fails or is empty."""
    u = _get_configured_username(username)
    b_url, _, _ = listenbrainz_fallback.get_backup_config()
    resolved_base = listenbrainz_fallback.get_primary_server_url(server_url)
    custom_primary = listenbrainz_fallback.is_custom_primary_url(resolved_base)
    if not u and not b_url and not custom_primary:
        return []

    valid_ranges = {"this_week", "this_month", "this_year", "all_time"}
    safe_range = time_range if time_range in valid_ranges else "this_week"
    if custom_primary:
        primary_ok, primary_rows, _ = listenbrainz_fallback.fetch_server_top_artists(
            resolved_base, u, _get_configured_token(user_token), time_range=safe_range, count=count,
            send_lb_fn=_send_lb_request, normalize_lb_fn=_parse_lb_top_artists, role="primary",
        )
    else:
        params: Dict[str, Any] = {"range": safe_range, "count": min(max(count, 5), 100)}
        res = (
            _send_lb_request(f"stats/user/{urllib.parse.quote(u)}/artists", params=params, user_token=user_token, cache_ttl=USER_TTL_SECONDS, base_url=resolved_base)
            if u else {"success": False}
        )
        primary_ok = bool(res.get("success"))
        primary_rows = _parse_lb_top_artists(res.get("data", {}), count) if primary_ok else []
    return listenbrainz_fallback.resolve_top_artists_cascade(
        primary_ok=primary_ok, primary_artists=primary_rows, username=u, time_range=safe_range,
        count=count, send_lb_fn=_send_lb_request, normalize_lb_fn=_parse_lb_top_artists,
    )


def get_user_feedback(
    username: Optional[str] = None,
    score: int = -1,
    count: int = 100,
    user_token: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches explicit user feedback from ListenBrainz:
      score = 1: Loved tracks
      score = -1: Hated tracks (critical for negative curation exclusion)
    Returns: [{'recording_mbid': '...', 'score': -1, 'created': 123456}]
    """
    u = _get_configured_username(username)
    if not u:
        return []

    params: Dict[str, Any] = {
        "score": 1 if score > 0 else -1,
        "count": min(max(count, 1), 100),
    }

    res = _send_lb_request(f"feedback/user/{urllib.parse.quote(u)}/get-feedback", params=params, user_token=user_token, cache_ttl=USER_TTL_SECONDS)
    if not res.get("success"):
        return []

    items = res.get("data", {}).get("feedback", [])
    feedback_list = []
    for it in items:
        mbid = it.get("recording_mbid")
        if mbid:
            feedback_list.append({
                "recording_mbid": mbid,
                "score": it.get("score", score),
                "created": it.get("created", 0),
            })
    return feedback_list


def get_cf_recording_recommendations(
    username: Optional[str] = None,
    count: int = 50,
    user_token: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Fetches open Collaborative Filtering recording recommendations for a user.
    Returns: [{'recording_mbid': '...', 'score': 0.0829}]
    """
    u = _get_configured_username(username)
    if not u:
        return []

    res = _send_lb_request(
        f"cf/recommendation/user/{urllib.parse.quote(u)}/recording",
        user_token=user_token,
        cache_ttl=GRAPH_TTL_SECONDS,
    )
    if not res.get("success"):
        return []

    mbids = res.get("data", {}).get("payload", {}).get("mbids", [])
    results = []
    for it in mbids:
        mbid = it.get("recording_mbid")
        if mbid:
            results.append({
                "recording_mbid": mbid,
                "score": float(it.get("score", 0.0) or 0.0),
            })
            if len(results) >= count:
                break
    return results
