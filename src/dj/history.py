"""
src/dj/history.py
Track usage history, canonical signatures, and cooldown management for the AI DJ.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, Set

import config
import library_db
import logger
from dj.cooldown import (
    DEFAULT_COOLDOWN_DAYS,
    normalize_bypass_set,
)
from dj.history_store import (  # noqa: F401  (re-exported for ai_dj / dj.__init__)
    DEFAULT_MAX_ARTISTS,
    HISTORY_FILE,
    _atomic_write_json,
    _resolve_history_file,
    load_and_migrate_history_data,
)

COOLDOWN_DAYS: int = DEFAULT_COOLDOWN_DAYS
DEFAULT_MAX_KEYS: int = 2500
DEFAULT_MAX_SIGS: int = 2500


def make_track_history_key(track: Dict[str, Any]) -> str:
    """Create a normalized key for a track dict."""
    rk = str(track.get("rating_key") or track.get("ratingKey") or track.get("id") or "").strip()
    artist = str(track.get("artist") or "").strip().lower()
    title = str(track.get("title") or "").strip().lower()
    if artist and title:
        return f"{artist}::{title}"
    return rk


def load_dj_history(
    max_keys: int = DEFAULT_MAX_KEYS,
    max_sigs: int = DEFAULT_MAX_SIGS,
    max_artists: int = DEFAULT_MAX_ARTISTS,
    history_file: Optional[str] = None,
    enforce_cooldown: Optional[bool] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Loads recent rating_keys, canonical track signatures, and active cooldown artists
    from ai_dj_history.json for hard pre-filter cooldowns (Option A).
    Respects ENABLE_COOLDOWN_HISTORY, ARTIST_COOLDOWN_DAYS, and COOLDOWN_BYPASS_ARTISTS.
    """
    if enforce_cooldown is None:
        try:
            enforce_cooldown = config.get_config("ENABLE_COOLDOWN_HISTORY", "true").lower() in ("true", "1", "yes")
        except Exception:
            enforce_cooldown = True

    if not enforce_cooldown:
        return {"recent_keys": set(), "recent_signatures": set(), "recent_artists": set(), "artist_last_used": {}}

    data = load_and_migrate_history_data(history_file=history_file, now=now, max_artists=max_artists)
    bypass_set = normalize_bypass_set()
    last_used = data.get("artist_last_used", {})
    active_artists = {
        a for a in data.get("recent_artists", [])[-max_artists:]
        if a not in bypass_set
        and str(last_used.get(a, {}).get("display", "")).strip().lower() not in bypass_set
    }
    return {
        "recent_keys": set(data.get("recent_keys", [])[-max_keys:]),
        "recent_signatures": set(data.get("recent_signatures", [])[-max_sigs:]),
        "recent_artists": active_artists,
        "artist_last_used": last_used,
    }


def load_recent_rating_keys(max_count: int = DEFAULT_MAX_KEYS, history_file: Optional[str] = None) -> Set[Any]:
    """Backward-compatible helper returning recent rating_keys set."""
    return load_dj_history(max_keys=max_count, history_file=history_file)["recent_keys"]


def record_used_tracks(
    tracks: List[Dict[str, Any]],
    max_keys: int = DEFAULT_MAX_KEYS,
    max_sigs: int = DEFAULT_MAX_SIGS,
    max_artists: int = DEFAULT_MAX_ARTISTS,
    history_file: Optional[str] = None,
    now: Optional[float] = None,
) -> None:
    """
    Records used track rating_keys, canonical signatures, normalized artists,
    and per-artist timestamps to prevent repetition across consecutive sessions.
    """
    target_file = _resolve_history_file(history_file)
    now_ts = float(now if now is not None else time.time())
    try:
        data = load_and_migrate_history_data(history_file=target_file, now=now_ts, max_artists=max_artists)
        existing_keys = data.get("recent_keys", [])
        existing_sigs = data.get("recent_signatures", [])
        existing_artists = data.get("recent_artists", [])
        artist_last_used = dict(data.get("artist_last_used", {}))

        new_keys = [t["rating_key"] for t in tracks if "rating_key" in t]
        new_sigs = [
            library_db.canonical_track_signature(t.get("artist"), t.get("title"))
            for t in tracks if t.get("artist") or t.get("title")
        ]
        new_artists: List[str] = []
        for t in tracks:
            raw_artist = str(t.get("artist") or "").strip()
            if not raw_artist:
                continue
            a_norm = library_db.normalize_artist_name(raw_artist)
            if not a_norm:
                continue
            new_artists.append(a_norm)
            artist_last_used[a_norm] = {"display": raw_artist, "ts": now_ts}

        comb_keys = (existing_keys + [k for k in new_keys if k not in existing_keys])[-max_keys:]
        comb_sigs = (existing_sigs + [s for s in new_sigs if s not in existing_sigs])[-max_sigs:]
        comb_artists = (existing_artists + [a for a in new_artists if a not in existing_artists])[-max_artists:]

        _atomic_write_json(target_file, {
            "recent_keys": comb_keys,
            "recent_signatures": comb_sigs,
            "recent_artists": comb_artists,
            "artist_last_used": artist_last_used,
        })
    except Exception as exc:
        import logger
        logger.warning(f"Failed recording AI DJ history ({target_file}): {exc}")


def record_used_rating_keys(
    keys: List[Any],
    max_count: int = DEFAULT_MAX_KEYS,
    history_file: Optional[str] = None,
) -> None:
    """Backward-compatible wrapper for recording rating_keys."""
    record_used_tracks([{"rating_key": k} for k in keys], max_keys=max_count, history_file=history_file)


def release_keys_from_history(
    keys_to_release: Iterable[Any],
    history_file: Optional[str] = None,
) -> int:
    """
    Removes specified keys from `recent_keys` in ai_dj_history.json,
    releasing unplayed tracks from cooldown. Returns number of keys released.
    """
    target_file = _resolve_history_file(history_file)
    to_remove = {int(k) for k in keys_to_release if str(k).isdigit()}
    if not to_remove:
        return 0
    try:
        data = load_and_migrate_history_data(history_file=target_file)
        existing_keys = data.get("recent_keys", [])
        new_keys = [k for k in existing_keys if k not in to_remove]
        released_count = len(existing_keys) - len(new_keys)
        if released_count > 0:
            data["recent_keys"] = new_keys
            _atomic_write_json(target_file, data)
        return released_count
    except Exception:
        return 0
