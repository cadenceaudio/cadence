"""
src/koito_adapter.py
Adapter for Koito's /apis/web/v1 read endpoints and timestamp/schema normalization.
Stdlib-only.
"""
from __future__ import annotations

import datetime
import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from core import tls_policy

USER_AGENT = "Cadence/1.6.0 (https://github.com/cadence-audio/cadence)"

KOITO_PERIOD_MAP = {
    "this_week": "week",
    "this_month": "month",
    "this_year": "year",
    "all_time": "all_time",
}


def parse_koito_timestamp(raw_ts: Any) -> int:
    """Parses Koito ISO-8601 timestamps (e.g. 2026-12-04T15:47:57Z) or integers to UTC epoch."""
    if raw_ts is None:
        return 0
    if isinstance(raw_ts, (int, float)):
        return max(0, int(raw_ts))
    text = str(raw_ts).strip()
    if not text:
        return 0
    if text.isdigit():
        return int(text)
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return max(0, int(dt.timestamp()))
    except ValueError:
        return 0


def normalize_koito_listens(
    payload: Dict[str, Any],
    max_ts: Optional[int] = None,
    min_ts: Optional[int] = None,
    count: int = 50,
    provider_source: str = "koito_backup",
) -> List[Dict[str, Any]]:
    """Normalizes Koito /apis/web/v1/listens response into Cadence's listen schema."""
    items = payload.get("items") if isinstance(payload, dict) else []
    results: List[Dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        uts = parse_koito_timestamp(item.get("time") or item.get("listened_at"))
        if max_ts is not None and uts > int(max_ts):
            continue
        if min_ts is not None and uts < int(min_ts):
            continue
        track = item.get("track") or {}
        if not isinstance(track, dict):
            continue
        title = str(track.get("title") or track.get("track_name") or "").strip()
        artists = track.get("artists") or []
        artist_names = [
            str(a.get("name") or "").strip()
            for a in artists
            if isinstance(a, dict) and str(a.get("name") or "").strip()
        ]
        artist = ", ".join(artist_names) or str(track.get("artist_name") or "").strip()
        if not title or not artist:
            continue
        album = str(track.get("album") or track.get("release_name") or "").strip()
        rec_mbid = str(track.get("musicbrainz_id") or "").strip()
        artist_mbids = [
            str(a.get("musicbrainz_id")).strip()
            for a in artists
            if isinstance(a, dict) and a.get("musicbrainz_id")
        ]
        results.append({
            "title": title,
            "artist": artist,
            "album": album,
            "uts": uts,
            "mbid": rec_mbid,
            "artist_mbids": artist_mbids,
            "release_mbid": "",
            "provider": "listenbrainz",
            "provider_source": provider_source,
        })
        if len(results) >= count:
            break
    return results


def normalize_koito_top_artists(
    payload: Dict[str, Any],
    count: int = 20,
    provider_source: str = "koito_backup",
) -> List[Dict[str, Any]]:
    """Normalizes Koito /apis/web/v1/top/artists response into Cadence's top-artists schema."""
    items = payload.get("items") if isinstance(payload, dict) else []
    results: List[Dict[str, Any]] = []
    for idx, entry in enumerate(items or [], start=1):
        if not isinstance(entry, dict):
            continue
        inner = entry.get("item") if isinstance(entry.get("item"), dict) else entry
        name = str(inner.get("name") or inner.get("artist_name") or "").strip()
        if not name:
            continue
        results.append({
            "artist": name,
            "playcount": int(inner.get("listen_count", 0) or 0),
            "rank": int(entry.get("rank", idx) or idx),
            "mbid": str(inner.get("musicbrainz_id") or "").strip(),
            "provider_source": provider_source,
        })
        if len(results) >= count:
            break
    return results


def extract_koito_listen_count(payload: Any) -> Optional[int]:
    """Extracts total scrobble count from Koito /listens (total_record_count) or /stats (listen_count)."""
    if not isinstance(payload, dict):
        return None
    for key in ("total_record_count", "listen_count"):
        raw = payload.get(key)
        if raw is None or isinstance(raw, bool):
            continue
        try:
            val = int(raw)
        except (TypeError, ValueError):
            continue
        if val >= 0:
            return val
    return None


def http_get_json(url: str, token: str = "", timeout: float = 6.0) -> Tuple[bool, Any, str, int]:
    """Executes an HTTP GET returning (ok, parsed_json_or_err, status_str, latency_ms)."""
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Token {token}"
    req = urllib.request.Request(url, headers=headers)
    start = time.time()
    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            elapsed_ms = int((time.time() - start) * 1000)
            return True, json.loads(resp.read().decode("utf-8")), "healthy", elapsed_ms
    except urllib.error.HTTPError as err:
        return False, None, f"http_{err.code}", 0
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as err:
        return False, str(err), "network_error", 0
