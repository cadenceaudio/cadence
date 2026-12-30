"""
src/dj/nl_library_search.py
'Ask My Library' natural-language filter compiler and parameterized SQLite search.
Strictly disabled when Local LLM is off or offline (never falls back to cloud, zero JIT).
"""
from __future__ import annotations

import contextlib
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

import config
from dj import local_llm_client

_NL_FILTER_SCHEMA: Dict[str, Any] = {
    "name": "nl_library_filter",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "bpm_min": {"type": ["number", "null"]},
            "bpm_max": {"type": ["number", "null"]},
            "moods": {"type": "array", "items": {"type": "string"}},
            "genres": {"type": "array", "items": {"type": "string"}},
            "exclude_genres": {"type": "array", "items": {"type": "string"}},
            "artist": {"type": ["string", "null"]},
            "era_start": {"type": ["integer", "null"]},
            "era_end": {"type": ["integer", "null"]},
            "min_rating": {"type": ["number", "null"]},
            "unplayed_days": {"type": ["integer", "null"]},
            "min_lra": {"type": ["number", "null"]},
        },
        "required": [
            "bpm_min", "bpm_max", "moods", "genres", "exclude_genres",
            "artist", "era_start", "era_end", "min_rating", "unplayed_days", "min_lra",
        ],
        "additionalProperties": False,
    },
}


def is_available() -> Tuple[bool, str]:
    """Returns (True, 'ok') only when Local LLM is configured and reachable (zero JIT)."""
    if not local_llm_client.is_local_llm_configured():
        return False, "Local LLM is not enabled or configured."
    ok, msg = local_llm_client.check_local_llm_health()
    return (True, "ok") if ok else (False, msg or "Local LLM is offline.")


def _clamp_num(val: Any, lo: float, hi: float) -> Optional[float]:
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        return None
    f = float(val)
    return max(lo, min(hi, f))


def _clean_tags(raw: Any, max_items: int = 6) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for item in (raw or []):
        t = str(item or "").strip().lower()
        if t and len(t) <= 40 and t not in seen:
            seen.add(t)
            out.append(t)
        if len(out) >= max_items:
            break
    return out


def sanitize_filter_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Validates and clamps LLM-compiled filter fields."""
    bpm_min = _clamp_num(raw.get("bpm_min"), 40.0, 240.0)
    bpm_max = _clamp_num(raw.get("bpm_max"), 40.0, 240.0)
    if bpm_min is not None and bpm_max is not None and bpm_min > bpm_max:
        bpm_min, bpm_max = bpm_max, bpm_min

    era_start = raw.get("era_start")
    era_end = raw.get("era_end")
    es = int(era_start) if isinstance(era_start, int) and 1900 <= era_start <= 2100 else None
    ee = int(era_end) if isinstance(era_end, int) and 1900 <= era_end <= 2100 else None
    if es is not None and ee is not None and es > ee:
        es, ee = ee, es

    artist = str(raw.get("artist") or "").strip()[:80] or None
    unplayed = raw.get("unplayed_days")
    unplayed_days = max(1, min(3650, int(unplayed))) if isinstance(unplayed, (int, float)) and not isinstance(unplayed, bool) and int(unplayed) > 0 else None

    return {
        "bpm_min": bpm_min,
        "bpm_max": bpm_max,
        "moods": _clean_tags(raw.get("moods")),
        "genres": _clean_tags(raw.get("genres")),
        "exclude_genres": _clean_tags(raw.get("exclude_genres")),
        "artist": artist,
        "era_start": es,
        "era_end": ee,
        "min_rating": _clamp_num(raw.get("min_rating"), 0.0, 10.0),
        "unplayed_days": unplayed_days,
        "min_lra": _clamp_num(raw.get("min_lra"), 0.0, 30.0),
    }


def compile_nl_filters(
    query: str,
    timeout: float = 12.0,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Compiles a natural-language query into a sanitized SQLite filter spec."""
    clean = str(query or "").strip()
    if not clean:
        return None
    parsed, _ = local_llm_client.call_local_llm_chat(
        system_instruction=(
            "Convert the user's music library search into structured filter fields. "
            "Use null for unspecified scalar fields and [] for unspecified lists. "
            "Ratings are on a 0-10 scale (5 stars = 10, 4 stars = 8). "
            "If the user says 'haven't played recently' or 'forgotten', set unplayed_days (e.g. 90 or 180)."
        ),
        user_query=clean,
        base_url=base_url,
        model=model,
        temperature=0.1,
        response_schema=_NL_FILTER_SCHEMA,
        timeout=timeout,
        reasoning_effort="off",
    )
    return sanitize_filter_spec(parsed) if isinstance(parsed, dict) else None


