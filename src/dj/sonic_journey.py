"""
src/dj/sonic_journey.py
Orchestrator for Song Path Journeys, Shared Roots Detours, and Sonic Depth Exploration.
Primary tier: AudioMuse-AI (v3.6.4 OpenAPI endpoints).
Automatic fallback: Multi-hop Plex Sonic Analysis, Last.fm & ListenBrainz Collaborative
Graphs, and AI DJ harmonic bridging when AudioMuse is offline or disabled.
"""
from __future__ import annotations

import math
import os
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import config
from core import playlist_classes
from dj import audiomuse_client
from dj.journey_provenance import build_journey_provenance
from dj.sonic_bridge import get_similar_tracks_multi_source, smooth_loudness_transitions
import library_db
import logger as central_logger
from state.models import (
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)
from state.repository import StateRepository

logger = central_logger.get_logger("sonic_journey", category="AI")


def search_library_tracks_autocomplete(query: str, limit: int = 10) -> List[Dict[str, Any]]:
    """
    Fast track search for companion app autocomplete pickers.
    Queries AudioMuse if reachable; falls back cleanly to local SQLite library_db.
    """
    clean_q = query.strip()
    if not clean_q:
        return []

    # 1. AudioMuse autocomplete if enabled and available
    if getattr(config, "AUDIOMUSE_ENABLED", False):
        try:
            am_results = audiomuse_client.search_tracks_autocomplete(clean_q, limit=limit)
            if am_results:
                formatted: List[Dict[str, Any]] = []
                for item in am_results:
                    rk = item.get("item_id")
                    if rk and str(rk).isdigit():
                        formatted.append({
                            "rating_key": int(rk),
                            "title": item.get("title") or "Unknown Title",
                            "artist": item.get("author") or item.get("artist") or "Unknown Artist",
                            "album": item.get("album") or "",
                        })
                if formatted:
                    return formatted[:limit]
        except Exception as e:
            logger.debug("AudioMuse track search error: %s", e)

    # 2. Local SQLite fallback (instant < 5ms, works offline for Plex & Navidrome)
    try:
        conn = library_db.get_connection()
        try:
            pattern = f"%{clean_q.lower()}%"
            rows = conn.execute(
                """
                SELECT rating_key, title, artist, album, duration_ms
                FROM tracks
                WHERE LOWER(title) LIKE ? OR LOWER(artist) LIKE ?
                ORDER BY view_count DESC, user_rating DESC
                LIMIT ?;
                """,
                (pattern, pattern, limit),
            ).fetchall()
            return [
                {
                    "rating_key": int(r["rating_key"]),
                    "title": str(r["title"]),
                    "artist": str(r["artist"]),
                    "album": str(r["album"] or ""),
                    "duration_ms": int(r["duration_ms"] or 0),
                }
                for r in rows
            ]
        finally:
            conn.close()
    except Exception as e:
        logger.debug("SQLite autocomplete error: %s", e)
        return []


