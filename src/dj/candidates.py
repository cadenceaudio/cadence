"""
src/dj/candidates.py
Catalog candidate pool querying, formatting, LLM response parsing, hydration, and backfill safeguards.
"""
from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List, Optional, Set, Tuple

import library_db
from dj import flow_order
from dj.prompt_artists import extract_prompt_artists as _extract_prompt_artists

CONVERSATIONAL_STOP_WORDS = {
    # Pronouns & determiners
    "a", "an", "the", "and", "or", "in", "for", "with", "to", "at", "by", "from",
    "of", "on", "into", "onto", "about", "above", "across", "after", "before",
    "i", "me", "my", "you", "your", "we", "our", "us", "he", "she", "it", "they", "them",
    "this", "that", "these", "those", "which", "what", "where", "when", "why", "how",
    # Conversational verbs / modal verbs
    "can", "could", "would", "should", "will", "shall", "may", "might", "must",
    "create", "make", "build", "generate", "put", "give", "curate", "craft", "design",
    "want", "need", "like", "love", "prefer", "please", "help",
    "relate", "relates", "relating", "connected", "connecting", "connect", "links",
    "preceding", "previous", "next", "following", "between", "both", "either",
    # Music entity generic meta-words
    "mix", "playlist", "songs", "song", "tracks", "track", "music", "audio", "sound",
    "sounds", "tunes", "tune", "cut", "cuts", "album", "albums", "artist", "artists",
    "title", "titles", "name", "names", "via", "using", "featuring",
    # Prompt directive keywords
    "limit", "limited", "limiting", "only", "strictly", "just", "clever", "creative",
    "perfect", "good", "great", "best", "nice", "journey", "trip", "ride",
}

