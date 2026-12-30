"""One-click resolution for Plex <-> Navidrome ratings conflicts."""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from config import APP_SUPPORT_CACHE_DIR, DB_PATH
from core import ratings
from core.atomic_io import atomic_write_json
import library_db
import navidrome_client
import plex_client
import ratings_merge
import ratings_sync


def _matches(entry: Dict[str, Any], rating_key: str, title: str, artist: str) -> bool:
    if rating_key and str(entry.get("rating_key") or "") == str(rating_key):
        return True
    t_norm = ratings_merge._norm(title)
    a_norm = ratings_merge._norm(artist)
    return bool(
        t_norm
        and ratings_merge._norm(entry.get("title")) == t_norm
        and (not a_norm or ratings_merge._norm(entry.get("artist")) == a_norm)
    )


def _load_state(path: str) -> Dict[str, Any]:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError):
            pass
    return {}


def resolve_conflict(
    winner: str,
    title: str = "",
    artist: str = "",
    rating_key: str = "",
    nav_id: str = "",
    plex_10: Optional[float] = None,
    navidrome_stars: Optional[int] = None,
    state_file: Optional[str] = None,
    pairs_file: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Applies the chosen side's rating to the other server, updates pairs, and clears the conflict."""
    win = str(winner or "").strip().lower()
    if win not in ("plex", "navidrome"):
        return {"success": False, "error": f"Invalid conflict winner '{winner}'. Expected 'plex' or 'navidrome'."}

    st_path = state_file or ratings_sync.RATINGS_SYNC_STATE_FILE
    state = _load_state(st_path)
    conflicts: List[Dict[str, Any]] = list(state.get("last_conflicts") or [])
    matched = next((c for c in conflicts if _matches(c, rating_key, title, artist)), None)

    if matched:
        title = title or str(matched.get("title") or "")
        artist = artist or str(matched.get("artist") or "")
        rating_key = rating_key or str(matched.get("rating_key") or "")
        nav_id = nav_id or str(matched.get("nav_id") or "")
        if plex_10 is None:
            plex_10 = matched.get("plex")
        if navidrome_stars is None:
            navidrome_stars = matched.get("navidrome_stars")

    target_db = db_path or DB_PATH
    if not rating_key and title:
        if os.path.exists(target_db):
            hit = library_db.find_track_by_title_artist(title, artist, db_path=target_db)
            if hit:
                rating_key = str(hit.get("rating_key") or "")
                if plex_10 is None and hit.get("user_rating"):
                    plex_10 = hit.get("user_rating")
        if not rating_key:
            p_hit = plex_client.search_track(title=title, artist=artist)
            if p_hit:
                rating_key = str(p_hit.get("ratingKey") or "")
                if plex_10 is None and p_hit.get("userRating"):
                    plex_10 = p_hit.get("userRating")

    if not nav_id and title:
        t_norm, a_norm = ratings_merge._norm(title), ratings_merge._norm(artist)
        for s in navidrome_client.get_all_navidrome_songs() or []:
            if ratings_merge._norm(s.get("title")) == t_norm and (not a_norm or ratings_merge._norm(s.get("artist")) == a_norm):
                nav_id = str(s.get("id") or "")
                if navidrome_stars is None and (s.get("userRating") or s.get("rating")):
                    navidrome_stars = int(s.get("userRating") or s.get("rating") or 0)
                break

    if win == "plex":
        r10 = ratings.clamp(plex_10)
        if r10 <= 0 or not nav_id:
            return {"success": False, "error": "Missing Plex rating or Navidrome song ID for conflict resolution."}
        res = navidrome_client.set_navidrome_track_rating(song_id=str(nav_id), rating_10=r10)
        if not res.get("success"):
            return {"success": False, "error": res.get("error") or "Failed to update Navidrome rating."}
        if r10 >= 10.0:
            try:
                navidrome_client.star_navidrome_track(str(nav_id))
            except Exception:
                pass
        resolved_r10 = float(r10)
    else:
        n_stars = int(navidrome_stars or 0)
        if n_stars <= 0 or not rating_key:
            return {"success": False, "error": "Missing Navidrome stars or Plex ratingKey for conflict resolution."}
        resolved_r10 = float(ratings.from_stars(n_stars))
        rate_kwargs = {"is_ten_point": True} if resolved_r10 <= 5.0 else {}
        res = plex_client.rate_track(rating_key=str(rating_key), rating=resolved_r10, **rate_kwargs)
        if not res.get("success"):
            return {"success": False, "error": res.get("error") or "Failed to update Plex rating."}
        if os.path.exists(target_db):
            try:
                library_db.update_track_user_rating(int(rating_key), resolved_r10, db_path=target_db, is_ten_point=True)
            except Exception:
                pass

    if rating_key and nav_id:
        p_path = pairs_file or os.path.join(APP_SUPPORT_CACHE_DIR, "ratings_sync_pairs.json")
        pairs = ratings_merge.load_pairs(p_path)
        pairs[str(rating_key)] = {"nav_id": str(nav_id), "r10": resolved_r10}
        ratings_merge.save_pairs(p_path, pairs)

    remaining = [c for c in conflicts if not _matches(c, rating_key, title, artist)]
    if state or conflicts:
        state["last_conflicts"] = remaining
        if isinstance(state.get("last_counts"), dict):
            state["last_counts"]["conflicts"] = len(remaining)
        atomic_write_json(st_path, state)

    return {
        "success": True,
        "winner": win,
        "title": title,
        "artist": artist,
        "rating_key": str(rating_key),
        "nav_id": str(nav_id),
        "resolved_r10": resolved_r10,
        "remaining_conflicts": remaining,
        "remaining_count": len(remaining),
    }
