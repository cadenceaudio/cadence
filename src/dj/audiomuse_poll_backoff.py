"""
src/dj/audiomuse_poll_backoff.py
Exponential-backoff poll state for AudioMuse-AI active task queries when idle.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, Optional

import config
from core.atomic_io import atomic_write_json

BASE_IDLE_BACKOFF_S = 30
MAX_IDLE_BACKOFF_S = 300


def _state_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "audiomuse_poll_state.json")


def idle_delay_seconds(idle_streak: int) -> int:
    """Returns 30s -> 60s -> 120s -> 240s -> 300s cap."""
    step = max(0, min(int(idle_streak or 0), 4))
    return min(MAX_IDLE_BACKOFF_S, BASE_IDLE_BACKOFF_S * (2 ** step))


def _load_state() -> Dict[str, Any]:
    try:
        with open(_state_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get_cached_idle_status(
    url: str, has_token: bool, now: Optional[float] = None
) -> Optional[Dict[str, Any]]:
    """Returns cached status when inside the idle backoff window for the same endpoint & token state."""
    st = _load_state()
    if not st or st.get("url") != url or bool(st.get("has_token")) != bool(has_token):
        return None
    cur = time.time() if now is None else now
    if cur < float(st.get("next_poll_at") or 0.0):
        cached = st.get("cached_status")
        if isinstance(cached, dict):
            return dict(cached)
    return None


def record_poll_result(
    url: str,
    has_token: bool,
    status_payload: Dict[str, Any],
    now: Optional[float] = None,
) -> None:
    """Updates idle backoff state: resets on scan/auth_error/offline, backs off on clean idle."""
    cur = time.time() if now is None else now
    is_ok = status_payload.get("status") == "ok"
    is_scanning = bool(status_payload.get("is_scanning"))
    auth_error = bool(status_payload.get("auth_error"))

    if not is_ok or is_scanning or auth_error or not has_token:
        payload = {
            "url": url,
            "has_token": bool(has_token),
            "idle_streak": 0,
            "next_poll_at": 0.0,
            "updated_at": cur,
            "cached_status": status_payload,
        }
    else:
        prev = _load_state()
        same_target = prev.get("url") == url and bool(prev.get("has_token")) == bool(has_token)
        streak = (int(prev.get("idle_streak") or 0) + 1) if same_target else 1
        delay = idle_delay_seconds(streak - 1)
        payload = {
            "url": url,
            "has_token": bool(has_token),
            "idle_streak": streak,
            "next_poll_at": cur + delay,
            "updated_at": cur,
            "cached_status": status_payload,
        }
    try:
        atomic_write_json(_state_path(), payload)
    except OSError:
        pass