SYNONYM_GENRE_MAP: Dict[str, List[str]] = {
    # 1. Goth, Post-Punk, Darkwave, Alternative
    "goth": ["goth rock", "gothic rock", "gothic", "dark wave", "post-punk"],
    "gothic": ["goth rock", "gothic rock", "gothic", "dark wave", "post-punk"],
    "darkwave": ["dark wave", "coldwave", "synthwave", "post-punk", "goth rock"],
    "dark wave": ["dark wave", "coldwave", "synthwave", "post-punk", "goth rock"],
    "coldwave": ["dark wave", "coldwave", "minimal wave", "post-punk", "synth pop"],
    "cold wave": ["dark wave", "coldwave", "minimal wave", "post-punk", "synth pop"],
    "new wave": ["new wave", "synth pop", "punk/new wave", "new wave/post-punk revival"],
    "new-wave": ["new wave", "synth pop", "punk/new wave", "new wave/post-punk revival"],
    "post punk": ["post-punk", "punk/new wave", "new wave/post-punk revival", "goth rock"],
    "post-punk": ["post-punk", "punk/new wave", "new wave/post-punk revival", "goth rock"],
    "shoegaze": ["shoegaze", "dream pop", "space rock", "noise pop"],
    "dream pop": ["dream pop", "shoegaze", "indie pop"],
    "industrial": ["industrial", "industrial metal", "industrial dance", "electro-industrial"],
    "deathrock": ["deathrock", "goth rock", "post-punk", "punk/new wave"],
    "alt rock": ["alternative/indie rock", "alternative rock", "alternative pop/rock"],
    "alternative rock": ["alternative/indie rock", "alternative rock", "alternative pop/rock"],
    "alternative": ["alternative/indie rock", "alternative rock", "alternative pop/rock"],
    "indie rock": ["indie rock", "alternative/indie rock", "indie pop", "alternative pop/rock"],
    "indie": ["alternative/indie rock", "indie rock", "indie pop"],

    # 2. Punk & Hardcore
    "punk": ["punk", "american punk", "british punk", "hardcore punk", "punk/new wave"],
    "hardcore punk": ["hardcore punk", "punk", "american punk"],
    "pop punk": ["pop punk", "pop-punk", "punk revival"],
    "pop-punk": ["pop-punk", "pop punk", "punk revival"],
    "proto punk": ["proto-punk", "garage rock", "punk"],
    "proto-punk": ["proto-punk", "garage rock", "punk"],

    # 3. Electronic, Synth, Dance
    "synthpop": ["synth pop", "synthwave", "electropop"],
    "synth pop": ["synth pop", "synthwave", "electropop"],
    "synthwave": ["synthwave", "synth pop", "electronic"],
    "retrowave": ["synthwave", "synth pop", "electronic"],
    "edm": ["club/dance", "dance-rock", "house", "techno", "electronic"],
    "house": ["house", "deep house", "tech house", "club/dance"],
    "techno": ["techno", "minimal techno", "acid techno"],
    "dnb": ["drum and bass", "drum 'n' bass", "jungle/drum'n'bass", "drum'n'bass", "jungle"],
    "drum and bass": ["drum and bass", "drum 'n' bass", "jungle/drum'n'bass", "drum'n'bass", "jungle"],
    "drum & bass": ["drum and bass", "drum 'n' bass", "jungle/drum'n'bass", "drum'n'bass", "jungle"],
    "trip hop": ["trip-hop", "trip hop", "downtempo", "acid jazz"],
    "trip-hop": ["trip-hop", "trip hop", "downtempo", "acid jazz"],
    "lofi": ["downtempo", "lo-fi", "ambient pop"],
    "lo-fi": ["downtempo", "lo-fi", "ambient pop"],
    "idm": ["idm", "ambient techno", "downtempo"],
    "ambient": ["ambient", "dark ambient", "drone", "space rock", "experimental ambient"],

    # 4. Hip-Hop, R&B, Soul, Funk
    "hip hop": ["hip-hop", "rap", "hip hop"],
    "hip-hop": ["hip-hop", "rap", "hip hop"],
    "rap": ["hip-hop", "rap", "hip hop"],
    "trap": ["trap", "southern rap", "hip-hop"],
    "rnb": ["r&b", "contemporary r&b", "smooth soul", "alternative r&b"],
    "r&b": ["r&b", "contemporary r&b", "smooth soul", "alternative r&b"],
    "r and b": ["r&b", "contemporary r&b", "smooth soul"],
    "neo soul": ["neo-soul", "contemporary r&b", "smooth soul"],
    "neo-soul": ["neo-soul", "contemporary r&b", "smooth soul"],
    "soul": ["soul", "southern soul", "deep soul", "motown", "smooth soul"],
    "funk": ["funk", "funk rock", "soul", "disco"],
    "disco": ["disco", "club/dance", "dance-rock", "funk"],

    # 5. Metal & Heavy Rock
    "metal": ["heavy metal", "thrash metal", "metal", "hard rock"],
    "heavy metal": ["heavy metal", "thrash metal", "metal", "hard rock"],
    "doom metal": ["doom metal", "sludge metal", "stoner rock"],
    "sludge": ["sludge metal", "doom metal", "heavy metal"],
    "grunge": ["grunge", "alternative metal", "alternative/indie rock"],
    "classic rock": ["album rock", "hard rock", "arena rock", "classic rock"],
    "psychedelic rock": ["psychedelic rock", "psychedelic", "acid rock", "neo-psychedelia"],
    "psychedelic": ["psychedelic", "psychedelic rock", "acid rock", "neo-psychedelia"],

    # 6. Jazz, Blues, Roots, World
    "jazz": ["jazz", "cool jazz", "hard bop", "modal jazz", "post-bop", "fusion"],
    "cool jazz": ["cool jazz", "bossa nova", "post-bop"],
    "blues": ["blues", "electric blues", "chicago blues", "texas blues"],
    "reggae": ["reggae", "roots reggae", "dub", "dancehall", "ska"],
    "dub": ["dub", "reggae", "ambient dub"],
    "bossa nova": ["bossa nova", "latin jazz"],
    "afrobeat": ["afrobeat", "afro-pop", "african traditions", "funk"],
    "folk": ["contemporary folk", "traditional folk", "indie folk", "folk-rock"],
    "americana": ["americana", "alt-country", "roots rock", "traditional country"],
    "bluegrass": ["bluegrass", "americana", "traditional country"],
    "celtic": ["celtic", "irish folk", "folk rock"],
    "irish": ["celtic", "irish folk", "folk rock"],
}

