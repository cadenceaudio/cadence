"""Hevy routine lifecycle events and auto sync.

Split out of hevy_bridge.py; everything is re-exported from hevy_bridge (import hevy_bridge, not hevy_sync, to avoid the cycle).
Helpers are called as `hb.<name>` so patches on `hevy_bridge.<name>` keep working.
"""
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
import json
import os

import hevy_bridge as hb
import wearable_sync


def detect_routine_lifecycle_events(
    routines: Optional[List[Dict[str, Any]]] = None,
    state_path: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """
    STRICT EVENT-ONLY GATEKEEPER:
    Detects genuine routine creation and update events vs persisted baseline.
    Never triggers bulk curation of existing un-synced routines.
    """
    try:
        from hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
    except ImportError:
        from src.hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
    from config import HEVY_PLAYLIST_STATE_PATH

    sp = state_path or HEVY_PLAYLIST_STATE_PATH
    state = load_playlist_sync_state(state_path=sp)

    if routines is None:
        routines = hb.get_all_hevy_routines(force_refresh=force_refresh) or []

    all_routines = [r for r in routines if r and (r.get("id") or r.get("routine_id"))]
    routine_snapshots = dict(state.get("routine_snapshots") or {})

    created_events = []
    updated_events = []
    skipped_events = []

    baseline_initialized = state.get("baseline_initialized", False)

    # 1. Cold baseline seeding: first run records current routines silently without curating
    if not baseline_initialized or not state.get("baseline_seeded_at"):
        now_iso = datetime.now().isoformat()
        for r in all_routines:
            rid = str(r.get("id") or r.get("routine_id"))
            if not rid or rid in ("r1", "r2", "r3"):
                continue
            h = hb.compute_routine_content_hash(r)
            routine_snapshots[rid] = {
                "content_hash": h,
                "title": r.get("title", ""),
                "updated_at": r.get("updated_at") or r.get("created_at") or "",
                "recorded_at": now_iso,
            }
        for dummy in ("r1", "r2", "r3"):
            routine_snapshots.pop(dummy, None)

        state["baseline_initialized"] = True
        state["baseline_seeded_at"] = now_iso
        state["routine_snapshots"] = routine_snapshots
        save_playlist_sync_state(state, state_path=sp)
        return {
            "baseline_initialized": True,
            "created_events": [],
            "updated_events": [],
            "skipped_count": len(all_routines),
            "state": "baseline_seeded",
        }

    # Helper to parse ISO-8601 timestamps
    def _parse_ts(ts_str: str) -> float:
        if not ts_str:
            return 0.0
        try:
            s = str(ts_str).replace("Z", "+00:00")
            return datetime.fromisoformat(s).timestamp()
        except Exception:
            return 0.0

    baseline_ts = _parse_ts(state.get("baseline_seeded_at"))

    # 2. Delta Detection: compare each routine against snapshot
    absorbed_new_baseline = False
    for r in all_routines:
        rid = str(r.get("id") or r.get("routine_id"))
        if not rid or rid in ("r1", "r2", "r3"):
            continue

        curr_hash = hb.compute_routine_content_hash(r)
        r_upd_str = r.get("updated_at") or r.get("created_at") or ""
        r_upd_ts = _parse_ts(r_upd_str)

        if rid not in routine_snapshots:
            if baseline_ts > 0 and r_upd_ts > 0 and r_upd_ts <= baseline_ts:
                # Pre-existing historical routine discovered later: absorb silently
                routine_snapshots[rid] = {
                    "content_hash": curr_hash,
                    "title": r.get("title", ""),
                    "updated_at": r_upd_str,
                    "recorded_at": datetime.now().isoformat(),
                }
                skipped_events.append(rid)
                absorbed_new_baseline = True
            else:
                # Genuine new routine created after baseline
                created_events.append(r)
        else:
            prev = routine_snapshots[rid]
            status_is_changed = (r.get("sync_status") == "changed" or r.get("has_update_delta") is True)
            if prev.get("content_hash") != curr_hash or status_is_changed:
                updated_events.append(r)
            else:
                skipped_events.append(rid)

    if absorbed_new_baseline:
        state["routine_snapshots"] = routine_snapshots
        save_playlist_sync_state(state, state_path=sp)

    return {
        "baseline_initialized": True,
        "created_events": created_events,
        "updated_events": updated_events,
        "skipped_count": len(skipped_events),
        "state": "deltas_detected",
    }


def auto_sync_hevy_events(
    padding_pct: Optional[int] = None,
    force_refresh: bool = False,
    provider: Optional[str] = None,
    target_routine_id: Optional[str] = None,
    force_reroll: bool = True,
    sonic_bridge_mode: Optional[str] = None,
    genre_override: Optional[str] = None,
    model: Optional[str] = None,
    trigger: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes autonomous sync ONLY on genuine routine creation or update events.
    If target_routine_id is provided, specifically processes that routine.
    """
    try:
        from hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
    except ImportError:
        from src.hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
    from config import HEVY_PLAYLIST_STATE_PATH

    if target_routine_id:
        all_r = hb.get_all_hevy_routines(force_refresh=force_refresh)
        target_id_str = str(target_routine_id)
        target = next(
            (
                r for r in all_r
                if str(r.get("id") or r.get("routine_id")) == target_id_str
                or target_id_str in [str(a) for a in (r.get("alias_ids") or [])]
            ),
            None,
        )
        if not target:
            return {"success": False, "error": f"Routine ID '{target_routine_id}' not found."}

        try:
            enriched = hb.enrich_routines_with_sync_status([target])
            if enriched:
                target = enriched[0]
        except Exception:
            pass

        state = load_playlist_sync_state(HEVY_PLAYLIST_STATE_PATH)
        playlists = dict(state.get("playlists") or {})
        routine_snapshots = dict(state.get("routine_snapshots") or {})

        rid = str(target.get("id") or target.get("routine_id") or target_id_str)
        existing_entry = playlists.get(rid)
        if not existing_entry:
            for alias in (target.get("alias_ids") or []):
                if str(alias) in playlists:
                    existing_entry = playlists.get(str(alias))
                    break

        resolved_trigger = trigger or ("reroll" if force_reroll else "manual_curate")
        res = hb.curate_and_push_hevy_routine(
            target,
            padding_pct=padding_pct,
            provider=provider,
            force_reroll=force_reroll,
            existing_entry=existing_entry,
            sonic_bridge_mode=sonic_bridge_mode,
            genre_override=genre_override,
            model=model,
            trigger=resolved_trigger,
        )
        if res.get("success"):
            playlists[rid] = res
            routine_snapshots[rid] = {
                "content_hash": res.get("content_hash") or hb.compute_routine_content_hash(target),
                "title": target.get("title", ""),
                "updated_at": target.get("updated_at") or target.get("created_at") or "",
                "recorded_at": datetime.now().isoformat(),
            }
            state["playlists"] = playlists
            state["routine_snapshots"] = routine_snapshots
            state["last_event_synced_at"] = datetime.now().isoformat()
            save_playlist_sync_state(state, HEVY_PLAYLIST_STATE_PATH)

        return {"success": bool(res.get("success")), "manual_curated": res}

    try:
        import config
        if not target_routine_id and not config.get_hevy_auto_curate_enabled():
            return {
                "success": True,
                "auto_curate_disabled": True,
                "created_count": 0,
                "updated_count": 0,
                "skipped_count": 0,
                "curated": [],
            }
    except Exception:
        pass

    events = hb.detect_routine_lifecycle_events(force_refresh=force_refresh)
    created = events.get("created_events", [])
    updated = events.get("updated_events", [])
    if created or updated:
        wearable_sync.ensure_fresh_wearables(force=True, include_hevy=True)

    curated_results = []
    created_count = 0
    updated_count = 0
    state = load_playlist_sync_state(HEVY_PLAYLIST_STATE_PATH)
    playlists = dict(state.get("playlists") or {})
    routine_snapshots = dict(state.get("routine_snapshots") or {})

    for r in created:
        rid = str(r.get("id") or r.get("routine_id"))
        res = hb.curate_and_push_hevy_routine(
            r,
            padding_pct=padding_pct,
            provider=provider,
            force_reroll=False,
            sonic_bridge_mode=sonic_bridge_mode,
            model=model,
            trigger="new_routine",
            refresh_providers=False,
        )
        if res.get("success"):
            playlists[rid] = res
            routine_snapshots[rid] = {
                "content_hash": res.get("content_hash") or hb.compute_routine_content_hash(r),
                "title": r.get("title", ""),
                "updated_at": r.get("updated_at") or r.get("created_at") or "",
                "recorded_at": datetime.now().isoformat(),
            }
            curated_results.append(res)
            created_count += 1
            # Persist immediately to prevent duplicate runs if subsequent routines timeout
            state["playlists"] = playlists
            state["routine_snapshots"] = routine_snapshots
            state["last_event_synced_at"] = datetime.now().isoformat()
            save_playlist_sync_state(state, HEVY_PLAYLIST_STATE_PATH)

    for r in updated:
        rid = str(r.get("id") or r.get("routine_id"))
        existing_entry = playlists.get(rid)
        res = hb.curate_and_push_hevy_routine(
            r,
            padding_pct=padding_pct,
            provider=provider,
            force_reroll=True,
            existing_entry=existing_entry,
            sonic_bridge_mode=sonic_bridge_mode,
            model=model,
            trigger="routine_update",
            refresh_providers=False,
        )
        if res.get("success"):
            playlists[rid] = res
            routine_snapshots[rid] = {
                "content_hash": res.get("content_hash") or hb.compute_routine_content_hash(r),
                "title": r.get("title", ""),
                "updated_at": r.get("updated_at") or r.get("created_at") or "",
                "recorded_at": datetime.now().isoformat(),
            }
            curated_results.append(res)
            updated_count += 1
            # Persist immediately to prevent duplicate runs if subsequent routines timeout
            state["playlists"] = playlists
            state["routine_snapshots"] = routine_snapshots
            state["last_event_synced_at"] = datetime.now().isoformat()
            save_playlist_sync_state(state, HEVY_PLAYLIST_STATE_PATH)

    state["playlists"] = playlists
    state["routine_snapshots"] = routine_snapshots
    state["last_event_synced_at"] = datetime.now().isoformat()
    save_playlist_sync_state(state, HEVY_PLAYLIST_STATE_PATH)

    return {
        "success": True,
        "created_count": created_count,
        "updated_count": updated_count,
        "skipped_count": events.get("skipped_count", 0),
        "curated": curated_results,
    }


def get_hevy_sync_metadata() -> Dict[str, Any]:
    """
    Returns synchronization metadata and timestamp from the routine cache.
    """
    for p in [hb.HEVY_CACHE_FILE]:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    fetched_at = int(float(data.get("fetched_at", 0)))
                    if fetched_at > 0:
                        iso_str = datetime.fromtimestamp(fetched_at, tz=timezone.utc).isoformat()
                        return {
                            "last_sync_epoch": fetched_at,
                            "last_sync_iso": iso_str,
                            "routine_count": int(data.get("count", len(data.get("routines", [])))),
                            "sync_source": "hevy_api" if hb.get_hevy_api_key() else "cache",
                        }
            except Exception:
                pass
            try:
                mtime = int(os.path.getmtime(p))
                return {
                    "last_sync_epoch": mtime,
                    "last_sync_iso": "",
                    "routine_count": 0,
                    "sync_source": "cache",
                }
            except Exception:
                pass
    return {
        "last_sync_epoch": 0,
        "last_sync_iso": "",
        "routine_count": 0,
        "sync_source": "none",
    }
