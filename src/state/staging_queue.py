"""Staged-playlist queue: parks review items so automatic publishing never touches them.

The live slot (pending_playlist.json) is what Publish pushes. Items "set aside" here are never
pushed, overwritten or counted by automatic runs. `isolated_staging` wraps an automatic run:
it parks a user's staged item first and puts it back afterwards if the slot is free again.
"""
import functools
import itertools
import json
import os
import re
import time
from pathlib import Path

from state.repository import StateRepository

MAX_QUEUE = 10
AUTO_ORPHAN_MAX_AGE_SECONDS = 6 * 3600
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
_SEQ = itertools.count()


def _pid_of_qid(stem):
    if not stem or not stem.endswith("a"):
        return None
    parts = stem[:-1].split("_")
    if len(parts) >= 2 and parts[1].isdigit():
        return int(parts[1])
    return None


def _is_other_process_alive(pid):
    if pid is None or pid <= 0 or pid == os.getpid():
        return False
    try:
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except OSError:
        return False


def _parked_age_seconds(path, now_s):
    head = path.stem.split("_", 1)[0]
    if head.isdigit():
        ts_s = int(head) / 1000.0
    else:
        ts_s = path.stat().st_mtime
    return max(0.0, now_s - ts_s)


def _demote_auto_file(path):
    base = path.stem[:-1] if path.stem.endswith("a") else path.stem
    target = path.with_name(f"{base}p.json")
    while target.exists():
        target = path.with_name(f"{base}_{next(_SEQ)}p.json")
    os.replace(path, target)
    return target


def _dir(repo):
    d = repo.state_dir / "staged_queue"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _has_tracks(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if (data.get("tracks") or (data.get("candidate_b") or {}).get("tracks")) else None


def list_queue(repo=None):
    repo = repo or StateRepository()
    items = []
    with repo._exclusive_lock():
        for p in sorted(_dir(repo).glob("*.json"), reverse=True):
            data = _has_tracks(p)
            if data:
                items.append({"id": p.stem, "title": data.get("title") or "Untitled", "origin": data.get("origin", ""),
                              "created_at_iso": data.get("created_at_iso", ""),
                              "track_count": data.get("track_count") or len(data.get("tracks") or []),
                              "duration_minutes": data.get("duration_minutes", 0)})
    return items


def show(qid, repo=None):
    """Full contents (wire dict with tracks) of one queued playlist, or None."""
    repo = repo or StateRepository()
    if not _ID.match(qid or ""):
        raise ValueError("Invalid queue id")
    with repo._exclusive_lock():
        p = _dir(repo) / f"{qid}.json"
        return _has_tracks(p) if p.exists() else None


def park(repo=None, only_if=None, auto=False):
    """Moves the live staged playlist into the queue. Returns the queue id or None."""
    repo = repo or StateRepository()
    with repo._exclusive_lock():
        src = repo.pending_playlist_path
        data = _has_tracks(src) if src.exists() else None
        if not data or (only_if and not only_if(data)):
            return None
        qid = f"{int(time.time() * 1000)}_{os.getpid()}_{next(_SEQ)}" + ("a" if auto else "")
        os.replace(src, _dir(repo) / f"{qid}.json")
        for old in sorted(_dir(repo).glob("*.json"))[:-MAX_QUEUE]:
            old.unlink()
        return qid


def activate(qid=None, repo=None):
    """Brings a queued item into the live slot (newest when qid is None). Parks the current item first."""
    repo = repo or StateRepository()
    if qid is not None and not _ID.match(qid):
        raise ValueError("Invalid queue id")
    with repo._exclusive_lock():
        files = sorted(_dir(repo).glob("*.json"), reverse=True)
        target = next((p for p in files if (qid is None or p.stem == qid) and _has_tracks(p)), None)
        if not target:
            return None
        live = repo.pending_playlist_path
        if live.exists() and _has_tracks(live):
            if qid is None:  # automatic restore never displaces a live item
                return None
            os.replace(live, _dir(repo) / f"{int(time.time() * 1000)}_{os.getpid()}_{next(_SEQ)}p.json")
        os.replace(target, live)
        return target.stem


def discard(qid, repo=None):
    repo = repo or StateRepository()
    if not _ID.match(qid or ""):
        raise ValueError("Invalid queue id")
    with repo._exclusive_lock():
        p = _dir(repo) / f"{qid}.json"
        if p.exists():
            p.unlink()
            return True
    return False


def _finish_auto_park(qid, repo=None):
    """Restores an auto-parked item if live is free, else demotes it so it won't auto-resurrect later."""
    repo = repo or StateRepository()
    with repo._exclusive_lock():
        src = _dir(repo) / f"{qid}.json"
        if not src.exists():
            return None
        if not _has_tracks(src):
            src.unlink(missing_ok=True)
            return None
        live = repo.pending_playlist_path
        if live.exists() and _has_tracks(live):
            _demote_auto_file(src)
            return None
        os.replace(src, live)
        return qid


def restore_orphaned(repo=None, max_age_seconds=AUTO_ORPHAN_MAX_AGE_SECONDS):
    """Puts back a recent item an automatic run set aside but never returned (the run was killed mid-way)."""
    repo = repo or StateRepository()
    with repo._exclusive_lock():
        auto_files = [
            p for p in sorted(_dir(repo).glob("*a.json"), reverse=True)
            if not _is_other_process_alive(_pid_of_qid(p.stem))
        ]
        if not auto_files:
            return None
        live = repo.pending_playlist_path
        if live.exists() and _has_tracks(live):
            for p in auto_files:
                if not _has_tracks(p):
                    p.unlink(missing_ok=True)
                else:
                    _demote_auto_file(p)
            return None
        now_s = time.time()
        target = next(
            (p for p in auto_files if _has_tracks(p) and _parked_age_seconds(p, now_s) <= max_age_seconds),
            None,
        )
        for p in auto_files:
            if p == target:
                continue
            if not _has_tracks(p):
                p.unlink(missing_ok=True)
            else:
                _demote_auto_file(p)
        if target:
            os.replace(target, live)
            return target.stem
        return None


def isolated_staging(fn):
    """Decorator for automatic publishing runs (daily pulse scheduler).

    Items waiting for review are set aside for the duration of the run and restored when the
    slot is free again. A staged Daily Pulse is left in place because the scheduler publishes it.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        repo = StateRepository()
        try:
            restore_orphaned(repo)
            parked = park(repo, only_if=lambda d: d.get("origin") != "daily_pulse", auto=True)
        except Exception:
            parked = None
        try:
            return fn(*args, **kwargs)
        finally:
            if parked:
                try:
                    _finish_auto_park(parked, repo)
                except Exception:
                    pass
    return wrapper
