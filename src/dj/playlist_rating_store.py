"""Atomic JSON sidecar store for Active on Server playlist ratings.

Stores Up / OK / Down ratings keyed by server playlist ID (with alternate IDs
for multi-server twins) so unarchived or pruned active playlists stay rated.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

import config
from core.atomic_io import atomic_write_json

VALID_RATINGS: Set[str] = {"up", "ok", "down"}


def default_ratings_path() -> Path:
    return Path(config.APP_SUPPORT_STATE_DIR) / "active_playlist_ratings.json"


def _clean_ids(ids: Iterable[Any]) -> List[str]:
    seen: Set[str] = set()
    ordered: List[str] = []
    for raw in ids:
        val = str(raw or "").strip()
        if val and val not in seen:
            seen.add(val)
            ordered.append(val)
    return ordered


def load_ratings_map(ratings_file: Optional[Path] = None) -> Dict[str, Dict[str, Any]]:
    path = Path(ratings_file) if ratings_file is not None else default_ratings_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    raw_ratings = data.get("ratings")
    if not isinstance(raw_ratings, dict):
        return {}
    cleaned: Dict[str, Dict[str, Any]] = {}
    for key, val in raw_ratings.items():
        k = str(key or "").strip()
        if k and isinstance(val, dict):
            cleaned[k] = dict(val)
    return cleaned


def _save_ratings_map(ratings_map: Dict[str, Dict[str, Any]], ratings_file: Optional[Path] = None) -> None:
    path = Path(ratings_file) if ratings_file is not None else default_ratings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {"version": 1, "ratings": ratings_map})


def _record_ids(key: str, rec: Dict[str, Any]) -> Set[str]:
    out = {key}
    for raw in rec.get("ids") or []:
        val = str(raw or "").strip()
        if val:
            out.add(val)
    return out


def lookup_rating(candidate_ids: Iterable[str], ratings_map: Dict[str, Dict[str, Any]]) -> Optional[str]:
    cids = set(_clean_ids(candidate_ids))
    if not cids or not ratings_map:
        return None
    for cid in cids:
        rec = ratings_map.get(cid)
        if isinstance(rec, dict):
            r = str(rec.get("rating") or "").strip().lower()
            if r in VALID_RATINGS:
                return r
    for key, rec in ratings_map.items():
        if not isinstance(rec, dict):
            continue
        if _record_ids(key, rec) & cids:
            r = str(rec.get("rating") or "").strip().lower()
            if r in VALID_RATINGS:
                return r
    return None


def set_sidecar_rating(
    primary_id: str,
    rating: Optional[str],
    all_ids: Iterable[str] = (),
    title: str = "",
    ratings_file: Optional[Path] = None,
    now_ts: Optional[float] = None,
) -> None:
    """Persists or clears a rating record for `primary_id` and its `all_ids` twins."""
    pid = str(primary_id or "").strip()
    if not pid:
        return
    clean_all = _clean_ids([pid, *all_ids])
    id_set = set(clean_all)

    ratings_map = load_ratings_map(ratings_file)
    for key in list(ratings_map.keys()):
        if _record_ids(key, ratings_map[key]) & id_set:
            ratings_map.pop(key, None)

    norm = str(rating or "").strip().lower()
    if norm in VALID_RATINGS:
        ts = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        updated_at = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        ratings_map[pid] = {
            "rating": norm,
            "updated_at": updated_at,
            "title": str(title or "").strip(),
            "ids": clean_all,
        }

    _save_ratings_map(ratings_map, ratings_file)


def sync_existing_sidecar_rating(
    candidate_ids: Iterable[str],
    rating: Optional[str],
    title: str = "",
    ratings_file: Optional[Path] = None,
    now_ts: Optional[float] = None,
) -> bool:
    """Updates or removes matching existing sidecar records so archive edits never go stale."""
    id_set = set(_clean_ids(candidate_ids))
    if not id_set:
        return False
    ratings_map = load_ratings_map(ratings_file)
    if not ratings_map:
        return False

    matched_keys = [k for k, rec in ratings_map.items() if _record_ids(k, rec) & id_set]
    if not matched_keys:
        return False

    norm = str(rating or "").strip().lower()
    if norm not in VALID_RATINGS:
        for k in matched_keys:
            ratings_map.pop(k, None)
    else:
        ts = float(now_ts if now_ts is not None else datetime.now(timezone.utc).timestamp())
        updated_at = datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
        for k in matched_keys:
            rec = dict(ratings_map[k])
            rec["rating"] = norm
            rec["updated_at"] = updated_at
            if title:
                rec["title"] = str(title).strip()
            rec["ids"] = _clean_ids([*(rec.get("ids") or []), *id_set])
            ratings_map[k] = rec

    _save_ratings_map(ratings_map, ratings_file)
    return True


def clear_ratings_for_ids(candidate_ids: Iterable[str], ratings_file: Optional[Path] = None) -> int:
    """Removes any sidecar rating matching `candidate_ids` and returns the count cleared."""
    id_set = set(_clean_ids(candidate_ids))
    if not id_set:
        return 0
    ratings_map = load_ratings_map(ratings_file)
    if not ratings_map:
        return 0

    removed = 0
    for key in list(ratings_map.keys()):
        if _record_ids(key, ratings_map[key]) & id_set:
            ratings_map.pop(key, None)
            removed += 1
    if removed:
        _save_ratings_map(ratings_map, ratings_file)
    return removed
