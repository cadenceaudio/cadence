"""
src/pulse/scheduler_trace.py
Decision tracing for the Daily Pulse scheduler. The 60-second timer calls the scheduler constantly,
so only changes of outcome (plus a periodic heartbeat) are written to cadence.log under [PULSE].
"""
from __future__ import annotations

import functools
import time
from typing import Any, Callable, Dict, Optional, Tuple

from logger import get_logger

pulse_logger = get_logger("scheduler", category="PULSE")

HEARTBEAT_SECONDS = 900
_last_signature: Optional[Tuple[Any, ...]] = None
_last_logged_at: float = 0.0


def summarize_result(res: Any) -> Dict[str, Any]:
    """Pulls the fields worth logging out of a scheduler result dict."""
    if not isinstance(res, dict):
        return {"action": "none"}
    status = res.get("status") if isinstance(res.get("status"), dict) else {}
    return {
        "action": res.get("action") or ("error" if res.get("success") is False else "none"),
        "phase": res.get("phase") or status.get("active_circadian_phase", ""),
        "reason": res.get("reason") or res.get("error") or "",
        "phases_completed": list(status.get("phases_completed", []) or []),
        "completed_today": status.get("completed_today"),
        "next_phase": status.get("next_phase", ""),
    }


def record_check(summary: Dict[str, Any], force_retry: bool, now_ts: Optional[float] = None) -> bool:
    """Logs the outcome when it changed since the last check or the heartbeat is due. Returns True if logged."""
    global _last_signature, _last_logged_at
    ts = time.time() if now_ts is None else now_ts
    signature = (summary["action"], summary["phase"], summary["reason"], tuple(summary["phases_completed"]))
    if signature == _last_signature and (ts - _last_logged_at) < HEARTBEAT_SECONDS:
        return False
    _last_signature, _last_logged_at = signature, ts
    pulse_logger.info(
        "Daily Pulse check: action=%s phase=%s reason=%s done=%s completed_today=%s next=%s force_retry=%s",
        summary["action"], summary["phase"] or "-", summary["reason"] or "-",
        ",".join(summary["phases_completed"]) or "none", summary["completed_today"],
        summary["next_phase"] or "-", force_retry,
    )
    return True


def traced(fn: Callable[..., Dict[str, Any]]) -> Callable[..., Dict[str, Any]]:
    """Decorator: logs each distinct scheduler outcome, and any exception, without altering behavior."""
    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Dict[str, Any]:
        force_retry = bool(kwargs.get("force_retry", args[0] if args else False))
        try:
            res = fn(*args, **kwargs)
        except Exception as exc:
            pulse_logger.error("Daily Pulse check raised %s: %s", type(exc).__name__, exc)
            raise
        record_check(summarize_result(res), force_retry)
        return res
    return wrapper
