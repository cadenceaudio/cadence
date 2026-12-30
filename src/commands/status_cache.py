"""Last good result of slow `--status` fields, so a slow server never shows as "unreachable".

Each slow task has its own time budget; when it overruns or fails, the previous successful value is
returned (flagged stale by the caller) instead of null. Written atomically; reads never raise.
"""
import json
import os
import tempfile
import time
from typing import Any, Dict, Optional, Tuple

import config

CACHE_FILE = os.path.join(config.APP_SUPPORT_STATE_DIR, "status_cache.json")


def _load_all() -> Dict[str, Any]:
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def load(name: str) -> Tuple[Optional[Any], Optional[float]]:
    """(value, saved_at_epoch) or (None, None)."""
    entry = _load_all().get(name)
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"], entry.get("saved_at")
    return None, None


def store(name: str, value: Any) -> None:
    """Atomically record `value`; failures are swallowed (a cache must never break status)."""
    try:
        data = _load_all()
        data[name] = {"value": value, "saved_at": time.time()}
        _write_all(data)
    except Exception:
        pass


def invalidate(name: str) -> None:
    """Atomically remove `name` from the status cache; failures are swallowed."""
    try:
        data = _load_all()
        if name not in data:
            return
        del data[name]
        _write_all(data)
    except Exception:
        pass


def _write_all(data: Dict[str, Any]) -> None:
    d = os.path.dirname(CACHE_FILE)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".status_cache.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as tf:
        json.dump(data, tf)
    os.replace(tmp, CACHE_FILE)