def query_tracks_by_filter(
    spec: Dict[str, Any],
    limit: int = 40,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Executes a strictly parameterized SQLite search on tracks using `spec`."""
    where: List[str] = ["duration_ms >= 30000"]
    params: List[Any] = []

    if spec.get("bpm_min") is not None:
        where.append("bpm IS NOT NULL AND bpm >= ?")
        params.append(float(spec["bpm_min"]))
    if spec.get("bpm_max") is not None:
        where.append("bpm IS NOT NULL AND bpm <= ?")
        params.append(float(spec["bpm_max"]))
    if spec.get("artist"):
        where.append("LOWER(artist) LIKE ?")
        params.append(f"%{spec['artist'].lower()}%")
    if spec.get("era_start") is not None:
        where.append("COALESCE(original_year, year) >= ?")
        params.append(int(spec["era_start"]))
    if spec.get("era_end") is not None:
        where.append("COALESCE(original_year, year) <= ?")
        params.append(int(spec["era_end"]))
    if spec.get("min_rating") is not None:
        where.append("user_rating >= ?")
        params.append(float(spec["min_rating"]))
    if spec.get("min_lra") is not None:
        where.append("lra_lu IS NOT NULL AND lra_lu >= ?")
        params.append(float(spec["min_lra"]))
    if spec.get("unplayed_days") is not None:
        cutoff = int(time.time()) - int(spec["unplayed_days"]) * 86400
        where.append("(last_viewed_at IS NULL OR last_viewed_at = 0 OR last_viewed_at < ?)")
        params.append(cutoff)

    if spec.get("moods"):
        mood_clauses = ["LOWER(COALESCE(moods, '')) LIKE ?" for _ in spec["moods"]]
        where.append("(" + " OR ".join(mood_clauses) + ")")
        params.extend(f"%{m}%" for m in spec["moods"])

    if spec.get("genres"):
        g_clauses = ["(LOWER(COALESCE(genres, '')) LIKE ? OR LOWER(COALESCE(styles, '')) LIKE ?)" for _ in spec["genres"]]
        where.append("(" + " OR ".join(g_clauses) + ")")
        for g in spec["genres"]:
            params.extend((f"%{g}%", f"%{g}%"))

    for ex in spec.get("exclude_genres") or []:
        where.append("LOWER(COALESCE(genres, '')) NOT LIKE ? AND LOWER(COALESCE(styles, '')) NOT LIKE ?")
        params.extend((f"%{ex}%", f"%{ex}%"))

    safe_limit = max(1, min(100, int(limit)))
    sql = (
        "SELECT rating_key, title, artist, album, COALESCE(original_year, year) AS year, "
        "duration_ms, bpm, camelot_key, user_rating, genres, moods "
        f"FROM tracks WHERE {' AND '.join(where)} "
        "ORDER BY user_rating DESC, lra_lu DESC, RANDOM() LIMIT ?"
    )
    params.append(safe_limit)

    def _run(c: sqlite3.Connection) -> List[Dict[str, Any]]:
        c.row_factory = sqlite3.Row
        rows = c.execute(sql, params).fetchall()
        return [dict(r) for r in rows]

    if conn is not None:
        return _run(conn)
    with contextlib.closing(sqlite3.connect(config.DB_PATH, timeout=10.0)) as c:
        return _run(c)


def search_library_nl(query: str, limit: int = 40) -> Dict[str, Any]:
    """End-to-end 'Ask My Library' search. Disabled if Local LLM is off or offline."""
    ok, reason = is_available()
    if not ok:
        return {
            "success": False,
            "disabled": True,
            "error": f"Ask My Library requires Local LLM to be enabled and online ({reason}).",
        }
    clean = str(query or "").strip()
    if not clean:
        return {"success": False, "error": "Enter a natural-language search query."}
    spec = compile_nl_filters(clean)
    if not spec:
        return {"success": False, "error": "Local LLM could not compile a valid filter for that query."}
    tracks = query_tracks_by_filter(spec, limit=limit)
    return {
        "success": True,
        "query": clean,
        "filters": spec,
        "tracks": tracks,
        "count": len(tracks),
    }
