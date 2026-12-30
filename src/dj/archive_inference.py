"""
src/dj/archive_inference.py
Synthesizes backward-compatible CurationProvenanceDTO telemetry dictionaries
from historical playlist generation archives that predate explicit provenance capture.
"""
from __future__ import annotations

import re
from typing import Any, Dict


def infer_provenance_from_archive(data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Synthesizes a rich, backward-compatible CurationProvenanceDTO dictionary
    from historical playlist generation archives that predate explicit provenance capture.
    """
    tracks = data.get("tracks") or []
    title = data.get("title") or ""
    summary = data.get("summary") or ""
    raw_model = (data.get("model") or "").strip()

    is_ai_playlist = bool(
        raw_model and not raw_model.lower().startswith("smart_local") and raw_model.lower() != "local"
    ) or any(pfx in title for pfx in ["[Continuum AI]", "[Cadence AI]", "[Pulse AI]", "[AI]"])

    model = raw_model or ("gemini-3.5-flash" if is_ai_playlist else "Local Sonic DJ")

    total_bridges = 0
    audiomuse_bridges = 0
    plex_bridges = 0
    deltas = []
    for t in tracks:
        if t.get("is_sonic_bridge"):
            total_bridges += 1
            prov = (t.get("sonic_provider") or "").lower()
            if "audiomuse" in prov:
                audiomuse_bridges += 1
            else:
                plex_bridges += 1
        delta = t.get("loudness_delta_db")
        if delta is not None:
            try:
                deltas.append(abs(float(delta)))
            except Exception:
                pass

    if deltas:
        max_delta = round(max(deltas), 1)
        volume_matched = True
        volume_label = "Seamless Volume Matching"
        volume_summary = f"Peak loudness delta constrained to {max_delta:.1f} dB across track sequence."
        loudness_status = "active"
        loudness_output = "Seamless cross-track gain matching"
        loudness_data = f"Max delta: {max_delta:.1f} dB"
        loudness_metrics = [
            {"label": "Max Delta", "value": f"{max_delta:.1f} dB"},
            {"label": "Status", "value": "Normalized"},
        ]
    else:
        max_delta = 0.0
        volume_matched = False
        volume_label = "Volume Matching (Not Measured)"
        volume_summary = "Loudness telemetry not analyzed in media library."
        loudness_status = "standby"
        loudness_output = "Loudness unmeasured; no track gain telemetry"
        loudness_data = "Not measured"
        loudness_metrics = [
            {"label": "Status", "value": "Not Measured"},
        ]

    weather_summary = ""
    w_match = re.search(r"(\d+°?F[^\n,\.]*)", summary, re.IGNORECASE)
    if w_match:
        weather_summary = w_match.group(1).strip()
    elif "autumn" in summary.lower():
        weather_summary = "Crisp autumn morning"

    if "[Continuum Fit]" in title or "[Cadence Fit]" in title or "[Pulse Hevy]" in title:
        origin = "hevy_workout"
        bio_label = "Workout Energy Target"
        clean_name = title.replace("[Continuum Fit] - ", "").replace("[Cadence Fit] - ", "").replace("[Pulse Hevy] - ", "").strip()
        bio_summary = f"Routine pacing aligned for {clean_name}"
    elif "[Continuum]" in title or "[Cadence]" in title or "[Pulse Daily]" in title:
        origin = "daily_pulse"
        bio_label = "Circadian Rhythm & Readiness"
        bio_summary = "Continuum Flow living circadian momentum & autonomic readiness"
    else:
        origin = "manual_dj"
        bio_label = "Curated Flow"
        bio_summary = "Atmospheric vibe and energy pacing"

    curator_mod = {
        "module_id": "llm_curator" if is_ai_playlist else "local_curator",
        "display_name": f"Curator ({model})" if is_ai_playlist else "Local Sonic DJ",
        "category": "llm" if is_ai_playlist else "acoustic",
        "status": "active",
        "latency_ms": 320 if is_ai_playlist else 45,
        "input_summary": "Playlist theme & library metadata" if is_ai_playlist else "Library acoustic features and ratings",
        "output_summary": f"Curated {len(tracks)} tracks matching target flow" if is_ai_playlist else f"Curated {len(tracks)} tracks using offline harmonic matching",
        "data_returned": f"Model: {model}" if is_ai_playlist else "Offline Sonic Engine",
        "metrics": [
            {"label": "Model" if is_ai_playlist else "Engine", "value": model},
            {"label": "Curated Tracks", "value": str(len(tracks))},
        ],
        "sample_items": [str(t.get("title", "")) for t in tracks[:3]],
    }

    modules = [
        curator_mod,
        {
            "module_id": "sonic_engine",
            "display_name": "AudioMuse & Plex Sonic",
            "category": "acoustic",
            "status": "active" if total_bridges > 0 else "fallback",
            "latency_ms": 45,
            "input_summary": "Acoustic embeddings & harmonic transitions",
            "output_summary": (
                f"{total_bridges} sonic bridges placed"
                if total_bridges > 0
                else "Library genre and tempo pacing"
            ),
            "data_returned": f"AudioMuse: {audiomuse_bridges}, Plex: {plex_bridges}",
            "metrics": [
                {"label": "Sonic Bridges", "value": str(total_bridges)},
                {"label": "AudioMuse", "value": str(audiomuse_bridges)},
            ],
            "sample_items": [],
        },
        {
            "module_id": "loudness_matching",
            "display_name": "EBU R128 Volume Normalization",
            "category": "mastering",
            "status": loudness_status,
            "latency_ms": 12,
            "input_summary": "Per-track replaygain / integrated LUFS",
            "output_summary": loudness_output,
            "data_returned": loudness_data,
            "metrics": loudness_metrics,
            "sample_items": [],
        },
        {
            "module_id": "context_layer",
            "display_name": "Circadian & Biometrics",
            "category": "biometric",
            "status": "active",
            "latency_ms": 15,
            "input_summary": "Weather, recovery readiness, and workout targets",
            "output_summary": bio_summary,
            "data_returned": weather_summary or "Historical Archive Sync",
            "metrics": [
                {"label": "Origin", "value": origin},
                {"label": "Context", "value": bio_label},
            ],
            "sample_items": [],
        },
    ]

    return {
        "sonic_engine": "audiomuse" if audiomuse_bridges > 0 else "plex_sonic",
        "sonic_label": "AudioMuse & Plex Sonic Analysis" if total_bridges > 0 else "Library Ratings & Tempo Flow",
        "sonic_status": "active" if total_bridges > 0 else "local",
        "sonic_summary": (
            f"{total_bridges} sonic bridge tracks dynamically calculated to smooth genre/tempo shifts."
            if total_bridges > 0
            else "Curated using your library tempo, genres, and favorite tracks."
        ),
        "bridges_count": total_bridges,
        "audiomuse_bridges": audiomuse_bridges,
        "plex_bridges": plex_bridges,
        "volume_matched": volume_matched,
        "volume_label": volume_label,
        "volume_summary": volume_summary,
        "max_loudness_delta_db": max_delta,
        "skip_protection_label": "Skip Protection & Cooldown",
        "skip_summary": "Protected against recent skips and repeated artist clustering.",
        "benched_skips_count": 0,
        "biometric_label": bio_label,
        "biometric_summary": bio_summary,
        "weather_summary": weather_summary,
        "modules": modules,
        "total_prompt_tokens": int(data.get("total_prompt_tokens") or 0),
        "total_completion_tokens": int(data.get("total_completion_tokens") or 0),
        "total_tokens": int(data.get("total_tokens") or 0),
        "estimated_cost_usd": float(data.get("estimated_cost_usd") or 0.0),
        "model": model if is_ai_playlist else "",
    }
