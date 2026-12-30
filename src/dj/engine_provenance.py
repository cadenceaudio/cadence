"""
src/dj/engine_provenance.py
Builds the Curation Provenance ledger and payload for dj.engine.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import config
import library_db
from dj import cohesion, curation_methods, pick_guards, pool_plan
from dj.cooldown import build_skip_cooldown_provenance
from core.circadian import parse_wake_dt, resolve_circadian_biometric_profile
from dj.provenance import (
    ProvenanceLedger,
    build_provenance_payload,
    record_curator_module,
)
from state.models import ModelCandidatePayload


def build_engine_provenance(
    staged_tracks: List[Dict[str, Any]],
    primary_candidate: ModelCandidatePayload,
    candidates: List[Dict[str, Any]],
    ranked_pool: List[Dict[str, Any]],
    clean_prompt: str,
    duration_minutes: int,
    curation_mode: str,
    origin: str,
    start_t: float,
    active_provider: str,
    active_method: str,
    m_notes: List[str],
    pool_notes: List[str],
    coh: Any,
    llm_summary: Dict[str, Any],
    daily_context_summary: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assembles full plain-English provenance telemetry for the staged playlist envelope."""
    ledger = ProvenanceLedger()

    audiomuse_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "audiomuse")
    plex_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "plex")
    navidrome_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "navidrome")
    lastfm_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "lastfm")
    local_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "local")
    _unused_local = local_bridges + lastfm_bridges  # accounted for via total_bridges
    total_bridges = sum(1 for t in staged_tracks if t.get("is_sonic_bridge"))

    clap_seeded_count = sum(1 for c in ranked_pool if c.get("clap_similarity") is not None)
    clap_picked_count = sum(
        1 for t in staged_tracks
        if any(c.get("clap_similarity") is not None and c.get("rating_key") == t.get("rating_key") for c in ranked_pool)
    )
    am_enabled = getattr(config, "AUDIOMUSE_ENABLED", False)
    am_url = getattr(config, "AUDIOMUSE_URL", "")

    curator_model_name = primary_candidate.model_id or active_provider.upper()
    record_curator_module(
        ledger=ledger,
        curator_model_name=curator_model_name,
        staged_tracks=staged_tracks,
        candidates=candidates,
        clean_prompt=clean_prompt,
        duration_minutes=duration_minutes,
        curation_mode=curation_mode,
        start_t=start_t,
        llm_summary=llm_summary,
    )

    if audiomuse_bridges > 0 or clap_seeded_count > 0:
        am_bridge_artists = list({
            t.get("artist", "") for t in staged_tracks
            if t.get("is_sonic_bridge") and t.get("sonic_provider") == "audiomuse"
        })
        output_desc = f"Inserted {audiomuse_bridges} sound-alike bridge tracks based on acoustic vector proximity."
        if clap_seeded_count > 0:
            output_desc += f" Pre-LLM CLAP seeded {clap_seeded_count} acoustic candidates ({clap_picked_count} selected by AI)."
        ledger.record_module(
            module_id="audiomuse_clap",
            display_name="AudioMuse-AI (CLAP Acoustic Vectors)",
            category="acoustic",
            status="active",
            input_summary=f"Queried neural CLAP vector similarity for prompt '{clean_prompt}'.",
            output_summary=output_desc,
            data_returned=f"Bridged artists: {', '.join(am_bridge_artists[:5]) if am_bridge_artists else 'CLAP Pre-LLM Matching'} ({audiomuse_bridges} bridges, {clap_picked_count} CLAP tracks in final mix)",
            metrics=[
                {"label": "Bridge Tracks", "value": str(audiomuse_bridges)},
                {"label": "CLAP Seeded", "value": str(clap_seeded_count)},
                {"label": "CLAP Selected", "value": str(clap_picked_count)},
            ],
            sample_items=[
                t.get("title", "") for t in staged_tracks
                if (t.get("is_sonic_bridge") and t.get("sonic_provider") == "audiomuse")
                or any(c.get("clap_similarity") is not None and c.get("rating_key") == t.get("rating_key") for c in ranked_pool)
            ][:4],
        )

    if plex_bridges > 0:
        plex_bridge_artists = list({
            t.get("artist", "") for t in staged_tracks
            if t.get("is_sonic_bridge") and t.get("sonic_provider") == "plex"
        })
        ledger.record_module(
            module_id="plex_sonic",
            display_name="Plex Sonic Analysis (Waveform Similarity)",
            category="acoustic",
            status="active",
            input_summary="Queried Plex Media Server sonic distance matrix for smooth transitions.",
            output_summary=f"Inserted {plex_bridges} sound-alike bridge tracks matching spectral timbre.",
            data_returned=f"Bridged artists: {', '.join(plex_bridge_artists[:5])} ({plex_bridges} total bridges)",
            metrics=[{"label": "Bridge Tracks", "value": str(plex_bridges)}],
            sample_items=[t.get("title", "") for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") == "plex"][:4],
        )

    lastfm_active = config.lastfm_enabled()
    lb_active = config.listenbrainz_enabled()
    cultural_tracks = [t for t in staged_tracks if t.get("is_sonic_bridge") and t.get("sonic_provider") in ("lastfm", "listenbrainz")]
    graph_active = (lastfm_active or lb_active) and bool(cultural_tracks)
    sources_str = "Last.fm & ListenBrainz" if (lastfm_active and lb_active) else ("ListenBrainz" if lb_active else "Last.fm & AllMusic")
    cult_artists = list(dict.fromkeys(t["artist"] for t in cultural_tracks))
    data_ret = f"Peer overlap verified for {len(cult_artists)} artists: {', '.join(cult_artists[:6])}" if graph_active else "No external graph query required for current selection."
    ledger.record_module(
        module_id="cultural_graph",
        display_name=f"Cultural Similarity Graph ({sources_str})",
        category="cultural",
        status="active" if graph_active else "standby",
        input_summary="Queried artist affinity and collaborative scrobble overlap." if graph_active else "Standby (Last.fm & ListenBrainz optional enrichment).",
        output_summary="Validated lateral peer affinities across library artists." if graph_active else "Standard library similar edges applied.",
        data_returned=data_ret,
    )

    if audiomuse_bridges > 0 and plex_bridges > 0:
        sonic_engine, sonic_label, sonic_status = "multi_source", "Multi-Source Sonic Analysis (AudioMuse + Plex)", "active"
        sonic_summary = f"{total_bridges} sound-alike bridge tracks blended from AudioMuse acoustic vectors and Plex waveform analysis."
    elif audiomuse_bridges > 0:
        sonic_engine, sonic_label, sonic_status = "audiomuse", "AudioMuse-AI Sound Match", "active"
        sonic_summary = f"{audiomuse_bridges} sound-alike bridge tracks added based on acoustic groove similarities."
    elif navidrome_bridges > 0:
        sonic_engine, sonic_label, sonic_status = "navidrome", "Navidrome Acoustic Similarity", "active"
        sonic_summary = f"{navidrome_bridges} sound-alike bridge tracks added via Navidrome acoustic similarity."
    elif plex_bridges > 0:
        sonic_engine, sonic_label, sonic_status = "plex", "Plex Sonic Analysis", "active"
        sonic_summary = f"{plex_bridges} sound-alike bridge tracks added via Plex waveform analysis."
    elif total_bridges > 0:
        sonic_engine, sonic_label, sonic_status = "local_library", "Library Sound Match", "active"
        sonic_summary = f"{total_bridges} bridge tracks added from your library's tempo, genre and mood similarity."
    elif am_enabled and am_url:
        sonic_engine, sonic_label, sonic_status = "audiomuse_standby", "Plex Library Ratings & Tempo", "standby"
        sonic_summary = "Curated using your library's tempo, genres, and favorite tracks."
    else:
        sonic_engine, sonic_label, sonic_status = "local_library", "Plex Library Ratings & Tempo", "local"
        sonic_summary = "Curated using your library's tempo, genres, and favorite tracks."

    deltas = [abs(t["loudness_delta_db"]) for t in staged_tracks if t.get("loudness_delta_db") is not None]
    if deltas:
        max_delta = round(max(deltas), 1)
        volume_matched = True
        volume_label = "Seamless Volume Matching"
        volume_summary = f"Peak loudness delta constrained to {max_delta:.1f} dB across track sequence."
        vol_tracks_adjusted = sum(1 for d in deltas if d > 0.1)
        vol_data_returned = f"Normalized {vol_tracks_adjusted} of {len(staged_tracks)} tracks (peak gain step: {max_delta:.1f} dB, target: -14 LUFS)"
        ledger_status = "active"
        vol_metrics = [{"label": "Max Step Delta", "value": f"{max_delta:.1f} dB"}]
    else:
        max_delta, volume_matched = 0.0, False
        volume_label = "Volume Matching (Not Measured)"
        volume_summary = "Loudness telemetry (LUFS / ReplayGain) not analyzed in media library."
        vol_data_returned, ledger_status = "Not measured", "standby"
        vol_metrics = [{"label": "Status", "value": "Not Measured"}]

    ledger.record_module(
        module_id="volume_mastering",
        display_name="Seamless Loudness Matching (ReplayGain / R128)",
        category="mastering",
        status=ledger_status,
        input_summary=f"Inspected track gain and integrated loudness across {len(staged_tracks)} tracks.",
        output_summary=volume_summary,
        data_returned=vol_data_returned,
        metrics=vol_metrics,
    )

    try:
        quarantined_count = library_db.get_quarantined_tracks_count()
    except Exception:
        quarantined_count = 0

    skip_prov = build_skip_cooldown_provenance(quarantined_count)
    skip_label = skip_prov["skip_label"]
    skip_summary = skip_prov["skip_summary"]
    ledger.record_module(
        module_id="skip_protection",
        display_name="Smart Skip Protection & Cooldown Safeguards",
        category="catalog",
        status="active",
        input_summary=skip_prov["skip_input_summary"],
        output_summary=skip_summary,
        data_returned=skip_prov["skip_data_returned"],
        metrics=[{"label": "Benched Skips", "value": str(quarantined_count)}],
    )

    bio_label, bio_summary = "Balanced Energy Flow", "Curated for today's flow"
    if daily_context_summary:
        raw_r = daily_context_summary.get("readiness")
        if isinstance(raw_r, dict):
            r_level = str(raw_r.get("readiness") or "normal").lower()
            trained_today = bool(raw_r.get("trained_today"))
        else:
            r_level = str(raw_r or daily_context_summary.get("readiness_tier") or "normal").lower()
            trained_today = bool(daily_context_summary.get("trained_today"))
        w_time = daily_context_summary.get("wake_time")
        profile = resolve_circadian_biometric_profile(
            readiness_level=r_level,
            daypart=daily_context_summary.get("daypart"),
            trained_today=trained_today,
            day_strain=daily_context_summary.get("day_strain"),
            minutes_since_workout=daily_context_summary.get("minutes_since_workout"),
            wake_dt=parse_wake_dt(w_time) if w_time else None,
        )
        bio_label = profile["label"]
        bio_summary = str(daily_context_summary.get("summary") or bio_summary)
        ledger.record_module(
            module_id="biometrics_daily_pulse",
            display_name="Biometrics & Daily Pulse Context",
            category="biometric",
            status="active",
            input_summary=f"Readiness state: {bio_label}",
            output_summary=bio_summary,
            data_returned=f"Biometric profile: readiness={profile['readiness_tier']}, phase={profile['circadian_phase']}, pulse vibe='{bio_label}'",
        )

    domain = "fit" if origin == "cadence_fit" else ("daily" if origin == "daily_pulse" else "ai")
    curation_methods.record_method_provenance(ledger, active_method, domain=domain, notes=m_notes)
    pool_plan.record_pool_provenance(ledger, pool_notes)
    cohesion.record_flow(ledger, primary_candidate.tracks, coh)
    pick_guards.record_provenance(ledger)

    weather_summary = ""
    if "°F" in clean_prompt or "weather" in clean_prompt.lower():
        weather_summary = clean_prompt.split("\n")[0]
        if len(weather_summary) > 60:
            weather_summary = weather_summary[:57] + "..."
        ledger.record_module(
            module_id="weather_alignment",
            display_name="Local Weather & Atmospheric Vibe",
            category="context",
            status="active",
            input_summary="Parsed local atmospheric conditions and temperature.",
            output_summary=weather_summary,
            data_returned=f"Environmental context: {weather_summary}",
        )

    return build_provenance_payload(
        ledger=ledger,
        llm_summary=llm_summary,
        sonic_engine=sonic_engine,
        sonic_label=sonic_label,
        sonic_status=sonic_status,
        sonic_summary=sonic_summary,
        total_bridges=total_bridges,
        audiomuse_bridges=audiomuse_bridges,
        plex_bridges=plex_bridges,
        volume_matched=volume_matched,
        volume_label=volume_label,
        volume_summary=volume_summary,
        max_delta=max_delta,
        skip_label=skip_label,
        skip_summary=skip_summary,
        quarantined_count=quarantined_count,
        bio_label=bio_label,
        bio_summary=bio_summary,
        weather_summary=weather_summary,
    )
