#!/usr/bin/env python3
"""
Standalone Hevy Fitness Integration Bridge for Cadence.
Zero external dependencies (Python stdlib only).
Handles:
  - API key resolution via hevy_client.py (Cadence settings -> env)
  - Direct Hevy v1 REST API client with automatic pagination
  - Stale-While-Revalidate (SWR) disk caching with offline fallback
  - Workout routine duration & muscle group analysis
  - Standalone Hevy status & connection verification
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Optional, Dict, Any, List

import hevy_jellyfin
from core import playlist_classes, servers

from config import (
    APP_SUPPORT_STATE_DIR,
    CACHE_DIR,
    get_config,
    DEFAULT_HEVY_DURATION_PADDING_PCT,
    DEFAULT_HEVY_DURATION_MIN_BUFFER_MINUTES,
    get_hevy_duration_padding_pct,
    set_hevy_duration_padding_pct,
    get_hevy_auto_curate_enabled,
    set_hevy_auto_curate_enabled,
)
from logger import get_logger

logger = get_logger("hevy_bridge", category="HEVY")

from hevy_client import (  # noqa: F401  (re-exported)
    HEVY_API_BASE,
    get_hevy_api_key,
    get_hevy_api_key_info,
    set_hevy_api_key,
    test_hevy_connection,
)

# Cache paths (Cadence local cache only)
HEVY_CACHE_FILE = os.path.join(CACHE_DIR, "hevy_routines_cache.json")
HEVY_FOLDERS_CACHE_FILE = os.path.join(CACHE_DIR, "hevy_folders_cache.json")
HEVY_WORKOUTS_CACHE_FILE = os.path.join(CACHE_DIR, "hevy_workouts_cache.json")
HEVY_SNAPSHOTS_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "hevy_routine_snapshots.json")

from hevy_duration import (  # noqa: F401  (re-exported)
    DEFAULT_REST_SECONDS,
    EXERCISE_TRANSITION_SECONDS,
    MINUTES_REGEX,
    WORK_SECONDS_PER_SET,
    _estimate_duration,
    calculate_padded_workout_duration,
)

def format_hevy_playlist_title(
    routine_title: str,
    engine_prefix: str = "Continuum Fit",
    provider: str = "Hevy",
) -> str:
    """
    Formats a strength routine title into a clean Cadence playlist title.
    Designed to be extensible if additional strength/fitness providers are integrated
    (e.g., provider='Peloton' -> '[Pulse Peloton] - ...').

    Navibeat compatibility invariant:
      Prefix inside `[...]` must contain strictly clean alphanumeric characters and spaces.
      No hyphens, dashes, or slashes inside brackets to prevent breaking folder splitting.

    Examples:
      "[Peloton] 15 min Core Strength (Ben Alldis) strength workout (Core, Cardio)"
        -> "[Pulse Hevy] - Peloton - 15 min Core Strength (Ben Alldis)"
      "[Gym Machine] Post-Op Extremity Bridge (Week 2 Deload - 100% Pin-Selected) strength workout (Back, Shoulders)"
        -> "[Pulse Hevy] - Gym Machine - Post-Op Extremity Bridge (Week 2 Deload - 100% Pin-Selected)"
      "Core Strength & Mobility"
        -> "[Pulse Hevy] - Core Strength & Mobility"
    """
    # Sanitize prefix to strictly alphanumeric characters and spaces
    clean_prefix = re.sub(r"[^\w\s]", "", engine_prefix).strip()
    if not clean_prefix:
        clean_provider = re.sub(r"[^\w\s]", "", provider).strip() or "Hevy"
        clean_prefix = f"Cadence {clean_provider}".strip()

    clean = (routine_title or "").strip()
    if not clean:
        return f"[{clean_prefix}] - Workout Mix"

    # Strip accidental trailing "strength workout (...)" or similar metadata
    clean = re.sub(r"\s+strength workout\s*(\([^)]*\))?", "", clean, flags=re.IGNORECASE).strip()

    # Convert leading [Category] Title or [Category] - Title -> Category - sanitized leaf (max 2 levels)
    m = re.match(r"^\[([^\]]+)\]\s*(?:-\s*)?(.+)$", clean)
    if m:
        category = playlist_classes.sanitize_subfolder(m.group(1))
        rest = playlist_classes.sanitize_segment(m.group(2))
        return f"[{clean_prefix}] - {category} - {rest}"

    return f"[{clean_prefix}] - {playlist_classes.sanitize_segment(clean)}"

# Key resolution, storage and connection test live in hevy_client.py (re-exported here).

def get_hevy_status() -> Dict[str, Any]:
    """Returns comprehensive status of Hevy integration for UI badges."""
    key_info = get_hevy_api_key_info()
    cached = load_cached_routines(max_age=None)
    routine_count = len(cached) if cached else 0

    return {
        "configured": key_info["configured"],
        "source": key_info["source"],
        "key_preview": (key_info["key"][:6] + "...") if key_info["key"] else "",
        "cached_routine_count": routine_count,
        "cache_file": HEVY_CACHE_FILE,
    }

# -----------------------------------------------------------------------------
# 3. Direct API Fetching & Pagination
# -----------------------------------------------------------------------------


# -----------------------------------------------------------------------------
# 4. Caching & Persistence
# -----------------------------------------------------------------------------


# -----------------------------------------------------------------------------
# 5. Metadata Inference & Unified Extraction
# -----------------------------------------------------------------------------

def _infer_muscles(exercises: List[Any], title: str = "") -> List[str]:
    combined_text = (title + " " + " ".join(
        (ex.get("title") or ex.get("name") or "") for ex in exercises if isinstance(ex, dict)
    )).lower()

    keyword_map = [
        ("Chest", ["chest", "bench", "pec", "push-up", "pushup", "dip", "fly"]),
        ("Back", ["back", "row", "lat", "pulldown", "pull-up", "pullup", "chin-up", "deadlift"]),
        ("Shoulders", ["shoulder", "overhead", "lateral raise", "deltoid", "arnold", "military", "shrug"]),
        ("Arms", ["bicep", "tricep", "curl", "extension", "preacher", "skullcrusher", "pushdown"]),
        ("Legs", ["squat", "leg", "lunge", "calf", "calves", "hamstring", "quad", "glute", "rdl", "hip thrust"]),
        ("Core", ["core", "ab", "crunch", "plank", "sit-up", "twist", "woodchop", "side bend"]),
        ("Cardio", ["run", "row", "bike", "cycle", "treadmill", "elliptical", "hiit", "cardio"]),
    ]

    muscles = []
    for label, keywords in keyword_map:
        if any(kw in combined_text for kw in keywords):
            muscles.append(label)

    if not muscles:
        t_low = title.lower()
        if "upper" in t_low:
            muscles = ["Chest", "Back", "Arms"]
        elif "lower" in t_low or "leg" in t_low or "posterior" in t_low:
            muscles = ["Legs", "Core"]
        elif "full" in t_low:
            muscles = ["Full Body"]
        elif "core" in t_low:
            muscles = ["Core"]
        else:
            muscles = ["Strength"]

    return muscles

def _build_exercise_details(exercises: List[Any]) -> List[Dict[str, Any]]:
    details = []
    for idx, ex in enumerate(exercises or []):
        if not isinstance(ex, dict):
            continue
        title = (ex.get("title") or ex.get("name") or "").strip()
        if not title:
            continue
        sets_out = []
        for s_idx, s in enumerate(ex.get("sets") or []):
            if not isinstance(s, dict):
                continue
            w_kg = s.get("weight_kg")
            w_lbs = round(float(w_kg) * 2.20462262, 1) if isinstance(w_kg, (int, float)) else None
            sets_out.append({
                "index": int(s.get("index") if s.get("index") is not None else s_idx),
                "type": str(s.get("type") or "normal"),
                "weight_kg": w_kg if isinstance(w_kg, (int, float)) else None,
                "weight_lbs": w_lbs,
                "reps": s.get("reps"),
                "duration_seconds": s.get("duration_seconds"),
                "distance_meters": s.get("distance_meters"),
            })
        sup_raw = ex.get("superset_id")
        details.append({
            "index": int(ex.get("index") if ex.get("index") is not None else idx),
            "title": title,
            "notes": str(ex.get("notes") or "").strip(),
            "superset_id": int(sup_raw) if isinstance(sup_raw, int) else None,
            "rest_seconds": int(ex.get("rest_seconds") or 0),
            "sets": sets_out,
        })
    return details


def compute_routine_content_hash(routine: Dict[str, Any]) -> str:
    """Computes a deterministic SHA-256 content fingerprint of a Hevy routine."""
    title = str(routine.get("title") or "").strip().lower()
    exercises = routine.get("exercises") or []
    norm_exercises = []
    for ex in exercises:
        if isinstance(ex, dict):
            tid = str(ex.get("exercise_template_id") or ex.get("id") or ex.get("title") or "")
            sets = ex.get("sets", [])
            num_sets = len(sets) if isinstance(sets, list) else 3
            rest = int(ex.get("rest_seconds") or 60)
            norm_exercises.append({"id": tid, "sets": num_sets, "rest": rest})
        elif isinstance(ex, str):
            norm_exercises.append({"id": ex, "sets": 3, "rest": 60})
    payload = {
        "title": title,
        "exercises": norm_exercises,
        "notes": str(routine.get("notes") or "").strip(),
    }
    raw = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _merge_routine_revision(existing: Dict[str, Any], candidate: Dict[str, Any]) -> Dict[str, Any]:
    """
    Arbitrates between two Hevy routines sharing the same normalized title.
    Selects the newest revision's exercises, duration, and timestamps, while
    preserving all historical routine UUIDs and fallback folder metadata.
    """
    ex_ts = str(existing.get("updated_at") or existing.get("created_at") or "")
    ca_ts = str(candidate.get("updated_at") or candidate.get("created_at") or "")

    alias_ids = list(dict.fromkeys(
        (existing.get("alias_ids") or [existing.get("id")]) +
        (candidate.get("alias_ids") or [candidate.get("id")])
    ))

    if ca_ts >= ex_ts:
        winner, older = dict(candidate), existing
    else:
        winner, older = dict(existing), candidate

    winner["alias_ids"] = [aid for aid in alias_ids if aid]

    # Preserve folder metadata if newer revision has none
    if not winner.get("folder_id") and older.get("folder_id"):
        winner["folder_id"] = older["folder_id"]
        winner["folder_name"] = older.get("folder_name", "")

    # Preserve workout logs if newer revision has 0 logged workouts
    if not winner.get("last_performed_at") and older.get("last_performed_at"):
        winner["last_performed_at"] = older["last_performed_at"]
    winner["times_completed"] = max(
        int(winner.get("times_completed") or 0),
        int(older.get("times_completed") or 0),
    )
    return winner

# -----------------------------------------------------------------------------
# 6. Public Catalog Endpoint (Sorted Alphabetically)
# -----------------------------------------------------------------------------

def get_all_hevy_routines(force_refresh: bool = False) -> List[Dict[str, Any]]:
    """
    Returns the complete list of unique Hevy workout routines.
    Hierarchy:
      1. Live Hevy API (if API key is configured & force_refresh or cache miss)
      2. Local SWR Cache (~/Library/Application Support/Cadence/cache/hevy_routines_cache.json)
      3. Equilibrium iCloud Drive Cache (~/.../Equilibrium/data/hevy_routines_cache.json)
      4. Stale Cache / Historical Workout Templates (infinite TTL fallback when API key is missing)
      5. Empty list [] (graceful degradation: hides Hevy UI without errors)
    """
    raw_routines = []
    api_key = get_hevy_api_key()

    # 1. If API key exists and not forcing refresh, check fresh cache first
    if api_key and not force_refresh:
        cached = load_cached_routines(max_age=1800)
        if cached is not None:
            raw_routines = cached

    # 2. Fetch live from API if key is present and cache miss/forced
    if api_key and raw_routines == [] and (force_refresh or load_cached_routines(max_age=1800) is None):
        try:
            fetched = fetch_routines_from_api(api_key)
            if fetched:
                raw_routines = fetched
                save_routines_cache(fetched)
        except Exception as e:
            logger.warn(f"Live Hevy fetch failed: {e}")

    # 3. If no API key is configured or live API failed, load from local or iCloud cache indefinitely (max_age=None)
    if not raw_routines:
        stale = load_cached_routines(max_age=None)
        if stale:
            raw_routines = stale

    if not raw_routines:
        return []

    folders = get_hevy_routine_folders(force_refresh=force_refresh)
    folder_map = {f.get("id"): (f.get("title") or "").strip() for f in folders if f.get("id") is not None}

    routines_by_title: Dict[str, Dict[str, Any]] = {}

    # Process programmed templates
    for r in raw_routines:
        if not isinstance(r, dict):
            continue
        title = (r.get("title") or r.get("name") or "").strip()
        if not title:
            continue

        exercises = r.get("exercises", [])
        ex_titles = [(ex.get("title") or ex.get("name") or "") for ex in exercises if isinstance(ex, dict) and (ex.get("title") or ex.get("name"))]
        duration = _estimate_duration(title, exercises, default=45)
        muscles = _infer_muscles(exercises, title=title)
        folder_id = r.get("folder_id")
        folder_name = folder_map.get(folder_id) if folder_id is not None else None

        # Extract leading bracket tag (e.g. "[Home DB] Upper Body" -> "Home DB")
        category_tag = ""
        m_tag = re.match(r"^\[([^\]]+)\]", title)
        if m_tag:
            category_tag = m_tag.group(1).strip()

        pad_pct = get_hevy_duration_padding_pct()
        padded_dur = calculate_padded_workout_duration(duration, padding_pct=pad_pct)
        r_id = r.get("id") or r.get("routine_id") or f"hevy_{len(routines_by_title)}"
        r_entry = {
            "id": r_id,
            "title": title,
            "folder_id": folder_id,
            "folder_name": folder_name or ("Unassigned" if folder_id is None else f"Folder {folder_id}"),
            "category_tag": category_tag,
            "duration_minutes": duration,
            "padded_duration_minutes": padded_dur,
            "padding_pct": pad_pct,
            "discipline": "Strength",
            "difficulty": 3.5,
            "muscle_summary": ", ".join(muscles[:4]) if muscles else "Strength",
            "exercises": ex_titles,
            "exercise_details": _build_exercise_details(exercises),
            "updated_at": r.get("updated_at") or r.get("created_at") or "",
            "created_at": r.get("created_at") or "",
            "last_performed_at": "",
            "times_completed": 0,
            "source": "hevy_api",
            "alias_ids": [r_id] if r_id else [],
        }

        t_key = title.lower()
        if t_key in routines_by_title:
            routines_by_title[t_key] = _merge_routine_revision(routines_by_title[t_key], r_entry)
        else:
            routines_by_title[t_key] = r_entry

    # Fetch/load logged workouts to populate last_performed_at and times_completed
    recent_workouts = get_recent_hevy_workouts(force_refresh=force_refresh)
    # Also incorporate workouts from fallback file if available
    for p in [HEVY_WORKOUTS_CACHE_FILE]:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    cached_w = json.load(f)
                if isinstance(cached_w, list):
                    existing_w_ids = {str(w.get("id")) for w in recent_workouts if isinstance(w, dict) and w.get("id")}
                    for cw in cached_w:
                        if isinstance(cw, dict) and str(cw.get("id")) not in existing_w_ids:
                            recent_workouts.append(cw)
            except Exception:
                pass

    # Build workout performance map by routine_id and normalized title
    workouts_by_routine_id: Dict[str, List[Dict[str, Any]]] = {}
    workouts_by_norm_title: Dict[str, List[Dict[str, Any]]] = {}

    for w in recent_workouts:
        if not isinstance(w, dict):
            continue
        w_rid = str(w.get("routine_id") or "").strip()
        w_title = (w.get("title") or "").strip()
        w_norm = _norm_routine_key(w_title)
        if w_rid:
            workouts_by_routine_id.setdefault(w_rid, []).append(w)
        if w_norm:
            workouts_by_norm_title.setdefault(w_norm, []).append(w)

    for key, r_item in routines_by_title.items():
        r_id = str(r_item.get("id") or "").strip()
        r_norm = _norm_routine_key(r_item.get("title") or "")
        matched_w = list(workouts_by_routine_id.get(r_id, []))
        
        # Also match workouts logged under historical revision UUIDs
        for aid in r_item.get("alias_ids", []):
            if str(aid) != r_id:
                for w in workouts_by_routine_id.get(str(aid), []):
                    if str(w.get("id")) not in {str(mw.get("id")) for mw in matched_w if mw.get("id")}:
                        matched_w.append(w)

        # Add matches by normalized title if not already included
        seen_w_ids = {str(w.get("id")) for w in matched_w if w.get("id")}
        for w in workouts_by_norm_title.get(r_norm, []):
            if str(w.get("id")) not in seen_w_ids:
                matched_w.append(w)

        if matched_w:
            matched_w.sort(key=lambda x: _parse_iso_ts(x.get("start_time") or x.get("created_at")), reverse=True)
            latest = matched_w[0]
            r_item["last_performed_at"] = latest.get("start_time") or latest.get("created_at") or ""
            r_item["times_completed"] = len(matched_w)

    # Supplement with historical workout cache for any unlisted custom workouts
    known_routine_ids = {str(aid) for r in routines_by_title.values() for aid in ([r.get("id")] + list(r.get("alias_ids") or [])) if aid}
    for w in recent_workouts:
        if not isinstance(w, dict):
            continue
        w_rid = w.get("routine_id")
        if w_rid and str(w_rid) in known_routine_ids:
            continue
        title = (w.get("title") or "").strip()
        if not title:
            continue
        key = title.lower()

        exercises = w.get("exercises", [])
        ex_titles = [(ex.get("title") or ex.get("name") or "") for ex in exercises if isinstance(ex, dict) and (ex.get("title") or ex.get("name"))]
        duration = _estimate_duration(title, exercises, start_time=w.get("start_time"), end_time=w.get("end_time"), default=45)
        muscles = _infer_muscles(exercises, title=title)
        category_tag = ""
        m_tag = re.match(r"^\[([^\]]+)\]", title)
        if m_tag:
            category_tag = m_tag.group(1).strip()

        if key not in routines_by_title:
            pad_pct = get_hevy_duration_padding_pct()
            padded_dur = calculate_padded_workout_duration(duration, padding_pct=pad_pct)
            routines_by_title[key] = {
                "id": w.get("routine_id") or w.get("id") or f"hevy_log_{len(routines_by_title)}",
                "title": title,
                "folder_id": None,
                "folder_name": "Unassigned",
                "category_tag": category_tag,
                "duration_minutes": duration,
                "padded_duration_minutes": padded_dur,
                "padding_pct": pad_pct,
                "discipline": "Strength",
                "difficulty": 3.5,
                "muscle_summary": ", ".join(muscles[:4]) if muscles else "Strength",
                "exercises": ex_titles,
                "exercise_details": _build_exercise_details(exercises),
                "updated_at": w.get("end_time") or w.get("start_time") or "",
                "created_at": w.get("start_time") or "",
                "last_performed_at": w.get("start_time") or "",
                "times_completed": 1,
                "source": "workout_history",
            }
        elif routines_by_title[key].get("source") == "workout_history":
            ex_e = routines_by_title[key]
            ex_e["times_completed"] = int(ex_e.get("times_completed") or 1) + 1
            if _parse_iso_ts(w.get("start_time")) > _parse_iso_ts(ex_e.get("last_performed_at")):
                ex_e["last_performed_at"] = w.get("start_time") or ""
            if duration:
                ex_e["duration_minutes"] = duration
        elif duration and routines_by_title[key].get("source") != "hevy_api":
            routines_by_title[key]["duration_minutes"] = duration

    sorted_list = sorted(
        routines_by_title.values(),
        key=lambda r: (r["title"].lower(), r["title"])
    )
    return enrich_routines_with_sync_status(sorted_list)


def recommend_vibe_for_routine(
    routine_title: str,
    exercises: Optional[List[Any]] = None,
    muscle_summary: str = "",
) -> Dict[str, str]:
    """
    Intelligently maps a Hevy routine to the ideal Vibe Archetype based on its title,
    exercises, and muscle focus.
    """
    t_clean = (routine_title or "").strip().lower()
    m_clean = (muscle_summary or "").strip().lower()

    ex_names = []
    if exercises:
        for ex in exercises:
            if isinstance(ex, dict):
                ex_names.append(str(ex.get("title") or ex.get("name") or "").lower())
            elif isinstance(ex, str):
                ex_names.append(ex.lower())
    ex_text = " ".join(ex_names)
    full_text = f"{t_clean} {m_clean} {ex_text}"

    # 1. Restorative / Deload / Mobility
    if any(k in full_text for k in ["deload", "recovery", "post-op", "mobility", "stretch", "rehab", "yoga", "walk"]):
        return {
            "vibe_key": "low_tide_recovery",
            "vibe_name": "Low-Tide Recovery",
            "category": "Restorative",
            "reason": "Steady, restorative pacing for deload, stretch, or recovery sessions.",
        }

    # 2. Cardio / Spin / HIIT / Peloton
    if any(k in full_text for k in ["cardio", "peloton", "spin", "bike", "run", "sprint", "interval", "hiit", "rower", "rowing"]):
        return {
            "vibe_key": "cadence_tempo",
            "vibe_name": "Cadence Tempo",
            "category": "Athletic",
            "reason": "Quantized, high-cadence driving tempo for cardio and interval pacing.",
        }

    # 3. High-Intensity Conditioning / Abs / Core
    if any(k in full_text for k in ["core", "abs", "ignition", "conditioning", "plyo", "kettlebell"]):
        return {
            "vibe_key": "kinetic_ignition",
            "vibe_name": "Kinetic Ignition",
            "category": "Athletic",
            "reason": "Punchy, high-energy electronic and breakbeat momentum for core & conditioning.",
        }

    # 4. Heavy Strength / Power / Barbell / Compound
    if any(k in full_text for k in ["heavy", "iron", "barbell", "power", "deadlift", "squat", "bench press", "overhead press", "strength"]):
        return {
            "vibe_key": "heavy_iron",
            "vibe_name": "Heavy Iron",
            "category": "Athletic",
            "reason": "Hard-hitting guitar riffs and driving percussion for heavy barbell lifts.",
        }

    # 5. Isolation / Hypertrophy / Cables / Mind-Muscle
    if any(k in full_text for k in ["cable", "curl", "arms", "bicep", "tricep", "shoulders", "isolation", "hypertrophy", "pump"]):
        return {
            "vibe_key": "flow_state_focus",
            "vibe_name": "Flow-State Focus",
            "category": "Cognitive",
            "reason": "Deep, hypnotic groove with minimal vocal distraction for isolation mind-muscle connection.",
        }

    # Default Athletic Vibe
    return {
        "vibe_key": "heavy_iron",
        "vibe_name": "Heavy Iron",
        "category": "Athletic",
        "reason": "Driving rhythm and athletic momentum for strength and workout focus.",
    }


def enrich_routines_with_sync_status(
    routines: List[Dict[str, Any]],
    snapshot_path: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Enriches Hevy routines with their playlist sync status across all enabled music servers
    (Plex, Navidrome):
      - 'synced': An active playlist exists on a configured server and routine has not been modified since.
      - 'changed': Routine exercises, duration, or PRs updated in Hevy after playlist creation.
      - 'new': No playlist has been curated for this routine yet.
    """
    active = servers.enabled_servers(get_config)
    enable_plex, enable_nav = "plex" in active, "navidrome" in active
    ai_pls: List[Dict[str, Any]] = []

    # 1. Ingest Plex playlists
    if enable_plex:
        try:
            import plex_client
            plex_res = plex_client.list_ai_playlists()
            if plex_res.get("success"):
                for pl in plex_res.get("playlists", []):
                    entry = dict(pl)
                    entry["destinations"] = ["plex"]
                    entry["plex_rating_key"] = pl.get("rating_key")
                    entry["plex_web_url"] = pl.get("web_url", "")
                    ai_pls.append(entry)
        except Exception:
            pass

    # 2. Ingest Navidrome playlists
    if enable_nav:
        try:
            import navidrome_client
            nav_res = navidrome_client.list_navidrome_pulse_playlists()
            if nav_res.get("success"):
                for pl in nav_res.get("playlists", []):
                    norm_t = re.sub(r"[^\w]", "", (pl.get("title") or "").lower())
                    match = next((e for e in ai_pls if re.sub(r"[^\w]", "", (e.get("title") or "").lower()) == norm_t), None)
                    if match:
                        if "navidrome" not in match["destinations"]:
                            match["destinations"].append("navidrome")
                        match["navidrome_id"] = pl.get("rating_key")
                        match["navidrome_web_url"] = pl.get("web_url", "")
                        if not match.get("web_url"):
                            match["web_url"] = pl.get("web_url", "")
                    else:
                        entry = dict(pl)
                        entry["destinations"] = ["navidrome"]
                        entry["navidrome_id"] = pl.get("rating_key")
                        entry["navidrome_web_url"] = pl.get("web_url", "")
                        ai_pls.append(entry)
        except Exception:
            pass

    if "jellyfin" in active:
        hevy_jellyfin.merge_playlists(ai_pls)

    snapshots = load_routine_snapshots(snapshot_path)

    enriched = []
    for r in routines:
        item = dict(r)
        title = (item.get("title") or "").strip()
        norm_title = _norm_routine_key(title)
        r_id = str(item.get("id") or "")
        item["recommended_vibe"] = recommend_vibe_for_routine(
            title, item.get("exercises"), item.get("muscle_summary", "")
        )
        matched_pl = None

        for pl in ai_pls:
            pl_title = (pl.get("title") or "").strip()
            pl_suffix = pl_title.split(" - ", 1)[-1] if " - " in pl_title else pl_title
            pl_norm = _norm_routine_key(pl_suffix)
            pl_summary = (pl.get("summary") or "").lower()
            if (norm_title and pl_norm == norm_title) or f"source: hevy routine • {title.lower()}" in pl_summary:
                matched_pl = pl
                break

        r_updated_epoch = _parse_iso_ts(item.get("updated_at"))
        prev_snap = snapshots.get(f"id:{r_id}") or snapshots.get(norm_title)
        if not prev_snap:
            for aid in item.get("alias_ids", []):
                if f"id:{aid}" in snapshots:
                    prev_snap = snapshots[f"id:{aid}"]
                    break

        if matched_pl:
            pl_epoch = float(matched_pl.get("updated_at") or matched_pl.get("added_at") or (prev_snap or {}).get("pushed_at") or 0)
            item["existing_playlist_title"] = matched_pl.get("title", "")
            item["existing_playlist_id"] = str(matched_pl.get("rating_key") or matched_pl.get("plex_rating_key") or matched_pl.get("navidrome_id") or "")
            item["existing_playlist_web_url"] = str(matched_pl.get("web_url") or "")
            item["plex_web_url"] = str(matched_pl.get("plex_web_url") or "")
            item["navidrome_web_url"] = str(matched_pl.get("navidrome_web_url") or "")
            item["jellyfin_web_url"] = str(matched_pl.get("jellyfin_web_url") or "")
            item["destinations"] = list(matched_pl.get("destinations") or ["plex"])
            item["existing_playlist_duration_ms"] = int(matched_pl.get("duration_ms") or 0)
            item["playlist_pushed_at"] = int(pl_epoch)

            snap_changed = False
            if prev_snap:
                snap_ex = [str(e).strip().lower() for e in (prev_snap.get("exercises") or [])]
                curr_ex = [str(e).strip().lower() for e in (item.get("exercises") or [])]
                if snap_ex and curr_ex and snap_ex != curr_ex:
                    snap_changed = True
                elif prev_snap.get("duration_minutes") and int(prev_snap["duration_minutes"]) != int(item.get("duration_minutes") or 0):
                    snap_changed = True

            # Buffer of 120s to prevent clock drift false positives
            if r_updated_epoch > (pl_epoch + 120.0) or snap_changed:
                item["sync_status"] = "changed"
                item["sync_label"] = "Routine Changed"
                item["has_update_delta"] = True
            else:
                item["sync_status"] = "synced"
                item["sync_label"] = "Synced"
                item["has_update_delta"] = False

            item["routine_delta"] = compute_routine_delta(item, previous_snapshot=prev_snap, existing_playlist=matched_pl)
        else:
            item["sync_status"] = "new"
            item["sync_label"] = "New"
            item["has_update_delta"] = False
            item["existing_playlist_title"] = ""
            item["existing_playlist_id"] = ""
            item["existing_playlist_web_url"] = ""
            item["plex_web_url"] = ""
            item["navidrome_web_url"] = ""
            item["destinations"] = []
            item["existing_playlist_duration_ms"] = 0
            item["playlist_pushed_at"] = 0
            if prev_snap:
                item["routine_delta"] = compute_routine_delta(item, previous_snapshot=prev_snap, existing_playlist=None)

        item["padded_duration_minutes"] = calculate_padded_workout_duration(item.get("duration_minutes", 45))
        item["padding_pct"] = get_hevy_duration_padding_pct()
        item["content_hash"] = compute_routine_content_hash(item)

        enriched.append(item)

    return enriched


