"""Runs the ratings sync in the background after a library sync or a Daily Pulse, at most every 12 hours.

Detached subprocess with all pipes on /dev/null, so the calling CLI call (and the app waiting on it) never blocks
and no pipe can fill. Disabled with ENABLE_RATINGS_SYNC=false, in tests, and while another run started recently.
"""
import json
import os
import subprocess
import sys
import time

import config
import ratings_sync

MIN_INTERVAL_S = 12 * 3600
RUNNING_GRACE_S = 15 * 60
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _marker_path():
    return os.path.join(config.APP_SUPPORT_CACHE_DIR, "ratings_sync_auto.json")


def _read(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def due(now=None):
    """True when sync is enabled and neither a finished sync nor an auto-started run is recent."""
    now = now or time.time()
    if not ratings_sync.is_ratings_sync_enabled():
        return False
    last = _read(ratings_sync.RATINGS_SYNC_STATE_FILE).get("last_sync_timestamp")
    try:
        if last and now - time.mktime(time.strptime(last[:19], "%Y-%m-%dT%H:%M:%S")) < MIN_INTERVAL_S:
            return False
    except ValueError:
        pass
    return now - float(_read(_marker_path()).get("started", 0)) > RUNNING_GRACE_S


def maybe_auto_sync():
    """Start `cli_actions.py --sync-ratings` detached if due. Returns True when started."""
    if os.environ.get("CADENCE_ENV") == "test" or not due():
        return False
    try:
        os.makedirs(config.APP_SUPPORT_CACHE_DIR, exist_ok=True)
        with open(_marker_path(), "w", encoding="utf-8") as f:
            json.dump({"started": time.time()}, f)
        subprocess.Popen([sys.executable, os.path.join(_ROOT, "cli_actions.py"), "--sync-ratings"],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False
