"""
src/play_ledger_auto.py
Throttled background play-ledger sync (Plex, ListenBrainz, Last.fm -> SQLite play_events).
No LLM calls; designed for periodic keep-alive and single wake-from-sleep catch-up without backlogs.
Stdlib-only.
"""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
from typing import Any, Dict, Optional

import config
from core.atomic_io import atomic_write_text
import logger as central_logger
import play_ledger

logger = central_logger.get_logger("play_ledger_auto", category="LEDGER")

DEFAULT_INTERVAL_HOURS = 2.0
MIN_INTERVAL_S = 1800.0
RUNNING_GRACE_S = 300.0
MAX_CATCHUP_DAYS = 14
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _is_test_runner() -> bool:
    return any(m in sys.modules for m in ("unittest", "pytest")) or os.environ.get("CADENCE_ENV") == "test"


def marker_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "play_ledger_auto.json")


def _lock_path() -> str:
    return marker_path() + ".lock"


def sync_interval_seconds() -> float:
    try:
        hours = float(config.get_config("PLAY_LEDGER_SYNC_INTERVAL_HOURS", str(DEFAULT_INTERVAL_HOURS)) or DEFAULT_INTERVAL_HOURS)
    except ValueError:
        hours = DEFAULT_INTERVAL_HOURS
    return max(MIN_INTERVAL_S, hours * 3600.0)


def _auto_enabled() -> bool:
    raw = str(config.get_config("ENABLE_AUTO_PLAY_LEDGER_SYNC", "true")).strip().lower()
    if raw in ("false", "0", "no"):
        return False
    plex_on = str(config.get_config("ENABLE_PLEX", "true")).strip().lower() in ("true", "1", "yes")
    return plex_on or config.listenbrainz_enabled() or config.lastfm_enabled()


def _read_marker() -> Dict[str, Any]:
    try:
        with open(marker_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_marker(payload: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(marker_path()), exist_ok=True)
    atomic_write_text(marker_path(), json.dumps(payload, indent=2))


def due(now: Optional[float] = None) -> bool:
    """True when auto-ledger sync is enabled and neither a completion nor a recent start occurred."""
    now = float(now if now is not None else time.time())
    if not _auto_enabled():
        return False
    state = _read_marker()
    completed = float(state.get("completed", 0) or 0)
    started = float(state.get("started", 0) or 0)
    interval = sync_interval_seconds()
    if completed > 0 and 0 <= (now - completed) < interval:
        return False
    if started > 0 and 0 <= (now - started) < RUNNING_GRACE_S:
        return False
    return True


def maybe_auto_sync(now: Optional[float] = None) -> bool:
    """Spawns detached `cli_actions.py --sync-play-ledger` if due; guarantees single catch-up on wake."""
    if _is_test_runner():
        return False
    now = float(now if now is not None else time.time())
    os.makedirs(os.path.dirname(_lock_path()), exist_ok=True)
    try:
        with open(_lock_path(), "a+", encoding="utf-8") as lock_f:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
            try:
                if not due(now=now):
                    return False
                prev = _read_marker()
                prev["started"] = now
                _write_marker(prev)
            finally:
                fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)
        subprocess.Popen(
            [sys.executable, os.path.join(_ROOT, "cli_actions.py"), "--sync-play-ledger"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError as exc:
        logger.debug(f"[LEDGER] Auto-sync spawn skipped: {exc}")
        return False


def run_sync_now(
    now: Optional[float] = None,
    db_path: Optional[str] = None,
    force: bool = False,
) -> Dict[str, Any]:
    """Executes an incremental catch-up ledger sync (bounded lookback, single run, no backlog)."""
    now = float(now if now is not None else time.time())
    if not force and not _auto_enabled():
        return {"success": True, "skipped": True, "reason": "disabled"}

    prev = _read_marker()
    completed = float(prev.get("completed", 0) or 0)
    if not force and completed > 0 and 0 <= (now - completed) < sync_interval_seconds():
        return {"success": True, "skipped": True, "reason": "throttled", "last_completed": completed}

    summary = play_ledger.sync_all_ledgers(
        db_path=db_path,
        max_plex_lookback_s=MAX_CATCHUP_DAYS * 86400,
    )
    if not _is_test_runner() or db_path is not None:
        try:
            _write_marker({
                "started": float(prev.get("started", now) or now),
                "completed": now,
                "last_result": {
                    "plex": summary.get("plex_plays_synced", 0),
                    "lastfm": summary.get("lastfm_plays_synced", 0),
                    "listenbrainz": summary.get("listenbrainz_plays_synced", 0),
                },
            })
        except OSError:
            pass
    return {"success": True, "skipped": False, **summary}
