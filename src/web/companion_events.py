"""In-memory event bus for native Mac Companion SSE push notifications and status updates."""
from __future__ import annotations

import collections
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Tuple

_MAX_HISTORY = 128
_cond = threading.Condition()
_next_id = 1
_history: Deque[Dict[str, Any]] = collections.deque(maxlen=_MAX_HISTORY)


def publish(kind: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Appends an event and wakes all connected companion SSE subscribers."""
    global _next_id
    with _cond:
        evt = {
            "id": _next_id,
            "kind": str(kind or "status_changed"),
            "ts": time.time(),
            "payload": payload if isinstance(payload, dict) else {},
        }
        _next_id += 1
        _history.append(evt)
        _cond.notify_all()
        return evt


def recent_since(last_id: int = 0) -> List[Dict[str, Any]]:
    """Returns buffered events with id > last_id."""
    with _cond:
        return [e for e in _history if e["id"] > last_id]


def wait_for_events(last_id: int, timeout: float = 15.0) -> Tuple[List[Dict[str, Any]], int]:
    """Blocks up to timeout seconds until events newer than last_id exist."""
    deadline = time.time() + max(0.1, timeout)
    with _cond:
        while True:
            newer = [e for e in _history if e["id"] > last_id]
            if newer:
                return newer, newer[-1]["id"]
            rem = deadline - time.time()
            if rem <= 0:
                return [], last_id
            _cond.wait(timeout=rem)


def reset_for_tests() -> None:
    """Clears history (used only by unit tests)."""
    global _next_id
    with _cond:
        _next_id = 1
        _history.clear()