SYNONYM_MOOD_MAP: Dict[str, List[str]] = {
    # Atmospheric / Nocturnal / Gothic / Halloween
    "dark": ["dark", "brooding", "nocturnal", "bleak", "gritty"],
    "eerie": ["eerie", "spooky", "macabre", "haunting", "mysterious", "dark"],
    "spooky": ["spooky", "eerie", "macabre", "ominous", "dark", "nocturnal"],
    "halloween": ["dark", "eerie", "brooding", "spooky", "macabre", "ominous", "gloomy", "nocturnal", "bleak"],
    "macabre": ["macabre", "eerie", "spooky", "dark", "bleak"],
    "gloomy": ["gloomy", "bleak", "somber", "melancholy", "dark"],
    "brooding": ["brooding", "dark", "angst-ridden", "intense", "nocturnal"],
    "haunting": ["haunting", "eerie", "mysterious", "dreamy"],
    "nocturnal": ["nocturnal", "dark", "intimate", "spacey", "hypnotic"],
    "mysterious": ["mysterious", "eerie", "haunting", "atmospheric"],

    # Energy / Training / High Drive
    "high energy": ["energetic", "driving", "rousing", "aggressive", "fiery"],
    "high-energy": ["energetic", "driving", "rousing", "aggressive", "fiery"],
    "upbeat": ["energetic", "upbeat", "driving", "lively", "exuberant", "rousing"],
    "aggressive": ["aggressive", "intense", "fierce", "confrontational", "belligerent"],
    "gritty": ["gritty", "raw", "aggressive", "acerbic", "confrontational"],
    "fast": ["energetic", "driving", "athletic", "fiery", "boisterous"],
    "hyped": ["energetic", "rousing", "anthemic", "boisterous", "exuberant"],
    "party": ["energetic", "exuberant", "boisterous", "rousing", "effervescent"],

    # Chill / Relax / Recovery
    "chill": ["relaxed", "mellow", "soothing", "laid-back", "calm/peaceful"],
    "chilled": ["relaxed", "mellow", "soothing", "laid-back", "calm/peaceful"],
    "calm": ["calm/peaceful", "relaxed", "mellow", "serene", "peaceful"],
    "mellow": ["mellow", "relaxed", "soothing", "gentle", "restrained"],
    "peaceful": ["calm/peaceful", "serene", "soothing"],
    "sleep": ["soothing", "calm/peaceful", "gentle", "restrained"],
    "unwind": ["relaxed", "mellow", "calm/peaceful", "soothing"],

    # Uplifting / Joy / Optimism
    "happy": ["happy", "joyous", "cheerful", "gleeful", "bright"],
    "joyous": ["joyous", "cheerful", "exuberant", "effervescent", "bright"],
    "summery": ["summery", "sunny", "bright", "joyous", "effervescent"],
    "sunny": ["sunny", "bright", "cheerful", "joyous", "effervescent", "optimistic"],
    "bright": ["bright", "cheerful", "optimistic", "sunny", "effervescent"],

    # Melancholy / Heartbreak / Introspection
    "melancholy": ["melancholy", "bittersweet", "sad", "poignant", "somber"],
    "sad": ["sad", "melancholy", "bleak", "somber"],
    "bittersweet": ["bittersweet", "melancholy", "poignant", "nostalgic", "yearning"],
    "nostalgic": ["nostalgic", "sentimental", "wistful", "bittersweet", "yearning"],
    "yearning": ["yearning", "poignant", "bittersweet", "romantic", "intense"],

    # Focus / Flow State / Trance
    "hypnotic": ["hypnotic", "spacey", "dreamy", "atmospheric"],
    "dreamy": ["dreamy", "spacey", "atmospheric", "airy"],
    "focus": ["hypnotic", "atmospheric", "calm/peaceful", "austere"],

    # Sensual / Romance / Intimacy
    "sensual": ["sensual", "slick", "smooth", "intimate", "romantic"],
    "romantic": ["romantic", "sensual", "sweet", "intimate", "sentimental"],
    "smooth": ["smooth", "slick", "sensual", "warm", "mellow"],
    "intimate": ["intimate", "warm", "sensual", "tender"],
}

SEASONAL_TAXONOMY_MAP: Dict[str, Dict[str, Any]] = {
    "autumn": {
        "moods": ["autumnal", "melancholy", "nostalgic", "bittersweet", "brooding", "warm", "reflective"],
        "styles": ["indie folk", "contemporary folk", "acoustic rock", "post-rock", "chamber pop"],
        "energy_min": 0.30,
        "energy_max": 0.65,
    },
    "fall": {
        "moods": ["autumnal", "melancholy", "nostalgic", "bittersweet", "brooding", "warm", "reflective"],
        "styles": ["indie folk", "contemporary folk", "acoustic rock", "post-rock", "chamber pop"],
        "energy_min": 0.30,
        "energy_max": 0.65,
    },
    "october": {
        "moods": ["autumnal", "melancholy", "nostalgic", "brooding", "eerie", "dark"],
        "styles": ["indie folk", "goth rock", "post-punk", "dark wave"],
        "energy_min": 0.30,
        "energy_max": 0.70,
    },
    "summer": {
        "moods": ["summery", "sunny", "bright", "joyous", "effervescent", "lively", "carefree"],
        "styles": ["indie pop", "surf rock", "reggae", "afro-pop", "disco", "synthpop"],
        "energy_min": 0.60,
        "energy_max": 0.95,
    },
    "spring": {
        "moods": ["springlike", "airy", "bright", "cheerful", "optimistic", "lively"],
        "styles": ["indie pop", "folk-rock", "bossa nova", "jangle pop", "chamber pop"],
        "energy_min": 0.45,
        "energy_max": 0.75,
    },
    "winter": {
        "moods": ["cold", "bleak", "austere", "intimate", "calm/peaceful", "nocturnal", "somber"],
        "styles": ["ambient", "post-rock", "dark ambient", "modern classical", "slowcore"],
        "energy_min": 0.10,
        "energy_max": 0.50,
    },
}

