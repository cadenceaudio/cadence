"""
src/dj/history_store.py
Persistent artist-cooldown history storage: path resolution, atomic writes, and
load/migrate/prune of ai_dj_history.json. Kept separate from dj.history so that
dj.cooldown can import it at module top without a circular import.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Set

import config
from config import PENDING_PLAYLIST_JSON
import library_db

HISTORY_FILE = os.path.join(os.path.dirname(PENDING_PLAYLIST_JSON), "ai_dj_history.json")
DEFAULT_MAX_ARTISTS: int = 300
MAX_COOLDOWN_DAYS: int = 90  # retention ceiling; dj.cooldown re-uses it as the setting's upper bound


def _resolve_history_file(explicit_path: Optional[str] = None) -> str:
    """
    Resolves the history file path dynamically to respect monkeypatching on `src.ai_dj` or `ai_dj`
    during tests.
    """
    if explicit_path:
        return explicit_path
    for mod_name in ("src.ai_dj", "ai_dj"):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, "HISTORY_FILE"):
            return getattr(mod, "HISTORY_FILE")
    return HISTORY_FILE


def _atomic_write_json(target_file: str, payload: Dict[str, Any]) -> None:
    """Atomically writes JSON payload to target_file via tempfile in same directory + os.replace."""
    parent = os.path.dirname(os.path.abspath(target_file))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".ai_dj_history_", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        os.replace(tmp_path, target_file)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _resolve_library_artist_displays() -> Dict[str, str]:
    """Best-effort map of normalized artist name -> canonical display name from active SQLite cache."""
    mapping: Dict[str, str] = {}
    try:
        db_path = config.get_active_db_path()
        if not db_path or not os.path.exists(db_path):
            return mapping
        conn = sqlite3.connect(db_path, timeout=2.0)
        try:
            rows = conn.execute("SELECT DISTINCT artist FROM tracks WHERE artist IS NOT NULL AND artist != ''").fetchall()
            for (raw_artist,) in rows:
                disp = str(raw_artist or "").strip()
                norm = library_db.normalize_artist_name(disp)
                if norm and norm not in mapping:
                    mapping[norm] = disp
        finally:
            conn.close()
    except Exception:
        pass
    return mapping


def load_and_migrate_history_data(
    history_file: Optional[str] = None,
    days: Optional[int] = None,
    now: Optional[float] = None,
    max_artists: int = DEFAULT_MAX_ARTISTS,
) -> Dict[str, Any]:
    """
    Loads ai_dj_history.json, migrates legacy recent_artists entries with ts = now,
    prunes entries older than the cooldown window, and persists changes atomically.
    """
    target_file = _resolve_history_file(history_file)
    now_ts = float(now if now is not None else time.time())
    # Retain up to the maximum window so lowering then raising the setting never loses history;
    # the active window is enforced by readers (dj.cooldown / cli_cooldown).
    cutoff = now_ts - (MAX_COOLDOWN_DAYS * 86400.0)

    if not os.path.exists(target_file):
        return {
            "recent_keys": [],
            "recent_signatures": [],
            "recent_artists": [],
            "artist_last_used": {},
        }

    try:
        with open(target_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        try:
            if os.path.exists(target_file):
                os.replace(target_file, f"{target_file}.corrupt.{int(time.time())}")
        except OSError:
            pass
        return {
            "recent_keys": [],
            "recent_signatures": [],
            "recent_artists": [],
            "artist_last_used": {},
        }

    recent_keys = list(data.get("recent_keys", []))
    recent_sigs = list(data.get("recent_signatures", []))
    recent_artists = list(data.get("recent_artists", []))
    raw_last_used = data.get("artist_last_used")
    had_last_used = isinstance(raw_last_used, dict)

    artist_last_used: Dict[str, Dict[str, Any]] = {}
    mutated = not had_last_used and bool(recent_artists)

    if had_last_used:
        for k, v in raw_last_used.items():
            a_norm = library_db.normalize_artist_name(k) or str(k).strip().lower()
            if not a_norm:
                continue
            if isinstance(v, dict):
                disp = str(v.get("display") or k).strip() or a_norm
                try:
                    ts_val = float(v.get("ts", now_ts))
                except (TypeError, ValueError):
                    ts_val = now_ts
            elif isinstance(v, (int, float)):
                disp = str(k).strip() or a_norm
                ts_val = float(v)
            else:
                disp = str(k).strip() or a_norm
                ts_val = now_ts
            artist_last_used[a_norm] = {"display": disp, "ts": ts_val}

    # Migrate legacy recent_artists entries that lack artist_last_used records with ts = now
    display_lookup: Optional[Dict[str, str]] = None
    for raw_a in recent_artists:
        a_norm = library_db.normalize_artist_name(raw_a) or str(raw_a).strip().lower()
        if a_norm and a_norm not in artist_last_used:
            if display_lookup is None:
                display_lookup = _resolve_library_artist_displays()
            disp = display_lookup.get(a_norm) or str(raw_a).strip() or a_norm
            artist_last_used[a_norm] = {
                "display": disp,
                "ts": now_ts,
            }
            mutated = True

    # Upgrade any previously migrated lowercase normalized displays if library DB has canonical casing
    needs_upgrade = [a for a, info in artist_last_used.items() if info.get("display") == a]
    if needs_upgrade:
        if display_lookup is None:
            display_lookup = _resolve_library_artist_displays()
        for a in needs_upgrade:
            if a in display_lookup and display_lookup[a] != a:
                artist_last_used[a]["display"] = display_lookup[a]
                mutated = True

    # Prune entries older than the active window
    expired = [a for a, info in artist_last_used.items() if float(info.get("ts", 0)) <= cutoff]
    if expired:
        for a in expired:
            del artist_last_used[a]
        mutated = True

    # Keep recent_artists synchronized with active artist_last_used entries
    kept_artists: List[str] = []
    seen: Set[str] = set()
    for raw_a in recent_artists:
        a_norm = library_db.normalize_artist_name(raw_a) or str(raw_a).strip().lower()
        if a_norm in artist_last_used and a_norm not in seen:
            kept_artists.append(a_norm)
            seen.add(a_norm)
    for a_norm in artist_last_used:
        if a_norm not in seen:
            kept_artists.append(a_norm)
            seen.add(a_norm)
    kept_artists = kept_artists[-max_artists:]
    if kept_artists != recent_artists:
        mutated = True

    payload = {
        "recent_keys": recent_keys,
        "recent_signatures": recent_sigs,
        "recent_artists": kept_artists,
        "artist_last_used": artist_last_used,
    }
    if mutated:
        try:
            _atomic_write_json(target_file, payload)
        except Exception:
            pass
    return payload
