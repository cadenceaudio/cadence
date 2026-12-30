"""
src/dj/audiomuse_client.py
Client for AudioMuse-AI self-hosted acoustic vector and sonic analysis service.
Provides sonic similarity queries, CLAP semantic retrieval, and health diagnostics.
Handles offline states and missing configuration gracefully with zero disruption.
"""
from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from core import tls_policy
import logger as central_logger
from dj import audiomuse_poll_backoff
logger = central_logger.get_logger("audiomuse", category="AUDIOMUSE")


def _get_settings(base_url: Optional[str] = None, token: Optional[str] = None) -> Tuple[str, str, bool]:
    """Resolves AudioMuse-AI URL, token, and enabled status from config or parameters."""
    try:
        import config
        resolved_url = (base_url or getattr(config, "AUDIOMUSE_URL", "")).rstrip("/")
        resolved_token = token if token is not None else getattr(config, "AUDIOMUSE_TOKEN", "")
        resolved_enabled = getattr(config, "AUDIOMUSE_ENABLED", False)
        return resolved_url, resolved_token, resolved_enabled
    except Exception:
        resolved_url = (base_url or "").rstrip("/")
        resolved_token = token or ""
        resolved_enabled = False
        return resolved_url, resolved_token, resolved_enabled


def check_audiomuse_health(base_url: Optional[str] = None, token: Optional[str] = None, timeout: float = 3.0) -> Dict[str, Any]:
    """
    Checks connectivity and authentication status of the AudioMuse-AI instance.
    Returns structured health dictionary:
      status: "ok" | "unconfigured" | "error"
      latency_ms: integer milliseconds or None
      message: human-readable description
      hint: actionable guidance for errors
    """
    url, tok, enabled = _get_settings(base_url, token)

    if not url:
        return {
            "status": "unconfigured",
            "latency_ms": None,
            "message": "AudioMuse-AI URL is not configured.",
            "hint": "Set AUDIOMUSE_URL in credentials.env (e.g. http://audiomuse.local:8000).",
        }

    start = time.monotonic()
    health_url = f"{url}/api/health"
    health_headers = {"Accept": "application/json", "User-Agent": "Cadence/1.0.4"}
    if tok:
        health_headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(health_url, headers=health_headers, method="GET")

    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            latency = round((time.monotonic() - start) * 1000)
            raw = resp.read().decode("utf-8")
            data = json.loads(raw) if raw else {}
            status_val = data.get("status", "ok")

            # If token is provided, test authenticated endpoint to verify token validity
            auth_msg = ""
            if tok:
                auth_ok, auth_err = _verify_token(url, tok, timeout=timeout)
                if not auth_ok:
                    return {
                        "status": "error",
                        "latency_ms": latency,
                        "message": f"Connected to AudioMuse-AI, but API token failed: {auth_err}",
                        "hint": "Verify AUDIOMUSE_TOKEN in credentials.env matches your AudioMuse API token.",
                    }
                auth_msg = " (Authenticated)"
            else:
                auth_msg = " (No token configured)"

            return {
                "status": "ok",
                "latency_ms": latency,
                "message": f"AudioMuse-AI healthy{auth_msg}",
                "hint": f"Server status: {status_val}",
            }
    except urllib.error.HTTPError as e:
        latency = round((time.monotonic() - start) * 1000)
        hint = "Check AudioMuse-AI server configuration."
        if e.code == 401:
            hint = "API Token is invalid or missing. Update AUDIOMUSE_TOKEN in credentials.env."
        elif e.code == 404:
            hint = "AudioMuse-AI is reachable but /api/health returned 404. Verify server version."
        return {
            "status": "error",
            "latency_ms": latency,
            "message": f"HTTP {e.code}: {e.reason}",
            "hint": hint,
        }
    except urllib.error.URLError as e:
        err_str = str(e.reason) if hasattr(e, "reason") else str(e)
        hint = "AudioMuse-AI appears offline. Verify host IP, port 8000, and network connectivity."
        if "Connection refused" in err_str:
            hint = "Connection refused: AudioMuse-AI is not running on configured port or host."
        elif "timed out" in err_str.lower():
            hint = f"Connection timed out after {timeout}s. Check LAN routing or firewall."
        return {
            "status": "error",
            "latency_ms": None,
            "message": f"Connection failed: {err_str}",
            "hint": hint,
        }
    except Exception as e:
        return {
            "status": "error",
            "latency_ms": None,
            "message": str(e),
            "hint": "Unexpected error connecting to AudioMuse-AI.",
        }