HOLIDAY_TAXONOMY_MAP: Dict[str, Dict[str, Any]] = {
    "halloween": {
        "moods": ["spooky", "eerie", "macabre", "dark", "ominous", "brooding", "gloomy", "nocturnal", "bleak", "mysterious"],
        "styles": ["goth rock", "gothic rock", "gothic", "dark wave", "post-punk", "industrial", "deathrock"],
        "exclude_holiday": False,
    },
    "spooky": {
        "moods": ["spooky", "eerie", "macabre", "dark", "ominous", "brooding", "nocturnal"],
        "styles": ["goth rock", "dark wave", "post-punk"],
        "exclude_holiday": False,
    },
    "christmas": {
        "moods": ["festive", "cheerful", "joyous", "warm", "sentimental", "nostalgic"],
        "genres": ["christmas", "holidays", "holiday"],
        "styles": ["christmas", "holidays"],
        "exclude_holiday": False,
    },
    "xmas": {
        "moods": ["festive", "cheerful", "joyous", "warm", "sentimental", "nostalgic"],
        "genres": ["christmas", "holidays", "holiday"],
        "styles": ["christmas", "holidays"],
        "exclude_holiday": False,
    },
    "holiday": {
        "moods": ["festive", "cheerful", "joyous", "warm", "sentimental"],
        "genres": ["holidays", "holiday", "christmas"],
        "styles": ["holidays", "christmas"],
        "exclude_holiday": False,
    },
    "nye": {
        "moods": ["energetic", "party", "exuberant", "anthemic", "rousing", "boisterous"],
        "styles": ["club/dance", "dance-rock", "disco", "synthpop", "electropop", "house"],
        "energy_min": 0.70,
    },
    "new year": {
        "moods": ["energetic", "party", "exuberant", "anthemic", "rousing", "boisterous"],
        "styles": ["club/dance", "dance-rock", "disco", "synthpop", "electropop", "house"],
        "energy_min": 0.70,
    },
    "valentine": {
        "moods": ["romantic", "sensual", "intimate", "sweet", "sentimental", "tender", "warm"],
        "styles": ["contemporary r&b", "smooth soul", "soul", "quiet storm", "indie pop"],
        "energy_max": 0.60,
    },
    "bbq": {
        "moods": ["summery", "joyous", "boisterous", "anthemic", "upbeat", "carefree"],
        "styles": ["classic rock", "americana", "indie rock", "funk", "southern rock", "roots rock"],
        "energy_min": 0.55,
        "energy_max": 0.85,
    },
    "st patrick": {
        "moods": ["boisterous", "rousing", "lively", "spirited", "fiery"],
        "genres": ["celtic", "irish folk", "folk rock", "celtic rock", "punk rock"],
        "styles": ["celtic", "irish folk", "folk rock"],
        "energy_min": 0.60,
    },
}

