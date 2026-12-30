"""Track selection inside one Cadence Pick: dedupe versions, drop skits, cap and space artists and albums."""
import hashlib
import math
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import config
from dj import track_filters

MIN_DURATION_MS = 75_000
ARTIST_CAP = 12  # upper bound; the real cap scales with playlist length (artist_cap)
ALBUM_CAP = 4    # upper bound per album
TRACK_CAP = 100
ARTIST_SPACING = 5

_SKIT_RE = re.compile(r"\b(skit|intro|interlude|outro|prelude|reprise)\b", re.I)
_VERSION_RE = re.compile(
    r"\s*[\(\[\-–—]\s*(?:\d{4}\s+)?(?:remaster(?:ed)?|live|demo|acoustic|mono|stereo|"
    r"single version|radio edit|extended|remix|deluxe|bonus)[^\)\]]*[\)\]]?\s*$", re.I)
_FEAT_RE = re.compile(r"\s+(?:feat\.?|featuring|ft\.?|with|vs\.?)\s+.*$", re.I)
_ALBUM_EDITION_RE = re.compile(
    r"\s*[\(\[\-–—]\s*(?:single|ep|deluxe(?:\s+edition)?|remaster(?:ed)?(?:\s*\d{2,4})?|bonus(?:\s+tracks?)?|"
    r"expanded(?:\s+edition)?|anniversary(?:\s+edition)?|special(?:\s+edition)?)[^\)\]]*[\)\]]?\s*$", re.I)


def _norm_title(title: str) -> str:
    t = str(title or "")
    for _ in range(2):
        t = _VERSION_RE.sub("", t)
    return re.sub(r"[^a-z0-9]+", "", t.lower())


def _norm_artist(artist: Optional[str]) -> str:
    """Extracts primary artist name, stripping guest features so collaborations count toward the primary artist."""
    raw = str(artist or "").strip()
    primary = _FEAT_RE.sub("", raw).strip()
    return re.sub(r"[^a-z0-9]+", "", primary.lower()) or "unknown"


def _norm_album(album: Optional[str], artist: Optional[str]) -> str:
    """Normalizes album title per primary artist, collapsing singles, deluxe, and remaster variations."""
    alb = str(album or "").strip()
    alb = _ALBUM_EDITION_RE.sub("", alb).strip()
    clean = re.sub(r"[^a-z0-9]+", "", alb.lower()) or "unknown"
    return f"{_norm_artist(artist)}::{clean}"


def track_score(t: Dict[str, Any]) -> float:
    """0..1 taste for one track: plays (log), rating, minus skips."""
    plays = min(1.0, math.log1p(max(0, int(t.get("view_count") or 0))) / math.log1p(50))
    rating = max(0.0, min(1.0, float(t.get("user_rating") or 0) / 10.0))
    skips = min(10, int(t.get("skip_count") or 0)) / 10.0
    return max(0.0, 0.55 * plays + 0.45 * rating - 0.25 * skips)


def _jitter(seed: str, rating_key: Any) -> float:
    """Stable 0..1 nudge so the order is steady within a seed (the week) but reshuffles weekly."""
    h = hashlib.sha1(f"{seed}:{rating_key}".encode()).digest()
    return int.from_bytes(h[:4], "big") / 0xFFFFFFFF


def _keep_better(a: Dict[str, Any], b: Dict[str, Any]) -> Dict[str, Any]:
    """Prefer the studio original, then higher rating, earlier year, then more plays."""
    def rank(t):
        return (int(bool(t.get("is_live"))), -float(t.get("user_rating") or 0.0), int(t.get("year") or 9999), -int(t.get("view_count") or 0))
    return a if rank(a) <= rank(b) else b


def artist_cap(cap: int) -> int:
    """Tracks one primary artist may contribute, respecting ARTIST_CAP_POLICY."""
    policy = str(config.get_config("ARTIST_CAP_POLICY", "dynamic") or "dynamic").strip().lower()
    if policy == "strict":
        return 1
    if policy == "relaxed":
        return 3 if cap <= 50 else 4
    if policy == "unrestricted":
        return ARTIST_CAP
    return 2 if cap <= 50 else (3 if cap <= 100 else 4)


def artist_spacing() -> int:
    """Minimum tracks between two songs by the same artist, respecting MIN_ARTIST_SEPARATION_TRACKS."""
    try:
        return max(0, min(8, int(config.get_config("MIN_ARTIST_SEPARATION_TRACKS", str(ARTIST_SPACING)) or ARTIST_SPACING)))
    except Exception:
        return ARTIST_SPACING


