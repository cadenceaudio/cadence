# Continuum Musical Taxonomy & Prompt Guide

This document is the engineering reference and runbook for Continuum's prompt parsing and musical taxonomy pipeline. Use this guide whenever you need to add new musical genres, moods, weather triggers, seasonal concepts, holidays, or troubleshoot natural language playlist generation.

---

## 1. Pipeline Architecture

Continuum utilizes a **Dual-Path Natural Language Architecture**:
1. **Raw Natural Language Prompt Path**: The complete, conversational user prompt (e.g. *"Halloween dark themed playlist. lean into 80's new-wave, goth etc. Include some deepcuts"*) is preserved and delivered directly to the LLM (Gemini / ChatGPT) for creative sequencing, thematic narrative, and energy flow.
2. **Deterministic SQL Candidate Grounding Path**: The prompt is processed through `src/dj/candidates.py` to extract multi-dimensional musical entities (genres, styles, moods, tempo/energy, eras, holiday rules, and deepcut preferences) against the shared library taxonomy across Plex, Navidrome, and AudioMuse.

```
+------------------------------------------------------------------------------------+
|                               User Natural Language Prompt                         |
+------------------------------------------------------------------------------------+
                                 |                                 |
                                 v                                 v
                 [Deterministic Extraction]                 [Raw LLM Prompt]
               src/dj/candidates.py:                         - Gemini 3.5 Flash
               - extract_musical_taxonomy_from_prompt()      - ChatGPT (o3-mini / 4o)
                                 |                           - Preserves conversational
                                 v                             instructions intact
                 [Multi-Source SQLite Query]
               src/library_db.py:
               - query_candidate_pool()
               - Strict Genre Boundary Fence
               - Mood Atmospheric Intersection
               - Era & Deepcut Stratification
                                 |
                                 v
                     [Pure Candidate Catalog]
                     ratingKey | Artist - Title (Year) | Genres | Moods
                                 |
                                 +-----------------> LLM Context Window
                                                     (Zero Off-Genre Leakage)
```

---

## 2. Multi-Source Taxonomy Discovery

The library taxonomy is cached dynamically by `get_library_taxonomy()` in `src/library_db.py`:
- **Plex**: Supplies Genres, Styles, 300 AllMusic Moods, and release years.
- **Navidrome**: Supplies Genres, tags, and playback telemetry.
- **AudioMuse**: Supplies continuous Acoustic Energy Scores (0.0 to 1.0) and Sonic Similarity embeddings.
- **Canonical Baseline**: A fallback dictionary ensuring robust curation even on a brand-new or single-source database.

---

## 3. Taxonomy Mappings & Dictionaries (`src/dj/candidates.py`)

### 3.1 Seasons (`SEASONAL_TAXONOMY_MAP`)
Translates seasonal terms into acoustic energy ranges, library styles, and Plex moods:
- **Autumn / Fall**: Triggers `autumn`, `fall`, `october`, `harvest`, `folky`. Maps to moods (`autumnal`, `melancholy`, `nostalgic`, `bittersweet`, `brooding`, `warm`), styles (`indie folk`, `post-rock`, `chamber pop`), energy `0.30 - 0.65`.
- **Summer**: Triggers `summer`, `summery`, `beach`, `poolside`, `sun-drenched`. Maps to moods (`summery`, `sunny`, `bright`, `joyous`, `effervescent`), styles (`surf rock`, `reggae`, `afro-pop`, `disco`, `synthpop`), energy `0.60 - 0.95`.
- **Spring**: Triggers `spring`, `springlike`, `breezy`, `fresh`. Maps to moods (`springlike`, `airy`, `cheerful`, `optimistic`), styles (`jangle pop`, `bossa nova`, `chamber pop`), energy `0.45 - 0.75`.
- **Winter**: Triggers `winter`, `snow`, `frost`, `icy`, `chilly`, `fireside`. Maps to moods (`cold`, `bleak`, `austere`, `calm/peaceful`, `nocturnal`), styles (`ambient`, `modern classical`, `slowcore`), energy `0.10 - 0.50`.

### 3.2 Holidays & Celebrations (`HOLIDAY_TAXONOMY_MAP`)
- **Halloween**: Maps to moods (`spooky`, `eerie`, `macabre`, `dark`, `ominous`, `brooding`, `gloomy`, `nocturnal`, `bleak`), styles (`goth rock`, `gothic rock`, `dark wave`, `post-punk`, `industrial`, `deathrock`).
- **Christmas / Holiday**: Sets `exclude_holiday = False` (bypassing the year-round Christmas quarantine), maps to styles (`christmas`, `holidays`) and moods (`festive`, `cheerful`, `warm`, `sentimental`).
- **New Year's Eve**: Maps to moods (`party`, `exuberant`, `anthemic`, `rousing`), styles (`club/dance`, `disco`, `synthpop`), energy $\ge 0.70$.
- **Valentine's Day**: Maps to moods (`romantic`, `sensual`, `intimate`, `sweet`), styles (`contemporary r&b`, `smooth soul`, `quiet storm`), energy $\le 0.60$.
- **Summer BBQ / 4th of July**: Maps to moods (`summery`, `joyous`, `boisterous`), styles (`classic rock`, `americana`, `funk`, `southern rock`).
- **St. Patrick's Day**: Maps to moods (`boisterous`, `rousing`, `lively`), genres (`celtic`, `irish folk`, `folk rock`, `punk rock`).

