"""
src/navidrome_stats.py
Parallel Navidrome library telemetry fetcher (extracted from navidrome_client.py).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from typing import Any, Dict, Optional, Tuple

import navidrome_client as nc


def _default_stats() -> Dict[str, Any]:
    return {
        "connected": False,
        "total_tracks": 0,
        "total_albums": 0,
        "total_artists": 0,
        "total_folders": 0,
        "genre_tracks": 0,
        "genre_albums": 0,
        "track_genre_coverage_pct": 0.0,
        "album_genre_coverage_pct": 0.0,
        "genre_coverage_pct": 0.0,
        "starred_tracks": 0,
        "rated_tracks": 0,
        "server_version": "",
        "open_subsonic": False,
        "last_scan": "",
        "is_scanning": False,
        "latency_ms": 0,
    }


def _fetch_scan(b_url: str, user: str, pw: str) -> Dict[str, Any]:
    ok_scan, scan_resp, _ = nc._send_subsonic_request("getScanStatus", base_url=b_url, username=user, password=pw)
    return scan_resp.get("scanStatus", {}) if ok_scan else {}


def _fetch_starred(b_url: str, user: str, pw: str) -> int:
    ok_star, star_resp, _ = nc._send_subsonic_request("getStarred2", base_url=b_url, username=user, password=pw)
    return len(star_resp.get("starred2", {}).get("song", [])) if ok_star else 0


def _fetch_rated_count(b_url: str, user: str, pw: str) -> int:
    rated_tracks = 0
    try:
        r_songs = nc.get_navidrome_rated_tracks(base_url=b_url, username=user, password=pw)
        if r_songs:
            rated_tracks = len(r_songs)
    except Exception:
        pass
    if rated_tracks == 0:
        state_file = os.path.join(nc.APP_SUPPORT_CACHE_DIR, "ratings_sync_state.json")
        if os.path.exists(state_file):
            try:
                with open(state_file, "r", encoding="utf-8") as f:
                    saved = json.load(f)
                    rated_tracks = saved.get("navidrome_rated_count", 0)
            except Exception:
                pass
    return rated_tracks


def _fetch_genres(b_url: str, user: str, pw: str) -> list:
    ok_g, g_resp, _ = nc._send_subsonic_request("getGenres", base_url=b_url, username=user, password=pw)
    if ok_g:
        return g_resp.get("genres", {}).get("genre", []) or []
    return []


def _fetch_header_total(url: str, headers: Dict[str, str]) -> int:
    try:
        resp = nc.requests.get(url, headers=headers, params={"_start": 0, "_end": 0}, timeout=2.5)
        cr = resp.headers.get("content-range") or resp.headers.get("x-total-count")
        if cr:
            return int(str(cr).split("/")[-1])
    except Exception:
        pass
    return 0


def _fetch_album_artist_counts(b_url: str, user: str, pw: str) -> Tuple[int, int]:
    total_albums = 0
    total_artists = 0
    jwt = nc.get_navidrome_jwt_token(base_url=b_url, username=user, password=pw)
    if jwt:
        headers = {"x-nd-authorization": f"Bearer {jwt}"}
        with ThreadPoolExecutor(max_workers=2) as sub_ex:
            f_alb = sub_ex.submit(_fetch_header_total, f"{b_url}/api/album", headers)
            f_art = sub_ex.submit(_fetch_header_total, f"{b_url}/api/artist", headers)
            total_albums = f_alb.result()
            total_artists = f_art.result()

    if total_albums == 0 or total_artists == 0:
        ok_art, art_resp, _ = nc._send_subsonic_request("getArtists", base_url=b_url, username=user, password=pw)
        if ok_art:
            indexes = art_resp.get("artists", {}).get("index", [])
            sub_artists = sum(len(idx.get("artist", [])) for idx in indexes)
            sub_albums = sum(int(a.get("albumCount", 0)) for idx in indexes for a in idx.get("artist", []))
            if total_albums == 0:
                total_albums = sub_albums
            if total_artists == 0:
                total_artists = sub_artists
    return total_albums, total_artists


def get_navidrome_library_stats(
    base_url: Optional[str] = None,
    username: Optional[str] = None,
    password: Optional[str] = None,
) -> Dict[str, Any]:
    """Retrieves Navidrome library telemetry concurrently via Subsonic REST API and local state."""
    b_url = nc._get_base_url(base_url)
    user = username if username is not None else nc.get_config("NAVIDROME_USER", "")
    pw = password if password is not None else nc.get_config("NAVIDROME_PASSWORD", "")
    if not b_url or not user:
        return _default_stats()

    health = nc.check_navidrome_health(base_url=b_url, username=user, password=pw)
    if not health.get("success"):
        return _default_stats()

    with ThreadPoolExecutor(max_workers=5) as ex:
        f_scan = ex.submit(_fetch_scan, b_url, user, pw)
        f_star = ex.submit(_fetch_starred, b_url, user, pw)
        f_rate = ex.submit(_fetch_rated_count, b_url, user, pw)
        f_gen = ex.submit(_fetch_genres, b_url, user, pw)
        f_counts = ex.submit(_fetch_album_artist_counts, b_url, user, pw)

        scan_status = f_scan.result()
        starred_tracks = f_star.result()
        rated_tracks = f_rate.result()
        g_list = f_gen.result()
        total_albums, total_artists = f_counts.result()

    total_tracks = scan_status.get("count", 0)
    folder_count = scan_status.get("folderCount", 0)
    last_scan = scan_status.get("lastScan", "")
    is_scanning = bool(scan_status.get("scanning", False))

    genre_tracks = 0
    genre_albums = 0
    track_genre_pct = 0.0
    album_genre_pct = 0.0
    if g_list:
        unknown_tracks = sum(int(g.get("songCount", 0)) for g in g_list if g.get("value", "").lower() in ("unknown", "none", "untagged", ""))
        unknown_albums = sum(int(g.get("albumCount", 0)) for g in g_list if g.get("value", "").lower() in ("unknown", "none", "untagged", ""))
        genre_tracks = max(0, total_tracks - unknown_tracks) if total_tracks > 0 else 0
        genre_albums = max(0, total_albums - unknown_albums) if total_albums > 0 else 0
        track_genre_pct = round((genre_tracks / float(total_tracks)) * 100.0, 1) if total_tracks > 0 else 0.0
        album_genre_pct = round((genre_albums / float(total_albums or 1)) * 100.0, 1) if total_albums > 0 else 0.0

    return {
        "connected": True,
        "total_tracks": total_tracks,
        "total_albums": total_albums,
        "total_artists": total_artists,
        "total_folders": folder_count,
        "genre_tracks": genre_tracks,
        "genre_albums": genre_albums,
        "track_genre_coverage_pct": track_genre_pct,
        "album_genre_coverage_pct": album_genre_pct,
        "genre_coverage_pct": track_genre_pct,
        "starred_tracks": starred_tracks,
        "rated_tracks": rated_tracks,
        "server_version": health.get("server_version", ""),
        "open_subsonic": True,
        "last_scan": last_scan,
        "is_scanning": is_scanning,
        "latency_ms": health.get("latency_ms", 0),
    }