def genre_capped_capacity(tracks: List[Dict[str, Any]], max_per_artist: int) -> int:
    """Maximum tracks a genre can yield under `max_per_artist`, avoiding 1-artist false positives."""
    if max_per_artist <= 0:
        return len(tracks)
    by_artist: Dict[str, int] = {}
    for t in tracks:
        a = _norm_artist(t.get("artist"))
        by_artist[a] = by_artist.get(a, 0) + 1
    return sum(min(n, max_per_artist) for n in by_artist.values())


def album_cap(cap: int) -> int:
    """Tracks one album may contribute: max 2 for 50 tracks, max 3 for 100, preventing single-album dominance."""
    if cap <= 25:
        return 4
    return 2 if cap <= 50 else (3 if cap <= 100 else ALBUM_CAP)


def eligible_tracks(tracks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop <3-star, quarantined, and skit/short tracks (unless loved), and merge remaster/live/remix duplicates."""
    best: Dict[tuple, Dict[str, Any]] = {}
    for t in tracks:
        rating = float(t.get("user_rating") or 0.0)
        if 0 < rating < 6.0:
            continue
        skips = int(t.get("skip_count") or 0)
        plays = int(t.get("view_count") or 0)
        if skips >= 3 and skips > (plays * 1.5):
            continue
        title = str(t.get("title") or "")
        if track_filters.is_instrumental_excluded(t):
            continue
        dur = int(t.get("duration_ms") or 0)
        loved = rating >= 8 or plays >= 10
        if not loved and ((dur and dur < MIN_DURATION_MS) or _SKIT_RE.search(title)):
            continue
        key = (_norm_title(title), _norm_artist(t.get("artist")))
        best[key] = _keep_better(best[key], t) if key in best else t
    return list(best.values())


def recent_publish_penalties(
    state: Dict[str, Any], now_ts: float, window_days: int = 14
) -> Tuple[Dict[str, float], Set[Any]]:
    """Returns (artist_penalties, recent_track_keys) from Picks published within `window_days`."""
    cutoff = now_ts - (window_days * 86400)
    raw = state.get("recent_published") if isinstance(state, dict) else None
    if not isinstance(raw, list):
        return {}, set()
    kept = []
    artists: Dict[str, float] = {}
    keys: Set[Any] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ts = float(entry.get("ts") or 0)
        if ts < cutoff:
            continue
        kept.append(entry)
        for a in entry.get("artists") or ():
            na = _norm_artist(a)
            artists[na] = min(0.55, artists.get(na, 0.0) + 0.25)
        for rk in entry.get("track_keys") or ():
            if rk is not None:
                keys.add(rk)
    if len(kept) != len(raw):
        state["recent_published"] = kept
    return artists, keys


def record_published_pick(
    state: Dict[str, Any], genre: str, tracks: List[Dict[str, Any]], now_ts: float, max_entries: int = 12
) -> None:
    """Records a published Pick's artists and track keys for cross-publish rotation."""
    if not isinstance(state, dict):
        return
    entries = list(state.get("recent_published") or [])
    entries.append({
        "ts": now_ts,
        "genre": genre,
        "artists": sorted({_norm_artist(t.get("artist")) for t in tracks if t.get("artist")}),
        "track_keys": [t.get("rating_key") for t in tracks if t.get("rating_key") is not None],
    })
    state["recent_published"] = entries[-max_entries:]


def build_track_list(tracks: List[Dict[str, Any]], seed: str, cap: int = TRACK_CAP,
                     genre: str = "", penalized_artists: Optional[Dict[str, float]] = None,
                     recent_track_keys: Optional[Set[Any]] = None) -> List[Dict[str, Any]]:
    """Most on-genre and best-loved tracks first, capped per artist and album, spaced across the playlist.
    Score = fit x (0.6 + 0.4 x taste): genre fit dominates.
    Artist and album caps ensure broad catalog diversity across multiple artists and releases."""
    scored = []
    pen_map = penalized_artists or {}
    recent_keys = recent_track_keys or set()
    for t in eligible_tracks(tracks):
        fit = float((t.get("_fit") or {}).get(genre, 1.0 if not genre else 0.0))
        # Multiplicative: taste can lift an on-genre track by up to ~67%, but never rescue a barely related one.
        score = fit * (0.6 + 0.4 * track_score(t)) + 0.22 * _jitter(seed, t.get("rating_key"))
        if pen_map:
            score -= min(0.55, float(pen_map.get(_norm_artist(t.get("artist")), 0.0)))
        if recent_keys and t.get("rating_key") in recent_keys:
            score -= 0.45
        scored.append((score, t))
    scored.sort(key=lambda x: x[0], reverse=True)

    a_cap = artist_cap(cap)
    alb_cap = album_cap(cap)

    per_artist: Dict[str, int] = {}
    per_album: Dict[str, int] = {}
    pool: List[Dict[str, Any]] = []
    spill: List[Dict[str, Any]] = []

    for _, t in scored:
        a = _norm_artist(t.get("artist"))
        alb = _norm_album(t.get("album"), t.get("artist"))
        if per_artist.get(a, 0) < a_cap and per_album.get(alb, 0) < alb_cap:
            per_artist[a] = per_artist.get(a, 0) + 1
            per_album[alb] = per_album.get(alb, 0) + 1
            pool.append(t)
        else:
            spill.append(t)

    # Short of tracks: lift caps gradually, least-represented artists and albums first
    while len(pool) < cap and spill:
        pick = min(
            range(len(spill)),
            key=lambda i: (
                per_artist.get(_norm_artist(spill[i].get("artist")), 0),
                per_album.get(_norm_album(spill[i].get("album"), spill[i].get("artist")), 0),
                i,
            ),
        )
        t = spill.pop(pick)
        a = _norm_artist(t.get("artist"))
        alb = _norm_album(t.get("album"), t.get("artist"))
        per_artist[a] = per_artist.get(a, 0) + 1
        per_album[alb] = per_album.get(alb, 0) + 1
        pool.append(t)
    pool = pool[:cap]

    out: List[Dict[str, Any]] = []
    remaining = list(pool)
    spacing = artist_spacing()
    while remaining:
        recent = {_norm_artist(x.get("artist")) for x in out[-spacing:]} if spacing > 0 else set()
        idx = next((i for i, t in enumerate(remaining) if _norm_artist(t.get("artist")) not in recent), None)
        if idx is None:
            # No candidate satisfies full spacing: pick the one whose artist appeared furthest back in `out`.
            last_seen: Dict[str, int] = {}
            for pos, prev in enumerate(out):
                last_seen[_norm_artist(prev.get("artist"))] = pos
            idx = min(range(len(remaining)), key=lambda i: (last_seen.get(_norm_artist(remaining[i].get("artist")), -1), i))
        out.append(remaining.pop(idx))
    return out


def build_picks_list(
    groups: Dict[str, List[Dict[str, Any]]],
    chosen: List[Dict[str, Any]],
    seed: str,
    cap: int,
    state: Dict[str, Any],
    now_ts: float,
    parent_fn,
) -> List[Dict[str, Any]]:
    """Builds diversified tracklists across the chosen Picks set using recent-publish and cross-pick artist penalties."""
    recent_artists, recent_keys = recent_publish_penalties(state, now_ts)
    used_artists: Dict[str, float] = {}
    picks = []
    for s in chosen:
        g = s["genre"]
        combined_penalties = dict(recent_artists)
        for a, p in used_artists.items():
            combined_penalties[a] = min(0.55, combined_penalties.get(a, 0.0) + p)
        tracks = build_track_list(
            groups[g], seed, cap=cap, genre=g,
            penalized_artists=combined_penalties or None,
            recent_track_keys=recent_keys or None,
        )
        for a in {_norm_artist(t.get("artist")) for t in tracks if t.get("artist")}:
            used_artists[a] = min(0.55, used_artists.get(a, 0.0) + 0.25)
        picks.append({
            "genre": g, "parent": parent_fn(g), "reason": ", ".join(s["reasons"]) or "fits right now",
            "track_count": len(tracks), "artist_count": len({str(t.get("artist") or "").lower() for t in tracks}),
            "tracks": [{"rating_key": t["rating_key"], "title": t.get("title"), "artist": t.get("artist"),
                        "album": t.get("album"), "duration_ms": t.get("duration_ms"),
                        "user_rating": t.get("user_rating"), "year": t.get("year")} for t in tracks],
        })
    return picks


def resolve_refresh_state(state: Dict[str, Any], today_key: str, refresh: bool, eligible_non_pinned: List[str]) -> tuple:
    """Tracks same-day manual refresh rotation so Refresh cycles genres/tracks while passive views stay stable."""
    mutated = False
    if state.get("refresh_date") != today_key:
        if any(k in state for k in ("refresh_date", "refresh_step", "refresh_seen", "refresh_last_genres")):
            mutated = True
        state["refresh_date"] = today_key
        state["refresh_step"] = 0
        state["refresh_seen"] = []
        state["refresh_last_genres"] = []

    step = int(state.get("refresh_step") or 0)
    seen = [str(g) for g in (state.get("refresh_seen") or []) if g]
    if refresh:
        last_shown = [str(g) for g in (state.get("refresh_last_genres") or []) if g]
        for g in last_shown:
            if g not in seen:
                seen.append(g)
        elig_set = set(eligible_non_pinned)
        if elig_set and len(elig_set - set(seen)) < min(3, len(elig_set)):
            seen = list(last_shown)
        step += 1
        state["refresh_step"] = step
        state["refresh_seen"] = seen
        mutated = True
    return step, set(seen), mutated
