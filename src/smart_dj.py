#!/usr/bin/env python3
"""
Smart DJ & Local Algorithmic Curation Engine for Cadence.
Provides intelligent, zero-cost, offline playlist generation:
  - Natural language intent & workout archetype parsing
  - Decades, genres, and mood tag extraction
  - Energy-arc 3-phase bucketing (Warm-up -> Peak Set -> Cool-down)
  - Sonic Analysis waveform transition chaining via Plex neural API (/similar)
  - Artist cooldown & rotation balancing
  - Seamless fallback when Gemini API key is missing or offline
"""
import json
import math
import os
import random
import re
import time
from datetime import datetime
from typing import Optional, Dict, Any, List

from dj.prompt_artists import extract_prompt_artists

from config import (
    PREFER_SONIC_ANALYSIS,
    PENDING_PLAYLIST_JSON,
    get_config,
)
from core import playlist_classes
from dj import bass_curation, beatmatch_local, cohesion, flow_order, local_liner_notes, track_filters
import library_db
import plex_client
import hevy_bridge
import live_readiness
import readiness
from state.models import StagedPlaylistEnvelope
from state.repository import StateRepository

def format_playlist_summary(
    base_rationale: str,
    prompt: Optional[str] = None,
    duration_minutes: Optional[float] = None,
    routine_title: Optional[str] = None,
    readiness_data: Optional[dict] = None,
    created_at_dt: Optional[datetime] = None,
    curator_model: Optional[str] = None,
) -> str:
    """
    Synthesizes an enriched, professional playlist summary for Plex & Plexamp.
    Idempotent: replaces or formats the metadata footer with:
      - 🧭 Source: Routine name or workout prompt
      - 🤖 Curator: AI model name or Local Sonic DJ
      - ⚡ Health Reason: Biometric readiness (if available)
      - 📅 Generated: Formatted timestamp
    """
    now = created_at_dt or datetime.now()
    date_str = now.strftime("%b %d, %Y at %I:%M %p").replace(" 0", " ")

    # Clean base rationale from any existing metadata footer
    base_clean = (base_rationale or "").strip()
    base_clean = re.split(r"\n+(?:🧭|🤖|🎯|⚡|📅|•\s*(?:Source|Curator|Health|Generated)|Source(?: Prompt)?:\s*)", base_clean)[0].strip()

    lines = []
    if base_clean:
        lines.append(base_clean)
        lines.append("")

    # Determine routine title if in prompt
    clean_p = (prompt or "").strip()
    detected_routine = routine_title
    if not detected_routine and clean_p:
        m_tag = re.search(r"^(\[.*?\][^\(]+)", clean_p)
        if m_tag:
            detected_routine = m_tag.group(1).strip()
        elif "strength workout" in clean_p.lower():
            detected_routine = clean_p.split(" strength workout")[0].strip()

    # 1. Source Routine or Prompt
    if detected_routine:
        dur_label = f" ({int(duration_minutes)}m)" if duration_minutes else ""
        lines.append(f"Source: Hevy Routine • {detected_routine}{dur_label}")
        lines.append("")
    elif clean_p:
        lines.append(f"Source Prompt: \"{clean_p}\"")
        lines.append("")

    # 2. AI Curator Model / Engine
    if curator_model and str(curator_model).strip():
        model_clean = str(curator_model).strip()
        if "gemini" in model_clean.lower():
            label = f"Gemini ({model_clean})"
        elif "gpt" in model_clean.lower() or "openai" in model_clean.lower():
            label = f"ChatGPT ({model_clean})"
        elif "local" in model_clean.lower() or "smart" in model_clean.lower():
            label = "Cadence Local Sonic DJ"
        else:
            label = model_clean
        lines.append(f"• Curator: {label}")

    # 3. Health Reason / Biometrics (ONLY for workout/athletic routines)
    clean_p_low = clean_p.lower()
    is_workout = bool(detected_routine) or any(
        kw in clean_p_low for kw in [
            "workout", "exercise", "lift", "lifting", "strength", "gym", "cardio",
            "tempo run", "run", "running", "deload", "superset", "peloton", "hevy",
            "hiit", "core", "abs", "legs", "chest", "arms", "back", "bodyweight",
            "dumbbell", "barbell", "machine", "crossfit", "intervals", "circuit"
        ]
    )
    if is_workout:
        bio = readiness_data
        if bio is None:
            try:
                bio = live_readiness.resolve_live_readiness(readiness_mod=readiness)
            except Exception:
                pass

        if bio and isinstance(bio, dict) and bio.get("available"):
            tier = (bio.get("readiness") or "normal").upper()
            hrv = bio.get("hrv_ms")
            rhr = bio.get("rhr_bpm")
            bio_parts = []
            if hrv:
                bio_parts.append(f"HRV {int(round(float(hrv)))}ms")
            if rhr:
                bio_parts.append(f"RHR {int(round(float(rhr)))}bpm")
            bio_str = f" ({', '.join(bio_parts)})" if bio_parts else ""

            if tier == "HIGH":
                reason = f"HIGH Readiness{bio_str} → Unlocked peak energy & elevated BPM ceiling"
            elif tier == "RECOVERY":
                reason = f"RECOVERY State{bio_str} → Smooth warmup and dialed-back intensity for CNS recharge"
            else:
                reason = f"NORMAL Readiness{bio_str} → Balanced progressive workout curve"
            lines.append(f"• Health Reason: {reason}")

    # 4. Date Generated
    lines.append(f"• Generated: {date_str} • Cadence")

    return "\n".join(lines).strip()

