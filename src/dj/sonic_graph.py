"""
src/dj/sonic_graph.py
Sound-alike neighbours for any library track, from whatever the setup offers, best source first:

  Plex sonic analysis  (/nearest, real audio distance)      -- Plex libraries
  AudioMuse-AI         (/api/similar_tracks, audio vectors)  -- Navidrome / Jellyfin installs, and a cross-check on Plex
  Last.fm similar tracks (crowd graph, matched to the library)
  ListenBrainz similar recordings (session-based crowd graph, matched to the library)
  Last.fm / local artist graph (similar artists' tracks)
  (tags are the final fallback and live in dj.flow_order, not here)

When Plex and AudioMuse both answer, a neighbour both agree on ranks first and one only a single source suggests is
marked unconfirmed. Results are cached on disk (30 days) so a mix costs a few dozen lookups, not hundreds.
`distance(a, b)` is 0 (same sound) .. 1 (unrelated / not a known neighbour) and feeds clustering, ordering and the Flow line.
"""
import json
import os
import sqlite3
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import config
from core import tls_policy
import library_db
import listenbrainz_labs

CACHE_TTL_S = 30 * 86400
PLEX_SCALE = 0.5            # Plex distances above this count as unrelated
NEIGHBOR_LIMIT = 300
ADJACENT_TOP_K = 25         # "sonic neighbour" for the Flow line
PROVIDERS = ("plex", "audiomuse", "lastfm", "listenbrainz", "artists")
CROWD = ("lastfm", "listenbrainz")
CROWD_LABELS = {"lastfm": "Last.fm", "listenbrainz": "ListenBrainz"}
WEIGHTS = {"plex": 0.6, "audiomuse": 0.4}

_lock = threading.Lock()
_mem: Dict[Tuple[str, int], Tuple[int, List[Tuple[int, float]]]] = {}
_merged: Dict[int, List[Tuple[int, float]]] = {}   # consensus lists for cache-only reads (cleared when the cache changes)
_maps: Dict[int, Dict[int, float]] = {}
_stats = {"hits": 0, "fetches": 0}
LAST_BUILD: Dict[str, Any] = {}


# ---------------------------------------------------------------- availability
def _truthy(key: str, default: str = "false") -> bool:
    return str(config.get_config(key, default) or default).strip().lower() in ("true", "1", "yes")


_UP: Dict[str, Tuple[float, bool]] = {}
HEALTH_TTL_S = 120.0
EMPTY_TTL_S = 600.0         # an empty answer may be a hiccup: look again after ten minutes, not thirty days


def _audiomuse_up() -> bool:
    """AudioMuse reachability, checked at most once every two minutes so an offline server never stalls a mix."""
    now = time.time()
    hit = _UP.get("audiomuse")
    if hit and now - hit[0] < HEALTH_TTL_S:
        return hit[1]
    try:
        from dj import audiomuse_client
        ok = bool(audiomuse_client.is_audiomuse_available())
    except Exception:  # noqa: BLE001
        ok = False
    _UP["audiomuse"] = (now, ok)
    return ok


def available_providers() -> List[str]:
    """Providers this setup can use right now, best first."""
    out: List[str] = []
    if config.get_config("PLEX_URL", "") and config.get_config("PLEX_TOKEN", "") and _truthy("ENABLE_PLEX", "true"):
        out.append("plex")
    if (getattr(config, "AUDIOMUSE_ENABLED", False) or _truthy("AUDIOMUSE_ENABLED")) and _audiomuse_up():
        out.append("audiomuse")
    if config.lastfm_enabled():
        out.append("lastfm")
    if config.listenbrainz_enabled():
        out.append("listenbrainz")
    out.append("artists")  # local artist-similarity table (Last.fm / MusicBrainz derived); empty tables simply yield nothing
    return out


def tier_name(providers: Optional[Sequence[str]] = None) -> str:
    p = list(providers if providers is not None else available_providers())
    sonic = [x for x in p if x in ("plex", "audiomuse")]
    crowd = " + ".join(CROWD_LABELS[x] for x in CROWD if x in p)
    if len(sonic) == 2:
        return "Plex + AudioMuse" + (f" + {crowd}" if crowd else "") + " (cross-checked)"
    if sonic:
        return {"plex": "Plex sonic analysis", "audiomuse": "AudioMuse-AI"}[sonic[0]] + (f" + {crowd}" if crowd else "")
    if crowd:
        return f"{crowd} crowd graph + tags"
    return "Tags only"


