"""Playlist registry: remembers each playlist by server ID and kind, so retention never depends on title spelling.

Kinds (see core/playlist_classes): continuous | daily | managed. A playlist that is not in the registry is classified once
from its title with the strict rules and adopted; a playlist the rules do not recognise is never adopted and so is never
auto-deleted. Renaming a playlist on the server does not change how it is treated.
"""
import fcntl
import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager

import config
from core import playlist_classes

_tlock = threading.Lock()


def _path():
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "playlist_registry.json")


@contextmanager
def _locked():
    with _tlock:
        os.makedirs(os.path.dirname(_path()), exist_ok=True)
        with open(_path() + ".lock", "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _load():
    try:
        with open(_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data):
    d = os.path.dirname(_path())
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".reg_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
        os.replace(tmp, _path())
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _key(server, playlist_id):
    return f"{server}:{playlist_id}"


def record(server, playlist_id, title, kind=None, source="", **meta):
    """Registers (or updates) a playlist. Returns the stored kind, or None if the title is not Cadence-owned."""
    kind = kind or playlist_classes.classify(title)
    if not kind or playlist_id in (None, ""):
        return kind
    with _locked():
        data = _load()
        old = data.get(_key(server, playlist_id), {})
        now_ts = int(time.time())
        entry = dict(old, kind=kind, title=title, source=source or old.get("source", ""),
                     created_at=old.get("created_at") or now_ts, updated_at=now_ts)
        entry.update(meta)
        data[_key(server, playlist_id)] = entry
        _save(data)
    return kind


def lookup(server, playlist_id):
    return _load().get(_key(server, playlist_id))


def last_pushed_at(server, playlist_id, server_ts=0):
    """Best-known push/update epoch seconds from server metadata or local registry."""
    reg = lookup(server, str(playlist_id)) if playlist_id not in (None, "") else None
    reg_ts = int((reg or {}).get("updated_at") or (reg or {}).get("created_at") or 0)
    return max(int(server_ts or 0), reg_ts)


def forget(server, playlist_id):
    with _locked():
        data = _load()
        if data.pop(_key(server, playlist_id), None) is not None:
            _save(data)


def all_for(server):
    prefix = f"{server}:"
    return {k[len(prefix):]: v for k, v in _load().items() if k.startswith(prefix)}


def kind_of(server, playlist_id, title):
    """Registered kind first; otherwise classify the title once and adopt it. Unknown playlists return None."""
    entry = lookup(server, playlist_id)
    if entry:
        return entry.get("kind")
    kind = playlist_classes.classify(title)
    if kind:
        record(server, playlist_id, title, kind=kind, source="adopted")
    return kind


def continuous_slot_of(server, playlist_id, title):
    """Deduplication slot for a Continuous playlist, falling back to its registered title if renamed."""
    slot = playlist_classes.continuous_slot(title)
    if slot:
        return slot
    entry = lookup(server, playlist_id)
    return playlist_classes.continuous_slot((entry or {}).get("title", "")) or "single"


def backfill(server_playlists, known_ids=None, dry_run=False):
    """server_playlists: {"plex": [{"rating_key", "title"}], "navidrome": [{"id", "name"}]}.
    known_ids: {"plex:<id>": ("kind", "source")} from history/Hevy/archive files (wins over title rules).
    Returns a report; writes the registry unless dry_run."""
    known_ids = known_ids or {}
    report = {"added": 0, "already": 0, "unclassified": [], "by_kind": {}}
    batch = {}
    existing = _load()
    for server, items in server_playlists.items():
        for pl in items:
            pid = str(pl.get("rating_key") or pl.get("id") or "")
            title = pl.get("title") or pl.get("name") or ""
            key = _key(server, pid)
            if not pid:
                continue
            if key in existing:
                report["already"] += 1
                continue
            hint = known_ids.get(key)
            kind = (hint[0] if hint else None) or playlist_classes.classify(title)
            if not kind:
                report["unclassified"].append({"server": server, "id": pid, "title": title})
                continue
            batch[key] = {"kind": kind, "title": title, "source": hint[1] if hint else "backfill", "created_at": int(time.time())}
            report["added"] += 1
            report["by_kind"][kind] = report["by_kind"].get(kind, 0) + 1
    if batch and not dry_run:
        with _locked():
            data = _load()
            data.update({k: v for k, v in batch.items() if k not in data})
            _save(data)
    return report
