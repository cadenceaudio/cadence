"""
src/scrobble_health.py
Alerts when an enabled scrobble service (ListenBrainz, Last.fm) stops receiving your listens.

Reference clock is Plex: if Plex played music recently but the service's newest listen is more than
SCROBBLE_STALE_HOURS (default 24) older than that, the chain feeding it is broken (Plex's Last.fm
scrobbling, ListenBrainz's Last.fm import, multi-scrobbler, a revoked token...). A service that
errors or returns nothing while Plex is active counts as stale too. No recent Plex plays: no verdict.

Runs at most every CHECK_EVERY_S (from the remote web server loop, after ledger syncs, and during periodic
Daily Cadence checks when the web server is off); re-alerts a still-stale service once a day. Alerts go through
web.alerts -> remote web UI + macOS notification.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import config
import lastfm_client
import lastfm_errors
import listenbrainz_client
import listenbrainz_fallback
import logger as central_logger
from core.atomic_io import atomic_write_text
from pulse import outcomes
from web import alerts

logger = central_logger.get_logger("scrobble_health", category="SYNC")

CHECK_EVERY_S = 6 * 3600
REALERT_S = 24 * 3600
PLEX_LOOKBACK_S = 3 * 86400
ERROR_ALERT_THRESHOLD = 2
LABELS = {"listenbrainz": "ListenBrainz", "lastfm": "Last.fm"}
HINTS = {"listenbrainz": "Check ListenBrainz's Last.fm import (Settings > Connected Services) or your scrobbler.",
         "lastfm": "Check Plex's Last.fm scrobbling (Plex Settings > Account) and your Last.fm key."}


def _state_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "scrobble_health.json")


def _load() -> Dict[str, Any]:
    try:
        with open(_state_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state: Dict[str, Any]) -> None:
    try:
        atomic_write_text(_state_path(), json.dumps(state, indent=2))
    except OSError as exc:
        logger.debug(f"[SCROBBLE] state save failed: {exc}")


def stale_hours() -> float:
    try:
        return max(1.0, float(config.get_config("SCROBBLE_STALE_HOURS", "24") or 24))
    except ValueError:
        return 24.0


def enabled_providers() -> List[str]:
    out = []
    if config.listenbrainz_enabled() and (
        listenbrainz_client._get_configured_username()
        or listenbrainz_fallback.is_custom_primary_url()
        or listenbrainz_fallback.get_backup_config()[0]
    ):
        out.append("listenbrainz")
    if config.lastfm_enabled() and lastfm_client._get_username(None):
        out.append("lastfm")
    return out


def newest_listen(provider: str) -> Optional[int]:
    """Epoch of the service's newest live listen; None when it errors or returns nothing."""
    rows = (listenbrainz_client.get_user_listens(count=1, use_cache=False) if provider == "listenbrainz"
            else lastfm_client.get_user_recent_tracks(limit=2, use_cache=False))
    stamps = [int(r.get("uts") or 0) for r in rows or []]
    return max([s for s in stamps if s > 0], default=None)


def newest_plex_play(now: float) -> Optional[int]:
    rows = outcomes.fetch_plex_history(now - PLEX_LOOKBACK_S)
    return max((int(r.get("viewed_at") or 0) for r in rows), default=None) or None


def evaluate(plex_newest: Optional[float], svc_newest: Optional[float], now: float, hours: float) -> Optional[str]:
    """Why the service looks stale, or None when it looks healthy / can't be judged."""
    if not plex_newest or now - plex_newest > PLEX_LOOKBACK_S:
        return None  # not listening on Plex lately: nothing to compare against
    if svc_newest is None:
        return "returned no listens (error, private profile or revoked token)"
    lag = plex_newest - svc_newest
    if lag <= hours * 3600:
        return None
    return f"newest listen is {lag / 3600:.0f} h older than your last Plex play"


def _provider_error_override(provider: str) -> Optional[Tuple[str, str, str]]:
    """Returns deterministic (error_kind, reason, hint) when a provider fails due to account/key policy."""
    if provider != "lastfm":
        return None
    err = lastfm_errors.get_last_error()
    if not err:
        return None
    code = err.get("code")
    if code == lastfm_errors.PRO_REQUIRED_CODE:
        return ("pro_required", lastfm_errors.PRO_REQUIRED_REASON, lastfm_errors.PRO_REQUIRED_HINT)
    if code == lastfm_errors.KEY_SUSPENDED_CODE:
        return ("key_suspended", lastfm_errors.KEY_SUSPENDED_REASON, lastfm_errors.PRO_REQUIRED_HINT)
    return None


