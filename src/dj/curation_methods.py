"""
src/dj/curation_methods.py
Unified Curation Method Registry & Execution Strategies for AI Playlists, Daily Cadence,
and Cadence Fit. Orthogonal to familiarity (`Balanced / Crowd Pleasers / Deep Cuts`)
and cohesion (`loose / balanced / tight`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set, Tuple

import config
from config import DB_PATH, get_config
import library_db
from logger import get_logger
from dj import bass_curation, method_rotation, track_filters

logger = get_logger("curation_methods", category="AI")


@dataclass(frozen=True)
class CurationMethodSpec:
    id: str
    label: str
    short_desc: str
    domain: str  # "ai" | "daily" | "fit"


AI_METHODS: Tuple[CurationMethodSpec, ...] = (
    CurationMethodSpec("adaptive", "Adaptive AI Movements",
        "Prompt taxonomy, Sonic Map neighbourhoods, and AI movement sequencing.", "ai"),
    CurationMethodSpec("sonic_chain", "Sonic Chain / Radio Drift",
        "Locks onto 1–3 high-fit seeds and chains tight acoustic neighbours.", "ai"),
    CurationMethodSpec("hyperbolic", "Hyperbolic Bridge",
        "Bridges familiar roots toward deeper catalog niche twins via AudioMuse/graph.", "ai"),
    CurationMethodSpec("album_vault", "Album Cuts & Vault Gems",
        "Favours studio album deep cuts, critic ratings, and avoids greatest hits.", "ai"),
    CurationMethodSpec("flow_instrumental", "Instrumental & Flow-Safe",
        "Steers toward lyric-light tracks, wider dynamic range, and steady transitions.", "ai"),
    CurationMethodSpec("external_radar", "External Radar Hybrid",
        "Pulls ListenBrainz loved/CF picks and multi-source similarity twins in your library.", "ai"),
    CurationMethodSpec("bass_showcase", "Bass Showcase (Sub + Punch + Dynamics)",
        "Targets deep sub-bass extension, tight mid-bass punch, bass texture, and wide dynamic headroom.", "ai"),
    CurationMethodSpec("beatmatch_local", "DJ Beatmatch (Instant)",
        "Zero-LLM BPM & Camelot harmonic chaining across your Sonic Graph.", "ai"),
    CurationMethodSpec("rotate", "AI Rotate",
        "Rotates across AI curation methods automatically using outcome-weighted rotation.", "ai"),
)

AI_ROTATION_ORDER: Tuple[str, ...] = (
    "adaptive", "sonic_chain", "hyperbolic", "album_vault",
    "flow_instrumental", "external_radar", "bass_showcase",
)

DAILY_METHODS: Tuple[CurationMethodSpec, ...] = (
    CurationMethodSpec("context_archetype", "Context Archetype (Default)",
        "Weather, autonomic readiness, workout timing, and circadian dayparts.", "daily"),
    CurationMethodSpec("circadian_mirror", "Circadian Habit Mirror",
        "Mirrors what you organically play around this hour (+/- 2h), tuned by readiness.", "daily"),
    CurationMethodSpec("picks_hybrid", "Pick-of-the-Day Hybrid",
        "Anchors today's mix on the top-fit Cadence Pick genre for current conditions.", "daily"),
    CurationMethodSpec("sonic_drift", "Acoustic Texture Drift",
        "Starts from CLAP texture + a recent unskipped track and drifts by sonic similarity.", "daily"),
    CurationMethodSpec("bass_showcase", "Bass Showcase (Low-End Dynamics)",
        "Curates a low-end audiophile showcase across sub-bass, punch, bass texture, and warm grooves.", "daily"),
    CurationMethodSpec("rotate", "Smart Rotate",
        "Rotates across daily curation methods automatically so steady weeks never repeat.", "daily"),
)

FIT_METHODS: Tuple[CurationMethodSpec, ...] = (
    CurationMethodSpec("auto_routine", "Auto by Routine Profile",
        "Picks Deload Flow, Interval Surge, Pyramid Ramp, or Plateau from workout & readiness.", "fit"),
    CurationMethodSpec("plateau", "Sustained Plateau",
        "Steady high-drive plateau from warmup through the final track with zero dips.", "fit"),
    CurationMethodSpec("interval_wave", "Interval / Wave Surge",
        "Alternating peak surge blocks and active-recovery grooves for HIIT/supersets/core.", "fit"),
    CurationMethodSpec("pyramid_ramp", "Progressive Pyramid Ramp",
        "Gradual energy climb saving peak anthems and 4★+ lifters for the final third.", "fit"),
    CurationMethodSpec("deload_flow", "Deload & Mobility Flow",
        "Smooth rhythmic groove with gentler dynamics; avoids harsh compressed spikes.", "fit"),
    CurationMethodSpec("fast_relay", "Fast Gym Relay (Offline)",
        "Zero-LLM instant mix built from your Fit genres, Sonic Graph, and LUFS energy floor.", "fit"),
    CurationMethodSpec("beatmatch_relay", "DJ Beatmatch (Instant)",
        "Zero-LLM workout BPM & Camelot beatmatching tailored to your routine.", "fit"),
    CurationMethodSpec("rotate", "Rotate Workout Methods",
        "Cycles Plateau, Interval Wave, and Pyramid Ramp across sessions (auto-safe on Recovery).", "fit"),
)

VALID_AI_METHODS: Set[str] = {m.id for m in AI_METHODS}
VALID_DAILY_METHODS: Set[str] = {m.id for m in DAILY_METHODS}
VALID_FIT_METHODS: Set[str] = {m.id for m in FIT_METHODS}

_COMPILATION_RE = ("greatest hits", "best of", "anthology", "essential", "collection")


def get_method_spec(method_id: str, domain: str = "ai") -> CurationMethodSpec:
    table = {"ai": AI_METHODS, "daily": DAILY_METHODS, "fit": FIT_METHODS}.get(domain, AI_METHODS)
    clean = str(method_id or "").strip().lower()
    for spec in table:
        if spec.id == clean:
            return spec
    return table[0]


def resolve_ai_method(explicit: Optional[str] = None) -> str:
    raw = (explicit or get_config("CURATION_METHOD", getattr(config, "CURATION_METHOD", "adaptive")) or "adaptive")
    clean = str(raw).strip().lower()
    return clean if clean in VALID_AI_METHODS else "adaptive"


def resolve_ai_method_with_rotation(
    explicit: Optional[str] = None,
    state_path: str = method_rotation.AI_METHOD_STATE_FILE,
) -> Tuple[str, str, str]:
    clean = resolve_ai_method(explicit)
    if clean != "rotate":
        return clean, clean, ""
    recent = method_rotation.load_recent_methods(state_path)
    picked, _scores, reason = method_rotation.pick_weighted_method(
        AI_ROTATION_ORDER, recent, daypart=method_rotation.current_daypart()
    )
    return "rotate", (picked or "adaptive"), reason


def record_ai_method_used(resolved: str, path: str = method_rotation.AI_METHOD_STATE_FILE) -> None:
    method_rotation.record_method_used(resolved, path)


def _is_compilation_row(track: Dict[str, Any]) -> bool:
    fmt = str(track.get("release_format") or "").strip().lower()
    if fmt == "compilation":
        return True
    alb = str(track.get("album") or "").strip().lower()
    return any(kw in alb for kw in _COMPILATION_RE)


def _fetch_tracks_by_keys(
    keys: List[int],
    exclude_keys: Set[int],
    db_path: Optional[str],
    exclude_signatures: Optional[Set[str]] = None,
    exclude_artists: Optional[Set[str]] = None,
    excluded_genres: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    wanted = [int(k) for k in keys if k and int(k) not in exclude_keys]
    if not wanted:
        return []
    path = db_path or config.get_active_db_path() or DB_PATH
    ex_sigs = {str(s).strip().lower() for s in (exclude_signatures or ()) if s}
    ex_arts = {str(a).strip().lower() for a in (exclude_artists or ()) if a}
    ex_genres = [str(g).strip().lower() for g in (excluded_genres or ()) if g and str(g).strip()]
    out: List[Dict[str, Any]] = []
    for rk in wanted:
        row = library_db.get_track_by_rating_key(rk, db_path=path)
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
        if track_filters.is_instrumental_excluded(row, excluded_genres=ex_genres):
            continue
        out.append(dict(row))
    return out


def enrich_and_steer_candidates(
    candidates: List[Dict[str, Any]],
    method: str,
    prompt: str = "",
    taxonomy: Optional[Dict[str, Any]] = None,
    summary: Optional[Dict[str, Any]] = None,
    exclude_keys: Optional[Set[int]] = None,
    db_path: Optional[str] = None,
    exclude_signatures: Optional[Set[str]] = None,
    exclude_artists: Optional[Set[str]] = None,
    excluded_genres: Optional[List[str]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """
    Applies strategy-specific filtering, injection, and `method_boost` scoring signals to `candidates`
    before `pool_rank` + `movements` run. Preserves a safe candidate floor so pools never empty.
    """
    clean = resolve_ai_method(method)
    if clean == "adaptive" or not candidates:
        return candidates, []

    exclude = set(exclude_keys or ())
    notes: List[str] = []
    by_key: Dict[int, Dict[str, Any]] = {
        int(t["rating_key"]): t for t in candidates if t.get("rating_key") is not None
    }
    pool = list(candidates)

    if clean == "album_vault":
        studio = [t for t in pool if not _is_compilation_row(t)]
        if len(studio) >= 40:
            dropped = len(pool) - len(studio)
            pool = studio
            if dropped:
                notes.append(f"Album Vault: excluded {dropped} compilation/best-of tracks")
        for t in pool:
            dc = float(t.get("deep_cut_score") or 0.0)
            cr = float(t.get("album_critic_rating") or 0.0)
            plays = float(t.get("organic_plays") or t.get("view_count") or 0.0)
            boost = (2.4 * min(1.0, dc)) + (0.15 * min(10.0, cr)) - (0.35 if plays >= 10 else 0.0)
            t["method_boost"] = round(float(t.get("method_boost") or 0.0) + boost, 3)
        notes.append("Album Vault: boosted deep_cut_score and studio album critic ratings")

    elif clean == "flow_instrumental":
        no_lyrics = [t for t in pool if int(t.get("has_synced_lyrics") or 0) == 0]
        if len(no_lyrics) >= 35:
            notes.append(f"Flow-Safe: prioritized {len(no_lyrics)} non-synced-lyric tracks")
            pool = no_lyrics
        for t in pool:
            lra = t.get("lra_lu")
            lufs = t.get("loudness_lufs")
            boost = 1.5 if int(t.get("has_synced_lyrics") or 0) == 0 else -1.5
            if lra is not None and float(lra) >= 6.0:
                boost += 1.0
            if lufs is not None and float(lufs) <= -11.0:
                boost += 0.6
            t["method_boost"] = round(float(t.get("method_boost") or 0.0) + boost, 3)
        notes.append("Flow-Safe: weighted dynamic headroom (LRA >= 6 LU) and calmer LUFS")

    elif clean == "sonic_chain":
        from dj import sonic_graph
        sorted_seeds = sorted(
            pool,
            key=lambda r: (
                1 if r.get("is_pick_seed") else 0,
                float(r.get("clap_similarity") or 0.0),
                float(r.get("affinity_score") or 0.0),
            ),
            reverse=True,
        )[:3]
        added = 0
        boosted = 0
        for seed in sorted_seeds:
            srk = int(seed["rating_key"])
            seed["method_boost"] = round(float(seed.get("method_boost") or 0.0) + 2.5, 3)
            for nrk, dist in sonic_graph.neighbors(srk, limit=45):
                if nrk in exclude:
                    continue
                if nrk in by_key:
                    by_key[nrk]["method_boost"] = round(
                        float(by_key[nrk].get("method_boost") or 0.0) + max(0.5, 2.5 * (1.0 - min(1.0, dist))), 3
                    )
                    boosted += 1
                elif added < 60:
                    extra = _fetch_tracks_by_keys([nrk], exclude, db_path, exclude_signatures, exclude_artists, excluded_genres)
                    for row in extra:
                        row["method_boost"] = round(max(0.5, 2.5 * (1.0 - min(1.0, dist))), 3)
                        pool.append(row)
                        by_key[int(row["rating_key"])] = row
                        added += 1
        notes.append(f"Sonic Chain: anchored {len(sorted_seeds)} seeds, boosted {boosted}, injected {added} close neighbours")

    elif clean == "hyperbolic":
        top_seeds = sorted(
            pool,
            key=lambda r: (float(r.get("clap_similarity") or 0.0), float(r.get("affinity_score") or 0.0)),
            reverse=True,
        )[:2]
        injected = 0
        mode_arg = "niche" if str((taxonomy or {}).get("deep_cuts_requested") or "").lower() == "true" else "roots"
        if getattr(config, "AUDIOMUSE_ENABLED", False):
            try:
                from dj import audiomuse_client
                for seed in top_seeds:
                    items = audiomuse_client.get_hyperbolic_similar(int(seed["rating_key"]), mode=mode_arg, limit=25) or []
                    for it in items:
                        rk_raw = it.get("item_id")
                        if not rk_raw or not str(rk_raw).isdigit():
                            continue
                        rk = int(rk_raw)
                        if rk in exclude:
                            continue
                        if rk in by_key:
                            by_key[rk]["method_boost"] = round(float(by_key[rk].get("method_boost") or 0.0) + 2.2, 3)
                        elif injected < 40:
                            for row in _fetch_tracks_by_keys([rk], exclude, db_path, exclude_signatures, exclude_artists, excluded_genres):
                                row["method_boost"] = 2.2
                                pool.append(row)
                                by_key[rk] = row
                                injected += 1
            except Exception as exc:
                logger.debug(f"[METHODS] Hyperbolic AudioMuse fallback to artist graph: {exc}")
        # Always include artist_similarity multi-source reinforcement as resilient fallback/partner
        from dj import signal_mining
        radar = signal_mining.collect_external_radar_signals(db_path=db_path, max_per_source=25)
        twin_artists = radar.get("radar_artists") or set()
        boosted = 0
        for t in pool:
            if library_db.normalize_artist_name(t.get("artist")) in twin_artists:
                t["method_boost"] = round(float(t.get("method_boost") or 0.0) + 1.5, 3)
                boosted += 1
        notes.append(f"Hyperbolic Bridge ({mode_arg}): injected {injected} AudioMuse hits, reinforced {boosted} graph twins")

    elif clean == "external_radar":
        from dj import signal_mining
        radar = signal_mining.collect_external_radar_signals(db_path=db_path)
        loved = radar["loved_keys"]
        cf_keys = radar["cf_keys"]
        artists = radar["radar_artists"]
        missing_keys = [k for k in (list(loved) + list(cf_keys)) if k not in by_key and k not in exclude][:45]
        injected_rows = _fetch_tracks_by_keys(missing_keys, exclude, db_path, exclude_signatures, exclude_artists, excluded_genres)
        for row in injected_rows:
            rk = int(row["rating_key"])
            by_key[rk] = row
            pool.append(row)
        loved_hits = cf_hits = artist_hits = 0
        for t in pool:
            rk = int(t.get("rating_key") or 0)
            art_norm = library_db.normalize_artist_name(t.get("artist"))
            b = 0.0
            if rk in loved:
                b += 3.0
                loved_hits += 1
            if rk in cf_keys:
                b += 2.2
                cf_hits += 1
            if art_norm in artists:
                b += 1.4
                artist_hits += 1
            if b > 0:
                t["method_boost"] = round(float(t.get("method_boost") or 0.0) + b, 3)
        sources = ", ".join(radar.get("sources_used") or ["local_graph"])
        notes.append(
            f"External Radar ({sources}): +{len(injected_rows)} injected, "
            f"{loved_hits} loved, {cf_hits} CF picks, {artist_hits} similarity artists"
        )

    elif clean == "bass_showcase":
        return bass_curation.steer_bass_showcase(
            pool, by_key, exclude, db_path, exclude_signatures, exclude_artists, excluded_genres,
            fetch_fn=_fetch_tracks_by_keys,
        )

    return pool, notes


def prompt_directive_for_method(method: str) -> str:
    clean = resolve_ai_method(method)
    directives = {
        "sonic_chain": (
            "METHOD (SONIC CHAIN / RADIO DRIFT): Treat track-to-track acoustic continuity as your top priority. "
            "Anchor on the strongest high-fit seeds and step smoothly through neighbouring timbres with minimal genre leaps."
        ),
        "hyperbolic": (
            "METHOD (HYPERBOLIC BRIDGE): Open on grounded, recognizable roots and progressively bridge toward "
            "niche deep-catalog discoveries that share underlying harmonic/textural DNA."
        ),
        "album_vault": (
            "METHOD (ALBUM CUTS & VAULT GEMS): Favour deep studio-album tracks over obvious radio singles or greatest-hits "
            "staples while keeping every transition stylistically coherent."
        ),
        "flow_instrumental": (
            "METHOD (INSTRUMENTAL & FLOW-SAFE): Prioritize non-vocal/low-lyric momentum, steady dynamics, and distraction-free flow "
            "without abrupt vocal or loudness jolts."
        ),
        "external_radar": (
            "METHOD (EXTERNAL RADAR HYBRID): Balance your trusted core favorites with overlooked library gems flagged by "
            "ListenBrainz recommendations, loved history, and multi-source peer similarity."
        ),
        "bass_showcase": bass_curation.BASS_PROMPT_DIRECTIVE,
    }
    return directives.get(clean, "")


def record_method_provenance(
    ledger: Any,
    method: str,
    domain: str = "ai",
    notes: Optional[List[str]] = None,
    resolved_method: Optional[str] = None,
) -> None:
    spec = get_method_spec(resolved_method or method, domain=domain)
    note_lines = [n for n in (notes or []) if n]
    suffix = f" ({resolved_method})" if resolved_method and resolved_method != method else ""
    ledger.record_module(
        module_id="curation_method",
        display_name=f"Curation Method ({spec.label}{suffix})",
        category="strategy",
        status="active",
        input_summary=f"Selected strategy '{method}' in {domain} curation.",
        output_summary=spec.short_desc,
        data_returned="; ".join(note_lines) if note_lines else spec.short_desc,
        metrics=[
            {"label": "Domain", "value": domain},
            {"label": "Method", "value": spec.id},
        ],
    )


_DAILY_METHOD_DISPLAY: Dict[str, Tuple[str, str]] = {
    "context_archetype": (
        "Context Archetype",
        "Matches the music to your sleep and recovery, local weather, workouts, and day of the week.",
    ),
    "circadian_mirror": (
        "Circadian Mirror",
        "Mirrors the artists and moods you naturally play around this hour.",
    ),
    "picks_hybrid": (
        "Picks Hybrid",
        "Starts with your top Cadence Pick genre for today and adjusts energy to how recovered you feel.",
    ),
    "sonic_drift": (
        "Sonic Drift",
        "Picks a recent favorite song and drifts smoothly into similar-sounding tracks.",
    ),
    "bass_showcase": (
        "Bass Showcase",
        "Showcases deep sub-bass extension, tight mid-bass punch, bass texture, and wide dynamic range.",
    ),
}


def format_daily_method_line(resolved_method: str, configured_method: str = "") -> str:
    """Plain-English `• Method:` line appended to Daily Cadence playlist descriptions."""
    res_key = str(resolved_method or "context_archetype").strip().lower()
    cfg_key = str(configured_method or "").strip().lower()
    label, desc = _DAILY_METHOD_DISPLAY.get(res_key, _DAILY_METHOD_DISPLAY["context_archetype"])
    via = " (via Daily Rotate)" if cfg_key == "rotate" else ""
    return f"• Method: {label}{via} — {desc}"