WEATHER_TAXONOMY_MAP: Dict[str, Dict[str, Any]] = {
    "rain": {
        "moods": ["gloomy", "reflective", "melancholy", "nocturnal", "calm/peaceful", "soothing", "brooding"],
        "styles": ["lo-fi", "downtempo", "trip hop", "ambient", "post-rock", "cool jazz"],
        "energy_min": 0.15,
        "energy_max": 0.50,
    },
    "rainy": {
        "moods": ["gloomy", "reflective", "melancholy", "nocturnal", "calm/peaceful", "soothing", "brooding"],
        "styles": ["lo-fi", "downtempo", "trip hop", "ambient", "post-rock", "cool jazz"],
        "energy_min": 0.15,
        "energy_max": 0.50,
    },
    "storm": {
        "moods": ["brooding", "intense", "dramatic", "ominous"],
        "styles": ["post-rock", "industrial", "dark wave", "ambient"],
        "energy_min": 0.40,
        "energy_max": 0.80,
    },
    "sunny": {
        "moods": ["sunny", "bright", "cheerful", "joyous", "effervescent", "optimistic"],
        "styles": ["indie pop", "synthpop", "funk", "power pop", "dance-rock"],
        "energy_min": 0.55,
        "energy_max": 0.85,
    },
    "snow": {
        "moods": ["cold", "bleak", "austere", "calm/peaceful", "nocturnal", "somber"],
        "styles": ["ambient", "dark ambient", "modern classical", "drone", "slowcore"],
        "energy_min": 0.10,
        "energy_max": 0.40,
    },
    "fog": {
        "moods": ["atmospheric", "dreamy", "brooding", "mysterious", "nocturnal", "spacey"],
        "styles": ["shoegaze", "dream pop", "post-rock", "ambient", "dark wave"],
        "energy_min": 0.30,
        "energy_max": 0.60,
    },
    "foggy": {
        "moods": ["atmospheric", "dreamy", "brooding", "mysterious", "nocturnal", "spacey"],
        "styles": ["shoegaze", "dream pop", "post-rock", "ambient", "dark wave"],
        "energy_min": 0.30,
        "energy_max": 0.60,
    },
    "heatwave": {
        "moods": ["summery", "hypnotic", "sweaty", "intense", "sensual"],
        "styles": ["afrobeat", "latin jazz", "dub", "reggae", "psychedelic rock"],
        "energy_min": 0.50,
        "energy_max": 0.85,
    },
}

TEMPO_FAST_PATTERNS = [
    r"\bfast\b", r"\buptempo\b", r"\bup-tempo\b", r"\bhigh tempo\b", r"\bhigh-tempo\b",
    r"\bhigh energy\b", r"\bhigh-energy\b", r"\bpumping\b", r"\bcardio\b", r"\bsprint\b",
    r"\bblistering\b", r"\bheavy lift\b", r"\bexplosive\b", r"\bhard-hitting\b"
]
TEMPO_SLOW_PATTERNS = [
    r"\bslow\b", r"\bdowntempo\b", r"\bdown-tempo\b", r"\blow tempo\b", r"\blow-tempo\b",
    r"\blow energy\b", r"\blow-energy\b", r"\bchill\b", r"\bcalm\b", r"\bmellow\b",
    r"\blaid-back\b", r"\blaid back\b", r"\bsleep\b", r"\bunwind\b", r"\bquiet\b"
]
TEMPO_MID_PATTERNS = [
    r"\bmid-tempo\b", r"\bmidtempo\b", r"\bmoderate tempo\b", r"\bsteady groove\b", r"\bmedium tempo\b"
]

DEEPCUT_PATTERNS = [
    r"\bdeepcuts?\b", r"\bdeep cuts?\b", r"\bb-sides?\b", r"\bobscure\b",
    r"\brare\b", r"\bunplayed\b", r"\blesser known\b", r"\bhypothetical gems\b"
]

def extract_era_range(prompt: str) -> Optional[Tuple[int, int]]:
    """
    Extracts release decade or era range directly from prompt text:
    - 80's, 80s, '80s, 1980s, eighties -> (1980, 1989)
    - 90's, 90s, 1990s, nineties -> (1990, 1999)
    - 2000s, 00s, aughts -> (2000, 2009)
    - 2010s, 10s -> (2010, 2019)
    - 2020s, 20s -> (2020, 2029)
    - 70's, 70s, seventies -> (1970, 1979)
    - 60's, 60s, sixties -> (1960, 1969)
    - 50's, 50s, fifties -> (1950, 1959)
    """
    p = (prompt or "").lower()

    # 1. 4-digit decades (e.g. 1980s, 1980's, 2000s)
    m4 = re.search(r"\b(19[5-9]0|20[0-2]0)(?:'?s)?\b", p)
    if m4:
        start = int(m4.group(1))
        return (start, start + 9)

    # 2. 2-digit 1900s decades (e.g. 80's, 80s, '80s, 90's, 90s, '90s)
    m2 = re.search(r"(?:'|\b)([5-9]0)(?:'s|s)\b", p)
    if m2:
        start = 1900 + int(m2.group(1))
        return (start, start + 9)

    # 3. 2-digit 2000s decades (e.g. 00's, 00s, 10's, 10s, 20's, 20s)
    m_recent = re.search(r"(?:'|\b)(00|10|20)(?:'s|s)\b", p)
    if m_recent:
        start = 2000 + int(m_recent.group(1))
        return (start, start + 9)

    # 4. Spelled-out decade names
    named = {
        r"\bfifties\b": (1950, 1959),
        r"\bsixties\b": (1960, 1969),
        r"\bseventies\b": (1970, 1979),
        r"\beighties\b": (1980, 1989),
        r"\bnineties\b": (1990, 1999),
        r"\baughts\b": (2000, 2009),
    }
    for pat, rng in named.items():
        if re.search(pat, p):
            return rng

    return None

