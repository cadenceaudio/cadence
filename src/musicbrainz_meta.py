"""
src/musicbrainz_meta.py
Artist MBID + community tags by artist name (free, no account). Replaces Last.fm artist lookups.

Primary: MusicBrainz artist search (one call gives MBID and tags; 1 request/second limit).
Fallback when MusicBrainz is busy/offline and a sample track title is known:
  ListenBrainz labs recording-search -> recording MBID -> ListenBrainz metadata (artist MBID + artist tags).
Profiles are cached 30 days in the shared ListenBrainz cache; "no match" is cached too, network failures are not.
Fixtures: tests/fixtures/listenbrainz/mb_artist_search_*.json, lb_metadata_recording_*.json.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import listenbrainz_client as lbc
import listenbrainz_labs
import logger as central_logger

logger = central_logger.get_logger("listenbrainz", category="LISTENBRAINZ")

MB_SEARCH_URL = "https://musicbrainz.org/ws/2/artist"
MIN_SEARCH_SCORE = 90
_mb_limiter = lbc.TokenBucketRateLimiter(rate_per_sec=1.0, burst_capacity=1.0)

Profile = Dict[str, Any]  # {"mbid": str, "name": str, "tags": [(tag, count), ...]} best tag first


def _norm(text: str) -> str:
    return listenbrainz_labs._norm(text)


def _sorted_tags(pairs: List[Tuple[str, int]]) -> List[Tuple[str, int]]:
    best: Dict[str, int] = {}
    for tag, count in pairs:
        t = (tag or "").strip().lower()
        if t:
            best[t] = max(best.get(t, 0), int(count or 0))
    return sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))


def parse_mb_search(data: Dict[str, Any], name: str) -> Optional[Profile]:
    """Best exact-name artist with search score >= MIN_SEARCH_SCORE, or None."""
    want = _norm(name)
    for a in data.get("artists") or []:
        if int(a.get("score") or 0) < MIN_SEARCH_SCORE:
            continue
        names = [a.get("name", "")] + [al.get("name", "") for al in a.get("aliases") or []]
        if any(_norm(n) == want for n in names):
            tags = _sorted_tags([(t.get("name", ""), t.get("count", 0)) for t in a.get("tags") or []])
            return {"mbid": a.get("id", ""), "name": a.get("name", name), "tags": tags}
    return None


def parse_lb_recording_metadata(data: Dict[str, Any], name: str) -> Optional[Profile]:
    """Artist MBID + artist tags for `name` from a ListenBrainz metadata/recording response."""
    want = _norm(name)
    for rec in data.values() if isinstance(data, dict) else []:
        artists = (rec.get("artist") or {}).get("artists") or []
        hit = next((a for a in artists if _norm(a.get("name", "")) == want), None)
        if not hit:
            continue
        mbid = hit.get("artist_mbid", "")
        tags = [(t.get("tag", ""), t.get("count", 0)) for t in (rec.get("tag") or {}).get("artist") or []
                if t.get("artist_mbid") == mbid]
        return {"mbid": mbid, "name": hit.get("name", name), "tags": _sorted_tags(tags)}
    return None


def _mb_search(name: str) -> Optional[Dict[str, Any]]:
    """Raw MusicBrainz search JSON, or None on any failure (busy, offline, bad JSON)."""
    query = urllib.parse.urlencode({"query": f'artist:"{name}"', "fmt": "json", "limit": 3})
    req = urllib.request.Request(f"{MB_SEARCH_URL}?{query}", headers={"User-Agent": lbc.USER_AGENT, "Accept": "application/json"})
    _mb_limiter.acquire()
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code in (429, 503):
            _mb_limiter.trigger_backoff(cooldown_seconds=5.0)
        logger.debug(f"[MUSICBRAINZ] artist search HTTP {err.code}")
        return None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as err:
        logger.debug(f"[MUSICBRAINZ] artist search failed: {err}")
        return None
    return data if isinstance(data, dict) and "artists" in data else None  # {"error": "...busy..."} counts as failure


def _lb_fallback(name: str, sample_title: str) -> Optional[Profile]:
    mbid = listenbrainz_labs.find_recording_mbid(sample_title, name)
    if not mbid:
        return None
    res = lbc._send_lb_request("metadata/recording/", params={"recording_mbids": mbid, "inc": "artist tag"},
                               cache_ttl=lbc.GRAPH_TTL_SECONDS)
    return parse_lb_recording_metadata(res.get("data") or {}, name) if res.get("success") else None


def artist_profile(name: str, sample_title: Optional[str] = None) -> Optional[Profile]:
    """MBID + tags for an artist name; None when unknown or unreachable. Cached 30 days."""
    clean = (name or "").strip()
    if not clean:
        return None
    key = f"mb_artist_profile={_norm(clean)}"
    cached = lbc._get_from_cache(key)
    if cached is not None:
        prof = cached.get("profile")
        return {**prof, "tags": [tuple(t) for t in prof["tags"]]} if prof else None

    raw = _mb_search(clean)
    if raw is not None:
        prof = parse_mb_search(raw, clean)
    elif sample_title:
        prof = _lb_fallback(clean, sample_title)
        if prof is None:
            return None  # both sources failed or unresolved: retry next time
    else:
        return None  # MusicBrainz unreachable: don't cache
    lbc._save_to_cache(key, {"profile": prof}, lbc.GRAPH_TTL_SECONDS)
    return prof


def artist_tags(name: str, min_count: int = 2, limit: int = 6) -> List[str]:
    prof = artist_profile(name)
    return [t for t, c in (prof or {}).get("tags", []) if c >= min_count][:limit]
