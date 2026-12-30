"""
src/dj/prompt_hygiene.py
Pre-curation Local LLM prompt hygiene: extracts hard exclusions, named artists,
and era bounds from free-form prompts without genre-leak into soft vibes (zero JIT).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

import library_db
from dj import local_llm_client

_HYGIENE_SCHEMA: Dict[str, Any] = {
    "name": "prompt_hygiene",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "hard_exclusions": {"type": "array", "items": {"type": "string"}},
            "named_artists": {"type": "array", "items": {"type": "string"}},
            "era_start": {"type": ["integer", "null"]},
            "era_end": {"type": ["integer", "null"]},
            "soft_vibe": {"type": "string"},
        },
        "required": ["hard_exclusions", "named_artists", "era_start", "era_end", "soft_vibe"],
        "additionalProperties": False,
    },
}


def extract_prompt_hygiene(
    prompt: str,
    timeout: float = 6.0,
    reasoning_effort: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Extracts structured hard constraints from a free-form prompt using Local LLM (zero JIT)."""
    clean = str(prompt or "").strip()
    if len(clean) < 15:
        return None
    if not local_llm_client.is_local_llm_configured():
        return None
    ok, _ = local_llm_client.check_local_llm_health()
    if not ok:
        return None

    try:
        parsed, _ = local_llm_client.call_local_llm_chat(
            system_instruction=(
                "Extract hard_exclusions (genres, moods, or artists the user explicitly wants excluded), "
                "named_artists (artists explicitly requested), era_start/era_end (4-digit years or null), "
                "and soft_vibe (positive mood/style description only, NEVER mentioning excluded terms)."
            ),
            user_query=clean,
            temperature=0.1,
            response_schema=_HYGIENE_SCHEMA,
            timeout=timeout,
            reasoning_effort=reasoning_effort or "off",
        )
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None

    exclusions: List[str] = []
    seen_ex: set[str] = set()
    for raw in parsed.get("hard_exclusions") or []:
        term = str(raw or "").strip().lower()
        if term and len(term) >= 2 and term not in seen_ex:
            seen_ex.add(term)
            exclusions.append(term)
        if len(exclusions) >= 8:
            break

    artists: List[str] = []
    seen_art: set[str] = set()
    for raw in parsed.get("named_artists") or []:
        name = str(raw or "").strip()
        low = name.lower()
        if name and low not in seen_art:
            seen_art.add(low)
            artists.append(name)
        if len(artists) >= 6:
            break

    era_range: Optional[Tuple[int, int]] = None
    e_start, e_end = parsed.get("era_start"), parsed.get("era_end")
    if isinstance(e_start, int) and isinstance(e_end, int) and 1900 <= e_start <= e_end <= 2100:
        era_range = (e_start, e_end)

    soft_vibe = str(parsed.get("soft_vibe") or "").strip()
    for term in exclusions:
        soft_vibe = re.sub(rf"\b{re.escape(term)}\b", "", soft_vibe, flags=re.IGNORECASE)
    soft_vibe = " ".join(soft_vibe.split())

    return {
        "hard_exclusions": exclusions,
        "named_artists": artists,
        "era_range": era_range,
        "soft_vibe": soft_vibe,
    }


def apply_hygiene_to_taxonomy(taxonomy: Dict[str, Any], hygiene: Optional[Dict[str, Any]]) -> None:
    """Merges extracted named_artists and era_range into taxonomy before pool querying."""
    if not hygiene:
        return
    artists = hygiene.get("named_artists") or []
    if artists:
        existing = list(taxonomy.get("seed_artists") or [])
        seen = {str(a).strip().lower() for a in existing if a}
        for name in artists:
            if name.lower() not in seen:
                existing.append(name)
                seen.add(name.lower())
        taxonomy["seed_artists"] = existing
    if not taxonomy.get("era_range") and hygiene.get("era_range"):
        taxonomy["era_range"] = hygiene["era_range"]


def apply_hygiene_exclusions(
    candidates: List[Dict[str, Any]],
    hygiene: Optional[Dict[str, Any]],
    excluded_genres_list: List[str],
    pool_notes: List[str],
) -> List[Dict[str, Any]]:
    """Filters hard_exclusions from candidates if at least 10 tracks remain."""
    exclusions = (hygiene or {}).get("hard_exclusions") or []
    if not exclusions or not candidates:
        return candidates
    kept: List[Dict[str, Any]] = []
    for c in candidates:
        tags = [
            t.lower()
            for t in (library_db.parse_tag_list(c.get("genres")) + library_db.parse_tag_list(c.get("styles")))
        ]
        artist_low = str(c.get("artist") or "").lower()
        if any(ex in tg for ex in exclusions for tg in tags) or any(ex == artist_low for ex in exclusions):
            continue
        kept.append(c)
    if len(kept) >= 10:
        for ex in exclusions:
            if ex not in excluded_genres_list:
                excluded_genres_list.append(ex)
        dropped = len(candidates) - len(kept)
        if dropped > 0:
            pool_notes.append(f"Prompt hygiene excluded {dropped} tracks ({', '.join(exclusions[:4])})")
        return kept
    return candidates