def _verify_token(base_url: str, token: str, timeout: float = 3.0) -> Tuple[bool, str]:
    """Tests token authorization against /api/similar_tracks with a dummy query."""
    test_url = f"{base_url}/api/similar_tracks?item_id=0&n=1"
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Cadence/1.0.4",
    }
    req = urllib.request.Request(test_url, headers=headers, method="GET")
    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            return True, "OK"
    except urllib.error.HTTPError as e:
        # A 404 or empty result means auth succeeded (endpoint found item not in DB)
        # Only 401/403 indicate token rejection
        if e.code in (401, 403):
            return False, f"HTTP {e.code} Unauthorized"
        return True, f"HTTP {e.code}"
    except Exception as e:
        # Network errors already caught by primary health check
        return True, "Verified"


def get_sonically_similar_tracks(
    rating_key: int | str,
    limit: int = 10,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
    timeout: float = 3.5,
) -> List[int]:
    """
    Queries AudioMuse-AI for sonically similar tracks given a seed ratingKey.
    Returns a list of integer ratingKeys.
    Returns [] on any failure, network error, or missing track without raising exceptions.
    """
    url, tok, enabled = _get_settings(base_url, token)

    if not url:
        return []

    query_params = urllib.parse.urlencode({
        "item_id": str(rating_key),
        "n": str(max(1, limit)),
        "eliminate_duplicates": "true",
    })
    full_url = f"{url}/api/similar_tracks?{query_params}"

    headers = {
        "Accept": "application/json",
        "User-Agent": "Cadence/1.0.4",
    }
    if tok:
        headers["Authorization"] = f"Bearer {tok}"

    req = urllib.request.Request(full_url, headers=headers, method="GET")

    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            if resp.status != 200:
                return []
            raw = resp.read().decode("utf-8")
            if not raw:
                return []
            payload = json.loads(raw)
            return _extract_rating_keys(payload)
    except urllib.error.HTTPError as e:
        logger.debug("AudioMuse-AI similar_tracks HTTP error for track %s: %s %s", rating_key, e.code, e.reason)
        return []
    except Exception as e:
        logger.debug("AudioMuse-AI query failed for track %s: %s", rating_key, e)
        return []


def _extract_rating_keys(payload: Any) -> List[int]:
    """
    Extracts integer rating keys from various potential AudioMuse-AI response formats:
    - List of ints or numeric strings: [123, 456]
    - List of track dicts: [{"id": 123}, {"item_id": "456"}, {"ratingKey": 789}]
    - Wrapped dict: {"tracks": [...]} or {"results": [...]} or {"data": [...]}
    """
    items: List[Any] = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for candidate_key in ("tracks", "results", "data", "items", "similar_tracks"):
            if candidate_key in payload and isinstance(payload[candidate_key], list):
                items = payload[candidate_key]
                break
        if not items and "id" in payload:
            items = [payload]

    keys: List[int] = []
    for item in items:
        rk: Optional[int] = None
        if isinstance(item, (int, float)):
            rk = int(item)
        elif isinstance(item, str) and item.isdigit():
            rk = int(item)
        elif isinstance(item, dict):
            for id_field in ("item_id", "ratingKey", "rating_key", "id", "track_id"):
                val = item.get(id_field)
                if val is not None:
                    try:
                        rk = int(val)
                        break
                    except (ValueError, TypeError):
                        pass
        if rk is not None and rk > 0 and rk not in keys:
            keys.append(rk)

    return keys


def is_audiomuse_available(base_url: Optional[str] = None, token: Optional[str] = None) -> bool:
    """Convenience helper to check if AudioMuse-AI is reachable and responding."""
    res = check_audiomuse_health(base_url=base_url, token=token, timeout=1.5)
    return res.get("status") == "ok"


