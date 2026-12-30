"""
src/dj/wishlist.py
Persistent storage and manager for Crate Digger artist wish lists and dismissals.
Zero external dependencies; reads/writes JSON to Application Support.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

from config import CACHE_DIR, APP_SUPPORT_STATE_DIR, DB_PATH
import library_db

WISHLIST_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "artist_wishlist.json")

def _load_wishlist_data() -> Dict[str, Any]:
    if os.path.exists(WISHLIST_FILE):
        try:
            with open(WISHLIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "version": 1,
        "bookmarked_artists": {},
        "dismissed_artists": {},
        "updated_at": 0,
    }

def _save_wishlist_data(data: Dict[str, Any]) -> bool:
    os.makedirs(os.path.dirname(WISHLIST_FILE), exist_ok=True)
    data["updated_at"] = int(time.time())
    try:
        temp_file = f"{WISHLIST_FILE}.tmp.{os.getpid()}"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(temp_file, WISHLIST_FILE)
        return True
    except Exception:
        return False

def add_to_wishlist(artist_data: Dict[str, Any]) -> bool:
    """
    Bookmarks an artist to the wish list.
    artist_data should include:
      artist_name, lineage_category, connected_library_artists,
      sonic_kinship_rationale, essential_albums
    """
    name = (artist_data.get("artist_name") or "").strip()
    if not name:
        return False
    data = _load_wishlist_data()
    key = name.lower()
    item = dict(artist_data)
    item["saved_at"] = int(time.time())
    # Remove from dismissed if previously dismissed
    data["dismissed_artists"].pop(key, None)
    data["bookmarked_artists"][key] = item
    return _save_wishlist_data(data)

def remove_from_wishlist(artist_name: str) -> bool:
    """Removes an artist from the wish list."""
    name = (artist_name or "").strip()
    if not name:
        return False
    data = _load_wishlist_data()
    key = name.lower()
    if key in data["bookmarked_artists"]:
        del data["bookmarked_artists"][key]
        return _save_wishlist_data(data)
    return True

def dismiss_artist(artist_name: str, reason: str = "not_my_vibe") -> bool:
    """
    Dismisses an artist so they are not recommended again by the LLM.
    """
    name = (artist_name or "").strip()
    if not name:
        return False
    data = _load_wishlist_data()
    key = name.lower()
    data["bookmarked_artists"].pop(key, None)
    data["dismissed_artists"][key] = {
        "artist_name": name,
        "dismissed_at": int(time.time()),
        "reason": reason,
    }
    return _save_wishlist_data(data)

def get_dismissed_artist_names() -> List[str]:
    """Returns list of normalized dismissed artist names."""
    data = _load_wishlist_data()
    return list(data.get("dismissed_artists", {}).keys())

def _library_artist_track_counts(db_path: Optional[str] = None) -> Dict[str, int]:
    """Returns `{lowercase_or_normalized_artist: track_count}` from library_db safely."""
    target = db_path or DB_PATH
    if not target or not os.path.exists(target):
        return {}
    counts: Dict[str, int] = {}
    conn = None
    try:
        conn = library_db.get_connection(target)
        for row in conn.execute("SELECT artist, COUNT(*) AS cnt FROM tracks WHERE COALESCE(artist, '') != '' GROUP BY artist;").fetchall():
            raw = str(row["artist"] or "").strip()
            cnt = int(row["cnt"] or 0)
            if not raw or cnt <= 0:
                continue
            low = raw.lower()
            counts[low] = max(counts.get(low, 0), cnt)
            norm = (library_db.normalize_artist_name(raw) or "").strip().lower()
            if norm:
                counts[norm] = max(counts.get(norm, 0), cnt)
    except Exception:
        return {}
    finally:
        if conn is not None:
            conn.close()
    return counts


def _matched_library_count(artist_name: str, counts: Dict[str, int]) -> int:
    low = (artist_name or "").strip().lower()
    if not low or not counts:
        return 0
    if low in counts:
        return int(counts[low])
    norm = (library_db.normalize_artist_name(artist_name) or "").strip().lower()
    return int(counts.get(norm, 0)) if norm else 0


def get_wishlist_items(artist_counts: Optional[Dict[str, int]] = None) -> List[Dict[str, Any]]:
    """Returns all bookmarked artists sorted newest first, annotated with library ownership."""
    data = _load_wishlist_data()
    counts = _library_artist_track_counts() if artist_counts is None else artist_counts
    items: List[Dict[str, Any]] = []
    for raw in data.get("bookmarked_artists", {}).values():
        entry = dict(raw)
        cnt = _matched_library_count(str(entry.get("artist_name") or ""), counts)
        entry["in_library"] = cnt > 0
        entry["library_track_count"] = cnt
        items.append(entry)
    items.sort(key=lambda x: x.get("saved_at", 0), reverse=True)
    return items


def clear_acquired_from_wishlist(artist_counts: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """Removes wish list artists that are already present in the user's library."""
    data = _load_wishlist_data()
    bookmarked = data.get("bookmarked_artists") or {}
    counts = _library_artist_track_counts() if artist_counts is None else artist_counts
    removed: List[str] = []
    for key in list(bookmarked.keys()):
        item = bookmarked.get(key) or {}
        name = str(item.get("artist_name") or key)
        if _matched_library_count(name, counts) > 0:
            removed.append(name)
            bookmarked.pop(key, None)
    if removed:
        data["bookmarked_artists"] = bookmarked
        _save_wishlist_data(data)
    return {
        "success": True,
        "removed": removed,
        "removed_count": len(removed),
        "wishlist": get_wishlist_items(artist_counts=counts),
    }

def export_wishlist_markdown() -> str:
    """Exports the wish list to clean, copyable Markdown format."""
    items = get_wishlist_items()
    if not items:
        return "# Cadence Artist Wish List\n\nNo artists currently bookmarked.\n"

    lines = [
        "# Cadence Crate Digger — Artist & Album Wish List",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"Total Bookmarked Artists: {len(items)}\n",
    ]

    for item in items:
        art = item.get("artist_name", "Unknown Artist")
        cat = item.get("lineage_category", "Discovery").replace("_", " ").title()
        kinship = item.get("sonic_kinship_rationale", "")
        connected = ", ".join(item.get("connected_library_artists", []))
        lines.append(f"## {art} ({cat})")
        if connected:
            lines.append(f"- **Plex Kinship**: Recommended via your listening to {connected}")
        if kinship:
            lines.append(f"- **Sound & Lineage**: {kinship}")

        albums = item.get("essential_albums", [])
        if albums:
            lines.append("- **Essential Albums**:")
            for alb in albums:
                title = alb.get("album_title", "Album")
                yr = alb.get("release_year")
                yr_str = f" ({yr})" if yr else ""
                acclaim = alb.get("acclaim_tier", "")
                tracks = ", ".join(alb.get("entry_point_tracks", []))
                lines.append(f"  - 💿 *{title}*{yr_str}")
                if acclaim:
                    lines.append(f"    - Acclaim: {acclaim}")
                if tracks:
                    lines.append(f"    - Audition Tracks: {tracks}")
        lines.append("")

    return "\n".join(lines)
