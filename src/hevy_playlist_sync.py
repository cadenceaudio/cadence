#!/usr/bin/env python3
"""
src/hevy_playlist_sync.py
Rolling Hevy Routine Playlist Synchronizer for Cadence.
Zero external dependencies (Python standard library only).
Maintains up-to-date Plex playlists for the athlete's top N (default 5, adjustable 1-20)
most relevant Hevy routines, automatically expanding and pruning as routines rotate.
"""
from __future__ import annotations

import datetime
import json
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional

try:
    from src.config import (
        HEVY_PLAYLIST_STATE_PATH,
        clamp_hevy_routine_playlists_limit,
        get_hevy_routine_playlists_limit,
    )
except ImportError:
    from config import (
        HEVY_PLAYLIST_STATE_PATH,
        clamp_hevy_routine_playlists_limit,
        get_hevy_routine_playlists_limit,
    )

RECENTLY_UPDATED_WINDOW_SECONDS = 72 * 3600  # 72 hours


def _parse_iso_timestamp(ts_str: Optional[str]) -> float:
    """Parses ISO-8601 timestamp strings into POSIX epoch seconds using stdlib."""
    if not ts_str or not isinstance(ts_str, str):
        return 0.0
    cleaned = ts_str.strip()
    if not cleaned:
        return 0.0
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def _normalize_title(title: Optional[str]) -> str:
    if not title:
        return ""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", title.lower())).strip()


def _routine_timestamp(routine: Dict[str, Any]) -> float:
    updated = _parse_iso_timestamp(routine.get("updated_at"))
    created = _parse_iso_timestamp(routine.get("created_at"))
    return max(updated, created)


