"""
src/dj/bridge_fallback.py
Small-pool local library fallback for sonic bridges when candidate pools are tiny or exhausted.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Set

import library_db
from dj import track_filters
from dj.bridge_gap import shares_genre


def find_small_pool_local_bridge(
    t1: Dict[str, Any],
    t2: Dict[str, Any],
    seen_keys: Set[int],
    seen_signatures: Set[str],
    mid_lufs: Optional[float] = None,
) -> Optional[Dict[str, Any]]:
    """
    Searches the local SQLite catalog for an on-theme bridge track when the candidate pool
    is empty or yields no guarded bridge. Prefers tracks sharing a sub-genre with both anchors.
    """
    try:
        conn = library_db.get_connection()
    except Exception:
        return None
    try:
        rows = conn.execute(
            """
            SELECT rating_key, title, artist, album, duration_ms, genres, moods, styles,
                   loudness_lufs, acoustic_energy_score, user_rating, is_live, is_holiday
            FROM tracks
            WHERE COALESCE(is_live, 0) = 0
              AND COALESCE(is_holiday, 0) = 0
              AND COALESCE(duration_ms, 0) BETWEEN 90000 AND 330000
              AND (COALESCE(user_rating, 0) = 0 OR user_rating >= 6.0)
            ORDER BY COALESCE(user_rating, 0) DESC, COALESCE(organic_plays, 0) DESC
            LIMIT 250
            """
        ).fetchall()
    except Exception:
        return None
    finally:
        try:
            conn.close()
        except Exception:
            pass

    best_track: Optional[Dict[str, Any]] = None
    best_score = float("inf")
    for row in rows:
        tr = dict(row)
        rk = int(tr.get("rating_key") or 0)
        if not rk or rk in seen_keys:
            continue
        sig = library_db.canonical_track_signature(tr.get("artist", ""), tr.get("title", ""))
        if sig in seen_signatures or track_filters.is_instrumental_excluded(tr):
            continue
        match_1 = shares_genre(t1, tr)
        match_2 = shares_genre(t2, tr)
        if not (match_1 or match_2):
            continue
        score = 0.0 if (match_1 and match_2) else 2.5
        if mid_lufs is not None and tr.get("loudness_lufs") is not None:
            try:
                score += abs(float(tr["loudness_lufs"]) - mid_lufs)
            except Exception:
                score += 1.0
        else:
            score += 1.0
        if score < best_score:
            best_score = score
            best_track = tr
    return best_track