def extract_prompt_keywords(clean_prompt: str) -> List[str]:
    """Extracts search keywords from prompt, stripping conversational stop words and metadata fluff."""
    raw_words = re.findall(r"[A-Za-z0-9]+", (clean_prompt or "").lower())
    return [w for w in raw_words if w not in CONVERSATIONAL_STOP_WORDS and len(w) > 2]

def extract_musical_taxonomy_from_prompt(clean_prompt: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Extracts multi-dimensional musical entities (genres, styles, moods, tempo/energy, eras, deepcut intent)
    from a natural language prompt against the shared library taxonomy across Plex, Navidrome,
    AudioMuse, and canonical music dictionaries.
    """
    p_raw = (clean_prompt or "").strip()
    p_low = p_raw.lower()
    p_norm = re.sub(r"[-/]", " ", p_low)

    taxonomy = library_db.get_library_taxonomy(db_path=db_path)
    lib_genres = taxonomy.get("genres", set())
    lib_styles = taxonomy.get("styles", set())
    lib_moods = taxonomy.get("moods", set())

    matched_genres: List[str] = []
    matched_styles: List[str] = []
    matched_moods: List[str] = []
    exclude_holiday: Optional[bool] = None

    # 1. Holiday & Cultural Thematic Map
    for h_key, h_data in sorted(HOLIDAY_TAXONOMY_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        pat = r"\b" + re.escape(h_key) + r"\b"
        if re.search(pat, p_low) or re.search(pat, p_norm):
            for m in h_data.get("moods", []):
                if m not in matched_moods:
                    matched_moods.append(m)
            for g in h_data.get("genres", []):
                if g not in matched_genres:
                    matched_genres.append(g)
            for s in h_data.get("styles", []):
                if s not in matched_styles:
                    matched_styles.append(s)
            if "exclude_holiday" in h_data:
                exclude_holiday = h_data["exclude_holiday"]

    # 2. Seasonal Map
    for s_key, s_data in sorted(SEASONAL_TAXONOMY_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        pat = r"\b" + re.escape(s_key) + r"\b"
        if re.search(pat, p_low) or re.search(pat, p_norm):
            for m in s_data.get("moods", []):
                if m not in matched_moods:
                    matched_moods.append(m)
            for s in s_data.get("styles", []):
                if s not in matched_styles:
                    matched_styles.append(s)

    # 3. Weather Map
    for w_key, w_data in sorted(WEATHER_TAXONOMY_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        pat = r"\b" + re.escape(w_key) + r"\b"
        if re.search(pat, p_low) or re.search(pat, p_norm):
            for m in w_data.get("moods", []):
                if m not in matched_moods:
                    matched_moods.append(m)
            for s in w_data.get("styles", []):
                if s not in matched_styles:
                    matched_styles.append(s)

    # 4. Direct Library Genre Matching (longest phrases first with greedy masking)
    p_genre_work = p_norm
    for g in sorted(lib_genres, key=len, reverse=True):
        if len(g) < 3 or g in matched_genres:
            continue
        g_norm = re.sub(r"[-/]", " ", g)
        pat = r"\b" + re.escape(g_norm) + r"\b"
        if re.search(pat, p_genre_work):
            matched_genres.append(g)
            p_genre_work = re.sub(pat, " ", p_genre_work)

    # 5. Check Synonym Genre Mappings on remaining prompt text
    for syn_key, target_genres in sorted(SYNONYM_GENRE_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        pat = r"\b" + re.escape(re.sub(r"[-/]", " ", syn_key)) + r"\b"
        if re.search(pat, p_genre_work):
            for tg in target_genres:
                if tg not in matched_genres:
                    matched_genres.append(tg)
            p_genre_work = re.sub(pat, " ", p_genre_work)

    # 6. Direct Library Style Matching (longest phrases first with greedy masking)
    p_style_work = p_norm
    for s in sorted(lib_styles, key=len, reverse=True):
        if len(s) < 3 or s in matched_styles:
            continue
        s_norm = re.sub(r"[-/]", " ", s)
        pat = r"\b" + re.escape(s_norm) + r"\b"
        if re.search(pat, p_style_work):
            matched_styles.append(s)
            p_style_work = re.sub(pat, " ", p_style_work)

    # 7. Direct Library Mood Matching (longest phrases first with greedy masking)
    p_mood_work = p_norm
    for m in sorted(lib_moods, key=len, reverse=True):
        if len(m) < 3 or m in matched_moods:
            continue
        m_norm = re.sub(r"[-/]", " ", m)
        pat = r"\b" + re.escape(m_norm) + r"\b"
        if re.search(pat, p_mood_work):
            matched_moods.append(m)
            p_mood_work = re.sub(pat, " ", p_mood_work)

    # 8. Check Synonym Mood Mappings on remaining prompt text
    for syn_key, target_moods in sorted(SYNONYM_MOOD_MAP.items(), key=lambda x: len(x[0]), reverse=True):
        pat = r"\b" + re.escape(re.sub(r"[-/]", " ", syn_key)) + r"\b"
        if re.search(pat, p_mood_work):
            for tm in target_moods:
                if tm not in matched_moods:
                    matched_moods.append(tm)
            p_mood_work = re.sub(pat, " ", p_mood_work)

    # 9. Tempo & Acoustic Energy Bracket Resolution
    energy_min: Optional[float] = None
    energy_max: Optional[float] = None
    if any(re.search(pat, p_low) for pat in TEMPO_FAST_PATTERNS):
        energy_min = 0.68
    elif any(re.search(pat, p_low) for pat in TEMPO_SLOW_PATTERNS):
        energy_max = 0.48
    elif any(re.search(pat, p_low) for pat in TEMPO_MID_PATTERNS):
        energy_min = 0.40
        energy_max = 0.75

    # Check energy hints from weather / seasons / holidays if not explicitly overridden by tempo words
    if energy_min is None and energy_max is None:
        for s_key, s_data in SEASONAL_TAXONOMY_MAP.items():
            if re.search(r"\b" + re.escape(s_key) + r"\b", p_low):
                if "energy_min" in s_data: energy_min = s_data["energy_min"]
                if "energy_max" in s_data: energy_max = s_data["energy_max"]
                break
        for w_key, w_data in WEATHER_TAXONOMY_MAP.items():
            if re.search(r"\b" + re.escape(w_key) + r"\b", p_low):
                if "energy_min" in w_data: energy_min = w_data["energy_min"]
                if "energy_max" in w_data: energy_max = w_data["energy_max"]
                break
        for h_key, h_data in HOLIDAY_TAXONOMY_MAP.items():
            if re.search(r"\b" + re.escape(h_key) + r"\b", p_low):
                if "energy_min" in h_data: energy_min = h_data["energy_min"]
                if "energy_max" in h_data: energy_max = h_data["energy_max"]
                break

    # 10. Release Era / Decade (Direct Regex on Full Clean Prompt)
    era_range = extract_era_range(clean_prompt)
    raw_kw = extract_prompt_keywords(clean_prompt)
    if era_range is None:
        era_range = library_db.parse_era_from_keywords(raw_kw)

    # 11. Deep Cut Intent Detection
    deep_cuts_requested = any(re.search(pat, p_low) for pat in DEEPCUT_PATTERNS)

    # 12. Boundary Detection
    is_explicit_genre_bounded = bool(
        re.search(r"\b(limit to|only|strictly|must be|confined to|exclusive to)\b", p_low)
        or (matched_genres and len(matched_genres) > 0)
    )

    return {
        "genres": matched_genres,
        "styles": matched_styles,
        "moods": matched_moods,
        "energy_min": energy_min,
        "energy_max": energy_max,
        "era_range": era_range,
        "deep_cuts_requested": deep_cuts_requested,
        "exclude_holiday": exclude_holiday,
        "clean_keywords": raw_kw,
        "seed_artists": _extract_prompt_artists(clean_prompt, db_path=db_path, lib_taxonomy=taxonomy, stop_words=CONVERSATIONAL_STOP_WORDS),
        "is_explicit_genre_bounded": is_explicit_genre_bounded,
    }

def format_candidate_catalog(
    candidates: List[Dict[str, Any]],
    shuffle: bool = True,
) -> Tuple[str, Dict[int, Dict[str, Any]]]:
    """
    Formats candidate pool into a compact catalog table for LLM context:
    ratingKey | Artist - Title (Year) | Genres | Moods | DurationSec
    Returns (catalog_text, lookup_map).
    """
    candidate_lines = []
    lookup = {}
    for c in candidates:
        r = float(c.get("user_rating") or 0.0)
        if 0 < r < 6.0:
            continue
        rk = c["rating_key"]
        lookup[rk] = c
        g_list = library_db.parse_tag_list(c.get("genres"))[:5]
        m_list = library_db.parse_tag_list(c.get("moods"))[:5]
        g = ", ".join(g_list)
        m = ", ".join(m_list)
        dur_s = (c.get("duration_ms") or 0) // 1000
        year_val = c.get("original_year") or c.get("year")
        year_str = f" ({year_val})" if year_val else ""
        extra = ""
        lufs = c.get("loudness_lufs")
        e_score = c.get("acoustic_energy_score")
        if lufs is not None and e_score is not None:
            extra = f"|E:{e_score:.2f},LUFS:{lufs:.1f}"
        clap_sim = c.get("clap_similarity")
        if clap_sim is not None:
            extra += f"|CLAP:{float(clap_sim):.2f}"
        if c.get("bpm"):
            extra += f"|BPM:{round(float(c['bpm']))}" + (f",K:{c['camelot_key']}" if c.get("camelot_key") else "")
        candidate_lines.append(f"{rk}|{c['artist']} - {c['title']}{year_str}|{g}|{m}{extra}|{dur_s}s")

    if shuffle:
        random.shuffle(candidate_lines)
    return "\n".join(candidate_lines), lookup

def parse_raw_into_staged_tracks(
    raw_dict: Optional[Dict[str, Any]],
    lookup: Dict[int, Dict[str, Any]],
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    duration_minutes: int,
    is_workout: bool = False,
    curation_mode: str = "balanced",
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Validates and hydrates tracks from raw LLM JSON phases against local catalog lookup.
    Enforces artist caps and exclusion sets based on unified guardrails.
    """
    if not raw_dict:
        return [], 0
    target_ms = duration_minutes * 60 * 1000
    phases = raw_dict.get("target_phases", [])
    staged = []
    dur_ms = 0
    s_keys = set()
    for k in hard_exclude_keys:
        try:
            s_keys.add(int(k))
        except (TypeError, ValueError):
            pass
    s_sigs = set(hard_exclude_sigs)
    a_counts: Dict[str, int] = {}
    recent_artists: List[str] = []

    try:
        from dj.guardrails import resolve_artist_guardrails
        gr = resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)
        max_artist = gr["max_per_artist"]
        min_spacing = gr["min_artist_spacing"]
    except Exception:
        max_artist = 1 if duration_minutes <= 60 else (2 if duration_minutes <= 180 else 3)
        min_spacing = 4

    for item in phases:
        try:
            rk = int(item.get("rating_key"))
        except (TypeError, ValueError):
            continue
        if rk <= 0 or rk not in lookup or rk in s_keys:
            continue
        t_info = lookup[rk]
        # Strictly disallow songs rated under 3 stars
        r = float(t_info.get("user_rating") or 0.0)
        if 0 < r < 6.0:
            continue
        sig = library_db.canonical_track_signature(t_info["artist"], t_info["title"])
        if sig in s_sigs:
            continue
        art_norm = library_db.normalize_artist_name(t_info["artist"])
        if a_counts.get(art_norm, 0) >= max_artist:
            continue
        if min_spacing > 0 and art_norm in recent_artists[-min_spacing:]:
            continue

        s_keys.add(rk)
        s_sigs.add(sig)
        a_counts[art_norm] = a_counts.get(art_norm, 0) + 1
        recent_artists.append(art_norm)

        phase_val = item.get("phase_name") or item.get("phase")
        if not phase_val:
            phase_val = "peak" if is_workout else "flow"

        genres_raw = t_info.get("genres") or ""
        g_list = library_db.parse_tag_list(genres_raw)[:3]
        primary_genre = ", ".join(g_list) if g_list else ""

        staged.append({
            "rating_key": rk,
            "title": t_info["title"],
            "artist": t_info["artist"],
            "album": t_info.get("album", ""),
            "duration_ms": t_info["duration_ms"],
            "phase": phase_val,
            "reason": item.get("reason", ""),
            "genre": primary_genre,
            "genres": genres_raw,
            "moods": t_info.get("moods") or "",
            "is_sonic_bridge": False,
            "user_rating": float(t_info.get("user_rating") or 0.0),
            "loudness_lufs": t_info.get("loudness_lufs"),
            "bpm": t_info.get("bpm"),
            "camelot_key": t_info.get("camelot_key"),
        })
        dur_ms += t_info["duration_ms"]
        max_allowed = (target_ms + 180000) if duration_minutes <= 20 else int(target_ms * 1.18)
        if dur_ms >= target_ms and dur_ms >= max_allowed and len(staged) >= 3:
            break

    return staged, dur_ms

from dj.backfill import backfill_duration_gap  # noqa: F401 - re-exported for callers & tests
