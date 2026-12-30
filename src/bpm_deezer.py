"""
src/bpm_deezer.py
Isolated, optional Deezer Public API BPM fallback (`api.deezer.com`).
Designed to be completely self-contained and easily removable without touching core code.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

import config
from core.atomic_io import atomic_write_json
import logger as central_logger

logger = central_logger.get_logger("bpm_deezer", category="BPM")

DEEZER_BASE_URL = "https://api.deezer.com"
HEALTH_FILENAME = "deezer_bpm_health.json"
SHORT_COOLDOWN_S = 3600
LONG_COOLDOWN_S = 86400
_REMIX_WORDS = ("remix", "mix", "edit", "version", "live", "acoustic", "instrumental", "demo", "dub")


def is_enabled() -> bool:
    return str(config.get_config("ENABLE_DEEZER_BPM", "true") or "true").strip().lower() in ("true", "1", "yes")


def _health_path() -> str:
    return os.path.join(config.APP_SUPPORT_CACHE_DIR, HEALTH_FILENAME)


def _default_health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "last_error_kind": "",
        "last_error_detail": "",
        "consecutive_failures": 0,
        "cooldown_until_epoch": 0,
        "last_logged_epoch": 0,
        "needs_attention": False,
        "lifetime_hits": 0,
        "lifetime_zero_bpm": 0,
        "lifetime_errors": 0,
    }


def get_health() -> Dict[str, Any]:
    path = _health_path()
    base = _default_health()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                base.update(loaded)
        except (OSError, ValueError):
            pass
    now = int(time.time())
    if base.get("status") == "tripped" and now >= int(base.get("cooldown_until_epoch") or 0):
        base["status"] = "degraded"
    return base


def _save_health(health: Dict[str, Any]) -> None:
    try:
        atomic_write_json(_health_path(), health)
    except OSError:
        pass


def _record_failure(health: Dict[str, Any], kind: str, detail: str, hard_trip: bool = False) -> None:
    now = int(time.time())
    prev_status = health.get("status", "ok")
    health["consecutive_failures"] = int(health.get("consecutive_failures") or 0) + 1
    health["lifetime_errors"] = int(health.get("lifetime_errors") or 0) + 1
    health["last_error_kind"] = kind
    health["last_error_detail"] = detail[:200]

    if hard_trip:
        health["status"] = "tripped"
        health["cooldown_until_epoch"] = now + LONG_COOLDOWN_S
        health["needs_attention"] = True
    elif health["consecutive_failures"] >= 3:
        health["status"] = "tripped"
        health["cooldown_until_epoch"] = now + SHORT_COOLDOWN_S
    else:
        health["status"] = "degraded"

    should_log = (
        (health["status"] == "tripped" and prev_status != "tripped")
        or (now - int(health.get("last_logged_epoch") or 0) >= LONG_COOLDOWN_S)
    )
    if should_log and health["status"] == "tripped":
        health["last_logged_epoch"] = now
        logger.warning(
            "Deezer BPM fallback paused (%s): %s. Investigate or remove src/bpm_deezer.py if persistent.",
            kind,
            detail[:160],
        )
    _save_health(health)


def _record_success(health: Dict[str, Any], got_bpm: bool) -> None:
    health["status"] = "ok"
    health["consecutive_failures"] = 0
    health["cooldown_until_epoch"] = 0
    health["needs_attention"] = False
    if got_bpm:
        health["lifetime_hits"] = int(health.get("lifetime_hits") or 0) + 1
    else:
        health["lifetime_zero_bpm"] = int(health.get("lifetime_zero_bpm") or 0) + 1
    _save_health(health)


def _norm_text(raw: str) -> str:
    txt = str(raw or "").lower()
    txt = re.sub(r"[^a-z0-9]+", " ", txt).strip()
    return txt


def _strip_parens(raw: str) -> str:
    return re.sub(r"\s*[\(\[].*?[\)\]]", "", str(raw or "")).strip()


def _remix_flags(raw: str) -> Tuple[str, ...]:
    low = str(raw or "").lower()
    return tuple(w for w in _REMIX_WORDS if re.search(rf"\b{w}\b", low))


def _matches_track(local: Dict[str, Any], item: Dict[str, Any]) -> bool:
    l_art = _norm_text(local.get("artist") or "")
    r_art = _norm_text((item.get("artist") or {}).get("name") or "")
    if not l_art or not r_art or (l_art != r_art and l_art not in r_art and r_art not in l_art):
        return False

    l_title_raw = str(local.get("title") or "")
    r_title_raw = str(item.get("title") or "")
    if _remix_flags(l_title_raw) != _remix_flags(r_title_raw):
        return False

    l_base = _norm_text(_strip_parens(l_title_raw))
    r_base = _norm_text(_strip_parens(r_title_raw))
    if not l_base or not r_base or l_base != r_base:
        return False

    l_dur_ms = int(local.get("duration_ms") or 0)
    r_dur_s = int(item.get("duration") or 0)
    if l_dur_ms > 0 and r_dur_s > 0 and abs((l_dur_ms / 1000.0) - r_dur_s) > 12.0:
        return False
    return True


def _default_fetch_json(url: str, timeout: float = 2.5) -> Tuple[int, Any]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Cadence/1.28"}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return resp.status, json.loads(raw) if raw else {}


def _sanitize_bpm(val: Any) -> Optional[float]:
    try:
        b = float(val)
    except (TypeError, ValueError):
        return None
    return round(b, 2) if 40.0 <= b <= 240.0 else None


def lookup_tracks_lazy(
    tracks: List[Dict[str, Any]],
    max_items: int = 20,
    budget_s: float = 3.5,
    fetch_json_fn: Optional[Callable[[str, float], Tuple[int, Any]]] = None,
) -> Dict[int, Optional[float]]:
    """Queries Deezer for tracks missing BPM; returns {rating_key: bpm_or_None}. Never raises."""
    if not tracks or not is_enabled():
        return {}
    if fetch_json_fn is None and str(os.environ.get("CADENCE_ENV", "")).strip().lower() == "test":
        return {}

    health = get_health()
    now = int(time.time())
    if health.get("status") == "tripped" and now < int(health.get("cooldown_until_epoch") or 0):
        return {}

    fetcher = fetch_json_fn or _default_fetch_json
    deadline = time.monotonic() + max(0.2, budget_s)
    results: Dict[int, Optional[float]] = {}

    for trk in tracks[:max(1, max_items)]:
        if time.monotonic() >= deadline:
            break
        rk = trk.get("rating_key")
        if rk is None:
            continue
        rk_int = int(rk)
        artist = str(trk.get("artist") or "").strip()
        title = _strip_parens(str(trk.get("title") or "")).strip()
        if not artist or not title:
            continue
        q = urllib.parse.urlencode({"q": f"{artist} {title}", "limit": 3})
        try:
            _, search_data = fetcher(f"{DEEZER_BASE_URL}/search?{q}", min(2.0, max(0.3, deadline - time.monotonic())))
            if not isinstance(search_data, dict) or "data" not in search_data or not isinstance(search_data["data"], list):
                _record_failure(health, "schema_changed", "Missing 'data' list on /search", hard_trip=True)
                break
            match = next((it for it in search_data["data"] if isinstance(it, dict) and _matches_track(trk, it)), None)
            if not match or not match.get("id"):
                _record_success(health, got_bpm=False)
                results[rk_int] = None
                continue
            _, det = fetcher(f"{DEEZER_BASE_URL}/track/{match['id']}", min(2.0, max(0.3, deadline - time.monotonic())))
            if not isinstance(det, dict) or ("bpm" not in det and "duration" not in det):
                _record_failure(health, "schema_changed", "Unexpected /track payload schema", hard_trip=True)
                break
            bpm_val = _sanitize_bpm(det.get("bpm"))
            _record_success(health, got_bpm=bpm_val is not None)
            results[rk_int] = bpm_val
        except urllib.error.HTTPError as exc:
            hard = exc.code in (401, 403)
            kind = "http_403_blocked" if hard else ("http_429" if exc.code == 429 else f"http_{exc.code}")
            _record_failure(health, kind, f"HTTP {exc.code}: {exc.reason}", hard_trip=hard)
            if health.get("status") == "tripped":
                break
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            _record_failure(health, "network_unreachable", str(exc), hard_trip=False)
            if health.get("status") == "tripped":
                break
        except Exception as exc:
            _record_failure(health, "unexpected_error", str(exc), hard_trip=False)
            if health.get("status") == "tripped":
                break

    return results
