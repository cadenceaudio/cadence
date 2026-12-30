"""Canonical track signatures, artist normalisation, era parsing and the library taxonomy.

Split out of library_db.py; everything is re-exported from library_db (import library_db, not library_taxonomy, to avoid the cycle).
Helpers are called as `lb.<name>` so patches on `library_db.<name>` keep working.
"""
from config import get_active_db_path, PLEX_DB_PATH, NAVIDROME_DB_PATH
from typing import Dict, Optional, Set
import contextlib
import os
import re
import time

import library_db as lb


def canonical_track_signature(artist, title):
    """
    Produces a normalized signature (e.g. 'washedout::newtheory') to deduplicate
    remasters, deluxe editions, and case mismatches across a music library.
    """
    a = (artist or "unknown").strip().lower()
    t = (title or "").strip().lower()
    # Strip (feat. ...), [feat ...], (with ...)
    t = re.sub(r"[\(\[](?:feat|featuring|ft|with)[\.\s][^\)\]]+[\)\]]", "", t, flags=re.IGNORECASE)
    # Strip (remastered...), (deluxe...), [2011 remaster], etc.
    t = re.sub(r"[\(\[](?:remastered|remaster|deluxe|version|edit|mono|stereo|anniversary|explicit|bonus track)[^\)\]]*[\)\]]", "", t, flags=re.IGNORECASE)
    # Strip non-alphanumeric
    a_clean = re.sub(r"[^\w]", "", a)
    t_clean = re.sub(r"[^\w]", "", t)
    return f"{a_clean}::{t_clean}"


FITNESS_EXCLUSION_WORDS = {
    "post", "op", "bridge", "extremity", "week", "deload", "strength",
    "routine", "dumbbell", "gym", "machine", "core", "cable", "arms",
    "legs", "shoulders", "back", "chest", "workout", "exercise", "warmup",
    "cooldown", "peak", "hybrid", "peloton", "pin", "selected", "classics",
    "longevity", "split", "superset", "min", "minutes", "arc"
}


CURATION_TIER_WEIGHTS = {
    # (Tier 1: Favs, Tier 2: Mid, Tier 3: Gems, Tier 4: Unplayed)
    "balanced":  (0.25, 0.35, 0.20, 0.20),
    "favorites": (0.65, 0.25, 0.10, 0.00),
    "discovery": (0.10, 0.20, 0.35, 0.35),
    "deep_cuts": (0.00, 0.10, 0.45, 0.45),
    # Legacy aliases default to balanced ratios
    "hybrid":    (0.25, 0.35, 0.20, 0.20),
    "pure_ai":   (0.25, 0.35, 0.20, 0.20),
}


def normalize_artist_name(artist):
    """Normalizes artist name for cooldown and per-artist capping."""
    return re.sub(r"[^\w]", "", (artist or "unknown").strip().lower())


def extract_artist_stems(artist: str):
    """
    Extracts individual constituent artist stems from compound or collaborative artist strings.
    Handles:
      - Parentheticals: 'Ciara (Feat. Justin Timberlake)' -> ['Ciara', 'Justin Timberlake']
      - Featuring: 'Daft Punk Feat. Pharrell & Nile Rodgers' -> ['Daft Punk', 'Pharrell', 'Nile Rodgers']
      - 'Röyksopp & Robyn' -> ['Röyksopp', 'Robyn']
      - Delimiters: '&', 'and', 'with', 'vs.', '/', ';'
    """
    if not artist:
        return []
    paren_contents = re.findall(r"\((?:feat\.?|ft\.?|featuring|with)\s+([^)]+)\)", artist, flags=re.I)
    cleaned = re.sub(r"\(.*?\)", "", artist)
    tokens = re.split(r"\s+(?:feat\.?|ft\.?|featuring|with|vs\.?|&|and|\/|;)\s+", cleaned, flags=re.I)
    for p in paren_contents:
        tokens.extend(re.split(r"\s+(?:feat\.?|ft\.?|featuring|with|vs\.?|&|and|\/|;|,)\s+", p, flags=re.I))
    stems = []
    for t in tokens:
        t_clean = t.strip()
        if t_clean and len(t_clean) > 1:
            stems.append(t_clean)
    return stems


