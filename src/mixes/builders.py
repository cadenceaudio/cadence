"""
src/mixes/builders.py
Listening-aware, zero-LLM Personal Mix builders across Plex, Navidrome, and Jellyfin.
"""
from __future__ import annotations

from datetime import datetime
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from config import get_config
from mixes.bass_mix import build_bass_beats
from mixes.daily_mix import build_daily_mix
from mixes.helpers import (
    MIN_MIX_TRACKS,
    MIX_SPECS,
    ON_REPEAT_WINDOW_DAYS,
    REDISCOVER_GRACE_DAYS,
    REDISCOVER_WINDOWS_DAYS,
    cap_tracks,
    load_db_context,
    polish_flow,
    space_artists,
    to_wire_track,
    track_cap,
)


def build_rediscover(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    now: Optional[datetime] = None,
    rows: Optional[List[Dict[str, Any]]] = None,
    polish_network: bool = False,
) -> Dict[str, Any]:
    now = now or datetime.now()
    now_ts = int(now.timestamp())
    cap = track_cap(track_count)
    eligible = rows if rows is not None else load_db_context(db_path, now_ts=now_ts)[0]
    grace_cutoff = now_ts - REDISCOVER_GRACE_DAYS * 86400

    loved_pool: List[Tuple[int, float, Dict[str, Any]]] = []
    for t in eligible:
        is_fav = int(t.get("is_favorite") or 0) == 1
        ur = float(t.get("user_rating") or 0.0)
        plays = int(t.get("view_count") or 0)
        if not (is_fav or ur >= 8.0 or plays >= 3):
            continue
        eff_last = max(int(t.get("last_viewed_at") or 0), int(t.get("_last_play_event") or 0))
        if eff_last <= 0 or eff_last > grace_cutoff:
            continue
        love_score = (2.0 if is_fav else 0.0) + (ur / 5.0) + min(plays, 20) / 10.0
        loved_pool.append((eff_last, -love_score, t))

    loved_pool.sort(key=lambda x: (x[0], x[1]))
    min_needed = min(MIN_MIX_TRACKS, cap)
    picked_window = REDISCOVER_WINDOWS_DAYS[0]
    window_candidates: List[Dict[str, Any]] = []
    for win_days in REDISCOVER_WINDOWS_DAYS:
        cutoff = now_ts - win_days * 86400
        matches = [t for eff_last, _, t in loved_pool if eff_last <= cutoff]
        capped = cap_tracks(matches, cap, max_per_artist=3, max_per_album=2)
        picked_window = win_days
        window_candidates = capped
        if len(capped) >= min_needed:
            break

    relaxed = picked_window < REDISCOVER_WINDOWS_DAYS[0]
    ordered = polish_flow(space_artists(window_candidates), allow_network=polish_network)
    if len(ordered) >= MIN_MIX_TRACKS:
        subtitle = (
            f"Favorites untouched for {picked_window}+ days (relaxed from 180d)"
            if relaxed else f"Favorites untouched for {picked_window}+ days"
        )
    else:
        subtitle = f"Needs at least {MIN_MIX_TRACKS} older favorites ({len(ordered)} found)"

    return {
        "id": "rediscover",
        "title": "[Continuum] - Rediscover",
        "label": "Rediscover",
        "ready": len(ordered) >= MIN_MIX_TRACKS,
        "track_count": len(ordered),
        "subtitle": subtitle,
        "description": f"Rediscover: {subtitle}. Skips anything played in the last {REDISCOVER_GRACE_DAYS} days.",
        "badges": [f"{picked_window}d+ untouched"] + (["relaxed window"] if relaxed and len(ordered) >= MIN_MIX_TRACKS else []),
        "meta": {"effective_window_days": picked_window, "relaxed": relaxed},
        "tracks": [to_wire_track(t) for t in ordered],
    }


def build_on_repeat(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    now: Optional[datetime] = None,
    rows: Optional[List[Dict[str, Any]]] = None,
    polish_network: bool = False,
) -> Dict[str, Any]:
    now = now or datetime.now()
    now_ts = int(now.timestamp())
    since_ts = now_ts - ON_REPEAT_WINDOW_DAYS * 86400
    cap = track_cap(track_count)
    eligible = rows if rows is not None else load_db_context(db_path, now_ts=now_ts)[0]

    ranked: List[Tuple[int, int, Dict[str, Any]]] = []
    source_mode = "play_events"
    for t in eligible:
        cnt = int(t.get("_recent_plays_30d") or 0)
        last_ts = int(t.get("_recent_last_ts") or 0)
        if cnt >= 2 and since_ts <= last_ts <= now_ts:
            ranked.append((cnt, last_ts, t))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)

    if len(ranked) < MIN_MIX_TRACKS:
        source_mode = "library_recency"
        seen_rk = {int(t["rating_key"]) for _, _, t in ranked}
        for t in eligible:
            rk = int(t["rating_key"])
            if rk in seen_rk:
                continue
            lv = int(t.get("last_viewed_at") or 0)
            vc = int(t.get("view_count") or 0)
            if lv >= since_ts and vc >= 2:
                ranked.append((vc, lv, t))
        ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)

    capped = cap_tracks([t for _, _, t in ranked], cap, max_per_artist=4, max_per_album=3)
    ordered = polish_flow(space_artists(capped, gap=2), allow_network=polish_network)
    subtitle = (
        f"Most played over the last {ON_REPEAT_WINDOW_DAYS} days"
        if source_mode == "play_events"
        else f"Recently played favorites (last {ON_REPEAT_WINDOW_DAYS} days)"
    )
    if len(ordered) < MIN_MIX_TRACKS:
        subtitle = f"Needs at least {MIN_MIX_TRACKS} repeated tracks in the last 30 days ({len(ordered)} found)"

    return {
        "id": "on_repeat",
        "title": "[Continuum] - On Repeat",
        "label": "On Repeat",
        "ready": len(ordered) >= MIN_MIX_TRACKS,
        "track_count": len(ordered),
        "subtitle": subtitle,
        "description": f"On Repeat: {subtitle}.",
        "badges": ["30d velocity" if source_mode == "play_events" else "30d library recency"],
        "meta": {"source_mode": source_mode, "window_days": ON_REPEAT_WINDOW_DAYS},
        "tracks": [to_wire_track(t) for t in ordered],
    }