def get_audiomuse_status(
    base_url: Optional[str] = None,
    token: Optional[str] = None,
    timeout: float = 3.5,
    force: bool = False,
) -> Dict[str, Any]:
    """Queries AudioMuse-AI health, task activity (with idle backoff), and auth state."""
    url, tok, enabled = _get_settings(base_url, token)
    if not force and url:
        cached = audiomuse_poll_backoff.get_cached_idle_status(url, bool(tok))
        if cached is not None:
            return cached

    health = check_audiomuse_health(base_url=url, token=tok, timeout=timeout)
    if health.get("status") != "ok":
        res = {
            "status": health.get("status", "error"),
            "health": health,
            "is_scanning": False,
            "progress_pct": None,
            "processed_items": None,
            "total_items": None,
            "task_name": None,
            "auth_error": False,
            "summary": health.get("message", "AudioMuse-AI offline or unavailable"),
        }
        if url:
            audiomuse_poll_backoff.record_poll_result(url, bool(tok), res)
        return res

    if not tok:
        return {
            "status": "ok",
            "health": health,
            "is_scanning": False,
            "progress_pct": None,
            "processed_items": None,
            "total_items": None,
            "task_name": None,
            "auth_error": False,
            "summary": "Online (Enter API Token to monitor scan progress & coverage)",
        }

    headers = {"Accept": "application/json", "Authorization": f"Bearer {tok}", "User-Agent": "Cadence/1.0.4"}
    is_scanning, auth_error = False, False
    progress_pct = processed_items = total_items = task_name = status_msg = None
    summary = "Online • Idle"

    try:
        req = urllib.request.Request(f"{url}/api/active_tasks", headers=headers, method="GET")
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            if resp.status == 200:
                raw = resp.read().decode("utf-8")
                data = json.loads(raw) if raw else {}
                tasks = data if isinstance(data, list) else (data.get("tasks") or data.get("active_tasks") or data.get("data") or ([data] if isinstance(data, dict) and "status" in data else []))
                for t in tasks:
                    if isinstance(t, dict) and str(t.get("status", "")).lower() in ("running", "active", "in_progress", "scanning"):
                        is_scanning = True
                        task_name = t.get("task_type") or t.get("task_name") or t.get("name") or "Analysis"
                        if "progress" in t:
                            try:
                                progress_pct = round(float(t["progress"]), 1)
                            except Exception:
                                pass
                        details = t.get("details", {})
                        if isinstance(details, dict):
                            processed_items = details.get("tracks_analyzed")
                            status_msg = details.get("status_message") or details.get("message")
                        if processed_items is None and ("current" in t or "processed" in t or "current_item" in t):
                            processed_items = t.get("current") or t.get("processed") or t.get("current_item")
                        if "total" in t or "total_items" in t:
                            total_items = t.get("total") or t.get("total_items")
                        break
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            auth_error = True
            summary = f"Online (API Token rejected — HTTP {e.code}; check AUDIOMUSE_TOKEN)"
        logger.debug("Failed querying /api/active_tasks: %s", e)
    except Exception as e:
        logger.debug("Failed querying /api/active_tasks: %s", e)

    if not is_scanning and not auth_error:
        try:
            req = urllib.request.Request(f"{url}/api/last_task", headers=headers, method="GET")
            with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
                if resp.status == 200:
                    raw = resp.read().decode("utf-8")
                    last_t = json.loads(raw) if raw else {}
                    if isinstance(last_t, dict) and last_t:
                        t_name = last_t.get("task_name") or last_t.get("name") or last_t.get("type")
                        t_st = last_t.get("status", "completed")
                        t_total = last_t.get("total") or last_t.get("total_items") or last_t.get("processed")
                        if t_total:
                            summary = f"Idle • Last task '{t_name or 'Analysis'}' finished ({t_total} tracks)"
                        elif t_name:
                            summary = f"Idle • Last task '{t_name}' ({t_st})"
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                auth_error = True
                summary = f"Online (API Token rejected — HTTP {e.code}; check AUDIOMUSE_TOKEN)"
            logger.debug("Failed querying /api/last_task: %s", e)
        except Exception as e:
            logger.debug("Failed querying /api/last_task: %s", e)

    if is_scanning:
        pct_str = f"{progress_pct:.1f}%" if progress_pct is not None else "scanning"
        details_str = f" • {processed_items:,} tracks analyzed" if processed_items is not None else ""
        if status_msg:
            details_str += f" ({status_msg})"
        summary = f"Analyzing: {task_name or 'Library'} • {pct_str}{details_str}"

    res = {
        "status": "ok",
        "health": health,
        "is_scanning": is_scanning,
        "progress_pct": progress_pct,
        "processed_items": processed_items,
        "total_items": total_items,
        "task_name": task_name,
        "auth_error": auth_error,
        "summary": summary,
    }
    audiomuse_poll_backoff.record_poll_result(url, bool(tok), res)
    return res


