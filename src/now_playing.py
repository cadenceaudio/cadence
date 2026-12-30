"""Live Now Playing and recent-track lookup across Plex (including Sonos) and Navidrome."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import config
import library_db
import navidrome_client
import playback_control
import playback_plex_direct
import plex_client

_TIMEOUT_S = 3.0
_LIVE_RATING_TTL_S = 12.0
_live_rating_lock = threading.Lock()
_live_rating_cache: Dict[Tuple[str, int], Tuple[float, float]] = {}
_prev_active_keys: Dict[str, Set[int]] = {}


def record_live_rating(rating_key: Any, rating_10: float, base_url: Optional[str] = None) -> None:
    """Updates in-memory live rating cache after a local Cadence rating write so polls don't flicker."""
    rk = _safe_int(rating_key)
    if rk <= 0:
        return
    b_url = (base_url if base_url is not None else config.get_config("PLEX_URL", "")).rstrip("/")
    val = min(10.0, max(0.0, _safe_float(rating_10, 0.0)))
    now = time.monotonic()
    with _live_rating_lock:
        if b_url:
            _live_rating_cache[(b_url, rk)] = (val, now)
        for key in list(_live_rating_cache.keys()):
            if key[1] == rk:
                _live_rating_cache[key] = (val, now)


def _fetch_plex_live_ratings(
    base: str,
    headers: Dict[str, str],
    keys: List[int],
    force_keys: Set[int],
) -> Dict[int, float]:
    """Batched /library/metadata/{keys} lookup (12s TTL; bypassed for newly finished tracks)."""
    unique = [k for k in dict.fromkeys(keys) if k > 0]
    if not unique:
        return {}
    now = time.monotonic()
    out: Dict[int, float] = {}
    to_fetch: List[int] = []
    with _live_rating_lock:
        for rk in unique:
            cached = _live_rating_cache.get((base, rk))
            if rk not in force_keys and cached is not None and (now - cached[1]) < _LIVE_RATING_TTL_S:
                out[rk] = cached[0]
            else:
                to_fetch.append(rk)
    if not to_fetch:
        return out
    try:
        keys_str = ",".join(str(k) for k in to_fetch)
        raw, _ = plex_client._send_resilient_request(
            f"{base}/library/metadata/{keys_str}",
            headers=headers,
            method="GET",
            timeout=_TIMEOUT_S,
            max_retries=1,
            base_url=base,
        )
        data = json.loads(raw.decode("utf-8"))
        items = data.get("MediaContainer", {}).get("Metadata", []) or []
        fetched: Dict[int, float] = {}
        for item in items:
            if not isinstance(item, dict) or "Player" in item:
                continue
            rk = _safe_int(item.get("ratingKey"))
            if rk > 0 and rk in to_fetch:
                fetched[rk] = min(10.0, max(0.0, _safe_float(item.get("userRating"), 0.0)))
        if fetched:
            ts = time.monotonic()
            with _live_rating_lock:
                for rk, val in fetched.items():
                    _live_rating_cache[(base, rk)] = (val, ts)
                if len(_live_rating_cache) > 256:
                    cutoff = ts - 300.0
                    for k in [k for k, (_, t) in _live_rating_cache.items() if t < cutoff]:
                        _live_rating_cache.pop(k, None)
            out.update(fetched)
    except Exception:
        pass
    return out


def _norm_key(artist: str, title: str) -> Tuple[str, str]:
    return (
        " ".join(str(artist or "").strip().lower().split()),
        " ".join(str(title or "").strip().lower().split()),
    )


def _stars_from_10(rating_10: Any) -> int:
    try:
        val = float(rating_10 or 0.0)
    except (TypeError, ValueError):
        return 0
    if val <= 0.0:
        return 0
    return max(1, min(5, int(round(val / 2.0))))


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _format_player_label(product: str, title: str, fallback: str = "Plex") -> str:
    p = str(product or "").strip()
    t = str(title or "").strip()
    if p and t and p.lower() != t.lower():
        return f"{p} • {t}"
    return p or t or fallback


