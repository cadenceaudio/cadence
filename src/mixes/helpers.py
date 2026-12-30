"""Shared helpers, multi-server play aggregation, and sonic flow ordering for Personal Mixes."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import config
from config import DB_PATH, EXCLUDED_GENRES, get_config
from core import servers
from dj import flow_order, track_filters
from genre_picks_tracks import _keep_better, _norm_album, _norm_artist, _norm_title

MIN_MIX_TRACKS = 10
DEFAULT_TRACK_COUNT = 35
REDISCOVER_GRACE_DAYS = 14
REDISCOVER_WINDOWS_DAYS = (180, 90, 45, 30)
ON_REPEAT_WINDOW_DAYS = 30

MIX_SPECS: Tuple[Dict[str, str], ...] = (
    {"id": "rediscover", "title": "[Continuum] - Rediscover", "label": "Rediscover",
     "short_desc": "Loved tracks you haven't played in months"},
    {"id": "daily_mix", "title": "[Continuum] - Daily Mix", "label": "Daily Mix",
     "short_desc": "An anchor artist + two closest neighbors, rotating weekly"},
    {"id": "on_repeat", "title": "[Continuum] - On Repeat", "label": "On Repeat",
     "short_desc": "What you've been playing most over the last 30 days"},
    {"id": "fresh_arrivals", "title": "[Continuum] - Fresh Arrivals", "label": "Fresh Arrivals",
     "short_desc": "New additions to your library, unheard tracks first"},
    {"id": "bass_beats", "title": "[Continuum] - Bass & Beats", "label": "Bass & Beats",
     "short_desc": "Sub-bass, mid-bass punch, bass texture & warm 808s"},
)

_NULL_FALLBACK_COLS = {"lra_lu", "loudness_lufs", "release_format"}

_SERVER_DB_ATTRS = {
    "plex": "PLEX_DB_PATH",
    "navidrome": "NAVIDROME_DB_PATH",
    "jellyfin": "JELLYFIN_DB_PATH",
}


def enabled_server_dbs() -> List[Tuple[str, str]]:
    """Returns [(display_name, db_path), ...] for enabled servers with an existing cache DB (main first)."""
    out: List[Tuple[str, str]] = []
    seen_paths: Set[str] = set()
    for sv in servers.enabled_servers():
        attr = _SERVER_DB_ATTRS.get(sv)
        p = getattr(config, attr, "") if attr else ""
        if p and os.path.exists(p) and p not in seen_paths:
            seen_paths.add(p)
            out.append((servers.DISPLAY_NAMES.get(sv, sv.title()), p))
    return out


def excluded_genres() -> Set[str]:
    raw = [g.strip().lower() for g in str(get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
    return set(raw) if raw else {e.lower() for e in EXCLUDED_GENRES}


def parse_tags(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    try:
        parsed = json.loads(raw or "[]")
        if isinstance(parsed, list):
            return [str(x).strip() for x in parsed if str(x).strip()]
    except (TypeError, ValueError):
        pass
    return [s.strip() for s in str(raw or "").split(";") if s.strip()]


def _read_tracks_and_events(path: str, since_30d: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    if not path or not os.path.exists(path):
        return [], []
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(tracks)")}
        if not cols:
            return [], []
        want = (
            "rating_key", "title", "artist", "album", "year", "original_year", "duration_ms",
            "genres", "styles", "moods", "user_rating", "view_count", "last_viewed_at",
            "added_at", "is_favorite", "skip_count", "is_live", "is_holiday", "is_quarantined",
            "acoustic_energy_score", "lra_lu", "loudness_lufs", "organic_plays", "release_format",
        )
        sel = ", ".join(
            c if c in cols else (f"NULL AS {c}" if c in _NULL_FALLBACK_COLS else f"0 AS {c}")
            for c in want
        )
        rows = [dict(r) for r in conn.execute(f"SELECT {sel} FROM tracks").fetchall()]
        events: List[Dict[str, Any]] = []
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='play_events';").fetchone():
            events = [
                dict(r) for r in conn.execute(
                    """
                    SELECT pe.track_id, pe.played_at, pe.source, t.title, t.artist, t.duration_ms
                    FROM play_events pe
                    LEFT JOIN tracks t ON t.rating_key = pe.track_id
                    WHERE pe.track_id IS NOT NULL
                    ORDER BY pe.played_at DESC;
                    """
                ).fetchall()
            ]
        return rows, events
    finally:
        conn.close()


def _record_events_for_key(
    events: List[Dict[str, Any]],
    best: Dict[Tuple[str, str], Dict[str, Any]],
    seen_ts: Dict[Tuple[str, str], List[int]],
    since_30d: int,
    sources_seen: List[str],
) -> None:
    rk_to_key = {int(v["rating_key"]): k for k, v in best.items()}
    for ev in events:
        ts = int(ev.get("played_at") or 0)
        if ts <= 0:
            continue
        key = rk_to_key.get(int(ev.get("track_id") or 0))
        if key is None and ev.get("title") and ev.get("artist"):
            cand = (_norm_title(str(ev["title"])), _norm_artist(ev["artist"]))
            if cand in best:
                key = cand
        if key is None:
            continue
        row = best[key]
        dur_s = max(60, int((row.get("duration_ms") or ev.get("duration_ms") or 0) / 1000))
        prior = seen_ts.setdefault(key, [])
        if any(abs(ts - p) < dur_s for p in prior):
            continue
        prior.append(ts)
        row["_last_play_event"] = max(int(row.get("_last_play_event") or 0), ts)
        if ts >= since_30d:
            row["_recent_plays_30d"] = int(row.get("_recent_plays_30d") or 0) + 1
            row["_recent_last_ts"] = max(int(row.get("_recent_last_ts") or 0), ts)
        src = str(ev.get("source") or "").strip().lower()
        lbl = {"lastfm": "Last.fm", "listenbrainz": "ListenBrainz"}.get(src)
        if lbl and lbl not in sources_seen:
            sources_seen.append(lbl)


def load_db_context(
    db_path: Optional[str] = None,
    extra_dbs: Optional[Sequence[Tuple[str, str]]] = None,
    now_ts: Optional[int] = None,
) -> Tuple[List[Dict[str, Any]], Dict[int, Tuple[int, int]], str, List[str]]:
    """Loads eligible tracks and aggregates plays/stars across all enabled music services."""
    ref_ts = int(now_ts if now_ts is not None else time.time())
    since_30d = ref_ts - ON_REPEAT_WINDOW_DAYS * 86400

    if db_path is not None:
        primary_path = db_path
        primary_label = servers.DISPLAY_NAMES.get(servers.main_server(), "Primary")
        secondary_dbs = list(extra_dbs or ())
    else:
        dbs = enabled_server_dbs()
        if dbs:
            primary_label, primary_path = dbs[0]
            secondary_dbs = dbs[1:]
        else:
            primary_label = servers.DISPLAY_NAMES.get(servers.main_server(), "Plex")
            primary_path = config.get_active_db_path() or DB_PATH
            secondary_dbs = []
        if extra_dbs:
            secondary_dbs.extend(extra_dbs)

    raw_rows, raw_events = _read_tracks_and_events(primary_path, since_30d)
    if not raw_rows:
        return [], {}, primary_path or "", []

    excluded = excluded_genres()
    best: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for d in raw_rows:
        if int(d.get("is_live") or 0) or int(d.get("is_holiday") or 0) or int(d.get("is_quarantined") or 0):
            continue
        ur = float(d.get("user_rating") or 0.0)
        if 0 < ur < 6.0:
            continue
        plays = int(d.get("view_count") or 0)
        skips = int(d.get("skip_count") or 0)
        if skips >= 3 and skips > (plays * 1.5):
            continue
        tags = parse_tags(d.get("genres")) + parse_tags(d.get("styles"))
        if any(t.lower() in excluded for t in tags):
            continue
        if track_filters.is_instrumental_excluded(d, excluded_genres=excluded):
            continue
        d["_last_play_event"] = 0
        d["_recent_plays_30d"] = 0
        d["_recent_last_ts"] = 0
        d["_tags"] = {t.lower() for t in tags}
        key = (_norm_title(d.get("title") or ""), _norm_artist(d.get("artist")))
        best[key] = _keep_better(best[key], d) if key in best else d

    history_sources: List[str] = [primary_label]
    seen_pe: Dict[Tuple[str, str], List[int]] = {}
    _record_events_for_key(raw_events, best, seen_pe, since_30d, history_sources)

    for sec_label, sec_path in secondary_dbs:
        if not sec_path or sec_path == primary_path:
            continue
        sec_rows, sec_events = _read_tracks_and_events(sec_path, since_30d)
        if not sec_rows and not sec_events:
            continue
        if sec_label and sec_label not in history_sources:
            history_sources.append(sec_label)
        for sd in sec_rows:
            key = (_norm_title(sd.get("title") or ""), _norm_artist(sd.get("artist")))
            target = best.get(key)
            if target is None:
                continue
            target["last_viewed_at"] = max(int(target.get("last_viewed_at") or 0), int(sd.get("last_viewed_at") or 0))
            target["is_favorite"] = max(int(target.get("is_favorite") or 0), int(sd.get("is_favorite") or 0))
            target["user_rating"] = max(float(target.get("user_rating") or 0.0), float(sd.get("user_rating") or 0.0))
            target["view_count"] = int(target.get("view_count") or 0) + int(sd.get("view_count") or 0)
            target["organic_plays"] = int(target.get("organic_plays") or 0) + int(sd.get("organic_plays") or 0)
            for col in _NULL_FALLBACK_COLS:
                if target.get(col) is None and sd.get(col) is not None:
                    target[col] = sd[col]
            if int(target.get("added_at") or 0) <= 0 and int(sd.get("added_at") or 0) > 0:
                target["added_at"] = int(sd["added_at"])
        _record_events_for_key(sec_events, best, seen_pe, since_30d, history_sources)

    play_stats = {
        int(v["rating_key"]): (int(v.get("_last_play_event") or 0), int(v.get("_recent_plays_30d") or 0))
        for v in best.values()
    }
    return list(best.values()), play_stats, primary_path, history_sources


def to_wire_track(t: Dict[str, Any], extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    item = {
        "rating_key": int(t["rating_key"]),
        "title": t.get("title") or "Untitled",
        "artist": t.get("artist") or "Unknown Artist",
        "album": t.get("album") or "",
        "duration_ms": int(t.get("duration_ms") or 0),
        "user_rating": float(t.get("user_rating") or 0.0),
        "year": int(t.get("original_year") or t.get("year") or 0),
    }
    if extra:
        item.update(extra)
    return item


def cap_tracks(ordered: Sequence[Dict[str, Any]], limit: int, max_per_artist: int, max_per_album: int = 2) -> List[Dict[str, Any]]:
    chosen: List[Dict[str, Any]] = []
    per_art: Dict[str, int] = {}
    per_alb: Dict[str, int] = {}
    for t in ordered:
        if len(chosen) >= limit:
            break
        art = _norm_artist(t.get("artist"))
        alb = _norm_album(t.get("album"), t.get("artist"))
        if max_per_artist > 0 and per_art.get(art, 0) >= max_per_artist:
            continue
        if max_per_album > 0 and per_alb.get(alb, 0) >= max_per_album:
            continue
        per_art[art] = per_art.get(art, 0) + 1
        per_alb[alb] = per_alb.get(alb, 0) + 1
        chosen.append(t)
    return chosen


def space_artists(tracks: List[Dict[str, Any]], gap: int = 3) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    rem = list(tracks)
    while rem:
        recent = {_norm_artist(x.get("artist")) for x in out[-gap:]}
        idx = next((i for i, t in enumerate(rem) if _norm_artist(t.get("artist")) not in recent), 0)
        out.append(rem.pop(idx))
    return out


def polish_flow(tracks: List[Dict[str, Any]], allow_network: bool = False) -> List[Dict[str, Any]]:
    """Applies flow ordering (full Plex Sonic + AudioMuse + crowd cascade when publishing; zero-network tag flow on preview)."""
    if len(tracks) < 6:
        return tracks
    try:
        if allow_network:
            return flow_order.reorder_for_flow(list(tracks))
        return flow_order._reorder(list(tracks))
    except Exception:
        return tracks


def track_cap(override: Optional[int] = None) -> int:
    if override is not None:
        return max(10, min(100, int(override)))
    try:
        return max(10, min(100, int(str(get_config("PERSONAL_MIX_TRACK_COUNT", str(DEFAULT_TRACK_COUNT)) or DEFAULT_TRACK_COUNT).strip())))
    except ValueError:
        return DEFAULT_TRACK_COUNT
