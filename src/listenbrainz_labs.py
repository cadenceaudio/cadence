"""
src/listenbrainz_labs.py
Seed-based track and artist similarity from the ListenBrainz Labs API (labs.api.listenbrainz.org).

No account or token needed. Two calls per seed, both cached for 30 days:
  1. recording-search: (title, artist) -> recording MBID
  2. similar-recordings: recording MBID -> recordings listeners play in the same sessions
Shares the main client's rate limiter and SQLite cache. Every failure returns empty.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

import listenbrainz_client as lbc
import logger as central_logger

logger = central_logger.get_logger("listenbrainz", category="LISTENBRAINZ")

LABS_BASE_URL = "https://labs.api.listenbrainz.org/"
# Session-based similarity over ~20 years of listens, top 1000 listeners per recording.
SIMILAR_ALGORITHM = "session_based_days_7500_session_300_contribution_5_threshold_15_limit_50_skip_30_top_n_listeners_1000"
SIMILAR_ARTISTS_ALGORITHM = "session_based_days_7500_session_300_contribution_5_threshold_10_limit_100_filter_True_skip_30"


def _norm(text: str) -> str:
    """Lowercase, drop bracketed suffixes ("(Remastered)") and punctuation."""
    text = re.sub(r"[\(\[].*?[\)\]]", "", (text or "").lower())
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def _labs_get(endpoint: str, params: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    query = urllib.parse.urlencode(params)
    cache_key = f"labs={endpoint}&{query}"
    cached = lbc._get_from_cache(cache_key)
    if cached is not None:
        return cached.get("rows") or []

    req = urllib.request.Request(
        f"{LABS_BASE_URL}{endpoint}/json?{query}",
        headers={"User-Agent": lbc.USER_AGENT, "Accept": "application/json"},
    )
    lbc._default_rate_limiter.acquire()
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            rows = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code == 429:
            lbc._default_rate_limiter.trigger_backoff(cooldown_seconds=10.0)
        logger.debug(f"[LISTENBRAINZ] labs {endpoint} HTTP {err.code}")
        return None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as err:
        logger.debug(f"[LISTENBRAINZ] labs {endpoint} failed: {err}")
        return None
    rows = rows if isinstance(rows, list) else []
    lbc._save_to_cache(cache_key, {"rows": rows}, lbc.GRAPH_TTL_SECONDS)
    return rows


def find_recording_mbid(title: str, artist: str) -> Optional[str]:
    """Best recording MBID whose artist and title both match the seed, else None."""
    want_t, want_a = _norm(title), _norm(artist)
    if not want_t or not want_a:
        return None
    rows = _labs_get("recording-search", {"query": f"{artist} {title}"}) or []
    for row in rows:
        if _norm(row.get("artist_credit_name", "")) == want_a and _norm(row.get("recording_name", "")) == want_t:
            return row.get("recording_mbid") or None
    return None


def get_similar_recordings(title: str, artist: str, count: int = 50) -> List[Dict[str, Any]]:
    """Recordings similar to the seed: [{'title', 'artist', 'recording_mbid', 'score'}], best first."""
    mbid = find_recording_mbid(title, artist)
    if not mbid:
        return []
    rows = _labs_get("similar-recordings", {"recording_mbids": mbid, "algorithm": SIMILAR_ALGORITHM}) or []
    out = []
    for row in rows:
        t, a = row.get("recording_name"), row.get("artist_credit_name")
        if t and a:
            out.append({"title": t, "artist": a, "recording_mbid": row.get("recording_mbid"),
                        "score": float(row.get("score") or 0.0)})
    out.sort(key=lambda r: r["score"], reverse=True)
    return out[:count]


def get_similar_artists_by_mbid(artist_mbid: str, count: int = 15) -> List[Dict[str, Any]]:
    """Artists listened to in the same sessions: [{'name', 'mbid', 'match'}], match 0-1 relative to the best."""
    if not artist_mbid:
        return []
    rows = _labs_get("similar-artists", {"artist_mbids": artist_mbid, "algorithm": SIMILAR_ARTISTS_ALGORITHM}) or []
    rows = [r for r in rows if r.get("name") and r.get("artist_mbid") != artist_mbid]
    top = max((float(r.get("score") or 0) for r in rows), default=0.0)
    out = [{"name": r["name"], "mbid": r.get("artist_mbid"), "match": round(float(r.get("score") or 0) / top, 4) if top else 0.0}
           for r in rows]
    out.sort(key=lambda r: r["match"], reverse=True)
    return out[:count]