def _request_json(
    endpoint: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 4.0,
) -> Optional[Any]:
    """Helper to query AudioMuse-AI JSON endpoints with authentication and error suppression."""
    url, tok, enabled = _get_settings()
    if not url:
        return None
    full_url = f"{url}{endpoint}"
    headers = {"Accept": "application/json", "User-Agent": "Cadence/1.4.3"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if tok:
        headers["Authorization"] = f"Bearer {tok}"
    req = urllib.request.Request(full_url, data=data, headers=headers, method=method)
    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            if resp.status == 200:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw else None
    except Exception as e:
        logger.debug("AudioMuse-AI %s %s error: %s", method, endpoint, e)
    return None


def search_clap_semantic(query: str, limit: int = 50) -> List[Dict[str, Any]]:
    """Performs zero-shot natural-language audio search using 512-d CLAP embeddings."""
    res = _request_json("/api/clap/search", method="POST", payload={"query": query, "limit": limit}, timeout=6.0)
    if isinstance(res, dict) and "results" in res and isinstance(res["results"], list):
        return res["results"]
    return []


def get_hyperbolic_similar(
    rating_key: int | str,
    mode: str = "similar",
    limit: int = 20,
    radial_spread: float = 0.5,
) -> List[Dict[str, Any]]:
    """Queries Sonic Depth on the Poincaré ball ('roots' inward, 'niche' outward, or 'similar')."""
    payload = {"item_id": str(rating_key), "mode": mode, "limit": limit, "radial_spread": radial_spread}
    res = _request_json("/api/hyperbolic/similar", method="POST", payload=payload, timeout=6.0)
    if isinstance(res, dict) and "results" in res and isinstance(res["results"], list):
        return res["results"]
    return []


def find_sonic_path(
    start_song_id: Optional[int | str] = None,
    end_song_id: Optional[int | str] = None,
    start_mood: Optional[str] = None,
    end_mood: Optional[str] = None,
    max_steps: int = 10,
    path_space: str = "euclidean",
) -> List[Dict[str, Any]]:
    """Finds a step-by-step acoustic transition path between two songs or between a song and a mood."""
    params: Dict[str, str] = {
        "max_steps": str(max(2, max_steps)),
        "path_fix_size": "true",
        "path_space": path_space,
    }
    if start_song_id:
        params["start_song_id"] = str(start_song_id)
    elif start_mood:
        params["start_mood"] = start_mood
    if end_song_id:
        params["end_song_id"] = str(end_song_id)
    elif end_mood:
        params["end_mood"] = end_mood
    qs = urllib.parse.urlencode(params)
    res = _request_json(f"/api/find_path?{qs}", method="GET", timeout=8.0)
    if isinstance(res, dict) and "path" in res and isinstance(res["path"], list):
        return res["path"]
    return []


def find_hyperbolic_journey(
    start_song_id: int | str,
    end_song_id: int | str,
    length: int = 10,
    ancestry_dive: float = 0.3,
) -> Dict[str, Any]:
    """Computes a Shared Roots Journey dipping toward the lowest-common-ancestor genre apex."""
    payload = {
        "start_item_id": str(start_song_id),
        "end_item_id": str(end_song_id),
        "length": max(3, length),
        "ancestry_dive": max(0.0, min(0.95, ancestry_dive)),
    }
    res = _request_json("/api/hyperbolic/journey", method="POST", payload=payload, timeout=8.0)
    return res if isinstance(res, dict) else {}


def get_acoustic_similar_artists(artist_name: str, limit: int = 15) -> List[Dict[str, Any]]:
    """Discovers Acoustic Twins using Gaussian Mixture Model divergence."""
    qs = urllib.parse.urlencode({"artist": artist_name, "n": str(max(1, limit))})
    res = _request_json(f"/api/similar_artists?{qs}", method="GET", timeout=5.0)
    return res if isinstance(res, list) else []


def get_dashboard_summary() -> Dict[str, Any]:
    """Retrieves full AudioMuse-AI catalog coverage and tempo/mood profiling metrics."""
    res = _request_json("/api/dashboard/summary", method="GET", timeout=4.0)
    return res.get("content", {}) if isinstance(res, dict) else {}


def search_tracks_autocomplete(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """Instant track search autocomplete via AudioMuse."""
    qs = urllib.parse.urlencode({"search_query": query, "end": str(max(1, limit))})
    res = _request_json(f"/api/search_tracks?{qs}", method="GET", timeout=4.0)
    return res if isinstance(res, list) else []

