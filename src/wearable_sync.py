"""src/wearable_sync.py
Automatic pre-curation refresh for Oura Ring, WHOOP, and Hevy telemetry.
Supports both age-based refresh (`max_age_hours`) with retry throttling and explicit
`force=True` refreshes immediately before auto-curation runs. Never raises.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, Optional

import config
import hevy_bridge
import logger as central_logger
import oura_client
import oura_telemetry
import whoop_client
import whoop_telemetry

logger = central_logger.get_logger("wearable_sync", category="SIGNALS")

DEFAULT_MAX_AGE_HOURS = 4.0
_MIN_RETRY_INTERVAL_S = 1800.0
_LAST_ATTEMPT: Dict[str, float] = {}
_REAL_OURA_CLIENT = oura_client.OuraClient
_REAL_WHOOP_CLIENT = whoop_client.WhoopClient


def reset_sync_throttle() -> None:
    """Clears the in-process wearable sync retry cooldown (used in unit tests)."""
    _LAST_ATTEMPT.clear()


def _is_mock_obj(obj: Any) -> bool:
    return any(cls.__module__.startswith("unittest.mock") for cls in type(obj).__mro__)


def _is_unmocked_test_client(client_cls: Any, real_cls: Any) -> bool:
    if os.environ.get("CADENCE_ENV") != "test":
        return False
    return client_cls is real_cls and not _is_mock_obj(getattr(client_cls, "sync_to_disk", None))


def _is_provider_enabled(name: str) -> bool:
    if name == "oura":
        return str(config.get_config("ENABLE_OURA", "true") or "true").strip().lower() in ("true", "1", "yes")
    if name == "whoop":
        raw = str(config.get_config("ENABLE_WHOOP", "") or "").strip().lower()
        return raw not in ("false", "0", "no", "off")
    return True


def _needs_refresh(telemetry: Optional[Dict[str, Any]], max_age_hours: float) -> bool:
    if not telemetry:
        return True
    if bool(telemetry.get("is_stale")):
        return True
    age_h = telemetry.get("source_age_hours")
    if age_h is None:
        return True
    try:
        return float(age_h) > max_age_hours
    except (TypeError, ValueError):
        return True


def _sync_provider(
    name: str,
    load_fn: Any,
    client_cls: Any,
    real_cls: Any,
    max_age_hours: float,
    force: bool,
    min_retry_s: float,
) -> str:
    if not _is_provider_enabled(name):
        return "disabled"
    now_m = time.monotonic()
    last = _LAST_ATTEMPT.get(name)
    if not force and last is not None and (now_m - last) < min_retry_s:
        return "throttled"
    try:
        client = client_cls()
        if not client.is_configured():
            return "not_configured"
        if _is_unmocked_test_client(client_cls, real_cls):
            return "skipped_test_offline"
        telemetry = load_fn()
        if not force and not _needs_refresh(telemetry, max_age_hours):
            return "fresh"
        _LAST_ATTEMPT[name] = now_m
        client.sync_to_disk(days=14)
        logger.info(f"[WEARABLE] Auto-synced {name} telemetry before curation.")
        return "synced"
    except Exception as e:
        _LAST_ATTEMPT[name] = now_m
        logger.debug(f"[WEARABLE] {name} auto-sync skipped/failed: {e}")
        return f"error: {e}"


def _sync_hevy(max_age_hours: float, force: bool, min_retry_s: float) -> str:
    now_m = time.monotonic()
    last = _LAST_ATTEMPT.get("hevy")
    if not force and last is not None and (now_m - last) < min_retry_s:
        return "throttled"
    try:
        if not hevy_bridge.get_hevy_api_key():
            return "not_configured"
        if os.environ.get("CADENCE_ENV") == "test":
            is_unmocked = (
                getattr(hevy_bridge.fetch_workouts_from_api, "__module__", "") == "hevy_cache"
                and not _is_mock_obj(hevy_bridge.get_recent_hevy_workouts)
                and not _is_mock_obj(hevy_bridge.fetch_workouts_from_api)
            )
            if is_unmocked:
                return "skipped_test_offline"
        if not force:
            max_age_s = max(0.0, float(max_age_hours) * 3600.0)
            if hevy_bridge.load_cached_workouts(max_age=max_age_s) is not None:
                return "fresh"
        _LAST_ATTEMPT["hevy"] = now_m
        hevy_bridge.get_recent_hevy_workouts(force_refresh=True)
        logger.info("[WEARABLE] Auto-synced hevy workouts before curation.")
        return "synced"
    except Exception as e:
        _LAST_ATTEMPT["hevy"] = now_m
        logger.debug(f"[WEARABLE] hevy auto-sync skipped/failed: {e}")
        return f"error: {e}"


def ensure_fresh_wearables(
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    force: bool = False,
    min_retry_s: float = _MIN_RETRY_INTERVAL_S,
    include_hevy: bool = False,
) -> Dict[str, str]:
    """Ensures connected Oura, WHOOP, and optionally Hevy data are up to date before curation."""
    status = {
        "oura": _sync_provider(
            "oura",
            oura_telemetry.load_oura_telemetry,
            oura_client.OuraClient,
            _REAL_OURA_CLIENT,
            max_age_hours,
            force,
            min_retry_s,
        ),
        "whoop": _sync_provider(
            "whoop",
            whoop_telemetry.load_whoop_telemetry,
            whoop_client.WhoopClient,
            _REAL_WHOOP_CLIENT,
            max_age_hours,
            force,
            min_retry_s,
        ),
    }
    if include_hevy:
        status["hevy"] = _sync_hevy(max_age_hours, force, min_retry_s)
    return status
