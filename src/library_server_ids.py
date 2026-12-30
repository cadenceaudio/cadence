"""Tracks server-native IDs and cover art IDs for Navidrome and Jellyfin tracks."""
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

import config


def init_server_ids_table(conn: sqlite3.Connection) -> None:
    """Ensures the server_ids mapping table exists."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS server_ids (
            rating_key INTEGER PRIMARY KEY,
            server_type TEXT NOT NULL,
            server_id TEXT NOT NULL,
            cover_art_id TEXT,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_server_ids_lookup ON server_ids(server_type, server_id);")


def set_server_id(
    rating_key: int,
    server_type: str,
    server_id: str,
    cover_art_id: Optional[str] = None,
    db_path: Optional[str] = None,
) -> None:
    """Persists a single rating_key -> server_id mapping."""
    path = db_path or config.DB_PATH
    conn = sqlite3.connect(path, timeout=10.0)
    with conn:
        init_server_ids_table(conn)
        conn.execute("""
            INSERT INTO server_ids (rating_key, server_type, server_id, cover_art_id, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(rating_key) DO UPDATE SET
                server_type=excluded.server_type,
                server_id=excluded.server_id,
                cover_art_id=excluded.cover_art_id,
                updated_at=CURRENT_TIMESTAMP;
        """, (rating_key, server_type, str(server_id), str(cover_art_id or "")))
    conn.close()


def set_server_ids_batch(
    rows: List[Tuple[int, str, str, str]],
    db_path: Optional[str] = None,
) -> None:
    """Batch-persists (rating_key, server_type, server_id, cover_art_id) tuples."""
    if not rows:
        return
    path = db_path or config.DB_PATH
    conn = sqlite3.connect(path, timeout=10.0)
    with conn:
        init_server_ids_table(conn)
        conn.executemany("""
            INSERT INTO server_ids (rating_key, server_type, server_id, cover_art_id, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(rating_key) DO UPDATE SET
                server_type=excluded.server_type,
                server_id=excluded.server_id,
                cover_art_id=excluded.cover_art_id,
                updated_at=CURRENT_TIMESTAMP;
        """, rows)
    conn.close()


def get_server_id(
    rating_key: int,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Returns the mapping dict for rating_key, or None if not found."""
    path = db_path or config.DB_PATH
    conn = sqlite3.connect(path, timeout=10.0)
    try:
        init_server_ids_table(conn)
        cur = conn.execute("SELECT server_type, server_id, cover_art_id FROM server_ids WHERE rating_key = ?", (rating_key,))
        row = cur.fetchone()
        if row:
            return {"server_type": row[0], "server_id": row[1], "cover_art_id": row[2]}
    finally:
        conn.close()
    return None
