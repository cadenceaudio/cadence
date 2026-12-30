"""
src/library_loudness.py
Time-boxed loudness (LUFS / ReplayGain) hydration for Seamless Volume Matching.

Plex only returns stream loudness through per-track telemetry calls, so the library cache
fills in gradually. `hydrate_for(seconds)` processes pending tracks in small chunks until the
time budget runs out, so it can run after every library sync without blocking it for long.
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

import library_db

CHUNK_SIZE = 400


def coverage(db_path: Optional[str] = None) -> Dict[str, int]:
    """Counts of tracks with measured loudness vs. total."""
    path = db_path or library_db.DB_PATH
    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        total = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        measured = conn.execute("SELECT COUNT(*) FROM tracks WHERE loudness_lufs IS NOT NULL").fetchone()[0]
        pending = conn.execute("SELECT COUNT(*) FROM tracks WHERE stream_hydrated = 0").fetchone()[0]
    finally:
        conn.close()
    return {"total": int(total), "measured": int(measured), "pending": int(pending)}


def hydrate_for(seconds: float, db_path: Optional[str] = None, chunk_size: int = CHUNK_SIZE) -> Dict[str, Any]:
    """Hydrates pending tracks until `seconds` elapse or none are left. Never raises."""
    path = db_path or library_db.DB_PATH
    deadline = time.time() + max(0.0, seconds)
    done = 0
    error = None
    try:
        while time.time() < deadline:
            n = library_db.hydrate_library_streams(db_path=path, limit=chunk_size, verbose=False)
            if not n:
                break
            done += n
    except Exception as e:  # network/Plex failures must not fail the caller
        error = str(e)
    result: Dict[str, Any] = {"hydrated_this_run": done, **coverage(path)}
    if error:
        result["error"] = error
    return result