# Re-exported from hevy_snapshots.py so `hevy_bridge.<name>` keeps working (bottom import on purpose: hevy_snapshots imports this module).
from hevy_snapshots import (  # noqa: E402
    _parse_iso_ts,
    _norm_routine_key,
    load_routine_snapshots,
    save_routine_snapshot,
    compute_routine_delta,
    get_routine_context_and_delta,
)

# Re-exported from hevy_cache.py so `hevy_bridge.<name>` keeps working (bottom import on purpose: hevy_cache imports this module).
from hevy_cache import (  # noqa: E402
    fetch_routines_from_api,
    fetch_routine_folders_from_api,
    fetch_workouts_from_api,
    save_workouts_cache,
    load_cached_workouts,
    get_recent_hevy_workouts,
    save_folders_cache,
    load_cached_folders,
    get_hevy_routine_folders,
    save_routines_cache,
    load_cached_routines,
)

# Re-exported from hevy_playlists.py so `hevy_bridge.<name>` keeps working (bottom import on purpose: hevy_playlists imports this module).
from hevy_playlists import (  # noqa: E402
    build_hevy_curation_prompt,
    curate_and_push_hevy_routine,
    delete_routine_playlist,
)

# Re-exported from hevy_sync.py so `hevy_bridge.<name>` keeps working (bottom import on purpose: hevy_sync imports this module).
from hevy_sync import (  # noqa: E402
    detect_routine_lifecycle_events,
    auto_sync_hevy_events,
    get_hevy_sync_metadata,
)

def get_today_workout_alignment(dt: Optional[datetime] = None, readiness_ctx: Optional[dict] = None) -> Dict[str, Any]:
    """Compatibility wrapper delegating to hevy_alignment."""
    import hevy_alignment
    return hevy_alignment.get_today_workout_alignment(dt=dt, readiness_ctx=readiness_ctx)
