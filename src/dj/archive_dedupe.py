"""Collapse per-destination archive twins.

A push to Plex and Navidrome archives the same generation once per destination (different
playlist ids, same title, minute and size). The UI should show it once.
"""
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Set

from core import playlist_classes


def _key(entry: Dict[str, Any]) -> tuple:
    return (
        entry.get("title"),
        str(entry.get("pushed_at") or "")[:16],
        entry.get("track_count"),
        entry.get("duration_ms"),
    )


def collapse_twins(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Keep one entry per (title, minute, size); prefer the one that records a model.
    The survivor lists the others under `twin_ids`. Input order is preserved."""
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for e in entries:
        groups.setdefault(_key(e), []).append(e)
    out = []
    for e in entries:
        group = groups.get(_key(e))
        if group is None:
            continue
        best = next((g for g in group if g.get("model")), group[0])
        if not best.get("user_rating"):
            inherited_rating = next((g.get("user_rating") for g in group if g.get("user_rating")), None)
            if inherited_rating:
                best["user_rating"] = inherited_rating
        best["twin_ids"] = [g["archive_id"] for g in group if g is not best]
        out.append(best)
        groups[_key(e)] = None  # type: ignore[assignment]
    return out


def expand_with_twins(entries: Iterable[Dict[str, Any]], archive_ids: Set[str]) -> Set[str]:
    """archive_ids plus the twins of any selected entry."""
    expanded = set(archive_ids)
    for e in entries:
        if e.get("archive_id") in archive_ids:
            expanded.update(e.get("twin_ids") or [])
    return expanded


def is_non_ai_auto_archive(entry: Any) -> bool:
    """True for zero-LLM Cadence Picks and Personal Mixes archive entries that shouldn't clutter AI Archive."""
    if not isinstance(entry, dict):
        return False
    if str(entry.get("model") or "").strip():
        return False
    return playlist_classes.is_non_ai_auto_playlist(str(entry.get("title") or ""))


def prune_non_ai_archive_slugs(archive_dir: Path) -> int:
    """Removes orphaned `_title_*.json` mirrors belonging to zero-LLM Picks or Personal Mixes."""
    removed = 0
    for slug_file in archive_dir.glob("_title_*.json"):
        try:
            with open(slug_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if is_non_ai_auto_archive(data):
                slug_file.unlink(missing_ok=True)
                removed += 1
        except Exception:
            pass
    return removed