# -----------------------------------------------------------------------------
# Workout Archetypes & Mood/Genre Profiles
# -----------------------------------------------------------------------------

ARCHETYPES = {
    "hiit_peak": {
        "display_name": "Peak Intervals",
        "triggers": {"hiit", "interval", "intervals", "sprint", "sprints", "peak", "intense", "hardcore", "surge", "fast", "max"},
        "moods": ["Energetic", "Aggressive", "Exuberant", "Fierce", "Visceral", "Driving", "Rowdy", "Excited"],
        "genres": ["Electronic", "Dance", "Rock", "Metal", "Hip-Hop", "Rap", "Drum & Bass", "Industrial", "Punk"],
        "arc_weights": (0.15, 0.70, 0.15),
        "suffix": "Peak Surge",
    },
    "endurance_tempo": {
        "display_name": "Endurance & Tempo",
        "triggers": {"tempo", "run", "running", "cardio", "cycling", "cycle", "steady", "flow", "upbeat", "workout", "exercise", "jog", "jogging"},
        "moods": ["Upbeat", "Energetic", "Confident", "Lively", "Fun", "Driving", "Bright", "Amiable", "Sweet"],
        "genres": ["Pop", "Dance", "Indie", "Electronic", "Alternative", "House", "Rock", "Synthpop"],
        "arc_weights": (0.20, 0.65, 0.15),
        "suffix": "Tempo Flow",
    },
    "strength_power": {
        "display_name": "Heavy Strength",
        "triggers": {"lift", "lifting", "weights", "strength", "power", "heavy", "gym", "pump", "bench", "squat", "deadlift"},
        "moods": ["Aggressive", "Confident", "Intense", "Gritty", "Heavy", "Defiant", "Gutsy", "Uncompromising"],
        "genres": ["Metal", "Hard Rock", "Rock", "Hip-Hop", "Rap", "Industrial", "Nu Metal", "Alternative Metal"],
        "arc_weights": (0.15, 0.75, 0.10),
        "suffix": "Power Set",
    },
    "focus_chill": {
        "display_name": "Focus & Chill",
        "triggers": {"focus", "study", "chill", "yoga", "stretch", "stretching", "recovery", "ambient", "relax", "coding", "work", "night", "mellow"},
        "moods": ["Calm", "Ambient", "Hypnotic", "Atmospheric", "Soothing", "Meditative", "Warm", "Peaceful", "Gentle"],
        "genres": ["Ambient", "Electronic", "Lo-Fi", "Instrumental", "Post-Rock", "Jazz", "Acoustic", "Downtempo", "Indie"],
        "arc_weights": (0.25, 0.50, 0.25),
        "suffix": "Focus Session",
    },
}