### 3.3 Weather States (`WEATHER_TAXONOMY_MAP`)
- **Rainy / Stormy**: Triggers `rain`, `rainy`, `drizzle`, `stormy`, `thunderstorm`. Maps to moods (`gloomy`, `reflective`, `melancholy`, `nocturnal`, `calm/peaceful`), styles (`lo-fi`, `downtempo`, `trip hop`, `ambient`, `post-rock`, `cool jazz`), energy `0.15 - 0.50`.
- **Sunny / Clear Sky**: Maps to moods (`sunny`, `bright`, `cheerful`, `joyous`, `effervescent`), energy `0.55 - 0.85`.
- **Snowy / Freezing**: Maps to moods (`cold`, `bleak`, `austere`), styles (`dark ambient`, `drone`, `modern classical`), energy `0.10 - 0.40`.
- **Foggy / Overcast**: Maps to moods (`atmospheric`, `dreamy`, `brooding`, `mysterious`), styles (`shoegaze`, `dream pop`, `post-rock`, `dark wave`), energy `0.30 - 0.60`.
- **Heatwave / Sweltering**: Maps to moods (`summery`, `hypnotic`, `sweaty`, `sensual`), styles (`afrobeat`, `latin jazz`, `dub`, `reggae`, `psychedelic rock`), energy `0.50 - 0.85`.

### 3.4 Musical Subgenre Synonyms (`SYNONYM_GENRE_MAP`)
Disambiguates slang and multi-word styles:
- `goth`, `gothic` $\to$ `goth rock`, `gothic rock`, `gothic`, `dark wave`, `post-punk`
- `darkwave`, `dark wave` $\to$ `dark wave`, `coldwave`, `synthwave`, `post-punk`, `goth rock`
- `new wave`, `new-wave` $\to$ `new wave`, `synth pop`, `punk/new wave`, `new wave/post-punk revival`
- `post punk`, `post-punk` $\to$ `post-punk`, `punk/new wave`, `goth rock`
- `shoegaze` $\to$ `shoegaze`, `dream pop`, `space rock`, `noise pop`
- `dnb` $\to$ `drum and bass`, `drum 'n' bass`
- `hip hop`, `rap` $\to$ `hip-hop`, `rap`, `hip hop`
- `rnb` $\to$ `r&b`, `contemporary r&b`, `smooth soul`, `alternative r&b`

### 3.5 Decades & Eras (`extract_era_range`)
Robust regex extracts start and end years:
- `80's`, `80s`, `'80s`, `1980s`, `eighties` $\to (1980, 1989)$
- `90's`, `90s`, `nineties` $\to (1990, 1999)$
- `00's`, `00s`, `2000s`, `aughts` $\to (2000, 2009)$
- `10's`, `2010s` $\to (2010, 2019)$
- `20's`, `2020s` $\to (2020, 2029)$
- `70's`, `seventies` $\to (1970, 1979)$
- `60's`, `sixties` $\to (1960, 1969)$
- `50's`, `fifties` $\to (1950, 1959)$

---

## 4. How to Add New Taxonomy Over Time

### Adding a New Genre Synonym
Open `src/dj/candidates.py` and add an entry to `SYNONYM_GENRE_MAP`:
```python
SYNONYM_GENRE_MAP["city pop"] = ["city pop", "j-pop", "funk", "smooth soul", "yacht rock"]
```

### Adding a New Mood Family
Open `src/dj/candidates.py` and add to `SYNONYM_MOOD_MAP`:
```python
SYNONYM_MOOD_MAP["angst"] = ["angst-ridden", "intense", "brooding", "gloomy", "volatile"]
```

### Adding a New Holiday / Event
Open `src/dj/candidates.py` and add to `HOLIDAY_TAXONOMY_MAP`:
```python
HOLIDAY_TAXONOMY_MAP["mardi gras"] = {
    "moods": ["boisterous", "exuberant", "joyous", "rousing", "party"],
    "styles": ["new orleans r&b", "funk", "brass band", "dixieland", "zydeco"],
    "energy_min": 0.65,
}
```

### Adding a New Weather State
Open `src/dj/candidates.py` and add to `WEATHER_TAXONOMY_MAP`:
```python
WEATHER_TAXONOMY_MAP["thunderstorm"] = {
    "moods": ["dramatic", "intense", "ominous", "brooding", "nocturnal"],
    "styles": ["post-rock", "industrial", "dark ambient"],
    "energy_min": 0.50,
}
```

---

## 5. Testing & Debugging Prompt Parsing

You can test how Continuum parses any prompt directly from the terminal without launching the UI:

```bash
cd /path/to/cadence
PYTHONPATH=src:.:$PYTHONPATH python3 -c '
from src.dj.candidates import extract_musical_taxonomy_from_prompt
import pprint
prompt = "Halloween dark themed playlist. lean into 80'\''s new-wave, goth etc. Include some deepcuts"
pprint.pprint(extract_musical_taxonomy_from_prompt(prompt))
'
```

To test the exact SQLite candidates retrieved for a prompt:

```bash
cd /path/to/cadence
PYTHONPATH=src:.:$PYTHONPATH python3 -c '
from src.dj.candidates import extract_musical_taxonomy_from_prompt
from src.library_db import query_candidate_pool
prompt = "Rainy day lo-fi beats and cozy jazz"
tax = extract_musical_taxonomy_from_prompt(prompt)
candidates = query_candidate_pool(
    genres=tax["genres"],
    styles=tax["styles"],
    moods=tax["moods"],
    era_range=tax["era_range"],
    energy_min=tax["energy_min"],
    energy_max=tax["energy_max"],
    pool_limit=20
)
for c in candidates:
    print(f"- {c[\"artist\"]} - {c[\"title\"]} ({c.get(\"year\")}) | styles: {c.get(\"styles\")}")
'
```
