"""Short-TTL stale-while-revalidate (SWR) cache for read endpoints in web/server.py."""
from __future__ import annotations

import copy
import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from core import test_env

# action_name -> (fresh_seconds, stale_seconds)
TTL_POLICY: Dict[str, Tuple[float, float]] = {
    "playlists": (15.0, 90.0),
    "archived": (30.0, 120.0),
    "pending": (5.0, 0.0),
    "queue": (10.0, 0.0),
    "status": (15.0, 45.0),
    "hevy_routines": (45.0, 180.0),
    "pulse_history": (20.0, 90.0),
    "genre_picks": (45.0, 180.0),
    "personal_mixes": (45.0, 180.0),
    "picks_status": (20.0, 60.0),
    "personal_mix_status": (20.0, 60.0),
    "app_settings": (60.0, 300.0),
    "models_catalog": (60.0, 300.0),
    "fit_genres": (60.0, 300.0),
    "theme_pref": (60.0, 300.0),
    "last_discoveries": (60.0, 300.0),
    "wishlist": (45.0, 180.0),
    "taste_profile": (120.0, 300.0),
}

# Write / job action -> cached read action prefixes to evict (None => clear all)
INVALIDATES: Dict[str, Optional[Tuple[str, ...]]] = {
    "playback_control": (),
    "rate_track": (),
    "app_settings_update": None,
    "delete_playlist": ("playlists", "archived", "status"),
    "delete_archived": ("archived", "playlists", "status"),
    "repush_archived": ("playlists", "archived", "status"),
    "rate_pulse_mix": ("pulse_history", "status"),
    "rate_archived_playlist": ("archived", "status"),
    "rate_active_playlist": ("playlists", "status"),
    "reset_mix_ratings": ("status", "playlists", "archived", "pulse_history"),
    "clear_daily_pulse_history": ("pulse_history", "status"),
    "skip_next_shift": ("status",),
    "queue_park": ("pending", "queue", "status"),
    "queue_activate": ("pending", "queue", "status"),
    "queue_discard": ("queue", "status"),
    "clear_pending": ("pending", "status"),
    "swap_pending": ("pending", "status"),
    "move_track": ("pending",),
    "add_track": ("pending",),
    "remove_track": ("pending",),
    "swap_track": ("pending",),
    "set_staged_bridges": ("pending",),
    "picks_publish": ("picks_status", "playlists", "archived"),
    "picks_publish_today": ("picks_status", "playlists", "archived"),
    "picks_refresh_pushed": ("picks_status", "playlists"),
    "picks_remove": ("picks_status", "playlists"),
    "picks_prefs": ("genre_picks", "status"),
    "personal_mix_publish": ("personal_mix_status", "playlists", "archived"),
    "personal_mix_publish_enabled": ("personal_mix_status", "playlists", "archived"),
    "personal_mix_refresh_pushed": ("personal_mix_status", "playlists"),
    "personal_mix_remove": ("personal_mix_status", "playlists"),
    "fit_genres_set": ("fit_genres", "fit_routine_suggestions", "status"),
    "fit_routine_clear": ("fit_routine_suggestions", "hevy_routines"),
    "wishlist_add": ("wishlist", "last_discoveries"),
    "wishlist_remove": ("wishlist", "last_discoveries"),
    "wishlist_dismiss": ("wishlist", "last_discoveries"),
    "wishlist_clear_acquired": ("wishlist", "last_discoveries"),
    "daily_pulse": ("pending", "playlists", "archived", "pulse_history", "status"),
    "generate": ("pending", "queue", "status"),
    "push": ("pending", "playlists", "archived", "status"),
    "hevy_curate": ("pending", "hevy_routines", "status"),
    "hevy_sync": ("hevy_routines", "fit_genres", "status"),
    "library_sync": ("status", "taste_profile", "playlists"),
    "jellyfin_sync": ("status", "playlists"),
    "artist_graph_sync": ("taste_profile", "last_discoveries", "status"),
    "discover": ("last_discoveries", "wishlist"),
    "oura_sync": ("status",),
    "whoop_sync": ("status",),
    "ratings_sync": ("status", "playlists", "archived"),
}