def build_fresh_arrivals(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    order: Optional[str] = None,
    now: Optional[datetime] = None,
    rows: Optional[List[Dict[str, Any]]] = None,
    polish_network: bool = False,
) -> Dict[str, Any]:
    now = now or datetime.now()
    cap = track_cap(track_count)
    eligible = rows if rows is not None else load_db_context(db_path, now_ts=int(now.timestamp()))[0]
    mode = str(order or get_config("PERSONAL_MIX_FRESH_ORDER", "added") or "added").strip().lower()
    if mode not in ("added", "released"):
        mode = "added"

    dated = [t for t in eligible if int(t.get("added_at") or 0) > 0]
    pool = dated if len(dated) >= MIN_MIX_TRACKS else list(eligible)

    if mode == "released":
        pool.sort(
            key=lambda t: (
                0 if int(t.get("view_count") or 0) == 0 else 1,
                -int(t.get("original_year") or t.get("year") or 0),
                -int(t.get("added_at") or 0),
                -int(t["rating_key"]),
            )
        )
        mode_label = "Newest releases, unheard first"
    else:
        pool.sort(
            key=lambda t: (
                0 if int(t.get("view_count") or 0) == 0 else 1,
                -int(t.get("added_at") or 0),
                -int(t["rating_key"]),
            )
        )
        mode_label = "Newest library additions, unheard first"

    capped = cap_tracks(pool, cap, max_per_artist=3, max_per_album=2)
    unheard = [t for t in capped if int(t.get("view_count") or 0) == 0]
    heard = [t for t in capped if int(t.get("view_count") or 0) > 0]
    ordered = (
        polish_flow(space_artists(unheard, gap=2), allow_network=polish_network)
        + polish_flow(space_artists(heard, gap=2), allow_network=polish_network)
    )
    unheard_count = len(unheard)

    return {
        "id": "fresh_arrivals",
        "title": "[Continuum] - Fresh Arrivals",
        "label": "Fresh Arrivals",
        "ready": len(ordered) >= MIN_MIX_TRACKS,
        "track_count": len(ordered),
        "subtitle": f"{mode_label} ({unheard_count} unheard)",
        "description": f"Fresh Arrivals: {mode_label}.",
        "badges": [f"{unheard_count} unheard", "by release year" if mode == "released" else "by date added"],
        "meta": {"order": mode, "unheard_count": unheard_count},
        "tracks": [to_wire_track(t) for t in ordered],
    }


def build_all_mixes(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    fresh_order: Optional[str] = None,
    now: Optional[datetime] = None,
    daily_mix_offset: int = 0,
) -> Dict[str, Any]:
    now = now or datetime.now()
    cap = track_cap(track_count)
    eligible, _, resolved_db, history_sources = load_db_context(db_path, now_ts=int(now.timestamp()))
    mixes = [
        build_rediscover(db_path=resolved_db, track_count=cap, now=now, rows=eligible),
        build_daily_mix(db_path=resolved_db, track_count=cap, now=now, offset=daily_mix_offset, rows=eligible),
        build_on_repeat(db_path=resolved_db, track_count=cap, now=now, rows=eligible),
        build_fresh_arrivals(db_path=resolved_db, track_count=cap, order=fresh_order, now=now, rows=eligible),
        build_bass_beats(db_path=resolved_db, track_count=cap, now=now, rows=eligible),
    ]
    note = None if eligible else "Sync your music library to see Personal Mixes."
    return {
        "success": True,
        "mixes": mixes,
        "history_sources": history_sources,
        "settings": {
            "track_count": cap,
            "fresh_order": str(fresh_order or get_config("PERSONAL_MIX_FRESH_ORDER", "added") or "added").strip().lower(),
            "refresh_pushed": str(get_config("PERSONAL_MIX_REFRESH_PUSHED", "off") or "off").strip().lower(),
            "auto_rediscover": str(get_config("PERSONAL_MIX_AUTO_REDISCOVER", "false")).lower() in ("true", "1", "yes"),
            "auto_daily_mix": str(get_config("PERSONAL_MIX_AUTO_DAILY_MIX", "false")).lower() in ("true", "1", "yes"),
            "auto_on_repeat": str(get_config("PERSONAL_MIX_AUTO_ON_REPEAT", "false")).lower() in ("true", "1", "yes"),
            "auto_fresh_arrivals": str(get_config("PERSONAL_MIX_AUTO_FRESH_ARRIVALS", "false")).lower() in ("true", "1", "yes"),
            "auto_bass_beats": str(get_config("PERSONAL_MIX_AUTO_BASS_BEATS", "false")).lower() in ("true", "1", "yes"),
        },
        **({"note": note} if note else {}),
    }