def enabled() -> bool:
    """The sonic map is on unless switched off; with no sonic or crowd provider callers fall back to tag clustering."""
    return _truthy("CURATION_SONIC_MAP", "true") and any(p in available_providers() for p in ("plex", "audiomuse") + CROWD)


# ---------------------------------------------------------------------- cache
def _db() -> sqlite3.Connection:
    path = os.path.join(config.APP_SUPPORT_CACHE_DIR, "sonic_neighbors.sqlite")
    conn = sqlite3.connect(path, timeout=10.0)
    conn.execute("CREATE TABLE IF NOT EXISTS neighbors (provider TEXT, rating_key INTEGER, fetched_at REAL, payload TEXT, "
                 "PRIMARY KEY (provider, rating_key))")
    return conn


def _cache_get(provider: str, rk: int, limit: int = NEIGHBOR_LIMIT) -> Optional[List[Tuple[int, float]]]:
    with _lock:
        if (provider, rk) in _mem:
            rec_limit, val = _mem[(provider, rk)]
            if rec_limit >= limit or len(val) < rec_limit:
                return val[:limit]
            return None
    try:
        conn = _db()
        try:
            row = conn.execute("SELECT fetched_at, payload FROM neighbors WHERE provider=? AND rating_key=?", (provider, rk)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    if row and time.time() - float(row[0]) < CACHE_TTL_S:
        loaded = json.loads(row[1])
        if isinstance(loaded, dict) and "v" in loaded:
            rec_limit = int(loaded.get("l") or NEIGHBOR_LIMIT)
            val = [(int(k), float(d)) for k, d in loaded["v"]]
        else:
            rec_limit = NEIGHBOR_LIMIT
            val = [(int(k), float(d)) for k, d in loaded]
        with _lock:
            _mem[(provider, rk)] = (rec_limit, val)
        if rec_limit >= limit or len(val) < rec_limit:
            return val[:limit]
    return None


def _cache_put(provider: str, rk: int, val: List[Tuple[int, float]], limit: int = NEIGHBOR_LIMIT) -> None:
    with _lock:
        _mem[(provider, rk)] = (limit, val)
        _merged.clear()
        _maps.clear()
    try:
        conn = _db()
        try:
            stamp = time.time() if val else time.time() - (CACHE_TTL_S - EMPTY_TTL_S)   # empty answers expire early
            conn.execute("INSERT OR REPLACE INTO neighbors VALUES (?,?,?,?)", (provider, rk, stamp, json.dumps({"l": limit, "v": val})))
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        pass


# ------------------------------------------------------------------- providers
def _fetch_plex(rk: int, limit: int) -> List[Tuple[int, float]]:
    import plex_client
    base = (config.get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    url = f"{base}/library/metadata/{rk}/nearest?limit={limit}&maxDistance=1.0"
    req = urllib.request.Request(url, headers=plex_client._make_headers(token=config.get_config("PLEX_TOKEN")), method="GET")
    try:
        with tls_policy.urlopen(req, timeout=15, allow_self_signed=True) as resp:
            items = json.loads(resp.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
    except Exception:
        return []
    return [(int(m["ratingKey"]), min(1.0, float(m.get("distance", PLEX_SCALE)) / PLEX_SCALE)) for m in items if str(m.get("ratingKey", "")).isdigit()]


def _map_audiomuse_ids(ids: List[int]) -> List[int]:
    """AudioMuse ids are library rating keys on Plex setups; on Navidrome/Jellyfin they are server ids, mapped through server_ids."""
    if not ids:
        return []
    have = library_db.get_tracks_by_rating_keys(ids)
    if len(have) >= len(ids) * 0.5:
        return [i for i in ids if i in have]
    out: List[int] = []
    try:
        conn = library_db.get_connection()
        try:
            for i in ids:
                row = conn.execute("SELECT rating_key FROM server_ids WHERE server_id=?", (str(i),)).fetchone()
                if row:
                    out.append(int(row[0]))
        finally:
            conn.close()
    except Exception:
        pass
    return out


def _fetch_audiomuse(rk: int, limit: int) -> List[Tuple[int, float]]:
    try:
        from dj import audiomuse_client
        ids = [int(x) for x in audiomuse_client.get_sonically_similar_tracks(rk, limit=limit)]
    except Exception:
        return []
    keys = _map_audiomuse_ids(ids)
    n = max(1, len(keys))
    return [(k, round(0.1 + 0.8 * i / n, 4)) for i, k in enumerate(keys) if k != rk]  # AudioMuse returns a ranked list: rank -> distance


def _fetch_lastfm(rk: int, limit: int) -> List[Tuple[int, float]]:
    row = library_db.get_track_by_rating_key(rk) or {}
    if not (row.get("title") and row.get("artist")):
        return []
    try:
        import lastfm_client
        sims = lastfm_client.get_similar_tracks(row["artist"], row["title"], limit=min(limit, 50))
    except Exception:
        return []
    out: List[Tuple[int, float]] = []
    for s in sims:
        m = library_db.find_track_by_title_artist(s.get("title", ""), s.get("artist", ""))
        if m and m.get("rating_key") and int(m["rating_key"]) != rk:
            out.append((int(m["rating_key"]), round(max(0.0, 1.0 - 0.8 * float(s.get("match_score", 0.0))), 4)))
    return out


def _fetch_listenbrainz(rk: int, limit: int) -> List[Tuple[int, float]]:
    row = library_db.get_track_by_rating_key(rk) or {}
    if not (row.get("title") and row.get("artist")):
        return []
    try:
        sims = listenbrainz_labs.get_similar_recordings(row["title"], row["artist"], count=min(limit, 50))
    except Exception:
        return []
    top = max((float(s.get("score") or 0) for s in sims), default=0.0)
    out: List[Tuple[int, float]] = []
    for s in sims:
        m = library_db.find_track_by_title_artist(s.get("title", ""), s.get("artist", ""))
        if m and m.get("rating_key") and int(m["rating_key"]) != rk:
            match = float(s.get("score") or 0) / top if top else 0.0
            out.append((int(m["rating_key"]), round(max(0.0, 1.0 - 0.8 * match), 4)))
    return out


def _fetch_artists(rk: int, limit: int) -> List[Tuple[int, float]]:
    row = library_db.get_track_by_rating_key(rk) or {}
    artist = row.get("artist")
    if not artist:
        return []
    try:
        conn = library_db.get_connection()
        try:
            sims = conn.execute("SELECT similar_artist_name, match_score FROM artist_similarity WHERE artist_name=? "
                                "ORDER BY match_score DESC LIMIT 12", (artist,)).fetchall()
            out: List[Tuple[int, float]] = []
            for name, score in sims:
                for (k,) in conn.execute("SELECT rating_key FROM tracks WHERE artist=? AND is_live=0 LIMIT 6", (name,)).fetchall():
                    out.append((int(k), round(max(0.4, 1.0 - 0.5 * float(score or 0.0)), 4)))
            return out[:limit]
        finally:
            conn.close()
    except Exception:
        return []


_FETCHERS = {"plex": _fetch_plex, "audiomuse": _fetch_audiomuse, "lastfm": _fetch_lastfm, "listenbrainz": _fetch_listenbrainz,
             "artists": _fetch_artists}


def provider_neighbors(provider: str, rk: int, limit: int = NEIGHBOR_LIMIT, fetch: bool = True) -> List[Tuple[int, float]]:
    cached = _cache_get(provider, rk, limit=limit)
    if cached is not None:
        _stats["hits"] += 1
        return cached
    if not fetch:
        return []
    _stats["fetches"] += 1
    val = _FETCHERS[provider](rk, limit)
    _cache_put(provider, rk, val, limit=limit)
    return val


# ------------------------------------------------------------------- consensus
def neighbors(rk: int, limit: int = NEIGHBOR_LIMIT, providers: Optional[Sequence[str]] = None, fetch: bool = True) -> List[Tuple[int, float]]:
    """[(rating_key, distance)] nearest first, merged across providers. Sources that agree rank first; a single-source
    neighbour is penalised when two sonic sources are active (unconfirmed)."""
    if not fetch and providers is None and limit == NEIGHBOR_LIMIT:
        with _lock:
            if rk in _merged:
                return _merged[rk]
        out = _consensus(rk, limit, None, False)
        with _lock:
            _merged[rk] = out
        return out
    return _consensus(rk, limit, providers, fetch)


def _consensus(rk: int, limit: int, providers: Optional[Sequence[str]], fetch: bool) -> List[Tuple[int, float]]:
    use = [p for p in (providers or available_providers()) if p in _FETCHERS]
    sonic_up = any(p in use for p in ("plex", "audiomuse"))
    # Crowd graphs are slow (seconds a lookup) and match few library tracks: only fetched when no sonic source exists
    per = {p: dict(provider_neighbors(p, rk, limit, fetch and not (p in CROWD and sonic_up))) for p in use}
    sonic = [p for p in ("plex", "audiomuse") if p in per and per[p]]
    merged: Dict[int, float] = {}
    keys = set().union(*[set(d) for d in per.values()]) if per else set()
    for k in keys:
        if sonic:
            ds = [(p, per[p][k]) for p in sonic if k in per[p]]
            if ds:
                w = sum(WEIGHTS[p] for p, _ in ds)
                d = sum(WEIGHTS[p] * v for p, v in ds) / w
                if len(sonic) == 2 and len(ds) == 1:
                    d = min(1.0, d + 0.12)   # only one of two sonic sources suggests it: unconfirmed
                elif len(ds) == 2:
                    d = max(0.0, d - 0.05)   # both agree
                if any(k in per.get(p, {}) for p in CROWD + ("artists",)):
                    d = max(0.0, d - 0.03)   # the crowd agrees too
                merged[k] = d
                continue
        crowd = [per[p][k] for p in CROWD + ("artists",) if p in per and k in per[p]]
        if crowd and not sonic:
            merged[k] = min(crowd)
    return sorted(((k, round(d, 4)) for k, d in merged.items() if k != rk), key=lambda x: (x[1], x[0]))[:limit]


def prefetch(keys: Iterable[int], providers: Optional[Sequence[str]] = None, workers: int = 8, budget_s: float = 12.0,
             limit: int = NEIGHBOR_LIMIT) -> int:
    """Warm the cache for `keys` in parallel; stops waiting after `budget_s`. Returns lookups completed."""
    use = [p for p in (providers or available_providers()) if p in (providers or ("plex", "audiomuse"))]
    todo = [(p, int(k)) for k in dict.fromkeys(keys) for p in use if _cache_get(p, int(k)) is None]
    if not todo:
        return 0
    done = 0
    deadline = time.time() + budget_s
    ex = ThreadPoolExecutor(workers)
    try:
        futs = [ex.submit(provider_neighbors, p, k, limit) for p, k in todo]
        for f in futs:
            try:
                f.result(timeout=max(0.1, deadline - time.time()))
                done += 1
            except Exception:
                break
    finally:
        ex.shutdown(wait=False, cancel_futures=True)   # a slow source must not hold the mix past its budget
    return done


# ------------------------------------------------------------------- distances
def distance(a: int, b: int, providers: Optional[Sequence[str]] = None) -> Optional[float]:
    """Sonic distance between two tracks from cached neighbour lists only (never fetches); None when neither list is known."""
    if a == b:
        return 0.0
    known = False
    best: Optional[float] = None
    for x, y in ((a, b), (b, a)):
        m = _nbr_map(x) if providers is None else dict(neighbors(x, providers=providers, fetch=False))
        if m:
            known = True
            if y in m:
                best = m[y] if best is None else min(best, m[y])
    if best is not None:
        return best
    return 1.0 if known else None


def _nbr_map(rk: int) -> Dict[int, float]:
    with _lock:
        if rk in _maps:
            return _maps[rk]
    m = dict(neighbors(rk, fetch=False))
    with _lock:
        _maps[rk] = m
    return m


def adjacency(keys: Sequence[int], top_k: int = ADJACENT_TOP_K) -> Optional[float]:
    """Share of adjacent pairs that are top-k sonic neighbours (cached lists only); None without data."""
    pairs = list(zip(keys, keys[1:]))
    if not pairs:
        return None
    known = hit = 0
    for a, b in pairs:
        la, lb = neighbors(a, fetch=False), neighbors(b, fetch=False)
        if not (la or lb):
            continue
        known += 1
        hit += any(k == b for k, _ in la[:top_k]) or any(k == a for k, _ in lb[:top_k])
    return None if known < max(3, len(pairs) // 2) else hit / known


def reset_memory() -> None:
    _UP.clear()
    with _lock:
        _mem.clear()
        _merged.clear()
        _maps.clear()
    LAST_BUILD.clear()
    _stats.update(hits=0, fetches=0)
