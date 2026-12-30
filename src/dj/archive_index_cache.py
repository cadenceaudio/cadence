"""In-process stat-keyed cache for playlist_archive.list_archived_playlists()."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set, Tuple

_Sig = Tuple[int, int, int]  # (st_mtime_ns, st_size, st_ino)
_lock = threading.Lock()
_entries: Dict[str, Tuple[_Sig, Optional[Dict[str, Any]]]] = {}


def cached_archive_entry(
    file_path: Path,
    builder: Callable[[], Optional[Dict[str, Any]]],
    seen_keys: Set[str],
) -> Optional[Dict[str, Any]]:
    """Returns a cached archive summary dict when (mtime_ns, size, inode) is unchanged."""
    key = str(file_path)
    seen_keys.add(key)
    try:
        st = file_path.stat()
        sig: _Sig = (int(st.st_mtime_ns), int(st.st_size), int(getattr(st, "st_ino", 0)))
    except OSError:
        with _lock:
            _entries.pop(key, None)
        return None

    with _lock:
        hit = _entries.get(key)
        if hit is not None and hit[0] == sig:
            return dict(hit[1]) if hit[1] is not None else None

    entry = builder()
    # Re-stat in case builder healed the file on disk and changed mtime/size
    try:
        st_after = file_path.stat()
        sig_after: _Sig = (int(st_after.st_mtime_ns), int(st_after.st_size), int(getattr(st_after, "st_ino", 0)))
    except OSError:
        with _lock:
            _entries.pop(key, None)
        return None

    with _lock:
        _entries[key] = (sig_after, dict(entry) if entry is not None else None)
    return dict(entry) if entry is not None else None


def prune_unseen(dir_prefix: str, seen_keys: Set[str]) -> None:
    """Removes cached keys under dir_prefix that are no longer on disk."""
    with _lock:
        for k in list(_entries.keys()):
            if k.startswith(dir_prefix) and k not in seen_keys:
                _entries.pop(k, None)


def clear_archive_index_cache() -> None:
    with _lock:
        _entries.clear()