def _format_provider_status(provider: str, entry: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "label": LABELS.get(provider, provider),
        "stale": bool(entry.get("stale")),
        "reason": entry.get("reason") or "",
        "hint": entry.get("hint") or HINTS.get(provider, ""),
        "error_kind": entry.get("error_kind") or "",
        "newest": entry.get("newest"),
        "plex_newest": entry.get("plex_newest"),
        "consecutive_errors": int(entry.get("consecutive_errors", 0) or 0),
    }


def _evaluate_provider_entry(
    provider: str,
    prev_entry: Dict[str, Any],
    plex_newest: Optional[float],
    svc_newest: Optional[int],
    now: float,
    hours: float,
    emit_alert: bool = True,
) -> Dict[str, Any]:
    override = _provider_error_override(provider) if svc_newest is None else None
    reason = evaluate(plex_newest, svc_newest, now, hours)
    plex_active = bool(plex_newest and now - plex_newest <= PLEX_LOOKBACK_S)
    if plex_active and svc_newest is None:
        consecutive_errors = int(prev_entry.get("consecutive_errors", 0) or 0) + 1
        prev_alerted = prev_entry.get("alerted", 0) or 0
        if override:
            err_kind, err_reason, err_hint = override
            entry = {
                "newest": svc_newest,
                "plex_newest": plex_newest,
                "stale": True,
                "reason": err_reason,
                "hint": err_hint,
                "error_kind": err_kind,
                "consecutive_errors": consecutive_errors,
                "last_error": err_reason,
                "alerted": prev_alerted,
            }
        elif consecutive_errors < ERROR_ALERT_THRESHOLD:
            logger.warning(
                f"[SCROBBLE] {LABELS[provider]} lookup failed ({consecutive_errors}/{ERROR_ALERT_THRESHOLD}); deferring alert until next check"
            )
            return {
                "newest": svc_newest,
                "plex_newest": plex_newest,
                "stale": False,
                "reason": "",
                "hint": "",
                "error_kind": "",
                "consecutive_errors": consecutive_errors,
                "last_error": reason or "",
                "alerted": prev_alerted,
            }
        else:
            entry = {
                "newest": svc_newest,
                "plex_newest": plex_newest,
                "stale": True,
                "reason": reason or "",
                "hint": "",
                "error_kind": "",
                "consecutive_errors": consecutive_errors,
                "last_error": reason or "",
                "alerted": prev_alerted,
            }
    elif reason:
        entry = {
            "newest": svc_newest,
            "plex_newest": plex_newest,
            "stale": True,
            "reason": reason,
            "hint": "",
            "error_kind": "",
            "consecutive_errors": 0,
            "last_error": "",
            "alerted": prev_entry.get("alerted", 0) or 0,
        }
    else:
        return {
            "newest": svc_newest,
            "plex_newest": plex_newest,
            "stale": False,
            "reason": "",
            "hint": "",
            "error_kind": "",
            "consecutive_errors": 0,
            "last_error": "",
            "alerted": 0,
        }

    if emit_alert and now - float(entry["alerted"] or 0) >= REALERT_S:
        hint = entry.get("hint") or HINTS[provider]
        alerts.add("scrobble_stale", f"{LABELS[provider]} stopped updating: {entry['reason']}. {hint}", provider, now=now)
        entry["alerted"] = now
    return entry


