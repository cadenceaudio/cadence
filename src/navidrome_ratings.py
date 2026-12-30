"""Navidrome ratings and stars (set rating, star, list rated and starred tracks).

Split out of navidrome_client.py; everything is re-exported from navidrome_client (import navidrome_client, not navidrome_ratings, to avoid the cycle).
Helpers are called as `nc.<name>` so patches on `navidrome_client.<name>` keep working.
"""
from __future__ import annotations

from config import get_config
from core import http_compat as requests
from core import ratings
from typing import Any, Dict, List, Optional

import navidrome_client as nc


def set_navidrome_track_rating(
    song_id: Optional[str] = None,
    artist: Optional[str] = None,
    title: Optional[str] = None,
    rating_10: float = 0.0,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Sets a track user rating on Navidrome via Subsonic setRating (0-5 stars).
    Maps 10-point scale (0.0 to 10.0) to 0-5 stars.
    """
    if not song_id and artist and title:
        song_id = nc.resolve_navidrome_song_id(artist, title, base_url=base_url, username=username, password=password)

    if not song_id:
        return {"success": False, "error": "No matching Navidrome track ID found"}

    stars = ratings.whole_stars(rating_10)
    ok, resp, err = nc._send_subsonic_request(
        "setRating",
        params={"id": song_id, "rating": stars},
        base_url=base_url,
        username=username,
        password=password,
    )
    return {"success": ok, "song_id": song_id, "rating_stars": stars, "error": err}


def star_navidrome_track(
    song_id: str,
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Marks a track as starred / favorite in Navidrome via Subsonic star API."""
    ok, resp, err = nc._send_subsonic_request(
        "star",
        params={"id": song_id},
        base_url=base_url,
        username=username,
        password=password,
    )
    return {"success": ok, "song_id": song_id, "error": err}


def get_navidrome_rated_tracks(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieves all tracks with user star ratings (1..5) from Navidrome.
    Uses Navidrome native REST API /api/song with rating filters, falling back to local SQLite DB annotations.
    """
    b_url = nc._get_base_url(base_url)
    user = username if username is not None else get_config("NAVIDROME_USER", "")
    pw = password if password is not None else get_config("NAVIDROME_PASSWORD", "")

    jwt = nc.get_navidrome_jwt_token(base_url=b_url, username=user, password=pw)
    rated_songs: List[Dict[str, Any]] = []

    if jwt:
        headers = {"x-nd-authorization": f"Bearer {jwt}"}
        for r_val in [5, 4, 3, 2, 1]:
            try:
                res = requests.get(
                    f"{b_url}/api/song",
                    headers=headers,
                    params={"rating": r_val, "_end": 5000},
                    timeout=10.0,
                )
                if res.status_code == 200:
                    for s in res.json():
                        art = s.get("artist") or ""
                        if not art and s.get("participants") and s["participants"].get("artist"):
                            art = s["participants"]["artist"][0].get("name", "")
                        rated_songs.append({
                            "id": s.get("id"),
                            "title": s.get("title", ""),
                            "artist": art,
                            "album": s.get("album", ""),
                            "userRating": r_val,
                            "starred": bool(s.get("starred")),
                        })
            except Exception as e:
                nc.logger.debug(f"Error querying Navidrome /api/song rating={r_val}: {e}")

    return rated_songs


def get_navidrome_starred_tracks(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieves all starred tracks from Navidrome via Subsonic getStarred2 API."""
    ok, resp, err = nc._send_subsonic_request(
        "getStarred2",
        base_url=base_url,
        username=username,
        password=password,
    )
    if not ok:
        return []
    return resp.get("starred2", {}).get("song", [])
