"""Hevy routine snapshots, deltas and context.

Split out of hevy_bridge.py; everything is re-exported from hevy_bridge (import hevy_bridge, not hevy_snapshots, to avoid the cycle).
Helpers are called as `hb.<name>` so patches on `hevy_bridge.<name>` keep working.
"""
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
import json
import os
import re
import time

import hevy_bridge as hb


def _parse_iso_ts(ts_str) -> float:
    if not ts_str:
        return 0.0
    s = str(ts_str).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return 0.0


def _norm_routine_key(title: str) -> str:
    clean = (title or "").strip()
    clean = re.sub(r"\s+strength workout\s*(\([^)]*\))?", "", clean, flags=re.IGNORECASE).strip()
    return re.sub(r"[^\w]", "", clean.lower())


def load_routine_snapshots(snapshot_path: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
    """Loads persisted Hevy routine snapshots from hevy_routine_snapshots.json."""
    target_path = snapshot_path or hb.HEVY_SNAPSHOTS_FILE
    if not os.path.isfile(target_path):
        return {}
    try:
        with open(target_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    except Exception:
        pass
    return {}


def save_routine_snapshot(
    routine_title: str,
    playlist_id: str = "",
    playlist_title: str = "",
    routine_data: Optional[Dict[str, Any]] = None,
    snapshot_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Persists a snapshot of a Hevy routine's parameters (exercises, duration, muscles, updated_at)
    at the time a playlist is curated/pushed so subsequent re-curations can compute exact deltas.
    """
    clean_title = (routine_title or "").strip()
    if not clean_title and not routine_data:
        return None

    target_path = snapshot_path or hb.HEVY_SNAPSHOTS_FILE
    snapshots = hb.load_routine_snapshots(target_path)

    matched_routine = routine_data
    if not matched_routine:
        norm_key = hb._norm_routine_key(clean_title)
        cached_raw = hb.load_cached_routines(max_age=None) or []
        for r in cached_raw:
            if not isinstance(r, dict):
                continue
            r_title = (r.get("title") or r.get("name") or "").strip()
            if hb._norm_routine_key(r_title) == norm_key:
                exercises = r.get("exercises", [])
                ex_titles = [
                    (ex.get("title") or ex.get("name") or "") if isinstance(ex, dict) else str(ex)
                    for ex in exercises
                    if (isinstance(ex, dict) and (ex.get("title") or ex.get("name"))) or isinstance(ex, str)
                ]
                dur = r.get("duration_minutes") or hb._estimate_duration(r_title, exercises, default=45)
                muscles = hb._infer_muscles(exercises, title=r_title) if exercises and isinstance(exercises[0], dict) else []
                matched_routine = {
                    "id": str(r.get("id") or r.get("routine_id") or ""),
                    "title": r_title,
                    "duration_minutes": int(dur),
                    "exercises": ex_titles,
                    "muscle_summary": r.get("muscle_summary") or (", ".join(muscles[:4]) if muscles else "Strength"),
                    "updated_at": str(r.get("updated_at") or r.get("created_at") or ""),
                }
                break

    if not matched_routine:
        return None

    r_title = str(matched_routine.get("title") or clean_title).strip()
    r_id = str(matched_routine.get("id") or matched_routine.get("routine_id") or "")
    norm_key = hb._norm_routine_key(r_title)
    if not norm_key:
        return None

    entry = {
        "routine_id": r_id,
        "routine_title": r_title,
        "duration_minutes": int(matched_routine.get("duration_minutes") or 45),
        "exercises": list(matched_routine.get("exercises") or []),
        "muscle_summary": str(matched_routine.get("muscle_summary") or "Strength"),
        "updated_at": str(matched_routine.get("updated_at") or ""),
        "playlist_id": str(playlist_id or matched_routine.get("existing_playlist_id") or ""),
        "playlist_title": str(playlist_title or matched_routine.get("existing_playlist_title") or ""),
        "pushed_at": int(time.time()),
    }

    snapshots[norm_key] = entry
    if r_id:
        snapshots[f"id:{r_id}"] = entry

    try:
        os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
        tmp_path = f"{target_path}.tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(snapshots, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, target_path)
    except Exception as e:
        hb.logger.warn(f"Failed to save Hevy routine snapshot: {e}")

    return entry


def compute_routine_delta(
    current_routine: Dict[str, Any],
    previous_snapshot: Optional[Dict[str, Any]] = None,
    existing_playlist: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Computes a structured delta between the current Hevy routine and its previous snapshot
    (or existing Plex playlist metadata when no prior snapshot exists yet).
    """
    curr_title = str(current_routine.get("title") or current_routine.get("routine_title") or "").strip()
    curr_dur = int(current_routine.get("duration_minutes") or 45)
    curr_ex = [str(e).strip() for e in (current_routine.get("exercises") or []) if str(e).strip()]
    curr_muscles = str(current_routine.get("muscle_summary") or "Strength").strip()

    prev_dur: Optional[int] = None
    prev_ex: List[str] = []
    prev_muscles: str = ""
    prev_title: str = ""
    has_previous = False

    if previous_snapshot and isinstance(previous_snapshot, dict):
        has_previous = True
        if previous_snapshot.get("duration_minutes"):
            prev_dur = int(previous_snapshot["duration_minutes"])
        prev_ex = [str(e).strip() for e in (previous_snapshot.get("exercises") or []) if str(e).strip()]
        prev_muscles = str(previous_snapshot.get("muscle_summary") or "").strip()
        prev_title = str(previous_snapshot.get("routine_title") or "").strip()

    if existing_playlist and isinstance(existing_playlist, dict):
        has_previous = True
        if prev_dur is None:
            pl_dur_ms = int(existing_playlist.get("duration_ms") or 0)
            if pl_dur_ms > 0:
                prev_dur = max(10, round(pl_dur_ms / 60000.0))

    def _norm_ex(s: str) -> str:
        return " ".join(s.lower().split())

    prev_ex_lower = {_norm_ex(e): e for e in prev_ex}
    curr_ex_lower = {_norm_ex(e): e for e in curr_ex}

    added_exercises = [e for e in curr_ex if _norm_ex(e) not in prev_ex_lower] if prev_ex else []
    removed_exercises = [e for e in prev_ex if _norm_ex(e) not in curr_ex_lower] if prev_ex else []
    duration_delta = (curr_dur - prev_dur) if (prev_dur is not None) else 0

    # Build human-readable delta summary
    parts: List[str] = []
    is_deload = "deload" in curr_title.lower()
    if prev_title and prev_title != curr_title:
        parts.append(f"Routine retitled from '{prev_title}' to '{curr_title}'")
    elif is_deload:
        parts.append(f"Updated '{curr_title}' with Deload recovery protocol")
    else:
        parts.append(f"Updated '{curr_title}'")

    if prev_dur is not None and prev_dur != curr_dur:
        parts.append(f"target duration shifted from {prev_dur}m → {curr_dur}m ({'+' if duration_delta > 0 else ''}{duration_delta}m)")
    else:
        parts.append(f"target duration {curr_dur}m")

    if added_exercises:
        added_preview = ", ".join(added_exercises[:4])
        if len(added_exercises) > 4:
            added_preview += f" (+{len(added_exercises) - 4} more)"
        parts.append(f"added {added_preview}")

    if removed_exercises:
        rem_preview = ", ".join(removed_exercises[:3])
        if len(removed_exercises) > 3:
            rem_preview += f" (+{len(removed_exercises) - 3} more)"
        parts.append(f"removed {rem_preview}")

    if not added_exercises and not removed_exercises and curr_ex:
        ex_preview = ", ".join(curr_ex[:4])
        if len(curr_ex) > 4:
            ex_preview += f" (+{len(curr_ex) - 4} more)"
        parts.append(f"programming {len(curr_ex)} exercises ({ex_preview}) targeting {curr_muscles}")
    elif curr_muscles:
        parts.append(f"emphasizing {curr_muscles}")

    summary_line = "; ".join(parts) + "."

    return {
        "has_previous": has_previous,
        "sync_status": str(current_routine.get("sync_status") or ("changed" if (added_exercises or removed_exercises or duration_delta) else "synced")),
        "routine_id": str(current_routine.get("id") or ""),
        "routine_title": curr_title,
        "previous_duration_minutes": prev_dur,
        "current_duration_minutes": curr_dur,
        "duration_delta_minutes": duration_delta,
        "added_exercises": added_exercises,
        "removed_exercises": removed_exercises,
        "current_exercises": curr_ex,
        "previous_muscles": prev_muscles,
        "current_muscles": curr_muscles,
        "existing_playlist_id": str(
            current_routine.get("existing_playlist_id")
            or (existing_playlist.get("rating_key") if existing_playlist else "")
            or (previous_snapshot.get("playlist_id") if previous_snapshot else "")
            or ""
        ),
        "existing_playlist_title": str(
            current_routine.get("existing_playlist_title")
            or (existing_playlist.get("title") if existing_playlist else "")
            or (previous_snapshot.get("playlist_title") if previous_snapshot else "")
            or ""
        ),
        "summary_line": summary_line,
    }


def get_routine_context_and_delta(
    routine_title: str,
    snapshot_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Looks up the full Hevy routine, its previous snapshot/playlist delta, and any previously
    archived playlist tracks for use by the AI DJ Curator Judge.
    """
    clean_query = (routine_title or "").strip()
    if not clean_query:
        return None

    norm_query = hb._norm_routine_key(clean_query)
    if not norm_query:
        return None

    routines = hb.get_all_hevy_routines()
    matched_routine = None
    for r in routines:
        r_norm = hb._norm_routine_key(r.get("title", ""))
        if r_norm == norm_query:
            matched_routine = r
            break

    if not matched_routine:
        return None

    snapshots = hb.load_routine_snapshots(snapshot_path)
    r_id = str(matched_routine.get("id") or "")
    r_norm = hb._norm_routine_key(matched_routine.get("title", ""))
    prev_snap = snapshots.get(f"id:{r_id}") or snapshots.get(r_norm)

    existing_pl = None
    if matched_routine.get("existing_playlist_id"):
        existing_pl = {
            "rating_key": matched_routine.get("existing_playlist_id"),
            "title": matched_routine.get("existing_playlist_title", ""),
            "duration_ms": matched_routine.get("existing_playlist_duration_ms", 0),
        }

    delta = hb.compute_routine_delta(matched_routine, previous_snapshot=prev_snap, existing_playlist=existing_pl)

    previous_tracks: List[Dict[str, Any]] = []
    pl_id = delta.get("existing_playlist_id", "")
    pl_title = delta.get("existing_playlist_title") or hb.format_hevy_playlist_title(matched_routine.get("title", ""))
    try:
        from dj.playlist_archive import get_archived_playlist, get_playlist_tracks
        archived = get_archived_playlist(pl_id, title=pl_title) if (pl_id or pl_title) else None
        if archived and archived.get("tracks"):
            previous_tracks = list(archived["tracks"])
        elif pl_id:
            live_pl = get_playlist_tracks(pl_id, title=pl_title)
            if live_pl and live_pl.get("tracks"):
                previous_tracks = list(live_pl["tracks"])
    except Exception:
        pass

    if previous_tracks and not delta.get("has_previous"):
        delta["has_previous"] = True
        if delta.get("previous_duration_minutes") is None:
            total_prev_ms = sum(int(t.get("duration_ms") or 0) for t in previous_tracks)
            if total_prev_ms > 0:
                prev_m = max(10, round(total_prev_ms / 60000.0))
                delta["previous_duration_minutes"] = prev_m
                delta["duration_delta_minutes"] = delta["current_duration_minutes"] - prev_m

    return {
        "routine": matched_routine,
        "routine_delta": delta,
        "previous_playlist_tracks": previous_tracks,
    }