_lock = threading.Lock()
_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_inflight: Dict[str, threading.Event] = {}
_revalidating: set[str] = set()


def _make_key(name: str, params: Dict[str, Any]) -> str:
    clean = sorted((str(k), str(v)) for k, v in (params or {}).items() if v not in (None, ""))
    if not clean:
        return name
    return f"{name}?" + "&".join(f"{k}={v}" for k, v in clean)


def _cache_enabled() -> bool:
    flag = os.environ.get("CADENCE_ENABLE_READ_CACHE", "").strip().lower()
    if flag in ("0", "false", "no"):
        return False
    if flag in ("1", "true", "yes"):
        return True
    return not test_env.is_test_env()


def _should_bypass(name: str, params: Dict[str, Any]) -> bool:
    if not _cache_enabled() or name not in TTL_POLICY:
        return True
    p = params or {}
    for flag in ("refresh", "force_refresh"):
        val = str(p.get(flag) or "").strip().lower()
        if val in ("1", "true", "yes"):
            return True
    return False


def clear() -> None:
    with _lock:
        _cache.clear()


def invalidate(action_name: str) -> None:
    targets = INVALIDATES.get(action_name, None)
    if targets == ():
        return
    with _lock:
        if targets is None:
            _cache.clear()
            return
        for key in list(_cache.keys()):
            head = key.split("?", 1)[0]
            if head in targets:
                _cache.pop(key, None)


def get_or_fetch(name: str, params: Dict[str, Any], fetcher: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    """Fetches a read payload using SWR TTL caching and single-flight coalescing."""
    if _should_bypass(name, params):
        res = fetcher()
        if isinstance(res, dict) and res.get("success") is True and name in TTL_POLICY:
            # Refresh base entry without refresh flag when explicitly refreshed
            clean_params = {k: v for k, v in (params or {}).items() if k not in ("refresh", "force_refresh")}
            with _lock:
                _cache[_make_key(name, clean_params)] = (time.monotonic(), copy.deepcopy(res))
        return res

    key = _make_key(name, params)
    fresh_ttl, stale_ttl = TTL_POLICY[name]
    now = time.monotonic()

    with _lock:
        entry = _cache.get(key)
        if entry is not None:
            ts, payload = entry
            age = now - ts
            if age <= fresh_ttl:
                return copy.deepcopy(payload)
            if stale_ttl > 0 and age <= (fresh_ttl + stale_ttl):
                if key not in _revalidating:
                    _revalidating.add(key)
                    threading.Thread(
                        target=_background_refresh,
                        args=(key, fetcher),
                        daemon=True,
                    ).start()
                return copy.deepcopy(payload)

        wait_ev = _inflight.get(key)
        if wait_ev is None:
            wait_ev = threading.Event()
            _inflight[key] = wait_ev
            is_leader = True
        else:
            is_leader = False

    if not is_leader:
        wait_ev.wait(timeout=30.0)
        with _lock:
            entry = _cache.get(key)
            if entry is not None:
                return copy.deepcopy(entry[1])
        return fetcher()

    try:
        res = fetcher()
        if isinstance(res, dict) and res.get("success") is True:
            with _lock:
                _cache[key] = (time.monotonic(), copy.deepcopy(res))
        return res
    finally:
        with _lock:
            ev = _inflight.pop(key, None)
            if ev is not None:
                ev.set()


def _background_refresh(key: str, fetcher: Callable[[], Dict[str, Any]]) -> None:
    try:
        res = fetcher()
        if isinstance(res, dict) and res.get("success") is True:
            with _lock:
                _cache[key] = (time.monotonic(), copy.deepcopy(res))
    except Exception:
        pass
    finally:
        with _lock:
            _revalidating.discard(key)
