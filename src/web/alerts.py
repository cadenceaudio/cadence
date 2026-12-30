"""Security and job alerts for the web UI and the Mac app. Never stores keys, tokens or request bodies."""
import json
import os
import threading
import time

import config
from web import settings

KINDS = {
    "device_paired": "A new device was paired",
    "login_burst": "Repeated failed sign-ins",
    "blocked_network": "A connection from a blocked network",
    "job_failed": "A job failed",
    "key_rotated": "The pairing key was changed",
    "ai_billing": "An AI provider has a billing or credit issue",
    "scrobble_stale": "A scrobble service stopped updating",
    "vault_admin_unlocked": "Headless vault admin session unlocked",
}
DEDUPE_SECONDS = 600
MAX_BYTES = 200_000
_lock = threading.Lock()
_recent = {}


def _path():
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "web_alerts.jsonl")


def add(kind, text, ip="", now=None):
    """Records an alert unless the kind is muted or the same kind+ip was recorded in the last 10 minutes."""
    if kind not in KINDS or kind in settings.load().get("muted_alerts", []):
        return False
    now = now or time.time()
    with _lock:
        if now - _recent.get((kind, ip), 0) < DEDUPE_SECONDS:
            return False
        _recent[(kind, ip)] = now
        entry = {"ts": now, "kind": kind, "text": str(text)[:200], "ip": ip}
        path = _path()
        try:
            if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
                os.replace(path, path + ".1")
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, separators=(",", ":")) + "\n")
        except OSError:
            return False
    return True


def read(since=0.0, limit=100):
    rows = []
    with _lock:
        try:
            with open(_path(), "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            return []
    rows = [r for r in rows if r.get("ts", 0) > since]
    return rows[-limit:][::-1]  # newest first


def clear():
    with _lock:
        for p in (_path(), _path() + ".1"):
            try:
                os.unlink(p)
            except OSError:
                pass
        _recent.clear()
