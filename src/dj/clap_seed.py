"""AudioMuse CLAP text search as a seed source for the candidate pool.

CLAP embeds audio and short music descriptions in one space, so the query should read like a music description
("vinyl crackle, warm mid-bass, acoustic guitars and analog synth, steady groove"), not weather prose. The query is built
from the archetype's own texture line plus daypart and energy words. Each hit keeps its CLAP `similarity` (raw response
field, about 0.3-0.5 for good text-to-audio matches) as `clap_similarity`, scaled to the best hit, so `pool_rank` scores
it and the provenance counts are real.
Raw fixture (Nov 2026, POST /api/clap/search): {"results": [{"item_id": "51752", "similarity": 0.41, "title", "author",
"album", "top_genre", "top_mood", "mood_vector", "other_features"}]}.
"""
import logging
import re
from typing import Any, Dict, List, Optional, Set

import library_db
from dj import pool_plan, track_filters

logger = logging.getLogger(__name__)

LIMIT = 40
_DAYPART_TERMS = {
    "morning": "fresh, gentle build, uplifting",
    "afternoon": "steady, sustained, focused",
    "evening": "relaxed, warm, winding down",
    "night": "dark, hypnotic, late night",
}
_TIER_TERMS = {"high": "driving, high energy", "restorative": "slow, gentle", "balanced": "mid-tempo"}
_NAME_RE = re.compile(r"Vibe Archetype:\s*([^—:]+?)\s*[—:-]", re.IGNORECASE)
_DAYPART_RE = re.compile(r"Time of day:\s*(\w+)", re.IGNORECASE)


def clap_query(prompt: str, max_chars: int = 220) -> str:
    """Music-terms query for a Daily Pulse prompt; any other prompt falls back to `pool_plan.sonic_query`."""
    if not pool_plan.is_pulse_prompt(prompt):
        return pool_plan.sonic_query(prompt, max_chars)
    parts: List[str] = []
    m = _NAME_RE.search(prompt)
    if m:
        from pulse.vibe_archetypes import VIBE_ARCHETYPES
        arch = next((a for a in VIBE_ARCHETYPES if a.name.lower() == m.group(1).strip().lower()), None)
        if arch:
            parts.append(arch.pacing_texture)
    d = _DAYPART_RE.search(prompt)
    if d and d.group(1).lower() in _DAYPART_TERMS:
        parts.append(_DAYPART_TERMS[d.group(1).lower()])
    t = pool_plan._TIER_RE.search(prompt)
    if t:
        parts.append(_TIER_TERMS.get(t.group(1).lower(), ""))
    text = ", ".join(p.strip().rstrip(".") for p in parts if p)
    return text[:max_chars] or pool_plan.sonic_query(prompt, max_chars)


def inject(candidates: List[Dict[str, Any]], prompt: str, exclude_keys: Optional[Set[int]] = None,
           search_fn: Any = None, track_fn: Any = None, limit: int = LIMIT,
           exclude_signatures: Optional[Set[str]] = None,
           exclude_artists: Optional[Set[str]] = None,
           excluded_genres: Optional[List[str]] = None) -> int:
    """Puts CLAP hits at the front of `candidates` with `clap_similarity` set; returns how many were added or tagged."""
    if search_fn is None:
        from dj import audiomuse_client
        search_fn = audiomuse_client.search_clap_semantic
    track_fn = track_fn or library_db.get_track_by_rating_key
    exclude = exclude_keys or set()
    ex_sigs = {str(s).strip().lower() for s in (exclude_signatures or ()) if s}
    ex_arts = {str(a).strip().lower() for a in (exclude_artists or ()) if a}
    ex_genres = [str(g).strip().lower() for g in (excluded_genres or ()) if g and str(g).strip()]
    hits = [h for h in search_fn(clap_query(prompt), limit=limit) if str(h.get("item_id", "")).isdigit()]
    top = max((float(h.get("similarity") or 0.0) for h in hits), default=0.0)
    if top <= 0.0:
        return 0
    by_key = {int(c["rating_key"]): c for c in candidates if "rating_key" in c}
    fresh: List[Dict[str, Any]] = []
    touched = 0
    for h in hits:
        k = int(h["item_id"])
        score = round(float(h.get("similarity") or 0.0) / top, 3)
        if k in exclude:
            continue
        if k in by_key:  # already in the pool: just record how well it matches
            by_key[k]["clap_similarity"] = score
            touched += 1
            continue
        row = track_fn(k)
        if not row or row.get("is_live") or row.get("is_holiday") or row.get("is_quarantined"):
            continue
        ur = float(row.get("user_rating") or 0.0)
        if 0 < ur < 6.0:
            continue
        sig = library_db.canonical_track_signature(row.get("artist"), row.get("title")).strip().lower()
        if sig and sig in ex_sigs:
            continue
        art = library_db.normalize_artist_name(row.get("artist"))
        if art and art in ex_arts:
            continue
        if ex_genres:
            tags = [x.lower() for x in (library_db.parse_tag_list(row.get("genres")) + library_db.parse_tag_list(row.get("styles")))]
            if any(any(eg in tg for eg in ex_genres) for tg in tags):
                continue
        if track_filters.is_instrumental_excluded(row, excluded_genres=ex_genres, allow_instrumental=track_filters.prompt_requests_instrumental(prompt)):
            continue
        row = dict(row)
        row["clap_similarity"] = score
        fresh.append(row)
        touched += 1
    candidates[:0] = fresh
    return touched