HIGH_ENERGY_TAGS = {
    "energetic", "aggressive", "driving", "upbeat", "fierce", "visceral", "intense",
    "exuberant", "fast", "electronic", "dance", "rock", "metal", "hip-hop", "rap", "punk"
}

LOW_ENERGY_TAGS = {
    "calm", "ambient", "peaceful", "gentle", "soothing", "meditative", "chill", "mellow",
    "acoustic", "downtempo", "lo-fi", "jazz", "ballad", "slow"
}

# -----------------------------------------------------------------------------
# Intent Parser
# -----------------------------------------------------------------------------

def parse_prompt_intent(prompt):
    """
    Parses user natural language prompt into archetype, matched tags, and decades.
    """
    stripped = re.sub(r"(?:Strictly exclude tracks in genres|Variety Guard active):[^.]*\.?", " ", prompt or "", flags=re.IGNORECASE)
    clean = stripped.strip().lower()
    tokens = set(re.findall(r"[a-z0-9]+", clean))

    # 1. Match archetype
    best_archetype_key = "endurance_tempo"
    max_hits = 0
    for key, spec in ARCHETYPES.items():
        hits = len(tokens.intersection(spec["triggers"]))
        if hits > max_hits:
            max_hits = hits
            best_archetype_key = key

    archetype = ARCHETYPES[best_archetype_key]

    # 2. Extract decades (e.g. 80s, 90s, 2000s, 70s)
    decade_min, decade_max = None, None
    for token in tokens:
        if token in ("70s", "1970s"):
            decade_min, decade_max = 1970, 1979
        elif token in ("80s", "1980s"):
            decade_min, decade_max = 1980, 1989
        elif token in ("90s", "1990s"):
            decade_min, decade_max = 1990, 1999
        elif token in ("00s", "2000s"):
            decade_min, decade_max = 2000, 2009
        elif token in ("10s", "2010s"):
            decade_min, decade_max = 2010, 2019

    # 3. Stop words filter for search keywords
    stop_words = {
        "a", "an", "the", "and", "or", "in", "for", "with", "mix", "playlist", "songs", "tracks",
        "music", "vibe", "give", "me", "make", "create", "tempo", "flow", "workout", "workout"
    }
    keywords = [w for w in tokens if len(w) > 2 and w not in stop_words]

    return {
        "archetype_key": best_archetype_key,
        "archetype": archetype,
        "keywords": keywords,
        "decade_range": (decade_min, decade_max) if decade_min else None,
        "prompt_summary": prompt.strip() if prompt else archetype["display_name"],
    }

# -----------------------------------------------------------------------------
# Track Scoring & Energy Bucketing
# -----------------------------------------------------------------------------