def _lookup_db_track(artist: str, title: str, db_path: str) -> Optional[Dict[str, Any]]:
    if not db_path or not os.path.exists(db_path) or not title:
        return None
    conn = None
    try:
        conn = sqlite3.connect(db_path, timeout=1.0)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT rating_key, title, artist, album, user_rating FROM tracks "
            "WHERE LOWER(title) = LOWER(?) AND LOWER(artist) = LOWER(?) LIMIT 1;",
            (title, artist),
        ).fetchone()
        return dict(row) if row else None
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def _lookup_db_by_keys(keys: List[int], db_path: str) -> Dict[int, Dict[str, Any]]:
    if not keys or not db_path or not os.path.exists(db_path):
        return {}
    try:
        return library_db.get_tracks_by_rating_keys(keys, db_path=db_path)
    except Exception:
        return {}


def _fetch_plex_sessions_and_recent(
    include_recent: bool, recent_limit: int
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    enabled = config.get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
    base = config.get_config("PLEX_URL", "").rstrip("/")
    token = config.get_config("PLEX_TOKEN", "")
    if not enabled or not base or not token:
        return [], []

    headers = plex_client._make_headers(token)
    active: List[Dict[str, Any]] = []
    all_db_map: Dict[int, Dict[str, Any]] = {}
    try:
        raw, _ = plex_client._send_resilient_request(
            f"{base}/status/sessions",
            headers=headers,
            method="GET",
            timeout=_TIMEOUT_S,
            max_retries=1,
            base_url=base,
        )
        data = json.loads(raw.decode("utf-8"))
        sessions = data.get("MediaContainer", {}).get("Metadata", []) or []
        raw_tracks = [s for s in sessions if isinstance(s, dict) and s.get("type") == "track"]
        keys = [_safe_int(s.get("ratingKey")) for s in raw_tracks if _safe_int(s.get("ratingKey")) > 0]
        db_map = _lookup_db_by_keys(keys, config.DB_PATH)
        all_db_map.update(db_map)

        plex_clients: Optional[Dict[str, Dict[str, Any]]] = None
        for s in raw_tracks:
            rk = _safe_int(s.get("ratingKey"))
            if rk <= 0:
                continue
            player = s.get("Player") if isinstance(s.get("Player"), dict) else {}
            product = str(player.get("product") or "").strip()
            platform = str(player.get("platform") or "").strip()
            player_name = str(player.get("title") or "").strip()
            machine_id = str(player.get("machineIdentifier") or "").strip()
            state = str(player.get("state") or "playing").strip().lower()
            db_row = db_map.get(rk) or {}
            live_ur = s.get("userRating")
            user_rating = _safe_float(live_ur if live_ur is not None else db_row.get("user_rating"), 0.0)
            track_title = str(s.get("title") or db_row.get("title") or "Untitled").strip()
            player_label = _format_player_label(product, player_name, "Plex")
            controllable, control_backend, control_target = False, "", ""
            volume: Optional[int] = None

            if "sonos" in product.lower() or "sonos" in platform.lower():
                match = playback_control.match_sonos_player(track_title, state=state)
                if match and match.get("ip"):
                    controllable = True
                    control_backend = "sonos"
                    control_target = match["ip"]
                    volume = match.get("volume")
                    room = str(match.get("room") or "").strip()
                    if room and room.lower() not in player_label.lower():
                        player_label = f"{player_label} • {room}"
            elif machine_id:
                if plex_clients is None:
                    plex_clients = playback_control.fetch_plex_controllable_clients(base, token)
                if machine_id in plex_clients:
                    controllable = True
                    control_backend = "plex"
                    control_target = machine_id
                else:
                    player_addr = str(player.get("address") or "").strip()
                    is_local = bool(player.get("local"))
                    if is_local and player_addr:
                        direct = playback_plex_direct.probe_plex_direct_client(player_addr, machine_id)
                        if direct and direct.get("host"):
                            controllable = True
                            control_backend = "plex"
                            control_target = f"{machine_id}@{direct['host']}:{direct.get('port', 32500)}"

            active.append({
                "rating_key": rk,
                "title": track_title,
                "artist": str(s.get("grandparentTitle") or s.get("originalTitle") or db_row.get("artist") or "").strip(),
                "album": str(s.get("parentTitle") or db_row.get("album") or "").strip(),
                "user_rating": user_rating,
                "rating_stars": _stars_from_10(user_rating),
                "source": "plex",
                "player_product": product,
                "player_name": player_name,
                "player_label": player_label,
                "state": state,
                "duration_ms": _safe_int(s.get("duration")),
                "view_offset_ms": _safe_int(s.get("viewOffset")),
                "controllable": controllable,
                "control_backend": control_backend,
                "control_target": control_target,
                "volume": volume,
            })
        active.sort(
            key=lambda x: (
                0 if x["state"] == "playing" else 1,
                0 if "sonos" in x["player_product"].lower() else 1,
            )
        )
    except Exception:
        active = []

    recent: List[Dict[str, Any]] = []
    if include_recent and recent_limit > 0:
        try:
            limit_q = max(recent_limit * 2, recent_limit)
            raw_h, _ = plex_client._send_resilient_request(
                f"{base}/status/sessions/history/all?sort=viewedAt:desc&limit={limit_q}",
                headers=headers,
                method="GET",
                timeout=_TIMEOUT_S,
                max_retries=1,
                base_url=base,
            )
            h_data = json.loads(raw_h.decode("utf-8"))
            h_items = h_data.get("MediaContainer", {}).get("Metadata", []) or []
            active_keys = {a["rating_key"] for a in active}
            seen_keys = set(active_keys)
            candidates: List[Dict[str, Any]] = []
            for item in h_items:
                if not isinstance(item, dict) or item.get("type") != "track":
                    continue
                rk = _safe_int(item.get("ratingKey"))
                if rk <= 0 or rk in seen_keys:
                    continue
                seen_keys.add(rk)
                candidates.append(item)
                if len(candidates) >= recent_limit:
                    break
            db_map = _lookup_db_by_keys([_safe_int(c.get("ratingKey")) for c in candidates], config.DB_PATH)
            all_db_map.update(db_map)
            for item in candidates:
                rk = _safe_int(item.get("ratingKey"))
                db_row = db_map.get(rk) or {}
                live_ur = item.get("userRating")
                user_rating = _safe_float(live_ur if live_ur is not None else db_row.get("user_rating"), 0.0)
                recent.append({
                    "rating_key": rk,
                    "title": str(item.get("title") or db_row.get("title") or "Untitled").strip(),
                    "artist": str(item.get("grandparentTitle") or db_row.get("artist") or "").strip(),
                    "album": str(item.get("parentTitle") or db_row.get("album") or "").strip(),
                    "user_rating": user_rating,
                    "rating_stars": _stars_from_10(user_rating),
                    "source": "plex",
                    "viewed_at": _safe_int(item.get("viewedAt")),
                })
        except Exception:
            recent = []

    cur_active_keys = {a["rating_key"] for a in active}
    with _live_rating_lock:
        finished_keys = _prev_active_keys.get(base, set()) - cur_active_keys
        _prev_active_keys[base] = cur_active_keys
    all_keys = [a["rating_key"] for a in active] + [r["rating_key"] for r in recent]
    live_ratings = _fetch_plex_live_ratings(base, headers, all_keys, force_keys=finished_keys)
    if live_ratings:
        for entry in active + recent:
            rk = entry["rating_key"]
            if rk in live_ratings:
                live_ur = live_ratings[rk]
                entry["user_rating"] = live_ur
                entry["rating_stars"] = _stars_from_10(live_ur)
        for rk, live_ur in live_ratings.items():
            db_row = all_db_map.get(rk)
            if db_row is not None and abs(live_ur - _safe_float(db_row.get("user_rating"), 0.0)) >= 0.1:
                try:
                    library_db.update_track_user_rating(rk, live_ur, db_path=config.DB_PATH, is_ten_point=True)
                except Exception:
                    pass

    return active, recent


def _fetch_navidrome_now_playing() -> List[Dict[str, Any]]:
    enabled = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
    url = config.get_config("NAVIDROME_URL", "")
    user = config.get_config("NAVIDROME_USER", "")
    if not enabled or not url or not user:
        return []

    ok, sub_resp, _ = navidrome_client._send_subsonic_request("getNowPlaying", timeout=_TIMEOUT_S)
    if not ok or not isinstance(sub_resp, dict):
        return []

    entries = (sub_resp.get("nowPlaying") or {}).get("entry") or []
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        return []

    out: List[Dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if _safe_int(entry.get("minutesAgo"), 0) > 10:
            continue
        title = str(entry.get("title") or "").strip()
        artist = str(entry.get("artist") or "").strip()
        album = str(entry.get("album") or "").strip()
        if not title:
            continue

        matched_db = config.DB_PATH
        db_row = _lookup_db_track(artist, title, config.DB_PATH)
        if not db_row:
            matched_db = config.NAVIDROME_DB_PATH
            db_row = _lookup_db_track(artist, title, config.NAVIDROME_DB_PATH)
        rk = _safe_int((db_row or {}).get("rating_key"))
        if rk <= 0:
            continue

        sub_ur = entry.get("userRating")
        if sub_ur is not None and _safe_float(sub_ur) > 0:
            user_rating = min(10.0, _safe_float(sub_ur) * 2.0)
            if db_row is not None and abs(user_rating - _safe_float(db_row.get("user_rating"), 0.0)) >= 0.1:
                try:
                    library_db.update_track_user_rating(rk, user_rating, db_path=matched_db, is_ten_point=True)
                except Exception:
                    pass
        else:
            user_rating = _safe_float((db_row or {}).get("user_rating"), 0.0)

        player_name = str(entry.get("playerName") or entry.get("username") or "").strip()
        out.append({
            "rating_key": rk,
            "title": title,
            "artist": artist,
            "album": album,
            "user_rating": user_rating,
            "rating_stars": _stars_from_10(user_rating),
            "source": "navidrome",
            "player_product": "Navidrome",
            "player_name": player_name,
            "player_label": _format_player_label("Navidrome", player_name, "Navidrome"),
            "state": "playing",
            "duration_ms": _safe_int(entry.get("duration")) * 1000,
            "view_offset_ms": 0,
            "controllable": False,
            "control_backend": "",
            "control_target": "",
            "volume": None,
        })
    return out


def get_now_playing(
    include_recent: bool = True,
    recent_limit: int = 5,
    allow_live: Optional[bool] = None,
) -> Dict[str, Any]:
    """Returns active and recently played tracks across Plex (Sonos) and Navidrome."""
    is_live = (os.environ.get("CADENCE_ENV") != "test") if allow_live is None else bool(allow_live)
    if not is_live:
        return {"success": True, "active": [], "recent": []}

    active, recent = _fetch_plex_sessions_and_recent(include_recent=include_recent, recent_limit=recent_limit)
    seen_pairs = {_norm_key(a.get("artist", ""), a.get("title", "")) for a in active}

    for nav_item in _fetch_navidrome_now_playing():
        pair = _norm_key(nav_item.get("artist", ""), nav_item.get("title", ""))
        if pair not in seen_pairs:
            seen_pairs.add(pair)
            active.append(nav_item)

    return {"success": True, "active": active, "recent": recent}