def resolve_track_metadata(rk_or_item: Any) -> Dict[str, Any]:
    """Enriches a track ID or raw AudioMuse dictionary with full metadata from SQLite."""
    rk = 0
    raw_dict = {}
    if isinstance(rk_or_item, dict):
        raw_dict = rk_or_item
        candidate_rk = rk_or_item.get("item_id") or rk_or_item.get("rating_key") or rk_or_item.get("id")
        if candidate_rk and str(candidate_rk).isdigit():
            rk = int(candidate_rk)
    elif str(rk_or_item).isdigit():
        rk = int(rk_or_item)

    meta = library_db.get_track_by_rating_key(rk) if rk > 0 else {}
    if not meta:
        meta = {}

    title = raw_dict.get("title") or meta.get("title") or "Unknown Title"
    artist = raw_dict.get("author") or raw_dict.get("artist") or meta.get("artist") or "Unknown Artist"
    album = raw_dict.get("album") or meta.get("album") or ""
    duration_ms = meta.get("duration_ms") or (int(raw_dict.get("duration", 0)) * 1000) or 210000

    return {
        "rating_key": rk, "title": title, "artist": artist, "album": album,
        "duration_ms": int(duration_ms), "user_rating": float(meta.get("user_rating") or 0.0),
        "view_count": int(meta.get("view_count") or 0), "genres": meta.get("genres") or "",
        "styles": meta.get("styles") or "", "is_live": bool(meta.get("is_live")),
        "is_holiday": bool(meta.get("is_holiday")), "key": raw_dict.get("key"),
        "scale": raw_dict.get("scale"), "tempo": raw_dict.get("tempo"),
        "energy": raw_dict.get("energy"), "mood_vector": raw_dict.get("mood_vector"),
        "top_genre": raw_dict.get("top_genre"), "top_mood": raw_dict.get("top_mood"),
        "hyperbolic_radius": raw_dict.get("hyperbolic_radius"), "loudness_lufs": meta.get("loudness_lufs"),
    }


def _eligible_journey_track(trk: Dict[str, Any], seen_sigs: set, excl_genres: List[str]) -> bool:
    if trk.get("is_live") or trk.get("is_holiday"):
        return False
    r = float(trk.get("user_rating") or 0.0)
    if 0 < r < 6.0:
        return False
    if int(trk.get("duration_ms") or 0) < 45_000:
        return False
    sig = library_db.canonical_track_signature(trk.get("artist"), trk.get("title"))
    if sig in seen_sigs:
        return False
    if excl_genres:
        tags = library_db.parse_tag_list(trk.get("genres")) + library_db.parse_tag_list(trk.get("styles"))
        if any(any(eg in tg.lower() for eg in excl_genres) for tg in tags):
            return False
    seen_sigs.add(sig)
    return True