def check(now: Optional[float] = None, force: bool = False,
          plex_fn: Optional[Callable[[float], Optional[int]]] = None,
          listen_fn: Optional[Callable[[str], Optional[int]]] = None) -> Dict[str, Any]:
    """Throttled health check; records alerts for newly stale services. Returns the status per provider."""
    now = now or time.time()
    state = _load()
    if not force and now - float(state.get("last_check", 0)) < CHECK_EVERY_S:
        return {"skipped": True, "providers": state.get("providers", {})}
    providers = enabled_providers()
    state["last_check"] = now
    if not providers:
        state["providers"] = {}
        _save(state)
        return {"skipped": False, "providers": {}}

    try:
        plex_newest = (plex_fn or newest_plex_play)(now)
    except Exception as exc:  # noqa: BLE001 - Plex offline: no reference, no verdict
        logger.debug(f"[SCROBBLE] Plex history unavailable: {exc}")
        plex_newest = None
    hours = stale_hours()
    prev = state.get("providers", {})
    status: Dict[str, Any] = {}
    for p in providers:
        try:
            svc_newest = (listen_fn or newest_listen)(p)
        except Exception as exc:  # noqa: BLE001
            logger.debug(f"[SCROBBLE] {p} lookup failed: {exc}")
            svc_newest = None
        status[p] = _evaluate_provider_entry(
            p,
            prev.get(p, {}) if isinstance(prev.get(p), dict) else {},
            plex_newest,
            svc_newest,
            now,
            hours,
            emit_alert=True,
        )
    state["providers"] = status
    _save(state)
    return {"skipped": False, "providers": status}


def check_provider(
    provider: str,
    now: Optional[float] = None,
    plex_fn: Optional[Callable[[float], Optional[int]]] = None,
    listen_fn: Optional[Callable[[str], Optional[int]]] = None,
) -> Dict[str, Any]:
    """Immediately re-checks a single provider (e.g. from Test Connection) without altering last_check or peers."""
    if provider not in LABELS:
        raise ValueError(f"Unknown scrobble provider: {provider}")
    now = now or time.time()
    try:
        plex_newest = (plex_fn or newest_plex_play)(now)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"[SCROBBLE] Plex history unavailable: {exc}")
        plex_newest = None
    try:
        svc_newest = (listen_fn or newest_listen)(provider)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"[SCROBBLE] {provider} lookup failed: {exc}")
        svc_newest = None

    state = _load()
    providers_map = state.get("providers")
    if not isinstance(providers_map, dict):
        providers_map = {}
    prev_entry = providers_map.get(provider) if isinstance(providers_map.get(provider), dict) else {}

    if plex_newest is not None and now - plex_newest <= PLEX_LOOKBACK_S:
        entry = _evaluate_provider_entry(
            provider,
            prev_entry,
            plex_newest,
            svc_newest,
            now,
            stale_hours(),
            emit_alert=False,
        )
    elif svc_newest is None and _provider_error_override(provider) is not None:
        err_kind, err_reason, err_hint = _provider_error_override(provider)  # type: ignore[misc]
        entry = {
            "newest": None,
            "plex_newest": prev_entry.get("plex_newest"),
            "stale": True,
            "reason": err_reason,
            "hint": err_hint,
            "error_kind": err_kind,
            "consecutive_errors": int(prev_entry.get("consecutive_errors", 0) or 0) + 1,
            "last_error": err_reason,
            "alerted": prev_entry.get("alerted", 0) or 0,
        }
    elif svc_newest is not None and prev_entry.get("newest") is None:
        # Plex is offline/idle, but a live fetch recovered from a prior lookup error.
        entry = {
            "newest": svc_newest,
            "plex_newest": prev_entry.get("plex_newest"),
            "stale": False,
            "reason": "",
            "hint": "",
            "error_kind": "",
            "consecutive_errors": 0,
            "last_error": "",
            "alerted": 0,
        }
    else:
        entry = dict(prev_entry)
        if svc_newest is not None:
            entry["newest"] = svc_newest
        if plex_newest is not None:
            entry["plex_newest"] = plex_newest

    providers_map[provider] = entry
    state["providers"] = providers_map
    _save(state)
    return _format_provider_status(provider, entry)


def current_status() -> Dict[str, Any]:
    """Reads persisted scrobble_health state (no network I/O) filtered to currently enabled providers."""
    state = _load()
    providers_map = state.get("providers") if isinstance(state.get("providers"), dict) else {}
    return {
        "last_check": float(state.get("last_check", 0) or 0),
        "providers": {
            p: _format_provider_status(p, providers_map[p])
            for p in enabled_providers()
            if isinstance(providers_map.get(p), dict)
        },
    }


def check_quietly() -> None:
    """Entry point for background callers: never raises."""
    try:
        check()
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"[SCROBBLE] health check failed: {exc}")
