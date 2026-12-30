"""
src/state/sqlite_store.py
WAL-mode SQLite spill store for large staged curation envelopes (> 500 KB).
"""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Optional

DB_FILENAME = "staged_curations.sqlite"


def _db_path(state_dir: Path) -> Path:
    return Path(state_dir) / DB_FILENAME


def _connect(state_dir: Path) -> sqlite3.Connection:
    state_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_db_path(state_dir)), timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS staged_curations (
            slot TEXT PRIMARY KEY,
            payload TEXT NOT NULL,
            updated_at REAL NOT NULL
        );
        """
    )
    return conn


def save_blob(state_dir: Path, slot: str, payload_text: str) -> None:
    """Stores a serialized JSON envelope blob atomically in SQLite."""
    conn = _connect(Path(state_dir))
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO staged_curations (slot, payload, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(slot) DO UPDATE SET payload = excluded.payload, updated_at = excluded.updated_at;
                """,
                (slot, payload_text, time.time()),
            )
    finally:
        conn.close()


def load_blob(state_dir: Path, slot: str) -> Optional[str]:
    """Reads a serialized JSON envelope blob from SQLite, or None if missing."""
    db_file = _db_path(Path(state_dir))
    if not db_file.exists():
        return None
    conn = _connect(Path(state_dir))
    try:
        row = conn.execute(
            "SELECT payload FROM staged_curations WHERE slot = ?",
            (slot,),
        ).fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def delete_blob(state_dir: Path, slot: str) -> bool:
    """Deletes a slot entry from SQLite if the database exists."""
    db_file = _db_path(Path(state_dir))
    if not db_file.exists():
        return False
    conn = _connect(Path(state_dir))
    try:
        with conn:
            cur = conn.execute("DELETE FROM staged_curations WHERE slot = ?", (slot,))
            return cur.rowcount > 0
    finally:
        conn.close()
