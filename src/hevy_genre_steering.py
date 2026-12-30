"""
src/hevy_genre_steering.py — Cadence Fit Genre Steering, Variety Guard, and Routine Memory.

Manages:
  1. Global Genre/Style chips and exclusion masks
  2. Variety Guard (Auto-Cooldown for last 3 Cadence Fit mixes)
  3. Sticky per-routine genre memory
  4. Under-played library genre discovery & athletic vibe suggestions
  5. Deterministic genre constraint resolution for LLM prompt & candidate pool
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
from collections import Counter
from typing import Any, Dict, List, Optional, Set, Tuple

import library_db
from config import APP_SUPPORT_STATE_DIR, HEVY_PLAYLIST_STATE_PATH
from logger import get_logger

logger = get_logger("hevy_genre_steering", category="FIT")

FIT_GENRE_STATE_PATH = os.path.join(APP_SUPPORT_STATE_DIR, "cadence_fit_genre_steering.json")

DEFAULT_GLOBAL_GENRES: List[str] = [
    "90s Boom Bap",
    "Alt / Post-Punk",
    "Dance / Electronic",
    "Drum & Bass",
    "Heavy Rock / Metal",
    "Hip-Hop / Rap",
    "House / EDM",
    "Indie Rock",
    "Industrial / Dark Electro",
    "Melodic Techno",
    "Nu-Disco / Funk",
    "R&B / Soul",
    "Synthwave / Outrun",
    "🎲 Surprise / Deep Cuts",
]

GENERIC_UMBRELLA_GENRES: Set[str] = {
    "pop/rock", "pop", "rock", "alternative/indie rock", "alternative pop/rock",
    "contemporary pop/rock", "adult alternative pop/rock", "adult contemporary",
    "am pop", "left-field pop", "album rock", "general", "other", "misc"
}

_GENRE_SPLIT_REGEX = re.compile(r"[/,;&+|]")


def _normalize_genre_tag(tag: str) -> str:
    return tag.strip().lower()


def load_fit_genre_state(state_path: str = FIT_GENRE_STATE_PATH) -> Dict[str, Any]:
    """Loads persisted Cadence Fit genre steering state with safe defaults."""
    defaults: Dict[str, Any] = {
        "selected_global_genres": [],
        "excluded_global_genres": [],
        "cooldown_recent_genres": True,
        "sticky_routine_genres": True,
        "routine_genre_overrides": {},
    }
    if not os.path.exists(state_path):
        return defaults
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                defaults["selected_global_genres"] = [str(g) for g in data.get("selected_global_genres", []) if str(g).strip()]
                defaults["excluded_global_genres"] = [str(g) for g in data.get("excluded_global_genres", []) if str(g).strip()]
                defaults["cooldown_recent_genres"] = bool(data.get("cooldown_recent_genres", True))
                defaults["sticky_routine_genres"] = bool(data.get("sticky_routine_genres", True))
                raw_overrides = data.get("routine_genre_overrides", {})
                if isinstance(raw_overrides, dict):
                    defaults["routine_genre_overrides"] = {
                        str(r): ([str(t) for t in v if str(t).strip()] if isinstance(v, list) else [v.strip()])
                        for r, v in raw_overrides.items() if (isinstance(v, list) or (isinstance(v, str) and v.strip()))
                    }
                return defaults
    except Exception as e:
        logger.warn(f"Failed to load Fit genre state ({e}); using defaults")
    return defaults


def save_fit_genre_state(state: Dict[str, Any], state_path: str = FIT_GENRE_STATE_PATH) -> None:
    """Atomically persists Cadence Fit genre state using a tempfile and os.replace."""
    dir_name = os.path.dirname(os.path.abspath(state_path))
    os.makedirs(dir_name, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=dir_name, delete=False, encoding="utf-8") as tf:
        json.dump(state, tf, indent=2, sort_keys=True)
        temp_name = tf.name
    os.replace(temp_name, state_path)


def sorted_global_genres() -> List[str]:
    """Returns DEFAULT_GLOBAL_GENRES alphabetized case-insensitively with Surprise pinned last."""
    available_genres = list(DEFAULT_GLOBAL_GENRES)
    regular = [g for g in available_genres if not ("surprise" in g.lower() or g.startswith("🎲"))]
    special = [g for g in available_genres if g not in regular]
    return sorted(regular, key=lambda s: s.lower()) + sorted(special, key=lambda s: s.lower())


def get_fit_genre_settings() -> Dict[str, Any]:
    """Returns full Fit genre settings payload for Swift UI and CLI."""
    state = load_fit_genre_state()
    cooldown_info = get_recent_fit_cooldown_genres(limit_playlists=3)
    available_genres = sorted_global_genres()

    return {
        "success": True,
        "selected_global_genres": state["selected_global_genres"],
        "excluded_global_genres": state["excluded_global_genres"],
        "cooldown_recent_genres": state["cooldown_recent_genres"],
        "sticky_routine_genres": state["sticky_routine_genres"],
        "routine_genre_overrides": state["routine_genre_overrides"],
        "available_global_genres": available_genres,
        "cooldown_recent_genres_list": cooldown_info.get("cooldown_genres", []),
        "cooldown_recent_artists_list": cooldown_info.get("cooldown_artists", []),
    }


def set_fit_genre_settings(
    selected_genres: Optional[List[str]] = None,
    excluded_genres: Optional[List[str]] = None,
    cooldown_recent_genres: Optional[bool] = None,
    sticky_routine_genres: Optional[bool] = None,
) -> Dict[str, Any]:
    """Updates global Fit genre preferences."""
    state = load_fit_genre_state()
    if selected_genres is not None:
        state["selected_global_genres"] = [g.strip() for g in selected_genres if g.strip()]
    if excluded_genres is not None:
        state["excluded_global_genres"] = [g.strip() for g in excluded_genres if g.strip()]
    if cooldown_recent_genres is not None:
        state["cooldown_recent_genres"] = bool(cooldown_recent_genres)
    if sticky_routine_genres is not None:
        state["sticky_routine_genres"] = bool(sticky_routine_genres)

    save_fit_genre_state(state)
    return get_fit_genre_settings()


def set_routine_genre_override(routine_id: str, genre_tags: List[str] | str) -> None:
    """Sets sticky genre tags for a specific routine."""
    if not routine_id:
        return
    state = load_fit_genre_state()
    tags = [genre_tags] if isinstance(genre_tags, str) else list(genre_tags)
    clean_tags = [str(t).strip() for t in tags if str(t).strip()]
    if clean_tags:
        state["routine_genre_overrides"][str(routine_id)] = clean_tags
    else:
        state["routine_genre_overrides"].pop(str(routine_id), None)
    save_fit_genre_state(state)


def clear_routine_genre_override(routine_id: str) -> None:
    """Removes sticky genre tags for a routine."""
    if not routine_id:
        return
    state = load_fit_genre_state()
    if state["routine_genre_overrides"].pop(str(routine_id), None) is not None:
        save_fit_genre_state(state)


def get_routine_genre_override(routine_id: str) -> List[str]:
    """Returns sticky genre tags for a routine if enabled."""
    state = load_fit_genre_state()
    if not state.get("sticky_routine_genres", True):
        return []
    return state.get("routine_genre_overrides", {}).get(str(routine_id), [])


def get_recent_fit_cooldown_genres(limit_playlists: int = 3) -> Dict[str, List[str]]:
    """
    Inspects up to `limit_playlists` last generated Cadence Fit playlists
    to identify dominant recent genres and artists for Variety Guard cooldown.
    """
    recent_playlists: List[Dict[str, Any]] = []

    # 1. Inspect playlist_archive
    try:
        from dj.playlist_archive import list_archived_playlists
        archived = list_archived_playlists(limit=20)
        for pl in archived:
            title = str(pl.get("title") or "")
            prov = pl.get("curation_provenance") or {}
            origin = prov.get("origin") or ""
            if "[Continuum Fit]" in title or "[Cadence Fit]" in title or "[Pulse Hevy]" in title or origin in ("cadence_fit", "hevy"):
                recent_playlists.append(pl)
                if len(recent_playlists) >= limit_playlists:
                    break
    except Exception:
        pass

    # 2. Backfill from hevy_routine_playlists.json state if needed
    if len(recent_playlists) < limit_playlists and os.path.exists(HEVY_PLAYLIST_STATE_PATH):
        try:
            with open(HEVY_PLAYLIST_STATE_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                pls = data.get("playlists", {})
                sorted_entries = sorted(
                    pls.values(),
                    key=lambda x: str(x.get("synced_at") or ""),
                    reverse=True,
                )
                for entry in sorted_entries:
                    if len(recent_playlists) >= limit_playlists:
                        break
                    recent_playlists.append(entry)
        except Exception:
            pass

    genre_counter: Counter = Counter()
    artist_counter: Counter = Counter()

    for pl in recent_playlists:
        tracks = pl.get("tracks") or []
        for t in tracks:
            if isinstance(t, dict):
                art = str(t.get("artist") or "").strip()
                if art:
                    artist_counter[art] += 1
                g_field = t.get("genres") or t.get("genre") or ""
                if isinstance(g_field, list):
                    for g in g_field:
                        if g and len(str(g)) > 2:
                            genre_counter[str(g).strip().title()] += 1
                elif isinstance(g_field, str) and g_field:
                    for g in _GENRE_SPLIT_REGEX.split(g_field):
                        g_clean = g.strip()
                        if len(g_clean) > 2:
                            genre_counter[g_clean.title()] += 1

    top_genres = [g for g, _ in genre_counter.most_common(5)]
    top_artists = [a for a, _ in artist_counter.most_common(8)]

    return {
        "cooldown_genres": top_genres,
        "cooldown_artists": top_artists,
    }


def _query_library_tag_counts(min_energy: float = 0.40, filter_umbrella: bool = True) -> Counter:
    """Queries high-energy track tags from local SQLite library."""
    try:
        with contextlib.closing(library_db.get_connection()) as conn:
            rows = conn.execute(
                "SELECT genres, styles FROM tracks WHERE (acoustic_energy_score IS NULL OR acoustic_energy_score >= ?)",
                (min_energy,),
            ).fetchall()
        c: Counter = Counter()
        for r in rows:
            for tag in library_db.parse_tag_list(r["genres"]) + library_db.parse_tag_list(r["styles"]):
                norm = tag.strip().lower()
                if len(norm) > 2 and not norm.isdigit() and (not filter_umbrella or norm not in GENERIC_UMBRELLA_GENRES):
                    c[tag.title()] += 1
        return c
    except Exception:
        return Counter()


def get_top_library_genres(limit: int = 8, min_tracks: int = 25) -> List[str]:
    """Queries top populated distinct high-energy genres from local SQLite."""
    c = _query_library_tag_counts(min_energy=0.40, filter_umbrella=True)
    return [g for g, count in c.most_common(limit * 2) if count >= min_tracks][:limit]


def get_underplayed_library_genres(limit: int = 2) -> List[str]:
    """
    Finds library styles with >= 25 high-energy tracks that have NOT been featured
    in recent Cadence Fit mixes and are not already top-level global chips.
    """
    cooldown = get_recent_fit_cooldown_genres(limit_playlists=3)
    cooldown_set = {g.lower() for g in cooldown.get("cooldown_genres", [])}
    state = load_fit_genre_state()
    excluded_set = {g.lower() for g in state.get("excluded_global_genres", [])}
    default_set = {g.lower() for g in DEFAULT_GLOBAL_GENRES}

    c = _query_library_tag_counts(min_energy=0.45, filter_umbrella=True)
    underplayed = [
        g for g, count in c.most_common(60)
        if count >= 25 and g.lower() not in cooldown_set and g.lower() not in excluded_set and g.lower() not in default_set
    ]
    if underplayed:
        return underplayed[:limit]

    fallbacks = ["Trip-Hop", "Alternative Dance", "Indie Electronic", "Electronica", "Post-Punk"]
    return [f for f in fallbacks if f.lower() not in cooldown_set and f.lower() not in excluded_set][:limit]


_MODIFIER_WORDS = {"heavy", "hard", "deep", "dark", "post", "classic", "retro", "driving", "high-bpm", "alt", "mid-tempo", "lo-fi", "uptempo"}


def _matches_excluded(suggestion: str, excluded_genres: List[str]) -> bool:
    """Returns True when `suggestion` touches any excluded global genre/style."""
    if not excluded_genres or not suggestion:
        return False
    low = suggestion.lower()
    for ex in excluded_genres:
        ex_low = (ex or "").strip().lower()
        if not ex_low:
            continue
        for part in _GENRE_SPLIT_REGEX.split(ex_low):
            p = part.strip()
            if len(p) >= 2 and re.search(rf"\b{re.escape(p)}\b", low):
                return True
            for word in p.split():
                w = word.strip()
                if len(w) >= 4 and w not in _MODIFIER_WORDS and re.search(rf"\b{re.escape(w)}\b", low):
                    return True
    return False


def get_routine_vibe_suggestions(
    title: str,
    muscle_summary: str = "",
    limit: int = 2,
    excluded_genres: Optional[List[str]] = None,
) -> List[str]:
    """Produces 2 athletic vibe / style suggestions based on workout focus and title, respecting exclusions."""
    text = f"{title} {muscle_summary}".lower()

    if any(k in text for k in ("post-op", "recovery", "deload", "rehab", "stretch", "mobility")):
        suggestions = ["Mid-Tempo Synth & Progressive", "Ambient Flow & Downtempo", "Lo-Fi Instrumental Beats"]
    elif any(k in text for k in ("chest", "upper", "hypertrophy", "arms", "push", "biceps", "triceps")):
        suggestions = ["Classic East Coast Grooves", "Retro Synthwave Drive", "Driving Melodic Techno"]
    elif any(k in text for k in ("leg", "squat", "quad", "hamstring", "lower", "deadlift")):
        suggestions = ["Heavy Industrial Beats", "High-BPM Hard Rock", "Aggressive Dark Electro"]
    elif any(k in text for k in ("core", "full body", "hiit", "metcon", "cardio")):
        suggestions = ["Driving Nu-Disco & Funk", "Uptempo Drum & Bass", "Electro-House Workout Flow"]
    else:
        suggestions = ["Synthwave / Outrun", "90s Boom Bap", "Melodic Techno"]

    excl = list(excluded_genres) if excluded_genres is not None else load_fit_genre_state().get("excluded_global_genres", [])
    filtered = [s for s in suggestions if not _matches_excluded(s, excl)]
    return (filtered or suggestions)[:limit]


def get_fit_routine_suggestions_payload(rid: str, title: str, muscle_summary: str = "") -> Dict[str, Any]:
    """Builds unified popover suggestion & steering context for one Hevy routine."""
    state = load_fit_genre_state()
    excluded = list(state.get("excluded_global_genres") or [])
    sticky = state.get("routine_genre_overrides", {}).get(str(rid), []) if state.get("sticky_routine_genres", True) else []
    return {
        "success": True,
        "routine_id": str(rid),
        "routine_title": title,
        "underplayed_genres": get_underplayed_library_genres(limit=2),
        "vibe_suggestions": get_routine_vibe_suggestions(title, muscle_summary, limit=2, excluded_genres=excluded),
        "sticky_genre": sticky[0] if sticky else "",
        "sticky_routine_genres": bool(state.get("sticky_routine_genres", True)),
        "available_global_genres": sorted_global_genres(),
        "selected_global_genres": list(state.get("selected_global_genres") or []),
        "excluded_global_genres": excluded,
    }


def resolve_fit_curation_genres(
    routine: Dict[str, Any],
    explicit_genre: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Hierarchical genre resolution:
      1. Explicit popover/re-roll pick or sticky routine tag
      2. Global selected genre chips
      3. Global excluded genres (filtered out)
      4. Auto-cooldown penalty items (Variety Guard)
    """
    state = load_fit_genre_state()
    rid = str(routine.get("id") or routine.get("routine_id") or "")
    routine_title = str(routine.get("title") or "Workout")
    muscle_summary = str(routine.get("muscle_summary") or "")

    # 1. Resolve target genre tags
    chosen_tags: List[str] = []
    if explicit_genre and explicit_genre.strip():
        chosen_tags = [explicit_genre.strip()]
        if state.get("sticky_routine_genres", True) and rid:
            set_routine_genre_override(rid, chosen_tags)
    elif state.get("sticky_routine_genres", True) and rid in state.get("routine_genre_overrides", {}):
        chosen_tags = list(state["routine_genre_overrides"][rid])
    elif state.get("selected_global_genres"):
        chosen_tags = list(state["selected_global_genres"])

    # Handle '🎲 Surprise / Deep Cuts'
    is_surprise = any("surprise" in t.lower() or "deep cut" in t.lower() for t in chosen_tags)
    effective_tags = [t for t in chosen_tags if not ("surprise" in t.lower() or "deep cut" in t.lower())]

    # 2. Excluded genres
    excluded_genres = list(state.get("excluded_global_genres") or [])

    # 3. Cooldown items (Variety Guard)
    cooldown_genres: List[str] = []
    cooldown_artists: List[str] = []
    if state.get("cooldown_recent_genres", True):
        cooldown_data = get_recent_fit_cooldown_genres(limit_playlists=3)
        cooldown_genres = cooldown_data.get("cooldown_genres", [])
        cooldown_artists = cooldown_data.get("cooldown_artists", [])

    # 4. Generate prompt instruction string
    prompt_parts: List[str] = []
    if effective_tags:
        prompt_parts.append(f"Musical style & sonic steering: {', '.join(effective_tags)}.")
    elif is_surprise:
        underplayed = get_underplayed_library_genres(limit=2)
        if underplayed:
            prompt_parts.append(f"Surprise Deep Cut focus: explore underplayed library styles like {', '.join(underplayed)}.")
        else:
            prompt_parts.append("Surprise Deep Cut focus: unearth hidden gems and unexpected high-drive styles.")

    if excluded_genres:
        prompt_parts.append(f"Strictly exclude tracks in genres: {', '.join(excluded_genres)}.")

    if cooldown_genres:
        prompt_parts.append(
            f"Variety Guard active: apply a soft penalty to recently featured styles ({', '.join(cooldown_genres[:3])}) and dig into fresh catalog."
        )

    return {
        "resolved_genres": effective_tags,
        "is_surprise": is_surprise,
        "excluded_genres": excluded_genres,
        "cooldown_genres": cooldown_genres,
        "cooldown_artists": cooldown_artists,
        "prompt_instruction": " ".join(prompt_parts).strip(),
    }
