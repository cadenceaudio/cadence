"""
src/dj/prompt_artists.py
Detect library artist names explicitly mentioned in user curation prompts so candidate pools
always include representative tracks by requested artists (bypassing artist cooldowns).
"""
from __future__ import annotations

import contextlib
import os
import re
import time
from typing import Dict, List, Optional, Set, Tuple

import library_db

_ARTIST_CACHE: Dict[str, Tuple[float, List[Tuple[str, str]]]] = {}
_CACHE_TTL_SECONDS = 300.0

_ANCHOR_PREFIX_RE = re.compile(
    r"(?:centered\s+on|focus(?:ed)?\s+on|anchored\s+(?:on|by)|built\s+around|around|"
    r"featuring|feat\.?|ft\.?|inspired\s+by|similar\s+to|artists?\s+like|like|"
    r"starring|with|by|from)\s+(?:[^,.;:\n]{0,20}\b)?$",
    re.IGNORECASE,
)

# Common English words that may also appear as band/artist names; ignored unless
# explicitly anchored by phrases like "centered on Air" or "like Low".
_GENERIC_NON_ARTIST_WORDS: Set[str] = {
    "air", "low", "live", "fast", "slow", "warm", "cold", "hot", "cool", "rain", "snow",
    "fog", "foggy", "sunny", "summer", "winter", "spring", "autumn", "fall", "morning",
    "afternoon", "evening", "night", "focus", "chill", "sleep", "deep", "cuts", "music",
    "songs", "tracks", "playlist", "mix", "sound", "sounds", "vibe", "vibes", "tempo",
    "energy", "beats", "drive", "workout", "training", "strength", "cardio", "running",
    "lifting", "boston", "chicago", "london", "berlin", "tokyo", "paris", "america",
    "kansas", "asia", "europe", "africa", "yes", "no", "her", "him", "them", "one",
    "two", "three", "love", "pain", "time", "home", "light", "dark", "blue", "red",
    "green", "pink", "black", "white", "gold", "silver", "tool", "cake", "rush", "bush",
    "muse", "blur", "pulp", "suede", "war", "can", "fun", "free", "cream", "heart",
    "queen", "prince", "ghost", "future", "present", "past", "unknown", "various",
}


def clear_artist_cache() -> None:
    """Clears the in-process library artist index cache (used by tests)."""
    _ARTIST_CACHE.clear()


def _resolve_db_paths(db_path: Optional[str]) -> List[str]:
    if db_path:
        return [db_path] if os.path.exists(db_path) else []
    from config import NAVIDROME_DB_PATH, PLEX_DB_PATH, get_active_db_path
    out: List[str] = []
    act = get_active_db_path()
    if act and os.path.exists(act):
        out.append(act)
    for cand in (PLEX_DB_PATH, NAVIDROME_DB_PATH):
        if cand and cand not in out and os.path.exists(cand):
            out.append(cand)
    return out


def get_library_artist_names(db_path: Optional[str] = None, force_refresh: bool = False) -> List[Tuple[str, str]]:
    """Returns cached (lowercase_name, canonical_name) pairs sorted longest-first for active library artists."""
    paths = _resolve_db_paths(db_path)
    cache_key = "|".join(paths) or "__empty__"
    now = time.time()
    cached = _ARTIST_CACHE.get(cache_key)
    if not force_refresh and cached is not None and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    by_lower: Dict[str, str] = {}
    for p in paths:
        try:
            with contextlib.closing(library_db.get_connection(p)) as conn:
                rows = conn.execute(
                    "SELECT DISTINCT artist FROM tracks WHERE artist IS NOT NULL AND TRIM(artist) != ''"
                ).fetchall()
            for r in rows:
                raw = str(r["artist"] if isinstance(r, dict) or hasattr(r, "keys") else r[0]).strip()
                if not raw:
                    continue
                low = re.sub(r"\s+", " ", raw.lower())
                by_lower.setdefault(low, raw)
                for stem in library_db.extract_artist_stems(raw):
                    s_low = re.sub(r"\s+", " ", stem.lower())
                    if s_low and s_low not in by_lower:
                        by_lower[s_low] = stem
        except Exception:
            pass

    items = sorted(by_lower.items(), key=lambda kv: (-len(kv[0]), kv[0]))
    _ARTIST_CACHE[cache_key] = (now, items)
    return items


def extract_prompt_artists(
    clean_prompt: str,
    db_path: Optional[str] = None,
    lib_taxonomy: Optional[Dict[str, Set[str]]] = None,
    stop_words: Optional[Set[str]] = None,
) -> List[str]:
    """Extracts owned library artist names referenced in a curation prompt."""
    prompt_raw = (clean_prompt or "").strip()
    if not prompt_raw:
        return []
    from dj.pool_plan import is_pulse_prompt
    if is_pulse_prompt(prompt_raw):
        return []

    tax = lib_taxonomy if lib_taxonomy is not None else library_db.get_library_taxonomy(db_path=db_path)
    blocked_tax: Set[str] = set()
    for k in ("genres", "styles", "moods"):
        blocked_tax.update(str(v).lower() for v in tax.get(k, set()) if v)
    stops = {str(w).lower() for w in (stop_words or set())}
    never_artist = blocked_tax | stops

    artists = get_library_artist_names(db_path=db_path)
    if not artists:
        return []

    p_work = prompt_raw.lower()
    is_all_upper = prompt_raw.isupper()
    matched: List[str] = []
    seen_norm: Set[str] = set()

    for a_low, canonical in artists:
        if len(a_low) < 2 or a_low in never_artist:
            continue
        pat = rf"(?<!\w){re.escape(a_low)}(?!\w)"
        m = re.search(pat, p_work)
        if not m:
            continue

        anchored = bool(_ANCHOR_PREFIX_RE.search(p_work[: m.start()]))
        if not anchored:
            if a_low in _GENERIC_NON_ARTIST_WORDS:
                continue
            tokens = [t for t in re.findall(r"[a-z0-9]+", a_low) if t]
            if not tokens or all(t in never_artist or t in _GENERIC_NON_ARTIST_WORDS for t in tokens):
                continue
            multi_word = " " in a_low and len(a_low) >= 5
            raw_slice = prompt_raw[m.start() : m.end()]
            has_cap = any(ch.isupper() for ch in raw_slice) and not is_all_upper
            distinctive_single = len(a_low) >= 5 or (len(a_low) >= 3 and has_cap)
            if not (multi_word or distinctive_single):
                continue
        elif len(a_low) < 3:
            continue

        norm = library_db.normalize_artist_name(canonical)
        if norm and norm not in seen_norm:
            seen_norm.add(norm)
            matched.append(canonical)
        # Mask matched span so shorter substrings don't double-match.
        p_work = p_work[: m.start()] + (" " * (m.end() - m.start())) + p_work[m.end() :]

    return matched