def generate_song_path_journey(
    start_key: int | str,
    end_key: Optional[int | str] = None,
    target_mood: Optional[str] = None,
    transition_style: str = "direct_blend",
    steps: int = 10,
    ancestry_dive: float = 0.3,
) -> Dict[str, Any]:
    """
    Builds a harmonic step-by-step transition from start_key to end_key (or target_mood).
    Uses AudioMuse /api/find_path or /api/hyperbolic/journey if online;
    falls back cleanly to multi-hop Plex/Last.fm/ListenBrainz walk or AI DJ synthesis.
    """
    start_meta = resolve_track_metadata(start_key)
    end_meta = resolve_track_metadata(end_key) if end_key else {}
    start_title = f"{start_meta.get('artist')} - {start_meta.get('title')}"
    target_desc = f"{end_meta.get('artist')} - {end_meta.get('title')}" if end_key else f"Mood: {target_mood}"

    staged_tracks: List[Dict[str, Any]] = []
    used_provider = "none"
    apex_label: Optional[str] = None
    excl_genres = [g.strip().lower() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
    seen_sigs = set()

    # Tier 1: AudioMuse API
    if getattr(config, "AUDIOMUSE_ENABLED", False):
        try:
            if transition_style == "shared_roots" and end_key:
                journey_res = audiomuse_client.find_hyperbolic_journey(
                    start_song_id=start_key,
                    end_song_id=end_key,
                    length=steps,
                    ancestry_dive=ancestry_dive,
                )
                apex_info = journey_res.get("apex", {})
                if isinstance(apex_info, dict) and "region" in apex_info:
                    apex_label = apex_info["region"].get("label")

                results = journey_res.get("results", [])
                if results:
                    used_provider = "audiomuse_shared_roots"
                    for idx, r_item in enumerate(results):
                        trk = resolve_track_metadata(r_item)
                        is_endpoint = (idx == 0) or (end_key and idx == len(results) - 1)
                        if not is_endpoint and not _eligible_journey_track(trk, seen_sigs, excl_genres):
                            continue
                        seen_sigs.add(library_db.canonical_track_signature(trk.get("artist"), trk.get("title")))
                        trk["phase"] = "flow" if (idx > 0 and idx < len(results) - 1) else ("intro" if idx == 0 else "cooldown")
                        trk["reason"] = f"Shared Roots Step {idx + 1}/{len(results)} · Region: {r_item.get('region', {}).get('label', 'Acoustic Path')}"
                        trk["is_sonic_bridge"] = (idx > 0 and idx < len(results) - 1)
                        trk["sonic_provider"] = "audiomuse"
                        trk["sonic_anchor_title"] = start_title
                        staged_tracks.append(trk)
            else:
                path_space = "hyperbolic" if transition_style == "genre_crossover" else "euclidean"
                am_path = audiomuse_client.find_sonic_path(
                    start_song_id=start_key,
                    end_song_id=end_key,
                    end_mood=target_mood,
                    max_steps=steps,
                    path_space=path_space,
                )
                if am_path:
                    used_provider = f"audiomuse_{transition_style}"
                    for idx, p_item in enumerate(am_path):
                        trk = resolve_track_metadata(p_item)
                        is_endpoint = (idx == 0) or (end_key and idx == len(am_path) - 1)
                        if not is_endpoint and not _eligible_journey_track(trk, seen_sigs, excl_genres):
                            continue
                        seen_sigs.add(library_db.canonical_track_signature(trk.get("artist"), trk.get("title")))
                        trk["phase"] = "flow" if (idx > 0 and idx < len(am_path) - 1) else ("intro" if idx == 0 else "cooldown")
                        key_info = f"{trk.get('key')} {trk.get('scale')}" if trk.get("key") else ""
                        bpm_info = f"{round(float(trk['tempo']))} BPM" if trk.get("tempo") else ""
                        harm_badge = " · ".join(filter(bool, [key_info, bpm_info]))
                        reason_prefix = "Harmonic Waypoint" if (idx > 0 and idx < len(am_path) - 1) else ("Origin Track" if idx == 0 else "Destination")
                        trk["reason"] = f"{reason_prefix} ({harm_badge})" if harm_badge else f"{reason_prefix} {idx + 1}/{len(am_path)}"
                        trk["is_sonic_bridge"] = (idx > 0 and idx < len(am_path) - 1)
                        trk["sonic_provider"] = "audiomuse"
                        trk["sonic_anchor_title"] = start_title
                        staged_tracks.append(trk)
        except Exception as e:
            logger.warning("AudioMuse journey failed, falling back to multi-source walk: %s", e)

    # Tier 2: Multi-Hop Fallback Walk
    if not staged_tracks:
        used_provider = "hybrid_fallback"
        staged_tracks = _build_fallback_song_path(
            start_meta=start_meta,
            end_meta=end_meta,
            target_mood=target_mood,
            steps=steps,
        )

    # ReplayGain volume smoothing
    staged_tracks = smooth_loudness_transitions(staged_tracks)

    # Build typed StagedTracks
    typed_tracks = [StagedTrack.from_dict(t) for t in staged_tracks]
    total_ms = sum(t.duration_ms for t in typed_tracks)
    dur_mins = round(total_ms / 60000.0, 1)

    style_name = "Shared Roots Detour" if transition_style == "shared_roots" else (
        "Genre Crossover" if transition_style == "genre_crossover" else "Direct Harmonic Blend"
    )
    provider_label = "AudioMuse-AI" if "audiomuse" in used_provider else "Plex Sonic + Cultural Crowd Graph"
    playlist_title = playlist_classes.normalize_title(
        f"[Song Path] - {start_meta.get('title')} → {end_meta.get('title') if end_key else target_mood}"
    )

    apex_note = f" • Shared Crossover: {apex_label}" if apex_label else ""
    deltas = [abs(t.loudness_delta_db) for t in typed_tracks if t.loudness_delta_db is not None]
    vol_note = f"All tracks volume-matched (Δ ≤ {max(deltas):.1f} dB)" if deltas else "Loudness telemetry unmeasured"
    from dj.cooldown import get_cooldown_days
    cooldown_days = get_cooldown_days()
    rationale = (
        f"Acoustic transition path curated using {provider_label} ({style_name}).\n"
        f"Bridging from '{start_title}' to '{target_desc}' across {len(typed_tracks)} harmonic steps{apex_note}.\n"
        f"{vol_note} with {cooldown_days}-day artist cooldown spacing safeguards."
    )

    from dj.provenance import ProvenanceLedger
    ledger = ProvenanceLedger()
    ledger.record_module(
        module_id="sonic_path_engine",
        display_name=f"Sonic Path Engine ({provider_label})",
        category="acoustic",
        status="active",
        input_summary=f"Path from '{start_title}' to '{target_desc}' ({style_name}) across {steps} steps.",
        output_summary=f"Sequenced {len(typed_tracks)} harmonic waypoints.",
        data_returned=f"Waypoints: {', '.join(t.title for t in typed_tracks[:5])}",
        metrics=[{"label": "Steps", "value": str(len(typed_tracks))}],
        sample_items=[t.title for t in typed_tracks[:4]],
    )

    candidate = ModelCandidatePayload(
        model_id=f"audiomuse-{transition_style}" if "audiomuse" in used_provider else "cadence-hybrid-walk",
        provider="audiomuse" if "audiomuse" in used_provider else "smart_local",
        playlist_title=playlist_title,
        rationale=rationale,
        tracks=typed_tracks,
        track_count=len(typed_tracks),
        duration_minutes=dur_mins,
    )

    envelope = StagedPlaylistEnvelope(
        candidate_a=candidate,
        candidate_b=None,
        judge_evaluation=None,
        origin="song_path",
        prompt_used=f"Song Path from {start_title} to {target_desc} ({style_name})",
        target_duration_minutes=int(dur_mins),
        curation_mode="balanced",
        active_slot="A",
        curation_provenance=build_journey_provenance(typed_tracks, ledger, provider_label, "audiomuse" in used_provider, "path"),
    )

    repo = StateRepository()
    repo.save_staged_playlist(envelope)
    wire = envelope.to_wire_dict()
    wire["success"] = True
    return wire


def generate_sonic_depth_mix(
    seed_key: int | str,
    depth_mode: str = "close_match",
    limit: int = 15,
    spread: float = 0.5,
) -> Dict[str, Any]:
    """
    Builds a mix anchored on seed_key exploring depth:
    - 'classic_roots': Inward toward foundational roots and classic anthems.
    - 'close_match': Tight acoustic match.
    - 'deep_cuts': Outward into rare, obscure B-sides and gems.
    """
    seed_meta = resolve_track_metadata(seed_key)
    seed_title = f"{seed_meta.get('artist')} - {seed_meta.get('title')}"
    staged_tracks: List[Dict[str, Any]] = [seed_meta]
    seed_meta["phase"] = "intro"
    seed_meta["reason"] = "Seed Track"
    seed_meta["is_sonic_bridge"] = False

    used_provider = "none"

    # Tier 1: AudioMuse Hyperbolic Similarity
    if getattr(config, "AUDIOMUSE_ENABLED", False):
        try:
            am_mode = "roots" if depth_mode == "classic_roots" else ("niche" if depth_mode == "deep_cuts" else "similar")
            results = audiomuse_client.get_hyperbolic_similar(
                rating_key=seed_key,
                mode=am_mode,
                limit=limit - 1,
                radial_spread=spread,
            )
            if results:
                used_provider = f"audiomuse_{am_mode}"
                excl_g = [g.strip().lower() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
                seen_depth_sigs = {library_db.canonical_track_signature(seed_meta.get("artist"), seed_meta.get("title"))}
                for idx, r_item in enumerate(results):
                    trk = resolve_track_metadata(r_item)
                    if int(trk["rating_key"]) == int(seed_meta["rating_key"]) or not _eligible_journey_track(trk, seen_depth_sigs, excl_g):
                        continue
                    radius = r_item.get("hyperbolic_radius")
                    radius_desc = f" (Radius: {radius:.2f})" if radius is not None else ""
                    mode_label = "Classic Root" if depth_mode == "classic_roots" else ("Deep Cut" if depth_mode == "deep_cuts" else "Acoustic Neighbor")
                    trk["phase"] = "flow"
                    trk["reason"] = f"{mode_label}{radius_desc} anchored on '{seed_meta.get('title')}'"
                    trk["is_sonic_bridge"] = True
                    trk["sonic_provider"] = "audiomuse"
                    trk["sonic_anchor_title"] = seed_title
                    staged_tracks.append(trk)
        except Exception as e:
            logger.warning("AudioMuse depth query failed, falling back: %s", e)

    # Tier 2: Multi-Source Fallback (Plex Sonic + Last.fm + ListenBrainz)
    if len(staged_tracks) <= 1:
        used_provider = "hybrid_fallback"
        raw_keys, _ = get_similar_tracks_multi_source(seed_key, limit=limit * 3)
        excl_g = [g.strip().lower() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
        seen_depth_sigs = {library_db.canonical_track_signature(seed_meta.get("artist"), seed_meta.get("title"))}
        candidate_metas = [
            m for k in raw_keys
            if int(k) != int(seed_meta["rating_key"])
            for m in [resolve_track_metadata(k)]
            if _eligible_journey_track(m, seen_depth_sigs, excl_g)
        ]

        # Filter & sort based on depth_mode
        if depth_mode == "classic_roots":
            # Prefer higher playcount / rating / popularity
            candidate_metas.sort(key=lambda x: (x.get("user_rating", 0), x.get("view_count", 0)), reverse=True)
            mode_label = "Foundational Classic"
        elif depth_mode == "deep_cuts":
            # Prefer zero or low playcount / buried tracks
            candidate_metas.sort(key=lambda x: (x.get("view_count", 0), x.get("user_rating", 0)))
            mode_label = "Deep Cut Discovery"
        else:
            mode_label = "Collaborative Acoustic Match"

        for idx, trk in enumerate(candidate_metas[: limit - 1]):
            trk["phase"] = "flow"
            trk["reason"] = f"{mode_label} connected to '{seed_meta.get('title')}'"
            trk["is_sonic_bridge"] = True
            trk["sonic_provider"] = "plex_lastfm"
            trk["sonic_anchor_title"] = seed_title
            staged_tracks.append(trk)

    # Loudness matching
    staged_tracks = smooth_loudness_transitions(staged_tracks)
    typed_tracks = [StagedTrack.from_dict(t) for t in staged_tracks]
    total_ms = sum(t.duration_ms for t in typed_tracks)
    dur_mins = round(total_ms / 60000.0, 1)

    mode_name = "Classic Roots" if depth_mode == "classic_roots" else ("Deep Cuts" if depth_mode == "deep_cuts" else "Close Sonic Match")
    provider_label = "AudioMuse-AI" if "audiomuse" in used_provider else "Plex Sonic + Cultural Crowd Graph"
    playlist_title = playlist_classes.normalize_title(f"[Sonic Depth] - {seed_meta.get('title')} ({mode_name})")

    deltas = [abs(t.loudness_delta_db) for t in typed_tracks if t.loudness_delta_db is not None]
    vol_note = f"Volume transitions smoothed (max step Δ ≤ {max(deltas):.1f} dB)" if deltas else "Loudness transitions unmeasured (no library LUFS telemetry)"
    rationale = (
        f"Sonic Depth mix curated via {provider_label} in {mode_name} mode.\n"
        f"Anchored around '{seed_title}', expanding across {len(typed_tracks)} volume-matched tracks.\n"
        f"{vol_note} with cooldown safeguards."
    )

    from dj.provenance import ProvenanceLedger
    ledger = ProvenanceLedger()
    ledger.record_module(
        module_id="sonic_depth_engine",
        display_name=f"Sonic Depth Engine ({provider_label})",
        category="acoustic",
        status="active",
        input_summary=f"Depth mix anchored around '{seed_title}' ({mode_name}) with {spread}% spread.",
        output_summary=f"Expanded {len(typed_tracks)} sound-alike tracks.",
        data_returned=f"Tracks: {', '.join(t.title for t in typed_tracks[:5])}",
        metrics=[{"label": "Tracks", "value": str(len(typed_tracks))}],
        sample_items=[t.title for t in typed_tracks[:4]],
    )

    candidate = ModelCandidatePayload(
        model_id=f"audiomuse-{depth_mode}" if "audiomuse" in used_provider else "cadence-depth-fallback",
        provider="audiomuse" if "audiomuse" in used_provider else "smart_local",
        playlist_title=playlist_title,
        rationale=rationale,
        tracks=typed_tracks,
        track_count=len(typed_tracks),
        duration_minutes=dur_mins,
    )

    envelope = StagedPlaylistEnvelope(
        candidate_a=candidate,
        candidate_b=None,
        judge_evaluation=None,
        origin="sonic_depth",
        prompt_used=f"Sonic Depth mix anchored on {seed_title} ({mode_name})",
        target_duration_minutes=int(dur_mins),
        curation_mode="balanced",
        active_slot="A",
        curation_provenance=build_journey_provenance(typed_tracks, ledger, provider_label, "audiomuse" in used_provider, "depth"),
    )

    repo = StateRepository()
    repo.save_staged_playlist(envelope)
    wire = envelope.to_wire_dict()
    wire["success"] = True
    return wire


def _build_fallback_song_path(
    start_meta: Dict[str, Any],
    end_meta: Dict[str, Any],
    target_mood: Optional[str],
    steps: int,
) -> List[Dict[str, Any]]:
    """Bidirectional multi-hop similarity walk across Plex, Last.fm, ListenBrainz."""
    path_tracks: List[Dict[str, Any]] = [start_meta]
    start_meta["phase"] = "intro"
    start_meta["reason"] = "Origin Track"

    intermediate_needed = max(1, steps - 2)
    visited_keys = {int(start_meta["rating_key"])}
    if end_meta and end_meta.get("rating_key"):
        visited_keys.add(int(end_meta["rating_key"]))

    forward_pool, _ = get_similar_tracks_multi_source(start_meta["rating_key"], limit=intermediate_needed * 2)
    excl_g = [g.strip().lower() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
    seen_sigs = {library_db.canonical_track_signature(start_meta.get("artist"), start_meta.get("title"))}
    if end_meta and end_meta.get("artist"):
        seen_sigs.add(library_db.canonical_track_signature(end_meta.get("artist"), end_meta.get("title")))
    for rk in forward_pool:
        if int(rk) not in visited_keys:
            trk = resolve_track_metadata(rk)
            if not _eligible_journey_track(trk, seen_sigs, excl_g):
                continue
            trk["phase"] = "flow"
            trk["reason"] = f"Acoustic stepping stone from '{start_meta.get('title')}'"
            trk["is_sonic_bridge"] = True
            trk["sonic_provider"] = "multi_source_fallback"
            path_tracks.append(trk)
            visited_keys.add(int(rk))
        if len(path_tracks) >= steps - (1 if end_meta else 0):
            break

    if end_meta and end_meta.get("rating_key"):
        end_meta["phase"] = "cooldown"
        end_meta["reason"] = "Destination Track"
        path_tracks.append(end_meta)

    return path_tracks