def parse_era_from_keywords(keywords):
    """
    Detects decade or era patterns from keyword tokens (e.g., '80s', '1990s', 'eighties').
    Returns (start_year, end_year) tuple if found, or None.
    """
    if not keywords:
        return None
    named = {
        "fifties": (1950, 1959),
        "sixties": (1960, 1969),
        "seventies": (1970, 1979),
        "eighties": (1980, 1989),
        "nineties": (1990, 1999),
    }
    for kw in keywords:
        w = str(kw).lower().strip()
        if w in named:
            return named[w]
        m = re.match(r"^(19[5-9]0|20[0-2]0)s?$", w)
        if m:
            start = int(m.group(1))
            return (start, start + 9)
        m2 = re.match(r"^([5-9]0)s$", w)
        if m2:
            start = 1900 + int(m2.group(1))
            return (start, start + 9)
        m3 = re.match(r"^(00|10|20)s$", w)
        if m3:
            start = 2000 + int(m3.group(1))
            return (start, start + 9)
    return None


CANONICAL_BASELINE_TAXONOMY = {
    "genres": {
        "rock", "pop", "hip hop", "rap", "electronic", "dance", "r&b", "soul", "funk",
        "jazz", "blues", "country", "folk", "metal", "punk", "reggae", "classical",
        "ambient", "indie", "latin", "world", "synthwave", "disco", "house", "techno",
        "goth", "industrial", "ska", "bluegrass", "new wave", "post-punk"
    },
    "styles": {
        "indie rock", "post-punk", "new wave", "synth pop", "synthwave", "disco", "euro-dance",
        "club/dance", "house", "techno", "trance", "downtempo", "trip-hop", "shoegaze",
        "grunge", "hard rock", "heavy metal", "thrash metal", "alternative rock",
        "alternative/indie rock", "alternative pop/rock", "alt-country", "folk rock",
        "lo-fi", "chillwave", "electropop", "dance-rock", "pop-punk", "hardcore punk",
        "emo", "britpop", "ambient pop", "dream pop", "contemporary r&b", "smooth soul"
    },
    "moods": {
        "energetic", "summery", "joyous", "sensual", "happy", "rousing", "lively", "earnest",
        "confident", "effervescent", "sentimental", "slick", "smooth", "bright", "yearning",
        "exuberant", "romantic", "aggressive", "dark", "gritty", "atmospheric", "hypnotic",
        "mellow", "relaxed", "peaceful", "calm", "melancholy", "brooding", "nocturnal",
        "fiery", "driving", "defiant", "intense", "uplifting", "intimate", "cerebral"
    }
}


_TAXONOMY_CACHE: Optional[Dict[str, Set[str]]] = None


_TAXONOMY_CACHE_TIME: float = 0.0


def get_library_taxonomy(db_path: Optional[str] = None, force_refresh: bool = False) -> Dict[str, Set[str]]:
    """
    Returns cached sets of distinct (genres, styles, moods) pooled across
    all available and configured database catalogs (Plex, Navidrome, etc.)
    with a built-in canonical dictionary fallback.
    """
    global _TAXONOMY_CACHE, _TAXONOMY_CACHE_TIME
    now = time.time()
    if not force_refresh and _TAXONOMY_CACHE is not None and (now - _TAXONOMY_CACHE_TIME) < 300.0:
        return _TAXONOMY_CACHE

    target_genres = set(CANONICAL_BASELINE_TAXONOMY["genres"])
    target_styles = set(CANONICAL_BASELINE_TAXONOMY["styles"])
    target_moods = set(CANONICAL_BASELINE_TAXONOMY["moods"])

    dbs_to_check = []
    if db_path and os.path.exists(db_path):
        dbs_to_check.append(db_path)
    else:
        act = get_active_db_path()
        if os.path.exists(act):
            dbs_to_check.append(act)
        for cand_db in (PLEX_DB_PATH, NAVIDROME_DB_PATH):
            if cand_db not in dbs_to_check and os.path.exists(cand_db):
                dbs_to_check.append(cand_db)

    for p in dbs_to_check:
        try:
            with contextlib.closing(lb.get_connection(p)) as conn:
                rows = conn.execute("SELECT DISTINCT genres, styles, moods FROM tracks").fetchall()
            for r in rows:
                for g in lb.parse_tag_list(r["genres"]):
                    if len(g) > 2 and not g.isdigit():
                        target_genres.add(g.lower())
                for s in lb.parse_tag_list(r["styles"]):
                    if len(s) > 2 and not s.isdigit():
                        target_styles.add(s.lower())
                for m in lb.parse_tag_list(r["moods"]):
                    if len(m) > 2:
                        target_moods.add(m.lower())
        except Exception:
            pass

    _TAXONOMY_CACHE = {
        "genres": target_genres,
        "styles": target_styles,
        "moods": target_moods,
    }
    _TAXONOMY_CACHE_TIME = now
    return _TAXONOMY_CACHE
