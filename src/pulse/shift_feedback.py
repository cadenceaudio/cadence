"""src/pulse/shift_feedback.py
Same-day shift feedback and state delta diffing for Living Pulse shifts:
- Diff Phase C signal snapshot against previous shift (trained since, weather turned, stress up).
- Read ledger plays and skips since previous shift push.
- Exclude skipped artists for the day and downweight skipped genres.
- Extract last 3 *played* tracks from ledger to seed the handoff ease-in and bridge.
- Release unplayed tracks from earlier shift from cooldown.
"""
from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import config
import library_db
from logger import get_logger

logger = get_logger("shift_feedback", category="PULSE")


def compute_signals_delta(
    previous_snapshot: Optional[List[Dict[str, Any]]],
    current_snapshot: List[Dict[str, Any]],
) -> List[str]:
    """
    Diffs the current Phase C signal snapshot against the previous shift's snapshot.
    Returns list of human-readable delta clauses for what changed.
    """
    if not previous_snapshot:
        return []

    prev_by_name = {s.get("name"): s for s in previous_snapshot if isinstance(s, dict)}
    curr_by_name = {s.get("name"): s for s in current_snapshot if isinstance(s, dict)}
    deltas: List[str] = []

    # 1. Workout: check if trained since earlier shift
    prev_wk = prev_by_name.get("workout", {})
    curr_wk = curr_by_name.get("workout", {})
    prev_trained = bool(prev_wk.get("status") in ("live", "fallback") and (prev_wk.get("value") or {}).get("is_trained_today"))
    curr_trained = bool(curr_wk.get("status") in ("live", "fallback") and (curr_wk.get("value") or {}).get("is_trained_today"))
    if not prev_trained and curr_trained:
        deltas.append("Athlete has trained since the earlier shift")

    # 2. Weather: check if weather turned (rain/overcast began or temp swung >= 6°F)
    prev_w = (prev_by_name.get("weather") or {}).get("value")
    curr_w = (curr_by_name.get("weather") or {}).get("value")
    if prev_w and curr_w:
        prev_tf = prev_w.get("temp_f")
        curr_tf = curr_w.get("temp_f")
        prev_cond = str(prev_w.get("condition") or "").strip()
        curr_cond = str(curr_w.get("condition") or "").strip()

        turned = False
        notes = []
        if prev_cond.lower() != curr_cond.lower():
            if any(k in curr_cond.lower() for k in ("rain", "drizzle", "thunderstorm", "overcast", "snow")):
                turned = True
                notes.append(f"{curr_cond.lower()} began")
        if prev_tf is not None and curr_tf is not None and abs(curr_tf - prev_tf) >= 6.0:
            turned = True
            direction = "dropped to" if curr_tf < prev_tf else "warmed to"
            notes.append(f"temp {direction} {int(round(curr_tf))}°F")

        if turned:
            desc = f"Weather turned ({', '.join(notes)})" if notes else f"Weather turned: {curr_cond.lower()}"
            deltas.append(desc)

    # 3. Stress: check if daytime stress elevated
    curr_bio = (curr_by_name.get("readiness") or {}).get("value")
    if isinstance(curr_bio, dict):
        stress_day = curr_bio.get("stress_day") or ""
        stress_summary = curr_bio.get("stress_summary") or ""
        if "stressful" in stress_day.lower() or "high" in stress_summary.lower():
            deltas.append("Stress elevated during the day; favor low-abrasion, calming textures")

    return deltas


def get_same_day_shift_feedback(
    previous_track_keys: List[int],
    push_epoch: float,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Reads ledger plays and skips since the previous shift's push.
    Returns:
    - handoff_seed: last 3 played tracks (from ledger)
    - played_track_keys: list of track keys played
    - skipped_artists: list of artists of skipped tracks
    - skipped_genres: list of genres of skipped tracks
    - unplayed_keys: tracks from earlier shift that were neither played nor skipped
    """
    path = db_path or config.get_active_db_path()
    keys_set = {int(k) for k in previous_track_keys if str(k).isdigit()}
    if not keys_set or not path or not os.path.exists(path):
        return {
            "handoff_seed": [],
            "played_track_keys": [],
            "skipped_artists": [],
            "skipped_genres": [],
            "unplayed_keys": list(keys_set),
        }

    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    played_keys_ordered: List[int] = []
    skipped_artists: Set[str] = set()
    skipped_genres: Set[str] = set()
    skipped_keys: Set[int] = set()

    try:
        # 1. Query ledger plays since push_epoch
        cur = conn.execute(
            "SELECT track_id, artist, played_at FROM play_events WHERE played_at >= ? ORDER BY played_at ASC",
            (int(push_epoch),),
        )
        for r in cur.fetchall():
            tid = r["track_id"]
            if tid is not None and int(tid) in keys_set:
                t_int = int(tid)
                if t_int not in played_keys_ordered:
                    played_keys_ordered.append(t_int)

        # 2. Query tracks table for skip events since push_epoch
        marks = ",".join("?" for _ in keys_set)
        cur2 = conn.execute(
            f"SELECT rating_key, artist, genres, skip_count, last_skipped_at FROM tracks WHERE rating_key IN ({marks})",
            list(keys_set),
        )
        for r in cur2.fetchall():
            rk = int(r["rating_key"])
            l_skip = int(r["last_skipped_at"] or 0)
            if l_skip >= int(push_epoch):
                skipped_keys.add(rk)
                art = str(r["artist"] or "").strip()
                if art:
                    norm_art = library_db.normalize_artist_name(art) or art.lower()
                    skipped_artists.add(norm_art)
                genres = library_db.parse_tag_list(r["genres"])
                for g in genres:
                    if g:
                        skipped_genres.add(g.lower())
    except Exception as e:
        logger.debug(f"[FEEDBACK] Error reading shift feedback: {e}")
    finally:
        conn.close()

    # Handoff seed: last 3 played tracks from the ledger
    handoff_seed = played_keys_ordered[-3:] if played_keys_ordered else []

    # Unplayed keys: in previous shift, but neither played nor skipped
    played_set = set(played_keys_ordered)
    unplayed_keys = [k for k in previous_track_keys if k in keys_set and k not in played_set and k not in skipped_keys]

    # Release unplayed tracks from cooldown
    if unplayed_keys:
        try:
            from dj.history import release_keys_from_history
            release_keys_from_history(unplayed_keys)
            logger.info("Released %d unplayed tracks from cooldown", len(unplayed_keys))
        except Exception as e:
            logger.debug(f"[FEEDBACK] Error releasing unplayed keys: {e}")

    return {
        "handoff_seed": handoff_seed,
        "played_track_keys": played_keys_ordered,
        "skipped_artists": sorted(skipped_artists),
        "skipped_genres": sorted(skipped_genres),
        "unplayed_keys": unplayed_keys,
    }