def calculate_track_scores(track, intent, curation_mode="balanced"):
    """
    Calculates affinity (quality/relevance) and estimated energy for a track.
    """
    genres = set(g.lower() for g in library_db.parse_tag_list(track.get("genres")))
    moods = set(m.lower() for m in library_db.parse_tag_list(track.get("moods")))
    styles = set(s.lower() for s in library_db.parse_tag_list(track.get("styles")))
    all_tags = genres.union(moods).union(styles)

    view_count = int(track.get("organic_plays") if track.get("organic_plays") is not None else (track.get("view_count") or 0))
    user_rating = float(track.get("user_rating") or 0.0)
    if 0 < user_rating < 6.0:
        return 0.0, 0.0

    # 1. Affinity Score (0.0 to 1.0)
    tag_matches = len(all_tags.intersection(intent["keywords"]))
    rating_norm = min(1.0, user_rating / 10.0)
    view_norm = min(1.0, math.log(view_count + 1) / math.log(25))

    mode_key = (curation_mode or "balanced").lower()
    if mode_key in ("discovery", "deep_cuts"):
        # In Discovery Mode, reward unplayed (0 plays) and forgotten gems (1 play)
        discovery_bonus = 1.0 if view_count == 0 else (0.85 if view_count == 1 else max(0.10, 1.0 - view_norm))
        affinity = (
            (0.45 * discovery_bonus) +
            (0.15 * rating_norm) +
            (0.25 * min(1.0, tag_matches * 0.5)) +
            (0.15 * random.random())
        )
    else:
        affinity = (
            (0.40 * rating_norm) +
            (0.30 * view_norm) +
            (0.20 * min(1.0, tag_matches * 0.5)) +
            (0.10 * random.random()) # Jitter to vary subsequent runs
        )

    # 2. Energy Score (0.0 to 1.0)
    base_energy = 0.50
    high_hits = len(all_tags.intersection(HIGH_ENERGY_TAGS))
    low_hits = len(all_tags.intersection(LOW_ENERGY_TAGS))

    energy = base_energy + (high_hits * 0.15) - (low_hits * 0.18)

    # Shorter tracks (3m - 4.5m) typically have higher drive in modern catalogs
    dur_s = (track.get("duration_ms") or 240000) / 1000
    if 160 <= dur_s <= 260:
        energy += 0.05
    elif dur_s > 480: # Long tracks reduce workout tempo
        energy -= 0.10

    # Decade filter penalty if outside requested decade
    decade_range = intent.get("decade_range")
    if decade_range and track.get("year"):
        y = track["year"]
        if not (decade_range[0] <= y <= decade_range[1]):
            affinity *= 0.3 # Demote but don't strictly exclude if library is small

    # Curation method hint (album_vault / flow_instrumental parity with AI engine)
    _cm = str(get_config("CURATION_METHOD", "adaptive") or "adaptive").strip().lower()
    if _cm == "album_vault" and (float(track.get("album_critic_rating") or 0) >= 8.0 or any(k in str(track.get("release_format") or "").lower() for k in ("vinyl", "lp", "sacd"))):
        affinity += 0.12
    elif _cm == "flow_instrumental" and not track.get("has_synced_lyrics") and any(t in all_tags for t in ("instrumental", "ambient", "classical", "post-rock", "jazz")):
        affinity += 0.12
    elif _cm == "bass_showcase":
        b_score, _ = bass_curation.score_bass_track(track)
        if b_score > 0:
            affinity += min(0.25, b_score * 0.08)

    energy = max(0.05, min(0.95, energy))
    return affinity, energy