def resolve_target_routines(
    limit: Optional[int] = None,
    routines: Optional[List[Dict[str, Any]]] = None,
    workouts: Optional[List[Dict[str, Any]]] = None,
    now_ts: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Resolves the target Hevy routines to maintain as Plex playlists, up to `limit` (clamped 1-20):
      1. Newly created or updated routines within the last 72 hours (sorted newest first),
         so routines just pushed by Equilibrium are immediately staged on Plex.
      2. Most recently performed routines from Hevy workout history (matched by `routine_id`
         or normalized title, sorted by most recent workout `start_time` descending).
      3. Backfill with remaining saved routines ordered by `updated_at`/`created_at` descending.
    """
    target_limit = clamp_hevy_routine_playlists_limit(
        limit if limit is not None else get_hevy_routine_playlists_limit()
    )
    current_ts = float(now_ts if now_ts is not None else time.time())
    cutoff_72h = current_ts - RECENTLY_UPDATED_WINDOW_SECONDS

    if routines is None:
        try:
            try:
                from src import hevy_bridge
            except ImportError:
                import hevy_bridge
            routines = hevy_bridge.get_all_hevy_routines() or []
        except Exception:
            routines = []

    if workouts is None:
        try:
            try:
                from src import hevy_bridge
            except ImportError:
                import hevy_bridge
            key = hevy_bridge.get_hevy_api_key_info()
            workouts = hevy_bridge.fetch_workouts_from_api(key["key"]) if key.get("configured") else []
        except Exception:
            workouts = []

    all_routines = [r for r in (routines or []) if r and r.get("id")]
    if not all_routines:
        return []

    routine_by_id: Dict[str, Dict[str, Any]] = {
        str(r["id"]): r for r in all_routines
    }
    routine_by_norm_title: Dict[str, Dict[str, Any]] = {}
    for r in sorted(all_routines, key=_routine_timestamp, reverse=True):
        norm_t = _normalize_title(r.get("title"))
        if norm_t and norm_t not in routine_by_norm_title:
            routine_by_norm_title[norm_t] = r

    selected: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add_routine(r: Dict[str, Any], reason: str) -> None:
        rid = str(r.get("id") or "")
        if not rid or rid in seen_ids or len(selected) >= target_limit:
            return
        seen_ids.add(rid)
        enriched = dict(r)
        enriched["_sync_reason"] = reason
        selected.append(enriched)

    # Tier 1: Newly created/updated routines within the last 72 hours
    fresh_72h = [
        r for r in all_routines if _routine_timestamp(r) >= cutoff_72h
    ]
    fresh_72h.sort(key=_routine_timestamp, reverse=True)
    for r in fresh_72h:
        _add_routine(r, "updated_last_72h")

    # Tier 2: Most recently performed routines from workout history
    sorted_workouts = sorted(
        list(workouts or []),
        key=lambda w: max(
            _parse_iso_timestamp(w.get("start_time")),
            _parse_iso_timestamp(w.get("end_time")),
            _parse_iso_timestamp(w.get("created_at")),
        ),
        reverse=True,
    )
    for w in sorted_workouts:
        if len(selected) >= target_limit:
            break
        w_rid = str(w.get("routine_id") or "")
        matched = routine_by_id.get(w_rid) if w_rid else None
        if not matched:
            w_norm = _normalize_title(w.get("title"))
            matched = routine_by_norm_title.get(w_norm) if w_norm else None
        if matched:
            _add_routine(matched, "recently_performed")

    # Tier 3: Backfill with remaining routines sorted by updated_at/created_at desc
    remaining = sorted(all_routines, key=_routine_timestamp, reverse=True)
    for r in remaining:
        if len(selected) >= target_limit:
            break
        _add_routine(r, "recent_fallback")

    return selected[:target_limit]


def load_playlist_sync_state(
    state_path: str = HEVY_PLAYLIST_STATE_PATH,
) -> Dict[str, Any]:
    """Loads persisted Hevy->Plex playlist state from hevy_routine_playlists.json."""
    if not os.path.exists(state_path):
        return {"limit": get_hevy_routine_playlists_limit(), "playlists": {}}
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
            if isinstance(data, dict):
                data.setdefault("playlists", {})
                return data
    except Exception:
        pass
    return {"limit": get_hevy_routine_playlists_limit(), "playlists": {}}


def save_playlist_sync_state(
    state: Dict[str, Any], state_path: str = HEVY_PLAYLIST_STATE_PATH
) -> None:
    """Atomically writes Hevy->Plex playlist state to hevy_routine_playlists.json."""
    os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
    tmp_path = f"{state_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
    os.replace(tmp_path, state_path)


def _default_plex_delete_playlist(rating_key: str) -> bool:
    """Deletes a playlist on Plex via plex_client."""
    try:
        try:
            from src import plex_client
        except ImportError:
            import plex_client
        res = plex_client.delete_playlist(rating_key)
        return bool(res.get("success", False)) if isinstance(res, dict) else bool(res)
    except Exception:
        return False


def _default_plex_upsert_playlist(
    routine: Dict[str, Any], existing_entry: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Default Plex playlist creator/updater for a Hevy routine delegating to the
    canonical curate_and_push_hevy_routine in hevy_bridge (Single Source of Truth).
    """
    routine_id = str(routine["id"])
    clean_title = (routine.get("title") or "Workout").strip()

    try:
        try:
            from src import hevy_bridge
        except ImportError:
            import hevy_bridge
        return hevy_bridge.curate_and_push_hevy_routine(
            routine=routine,
            existing_entry=existing_entry,
            force_reroll=bool(existing_entry),
            trigger="routine_update" if existing_entry else "new_routine",
        )
    except Exception as exc:
        return {"success": False, "routine_id": routine_id, "routine_title": clean_title, "error": str(exc)}


def sync_recent_hevy_playlists(
    limit: Optional[int] = None,
    force_refresh: bool = False,
    prune_older: bool = True,
    routines: Optional[List[Dict[str, Any]]] = None,
    workouts: Optional[List[Dict[str, Any]]] = None,
    state_path: str = HEVY_PLAYLIST_STATE_PATH,
    plex_upsert_fn: Optional[Callable[[Dict[str, Any], Optional[Dict[str, Any]]], Dict[str, Any]]] = None,
    plex_delete_fn: Optional[Callable[[str], bool]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Synchronizes the top `limit` Hevy routines (smart blend of 72h updated + recently
    performed) to Plex playlists:
      - Creates/updates playlists for target routines.
      - Dynamically prunes older playlists from Plex when `limit` shrinks or when newer
        routines rotate older ones out of the active window (`prune_older=True`).
      - Dynamically expands and builds new playlists when `limit` increases.
      - Persists state in `data/hevy_routine_playlists.json`.
    """
    effective_limit = clamp_hevy_routine_playlists_limit(
        limit if limit is not None else get_hevy_routine_playlists_limit()
    )
    upsert_cb = plex_upsert_fn or _default_plex_upsert_playlist
    delete_cb = plex_delete_fn or _default_plex_delete_playlist

    state = load_playlist_sync_state(state_path=state_path)
    previous_playlists: Dict[str, Dict[str, Any]] = dict(state.get("playlists") or {})

    target_routines = resolve_target_routines(
        limit=effective_limit,
        routines=routines,
        workouts=workouts,
        now_ts=now_ts,
    )
    target_ids = {str(r["id"]) for r in target_routines}

    created: List[str] = []
    updated: List[str] = []
    kept: List[str] = []
    pruned: List[str] = []

    new_playlists_map: Dict[str, Dict[str, Any]] = {}

    for routine in target_routines:
        rid = str(routine["id"])
        existing = previous_playlists.get(rid)
        routine_ver = str(routine.get("updated_at") or routine.get("created_at") or "")
        clean_title = (routine.get("title") or "Workout").strip()

        needs_upsert = (
            force_refresh
            or existing is None
            or existing.get("routine_updated_at") != routine_ver
            or existing.get("routine_title") != clean_title
        )

        if needs_upsert:
            entry = upsert_cb(routine, existing)
            if isinstance(entry, dict) and entry.get("success") is False:
                if existing is not None:
                    new_playlists_map[rid] = existing
                continue
            new_playlists_map[rid] = entry
            if existing is None:
                created.append(rid)
            else:
                updated.append(rid)
        else:
            new_playlists_map[rid] = existing
            kept.append(rid)

    # Prune older playlists that rotated out or exceeded the new limit
    for old_rid, old_entry in previous_playlists.items():
        if old_rid not in target_ids:
            if prune_older:
                rating_key = str(old_entry.get("plex_rating_key") or "")
                if rating_key:
                    delete_cb(rating_key)
                pruned.append(old_rid)
            else:
                new_playlists_map[old_rid] = old_entry

    updated_state = dict(state)
    updated_state.update({
        "limit": effective_limit,
        "last_synced_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "playlists": new_playlists_map,
    })
    save_playlist_sync_state(updated_state, state_path=state_path)

    return {
        "limit": effective_limit,
        "target_routine_ids": [str(r["id"]) for r in target_routines],
        "created": created,
        "updated": updated,
        "kept": kept,
        "pruned": pruned,
        "active_count": len(new_playlists_map),
        "state_path": state_path,
    }
