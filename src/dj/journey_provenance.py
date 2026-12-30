"""
src/dj/journey_provenance.py
Provenance payload for AudioMuse-driven mixes (Sonic Depth, Song Path).

Those mixes have no daily-context, skip-protection or bridge-toggle story: every track is itself a
sound match. This fills the two cards that do apply (sound source, volume matching) so the review
window shows real values instead of the AI-curation defaults ("No Bridges", "Not Measured").
"""
from __future__ import annotations

from typing import Any, Dict, List


def build_journey_provenance(
    tracks: List[Any],
    ledger: Any,
    provider_label: str,
    used_audiomuse: bool,
    kind: str,
) -> Dict[str, Any]:
    """Returns the curation_provenance dict for a Sonic Depth ('depth') or Song Path ('path') mix."""
    matched = max(0, len(tracks) - 1)
    deltas = [abs(t.loudness_delta_db) for t in tracks if getattr(t, "loudness_delta_db", None) is not None]
    max_delta = round(max(deltas), 1) if deltas else 0.0
    noun = "waypoints" if kind == "path" else "sound-alike tracks"
    how = "stepped along an acoustic path between the two songs" if kind == "path" else "picked by acoustic similarity to the seed track"

    if deltas:
        volume_label = "Seamless Volume Matching"
        volume_summary = f"Peak loudness step between neighbouring tracks is {max_delta:.1f} dB."
    else:
        volume_label = "Volume Matching (Not Measured)"
        volume_summary = "No loudness data for these tracks yet. Run a library sync to measure it."

    return {
        "sonic_engine": "audiomuse" if used_audiomuse else "local_library",
        "sonic_label": "AudioMuse-AI Sound Match" if used_audiomuse else provider_label,
        "sonic_status": "active",
        "sonic_summary": f"All {matched} {noun} were {how}.",
        "bridges_count": 0,
        "audiomuse_bridges": 0,
        "plex_bridges": 0,
        "volume_matched": bool(deltas),
        "volume_label": volume_label,
        "volume_summary": volume_summary,
        "max_loudness_delta_db": max_delta,
        "modules": ledger.to_modules_list(),
    }
