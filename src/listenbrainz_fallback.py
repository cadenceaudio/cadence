"""
src/listenbrainz_fallback.py
Custom ListenBrainz server URLs, multi-tier fallback cascade (Primary -> Backup -> Cache/Plex),
and source provenance tracking. Stdlib-only.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.parse
from typing import Any, Callable, Dict, List, Optional, Tuple

import config
from core.atomic_io import atomic_write_text
from core.credential_vault import vault
import koito_adapter
import library_db
import logger as central_logger

logger = central_logger.get_logger("listenbrainz", category="LISTENBRAINZ")

DEFAULT_PRIMARY_URL = "https://api.listenbrainz.org/1/"

_server_mode_lock = threading.Lock()
_server_mode_cache: Dict[str, str] = {}

_provenance_lock = threading.Lock()
_last_provenance: Dict[str, Any] = {}


def _is_test_runner() -> bool:
    return (
        any(m in sys.modules for m in ("unittest", "pytest"))
        or os.environ.get("CADENCE_ENV", "").strip().lower() == "test"
    )


def _provenance_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "listenbrainz_provenance.json")


def normalize_server_root(url: Optional[str]) -> str:
    """Strips /apis/listenbrainz/1, /apis/web/v1, or /1 suffix to yield root server URL."""
    raw = (url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        scheme = "https" if "listenbrainz.org" in raw.lower() else "http"
        raw = f"{scheme}://{raw}"
    raw = raw.rstrip("/")
    for suffix in ("/apis/listenbrainz/1", "/apis/web/v1", "/1"):
        if raw.lower().endswith(suffix):
            return raw[: -len(suffix)]
    return raw


def normalize_lb_base_url(url: Optional[str], default: str = DEFAULT_PRIMARY_URL) -> str:
    """Normalizes a ListenBrainz v1 base URL with trailing slash."""
    raw = (url or "").strip()
    if not raw:
        return default
    if "://" not in raw:
        scheme = "https" if "listenbrainz.org" in raw.lower() else "http"
        raw = f"{scheme}://{raw}"
    parsed = urllib.parse.urlparse(raw)
    path = parsed.path.rstrip("/")
    if not path:
        path = "/1"
    return f"{parsed.scheme}://{parsed.netloc}{path}/"


def host_cache_prefix(base_url: str) -> str:
    """Returns a stable host+path prefix so primary and backup cache entries never collide."""
    parsed = urllib.parse.urlparse(normalize_lb_base_url(base_url))
    netloc = parsed.netloc.lower() or "default"
    path = parsed.path.rstrip("/")
    return f"host={netloc}{path}"


def get_primary_server_url(explicit_url: Optional[str] = None) -> str:
    raw = explicit_url if explicit_url is not None else config.get_config("LISTENBRAINZ_SERVER_URL", "")
    return normalize_lb_base_url(raw, default=DEFAULT_PRIMARY_URL)


def is_custom_primary_url(url: Optional[str] = None) -> bool:
    """True when primary ListenBrainz URL points to a non-default custom or Koito server."""
    return normalize_lb_base_url(url if url is not None else get_primary_server_url()) != DEFAULT_PRIMARY_URL


def is_known_koito(url: str) -> bool:
    root = normalize_server_root(url)
    with _server_mode_lock:
        return _server_mode_cache.get(root) == "koito"


def get_backup_config(
    explicit_url: Optional[str] = None,
    explicit_username: Optional[str] = None,
    explicit_token: Optional[str] = None,
) -> Tuple[str, str, str]:
    """Returns (backup_url, backup_username, backup_token) with vault lookup for the token."""
    raw_url = explicit_url if explicit_url is not None else config.get_config("LISTENBRAINZ_BACKUP_URL", "")
    backup_url = (raw_url or "").strip()

    if explicit_username is not None:
        backup_user = explicit_username.strip()
    else:
        backup_user = (
            config.get_config("LISTENBRAINZ_BACKUP_USERNAME", "")
            or config.get_config("LISTENBRAINZ_USERNAME", "")
        ).strip()

    if explicit_token is not None:
        backup_tok = explicit_token.strip()
    else:
        backup_tok = (vault.get_credential("LISTENBRAINZ_BACKUP_TOKEN") or "").strip()
        if not backup_tok:
            backup_tok = (config.get_config("LISTENBRAINZ_BACKUP_TOKEN", "") or "").strip()
    return backup_url, backup_user, backup_tok


def _stale_threshold_seconds() -> float:
    try:
        hours = max(1.0, float(config.get_config("SCROBBLE_STALE_HOURS", "24") or 24))
    except ValueError:
        hours = 24.0
    return hours * 3600.0


def record_provenance(
    provider_source: str,
    active_url: str,
    fallback_active: bool,
    fallback_reason: str = "",
    fallback_message: str = "",
) -> Dict[str, Any]:
    """Records which ListenBrainz source served the latest read for UI provenance."""
    entry = {
        "provider_source": provider_source,
        "active_url": active_url,
        "fallback_active": bool(fallback_active),
        "fallback_reason": fallback_reason,
        "fallback_message": fallback_message,
        "updated_at": time.time(),
    }
    with _provenance_lock:
        _last_provenance.clear()
        _last_provenance.update(entry)
    if not _is_test_runner():
        try:
            atomic_write_text(_provenance_path(), json.dumps(entry, indent=2))
        except OSError:
            pass
    return dict(entry)


def get_provenance() -> Dict[str, Any]:
    with _provenance_lock:
        if _last_provenance:
            return dict(_last_provenance)
    if not _is_test_runner():
        try:
            with open(_provenance_path(), "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {
        "provider_source": "listenbrainz",
        "active_url": get_primary_server_url(),
        "fallback_active": False,
        "fallback_reason": "",
        "fallback_message": "",
        "updated_at": 0.0,
    }


def reset_runtime_caches() -> None:
    """Clears in-memory server mode and provenance caches (intended for tests)."""
    with _server_mode_lock:
        _server_mode_cache.clear()
    with _provenance_lock:
        _last_provenance.clear()


def _local_plex_fallback_listens(count: int = 50) -> List[Dict[str, Any]]:
    """Tier 3: local SQLite Plex play_events fallback when Primary & Backup are unavailable."""
    try:
        db_path = config.get_active_db_path()
        if not db_path or not os.path.exists(db_path):
            return []
        conn = library_db.get_connection(db_path)
        try:
            rows = conn.execute(
                """
                SELECT COALESCE(t.title, '') AS title,
                       COALESCE(NULLIF(t.artist, ''), pe.artist) AS artist,
                       COALESCE(t.album, '') AS album,
                       pe.played_at AS played_at
                FROM play_events pe
                LEFT JOIN tracks t ON t.rating_key = pe.track_id
                WHERE pe.source = 'plex'
                ORDER BY pe.played_at DESC
                LIMIT ?;
                """,
                (max(1, int(count)),),
            ).fetchall()
        finally:
            conn.close()
    except Exception:
        return []
    out: List[Dict[str, Any]] = []
    for r in rows or []:
        title = str(r["title"] or "").strip()
        artist = str(r["artist"] or "").strip()
        if not title or not artist:
            continue
        out.append({
            "title": title,
            "artist": artist,
            "album": str(r["album"] or "").strip(),
            "uts": int(r["played_at"] or 0),
            "mbid": "",
            "artist_mbids": [],
            "release_mbid": "",
            "provider": "plex",
            "provider_source": "local_cache",
        })
    return out


def fetch_server_listens(
    server_url: str,
    username: str,
    token: str,
    count: int = 50,
    max_ts: Optional[int] = None,
    min_ts: Optional[int] = None,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], str], List[Dict[str, Any]]]] = None,
    role: str = "backup",
) -> Tuple[bool, List[Dict[str, Any]], str, str]:
    """Queries a custom or Koito server via LB v1 API first (if applicable) or Koito /apis/web/v1/listens."""
    root = normalize_server_root(server_url)
    lb_base = normalize_lb_base_url(server_url, default="")
    lb_src = "custom_primary" if role == "primary" else "custom_mirror"
    koito_src = "koito_primary" if role == "primary" else "koito_backup"
    with _server_mode_lock:
        known_mode = _server_mode_cache.get(root)

    if known_mode != "koito" and lb_base and send_lb_fn and normalize_lb_fn and username:
        params: Dict[str, Any] = {"count": min(max(count, 1), 100)}
        if max_ts is not None:
            params["max_ts"] = int(max_ts)
        if min_ts is not None:
            params["min_ts"] = int(min_ts)
        res = send_lb_fn(f"user/{urllib.parse.quote(username)}/listens", params=params, user_token=token, base_url=lb_base, max_retries=1)
        if res.get("success"):
            with _server_mode_lock:
                _server_mode_cache[root] = "lb"
            return True, normalize_lb_fn(res.get("data", {}), lb_src), lb_src, ""
        if res.get("status") != "not_found":
            return False, [], lb_src, res.get("error", res.get("status", f"{role}_failed"))

    koito_url = f"{root}/apis/web/v1/listens?period=all_time&limit={min(max(count, 1), 100)}"
    ok, payload, status, _ = koito_adapter.http_get_json(koito_url, token=token)
    if ok and isinstance(payload, dict):
        with _server_mode_lock:
            _server_mode_cache[root] = "koito"
        rows = koito_adapter.normalize_koito_listens(
            payload, max_ts=max_ts, min_ts=min_ts, count=count, provider_source=koito_src
        )
        return True, rows, koito_src, ""
    return False, [], koito_src, str(payload or status)


def fetch_backup_listens(
    backup_url: str,
    username: str,
    token: str,
    count: int = 50,
    max_ts: Optional[int] = None,
    min_ts: Optional[int] = None,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], str], List[Dict[str, Any]]]] = None,
) -> Tuple[bool, List[Dict[str, Any]], str, str]:
    return fetch_server_listens(
        backup_url, username, token, count=count, max_ts=max_ts, min_ts=min_ts,
        send_lb_fn=send_lb_fn, normalize_lb_fn=normalize_lb_fn, role="backup",
    )


def fetch_server_top_artists(
    server_url: str,
    username: str,
    token: str,
    time_range: str = "this_week",
    count: int = 20,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], int, str], List[Dict[str, Any]]]] = None,
    role: str = "backup",
) -> Tuple[bool, List[Dict[str, Any]], str]:
    root = normalize_server_root(server_url)
    lb_base = normalize_lb_base_url(server_url, default="")
    lb_src = "custom_primary" if role == "primary" else "custom_mirror"
    koito_src = "koito_primary" if role == "primary" else "koito_backup"
    with _server_mode_lock:
        known_mode = _server_mode_cache.get(root)

    if known_mode != "koito" and lb_base and send_lb_fn and normalize_lb_fn and username:
        res = send_lb_fn(
            f"stats/user/{urllib.parse.quote(username)}/artists",
            params={"range": time_range, "count": min(max(count, 5), 100)},
            user_token=token,
            base_url=lb_base,
            max_retries=1,
        )
        if res.get("success"):
            return True, normalize_lb_fn(res.get("data", {}), count, lb_src), lb_src

    period = koito_adapter.KOITO_PERIOD_MAP.get(time_range, "week")
    koito_url = f"{root}/apis/web/v1/top/artists?period={period}&limit={min(max(count, 5), 100)}"
    ok, payload, _, _ = koito_adapter.http_get_json(koito_url, token=token)
    if ok and isinstance(payload, dict):
        with _server_mode_lock:
            _server_mode_cache[root] = "koito"
        return True, koito_adapter.normalize_koito_top_artists(payload, count=count, provider_source=koito_src), koito_src
    return False, [], koito_src


def fetch_backup_top_artists(
    backup_url: str,
    username: str,
    token: str,
    time_range: str = "this_week",
    count: int = 20,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], int, str], List[Dict[str, Any]]]] = None,
) -> Tuple[bool, List[Dict[str, Any]], str]:
    return fetch_server_top_artists(
        backup_url, username, token, time_range=time_range, count=count,
        send_lb_fn=send_lb_fn, normalize_lb_fn=normalize_lb_fn, role="backup",
    )


def _test_custom_or_koito_connection(url: str, user: str, tok: str, role: str) -> Dict[str, Any]:
    root = normalize_server_root(url)
    lb_base = normalize_lb_base_url(url, default="")
    token_valid = False
    latency_ms = 0
    role_noun = "primary server" if role == "primary" else "backup mirror"

    if tok:
        tok_candidates = (
            (f"{lb_base}validate-token", f"{root}/apis/listenbrainz/1/validate-token")
            if url.rstrip("/").endswith("/1")
            else (f"{root}/apis/listenbrainz/1/validate-token", f"{lb_base}validate-token")
        )
        for tok_url in tok_candidates:
            ok, data, status, ms = koito_adapter.http_get_json(tok_url, token=tok)
            if ok and isinstance(data, dict) and data.get("valid"):
                token_valid = True
                latency_ms = ms
                user = data.get("user_name") or user
                break
            if status == "http_401":
                return {"success": False, "status": "invalid_token", "message": f"{role_noun.capitalize()} rejected token (HTTP 401)."}

    ok, listens, source, err = fetch_server_listens(url, user, tok, count=1, role=role)
    if ok:
        is_koito = source in ("koito_primary", "koito_backup")
        kind_label = f"Koito {role_noun}" if is_koito else f"ListenBrainz {role_noun}"
        auth_note = " (token validated)" if token_valid else ""
        if role == "primary":
            record_provenance(source, url, False)
        return {
            "success": True, "status": "healthy", "mode": source, "authenticated": token_valid,
            "username": user, "latency_ms": latency_ms, "sample_count": len(listens),
            "message": f"Connected to {kind_label}{auth_note}",
        }
    return {"success": False, "status": "error", "message": f"{role_noun.capitalize()} unreachable: {err or 'check URL'}"}


def test_backup_connection(
    backup_url: Optional[str] = None,
    username: Optional[str] = None,
    user_token: Optional[str] = None,
) -> Dict[str, Any]:
    """Tests connectivity against a Koito or ListenBrainz-compatible backup server."""
    url, user, tok = get_backup_config(backup_url, username, user_token)
    if not url:
        return {"success": False, "status": "unconfigured", "message": "Backup server URL not configured."}
    return _test_custom_or_koito_connection(url, user, tok, role="backup")


def test_custom_primary_connection(
    server_url: str,
    username: str = "",
    user_token: str = "",
) -> Dict[str, Any]:
    """Tests connectivity against a custom ListenBrainz or Koito primary server."""
    return _test_custom_or_koito_connection(server_url, username, user_token, role="primary")


def resolve_listens_cascade(
    primary_ok: bool,
    primary_listens: List[Dict[str, Any]],
    primary_status: str,
    primary_error: str,
    primary_url: str,
    username: str,
    count: int = 50,
    max_ts: Optional[int] = None,
    min_ts: Optional[int] = None,
    backup_url: Optional[str] = None,
    backup_username: Optional[str] = None,
    backup_token: Optional[str] = None,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], str], List[Dict[str, Any]]]] = None,
    stale_cache_fn: Optional[Callable[[], Optional[List[Dict[str, Any]]]]] = None,
    allow_local_fallback: bool = True,
    primary_source: str = "listenbrainz",
) -> List[Dict[str, Any]]:
    """Resolves Tier 1 (Primary) -> Tier 2 (Backup Mirror on error/empty/stale) -> Tier 3 (Cache/Plex)."""
    b_url, b_user, b_tok = get_backup_config(backup_url, backup_username, backup_token)
    primary_newest = max((int(r.get("uts") or 0) for r in primary_listens), default=0)
    stale_limit = _stale_threshold_seconds()
    is_stale = bool(primary_ok and primary_listens and primary_newest > 0 and (time.time() - primary_newest) > stale_limit)

    if primary_ok and primary_listens and not is_stale:
        record_provenance(primary_source, primary_url, False)
        return primary_listens

    if b_url:
        b_ok, b_listens, b_source, b_err = fetch_backup_listens(
            b_url, b_user or username, b_tok, count=count, max_ts=max_ts, min_ts=min_ts,
            send_lb_fn=send_lb_fn, normalize_lb_fn=normalize_lb_fn,
        )
        b_newest = max((int(r.get("uts") or 0) for r in b_listens), default=0)
        if b_ok and (not primary_ok or not primary_listens or b_newest > primary_newest):
            if not primary_ok:
                reason = primary_status or "primary_error"
                msg = f"Primary server failed ({primary_error or reason}); serving from {b_source}."
            elif not primary_listens:
                reason = "primary_empty"
                msg = f"Primary server returned no listens; serving from {b_source}."
            else:
                lag_h = max(1, int((time.time() - primary_newest) / 3600))
                reason = "primary_stale"
                msg = f"Primary server stale ({lag_h}h since newest listen); serving fresher data from {b_source}."
            logger.info(f"[LISTENBRAINZ] Fallback active ({reason}): {msg}")
            record_provenance(b_source, b_url, True, reason, msg)
            return b_listens

    if primary_ok and primary_listens:
        record_provenance(primary_source, primary_url, False)
        return primary_listens

    if allow_local_fallback and stale_cache_fn:
        cached_rows = stale_cache_fn()
        if cached_rows:
            record_provenance("local_cache", primary_url, True, "stale_cache", "Serving stale local SQLite cache because servers are unreachable.")
            return cached_rows

    if allow_local_fallback:
        plex_rows = _local_plex_fallback_listens(count=count)
        if plex_rows:
            record_provenance("local_cache", "plex_local", True, "plex_history", "Serving local Plex play history because scrobble servers are unreachable.")
            return plex_rows

    return []


def resolve_top_artists_cascade(
    primary_ok: bool,
    primary_artists: List[Dict[str, Any]],
    username: str,
    time_range: str = "this_week",
    count: int = 20,
    send_lb_fn: Optional[Callable[..., Dict[str, Any]]] = None,
    normalize_lb_fn: Optional[Callable[[Dict[str, Any], int, str], List[Dict[str, Any]]]] = None,
) -> List[Dict[str, Any]]:
    """Resolves top artists across Primary -> Backup Mirror (Koito / custom LB)."""
    if primary_ok and primary_artists:
        return primary_artists
    b_url, b_user, b_tok = get_backup_config()
    if b_url:
        b_ok, b_artists, _ = fetch_backup_top_artists(
            b_url, b_user or username, b_tok, time_range=time_range, count=count,
            send_lb_fn=send_lb_fn, normalize_lb_fn=normalize_lb_fn,
        )
        if b_ok and b_artists:
            return b_artists
    return primary_artists if primary_ok else []