def partition_into_arc_buckets(candidates, intent, curation_mode="balanced"):
    """
    Partitions scored candidates into Warmup, Peak, and Cooldown pools.
    """
    scored = []
    for c in candidates:
        aff, nrg = calculate_track_scores(c, intent, curation_mode=curation_mode)
        scored.append((c, aff, nrg))

    # Sort primarily by affinity, then assign to energy bands
    scored.sort(key=lambda x: x[1], reverse=True)

    warmup_pool = []
    peak_pool = []
    cooldown_pool = []

    for c, aff, nrg in scored:
        if nrg >= 0.60:
            peak_pool.append((c, nrg))
        elif nrg <= 0.40:
            cooldown_pool.append((c, nrg))
        else:
            warmup_pool.append((c, nrg))

    # Fallback balancing if pools are uneven
    if not warmup_pool and peak_pool:
        warmup_pool = peak_pool[-len(peak_pool)//3:]
    if not cooldown_pool and peak_pool:
        cooldown_pool = peak_pool[-len(peak_pool)//4:]

    return warmup_pool, peak_pool, cooldown_pool

# -----------------------------------------------------------------------------
# Sonic & Heuristic Sequence Builder
# -----------------------------------------------------------------------------

def is_workout_prompt(prompt: str, routine_title: str = None) -> bool:
    """
    Determines whether a playlist prompt is for athletic training vs. ambient/lifestyle listening.
    """
    if routine_title and routine_title.strip():
        return True
    p = (prompt or "").lower()
    workout_keywords = [
        "workout", "exercise", "lift", "lifting", "strength", "gym", "cardio",
        "tempo run", "run", "running", "deload", "superset", "peloton", "hevy",
        "hiit", "core", "abs", "legs", "chest", "arms", "back", "bodyweight",
        "dumbbell", "barbell", "machine", "crossfit", "intervals", "circuit",
        "heavy lift", "upbeat exercise"
    ]
    return any(kw in p for kw in workout_keywords)

def _resolve_arc_weights(intent, routine_title, include_warmup):
    is_workout = is_workout_prompt(intent.get("prompt_summary", ""), routine_title=routine_title)
    if not is_workout:
        return False, (intent["archetype"]["arc_weights"] if include_warmup else (0.0, 0.85, 0.15))
    enable_cooldown = (
        str(get_config("ENABLE_FIT_COOLDOWN_TAPER", "false")).lower() in ("true", "1", "yes")
        or "cooldown" in (intent.get("prompt_summary") or "").lower()
    )
    if include_warmup and enable_cooldown:
        return True, (0.10, 0.78, 0.12)
    if include_warmup:
        return True, (0.12, 0.88, 0.0)
    return True, ((0.0, 0.88, 0.12) if enable_cooldown else (0.0, 1.0, 0.0))


def build_smart_playlist_sequence(
    warmup_pool, peak_pool, cooldown_pool, target_duration_ms, intent,
    use_sonic=True, include_warmup=True, routine_title=None, curation_mode="balanced",
    exclude_keys=None, exclude_signatures=None, exclude_artists=None,
):
    """Sequences tracks across energy phases with artist diversity and Sonic Analysis."""
    _, (w_ratio, p_ratio, c_ratio) = _resolve_arc_weights(intent, routine_title, include_warmup)
    warmup_target_ms = int(target_duration_ms * w_ratio)
    peak_target_ms = int(target_duration_ms * p_ratio)
    cooldown_target_ms = int(target_duration_ms * c_ratio)

    selected_tracks = []
    seen_rating_keys = set(exclude_keys or ())
    seen_track_signatures = set(exclude_signatures or ())
    blocked_artists = {library_db.normalize_artist_name(str(a)) or str(a).strip().lower() for a in (exclude_artists or ()) if a}
    excl_genres = [g.strip().lower() for g in str(get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
    active_sonic_providers: Set[str] = set()
    # Resolve guardrails for artist limits and spacing
    try:
        from dj.guardrails import resolve_artist_guardrails
        gr = resolve_artist_guardrails(duration_minutes=int(target_duration_ms / 60000), curation_mode=curation_mode or "balanced")
        max_per_artist = gr["max_per_artist"]
        min_spacing = gr["min_artist_spacing"]
    except Exception:
        max_per_artist = 1 if target_duration_ms <= 3600000 else 2
        min_spacing = 2

    artist_recent = [] # Sliding window of recent artists
    artist_counts = {} # Total tracks per artist limit

    def can_add_track(track):
        rk = track.get("rating_key")
        if rk is None or rk in seen_rating_keys or track.get("is_live") or track.get("is_holiday") or track.get("is_quarantined"):
            return False
        dur = int(track.get("duration_ms") or 0)
        if dur and (dur < 90_000 or dur > 480_000):
            return False
        if 0 < float(track.get("user_rating") or 0.0) < 6.0:
            return False
        sig = library_db.canonical_track_signature(track.get("artist"), track.get("title"))
        if sig in seen_track_signatures:
            return False
        if excl_genres:
            tags = [x.lower() for x in (library_db.parse_tag_list(track.get("genres")) + library_db.parse_tag_list(track.get("styles")))]
            if any(any(eg in tg for eg in excl_genres) for tg in tags):
                return False
        if track_filters.is_instrumental_excluded(track, excluded_genres=excl_genres, allow_instrumental=track_filters.prompt_requests_instrumental(intent.get("prompt_summary", ""), get_config("CURATION_METHOD", "adaptive"))):
            return False
        artist = library_db.normalize_artist_name(track.get("artist")) or (track.get("artist") or "Unknown").strip().lower()
        if artist in blocked_artists:
            return False
        if min_spacing > 0 and artist in artist_recent[-min_spacing:]:
            return False
        if artist_counts.get(artist, 0) >= max_per_artist:
            return False
        return True

    def record_added(track, phase, reason, is_bridge=False):
        rk = track["rating_key"]
        seen_rating_keys.add(rk)
        artist = library_db.normalize_artist_name(track.get("artist")) or (track.get("artist") or "Unknown").strip().lower()
        seen_track_signatures.add(library_db.canonical_track_signature(track.get("artist"), track.get("title")))
        artist_recent.append(artist)
        artist_counts[artist] = artist_counts.get(artist, 0) + 1
        genres_raw = track.get("genres") or ""
        g_list = library_db.parse_tag_list(genres_raw)[:3]
        selected_tracks.append({
            "rating_key": rk,
            "title": track["title"],
            "artist": track["artist"],
            "album": track.get("album", ""),
            "duration_ms": track["duration_ms"],
            "phase": phase,
            "reason": reason,
            "genre": ", ".join(g_list) if g_list else "",
            "genres": genres_raw,
            "is_sonic_bridge": is_bridge,
            "user_rating": float(track.get("user_rating") or 0.0),
        })

    def fill_phase(pool, phase_target_ms, phase_name, default_reason):
        accumulated_ms = 0
        idx = 0
        while idx < len(pool) and accumulated_ms < phase_target_ms:
            track, nrg = pool[idx]
            idx += 1
            if can_add_track(track):
                if use_sonic and PREFER_SONIC_ANALYSIS and track.get("has_sonic") and accumulated_ms < phase_target_ms * 0.7:
                    record_added(track, phase_name, f"{default_reason} (Sonic Anchor)")
                    accumulated_ms += track["duration_ms"]
                    from dj.sonic_bridge import get_similar_tracks_multi_source
                    similar_rks, s_provs = get_similar_tracks_multi_source(track["rating_key"], limit=4)
                    for sp in s_provs:
                        active_sonic_providers.add(sp)
                    for s_rk in similar_rks:
                        if s_rk not in seen_rating_keys and accumulated_ms < phase_target_ms:
                            s_track = library_db.get_track_by_rating_key(s_rk)
                            if s_track and can_add_track(s_track):
                                record_added(s_track, phase_name, "Sonic harmonic transition", is_bridge=True)
                                accumulated_ms += s_track["duration_ms"]
                                break
                else:
                    record_added(track, phase_name, default_reason)
                    accumulated_ms += track["duration_ms"]

    if include_warmup and warmup_target_ms > 0:
        fill_phase(warmup_pool, warmup_target_ms, "warmup", "Rhythmic groove & tempo build")
    fill_phase(peak_pool, peak_target_ms, "peak", "High-energy workout drive")

    total_ms = sum(t["duration_ms"] for t in selected_tracks)
    if total_ms + cooldown_target_ms < target_duration_ms:
        for track, nrg in (peak_pool + warmup_pool):
            if total_ms + cooldown_target_ms >= target_duration_ms:
                break
            if can_add_track(track):
                record_added(track, "peak", "High affinity bonus surge")
                total_ms += track["duration_ms"]

    if cooldown_target_ms > 0:
        fill_phase(cooldown_pool, cooldown_target_ms, "cooldown", "Smooth cadence & cooldown flow")

    return selected_tracks, list(active_sonic_providers)

# -----------------------------------------------------------------------------
# Main Public Entrypoint: generate_local_smart_playlist
# -----------------------------------------------------------------------------

def generate_local_smart_playlist(
    prompt,
    duration_minutes=45,
    fallback_reason=None,
    use_sonic=True,
    include_warmup=True,
    curation_mode="balanced",
    exclude_keys=None,
    exclude_signatures=None,
    exclude_artists=None,
    routine_title=None,
    persist_staged=True,
    curation_method=None,
):
    bm_res = beatmatch_local.try_local_beatmatch_fallback(
        prompt=prompt, duration_minutes=duration_minutes, curation_mode=curation_mode,
        curation_method=curation_method, exclude_keys=exclude_keys, exclude_signatures=exclude_signatures,
        exclude_artists=exclude_artists, routine_title=routine_title, fallback_reason=fallback_reason,
        persist_staged=persist_staged,
    )
    if bm_res:
        return bm_res
    """Deterministic, offline Smart DJ playlist generator (intent, FTS5 pool, arc phases, sonic flow)."""
    start_t = time.time()
    intent = parse_prompt_intent(prompt)
    seed_artists = extract_prompt_artists(prompt)
    target_ms = duration_minutes * 60 * 1000

    # 1. Fetch catalog candidates from local SQLite
    try:
        from dj.guardrails import resolve_artist_guardrails
        gr = resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)
        max_pool_art = gr["max_per_artist_in_pool"]
    except Exception:
        max_pool_art = 1 if duration_minutes <= 90 else 2

    candidates = library_db.query_candidate_pool(
        keywords=intent["keywords"],
        moods=intent["archetype"]["moods"],
        genres=intent["archetype"]["genres"],
        seed_artists=seed_artists,
        pool_limit=500,
        max_per_artist_in_pool=max_pool_art,
        curation_mode=curation_mode,
        exclude_keys=exclude_keys,
        exclude_signatures=exclude_signatures,
        exclude_artists=exclude_artists,
    )

    if not candidates:
        # Fallback to broader catalog pull if specific tags returned empty
        candidates = library_db.query_candidate_pool(
            keywords=[],
            seed_artists=seed_artists,
            pool_limit=300,
            curation_mode=curation_mode,
            exclude_keys=exclude_keys,
            exclude_signatures=exclude_signatures,
            exclude_artists=exclude_artists,
        )

    if not candidates:
        return {"success": False, "error": "No tracks found in local catalog. Please sync your Plex music library first."}

    warmup_p, peak_p, cooldown_p = partition_into_arc_buckets(candidates, intent, curation_mode=curation_mode)
    seq_result = build_smart_playlist_sequence(
        warmup_p, peak_p, cooldown_p, target_ms, intent,
        use_sonic=use_sonic, include_warmup=include_warmup, routine_title=routine_title,
        curation_mode=curation_mode, exclude_keys=exclude_keys,
        exclude_signatures=exclude_signatures, exclude_artists=exclude_artists,
    )
    tracks, active_sonic_providers = seq_result if isinstance(seq_result, tuple) else (seq_result, [])

    if not tracks:
        return {"success": False, "error": "Unable to curate tracks matching your duration target."}

    tracks = flow_order.reorder_for_flow(tracks, plan=cohesion.local_plan(prompt, duration_minutes, routine_title, curation_mode))  # inside each phase
    total_dur_ms = sum(t["duration_ms"] for t in tracks)
    total_mins = round(total_dur_ms / 60000, 1)

    # 4. Format Title & Transparent Rationale
    archetype_spec = intent["archetype"]
    p_summary = intent["prompt_summary"]
    # Clean up title
    clean_modifier = re.sub(r"^\[.*?\]\s*", "", p_summary).strip()
    clean_modifier = re.sub(r"[^\w\s-]", "", clean_modifier).strip().title()
    if len(clean_modifier) > 28:
        clean_modifier = clean_modifier[:25] + "..."

    detected_routine = routine_title
    if not detected_routine and prompt:
        m_tag = re.search(r"^(\[.*?\][^\(]+)", prompt)
        if m_tag:
            detected_routine = m_tag.group(1).strip()
        elif "strength workout" in prompt.lower():
            detected_routine = prompt.split(" strength workout")[0].strip()

    if routine_title and routine_title.strip():
        playlist_title = hevy_bridge.format_hevy_playlist_title(routine_title, engine_prefix="Cadence Fit")
    elif detected_routine:
        playlist_title = hevy_bridge.format_hevy_playlist_title(detected_routine, engine_prefix="Cadence Fit")
    else:
        playlist_title = playlist_classes.normalize_title(f"[Continuum AI] - {clean_modifier} {archetype_spec['suffix']}")

    sonic_tracks_count = sum(1 for t in tracks if t.get("is_sonic_bridge") or "Sonic" in t.get("reason", ""))
    prov_str = " + ".join(sorted(active_sonic_providers)) if active_sonic_providers else "Plex Sonic Analysis"
    flow_method = (
        f"Local Sonic Analysis ({prov_str} - {sonic_tracks_count} bridges) + rating affinity"
        if sonic_tracks_count > 0 else
        "Local tag & rating affinity with artist cooldown"
    )

    _, (w_r, p_r, c_r) = _resolve_arc_weights(intent, routine_title, include_warmup)
    arc_parts = [f"{int(r * 100)}% {lbl}" for r, lbl in ((w_r, "Warm-up"), (p_r, "Peak"), (c_r, "Cool-down")) if r > 0]
    profile_line = f"• Profile: {archetype_spec['display_name']} ({' → '.join(arc_parts)})"

    dj_rationale = (
        f"• Curated by Cadence Smart DJ (Local Multi-Source Engine)\n{profile_line}\n"
        f"• Sequencing: {flow_method}\n• Length: {len(tracks)} tracks ({total_mins} minutes)"
        + (f"\n• Fallback: {fallback_reason}" if fallback_reason else "")
    )
    dj_rationale = local_liner_notes.enrich_rationale(dj_rationale, tracks, context_label=playlist_title)
    enriched_summary = format_playlist_summary(
        dj_rationale, prompt=prompt, duration_minutes=total_mins, curator_model="smart_local",
    )

    # 5. Stage to data/pending_playlist.json
    pending_payload = {
        "title": playlist_title,
        "routine_title": routine_title or detected_routine,
        "rationale": enriched_summary,
        "target_duration_minutes": duration_minutes,
        "duration_minutes": total_mins,
        "track_count": len(tracks),
        "created_at": int(time.time()),
        "generation_time_sec": round(time.time() - start_t, 2),
        "engine": "smart_local", "model": "smart_local", "provider": "smart_local",
        "tracks": tracks,
    }

    if persist_staged:
        envelope = StagedPlaylistEnvelope.from_dict(pending_payload)
        StateRepository().save_staged_playlist(envelope)

    return {
        "success": True,
        "playlist_title": playlist_title,
        "title": playlist_title,
        "routine_title": routine_title or detected_routine,
        "track_count": len(tracks),
        "target_duration_minutes": duration_minutes,
        "duration_minutes": total_mins,
        "dj_rationale": enriched_summary,
        "engine": "smart_local",
        "active_sonic_providers": active_sonic_providers,
        "generation_time_sec": round(time.time() - start_t, 2),
        "staged_file": PENDING_PLAYLIST_JSON,
        "tracks": tracks,
    }


def generate_workout_playlist(
    duration_minutes=45,
    prompt="Upbeat high energy exercise workout",
    routine_title=None,
    curation_mode=None,
    exclude_artists=None,
    curation_method=None,
):
    """
    Convenience wrapper for automated Hevy routine playlist syncs.
    Respects cooldown history and active curation_mode (including Discovery Mode).
    """
    from config import get_config
    try:
        from dj.history import load_dj_history, record_used_tracks
        hist = load_dj_history()
    except Exception:
        hist = {"recent_keys": set(), "recent_signatures": set(), "recent_artists": set()}
        record_used_tracks = None

    effective_mode = (
        curation_mode
        or get_config("DAILY_PULSE_CURATION_MODE", get_config("CURATION_MODE", "balanced"))
        or "balanced"
    ).strip().lower()

    all_exclude_artists = set(hist.get("recent_artists") or set())
    if exclude_artists:
        all_exclude_artists.update(str(a).strip().lower() for a in exclude_artists if a)

    res = generate_local_smart_playlist(
        prompt=prompt,
        duration_minutes=duration_minutes,
        curation_mode=effective_mode,
        exclude_keys=hist.get("recent_keys"),
        exclude_signatures=hist.get("recent_signatures"),
        exclude_artists=all_exclude_artists,
        routine_title=routine_title,
        persist_staged=False,
        curation_method=curation_method,
    )
    return res
