"""
src/state/bridge_toggle.py
Include or exclude sonic bridge tracks in a staged playlist candidate, from the review window.

Off removes every bridge track. On re-runs bridge placement on the remaining (LLM-chosen) tracks,
so the bridges may differ from the first pass but follow the same rules and settings.
"""
from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional

import library_db
from config import get_config
from dj.sonic_bridge import apply_sonic_bridges

from .models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack

_MODE_KEYS = {
    "daily_pulse": ("DAILY_PULSE_BRIDGE_MODE", "balanced"),
    "cadence_fit": ("CADENCE_FIT_BRIDGE_MODE", "subtle"),
    "hevy": ("CADENCE_FIT_BRIDGE_MODE", "subtle"),
}


def _bridge_mode(origin: str) -> str:
    key, default = _MODE_KEYS.get(origin, ("SONIC_BRIDGE_MODE", "balanced"))
    mode = (get_config(key, default) or default).strip().lower()
    return default if mode == "off" else mode  # the user asked for bridges, so "off" means "use the default"


def _enrich(track: StagedTrack) -> Dict[str, Any]:
    """Track dict plus the library tags that bridge gap detection reads."""
    d = asdict(track)
    row = library_db.get_track_by_rating_key(track.rating_key) if track.rating_key else None
    if row:
        for k in ("genres", "moods", "acoustic_energy_score"):
            d[k] = row.get(k)
        if d.get("loudness_lufs") is None:
            d["loudness_lufs"] = row.get("loudness_lufs")
    return d


def _refresh(cand: ModelCandidatePayload) -> None:
    prev: Optional[StagedTrack] = None
    for t in cand.tracks:
        has = prev is not None and prev.loudness_lufs is not None and t.loudness_lufs is not None
        t.loudness_delta_db = round(t.loudness_lufs - prev.loudness_lufs, 1) if has else None
        prev = t
    cand.track_count = len(cand.tracks)
    cand.duration_minutes = round(sum(t.duration_ms for t in cand.tracks) / 60000.0, 1)


def set_bridges(env: StagedPlaylistEnvelope, include: bool, slot: Optional[str] = None) -> StagedPlaylistEnvelope:
    target = (slot or env.active_slot).upper()
    cand = env.candidate_a if target == "A" else env.candidate_b
    if not cand:
        return env
    base: List[StagedTrack] = [t for t in cand.tracks if not t.is_sonic_bridge]
    if not include:
        cand.tracks = base
    elif len(base) == len(cand.tracks):  # no bridges yet: place them
        dicts = [_enrich(t) for t in base]
        total_ms = sum(t.duration_ms for t in base)
        seen_keys = {t.rating_key for t in base}
        seen_sigs = {library_db.canonical_track_signature(t.artist, t.title) for t in base}
        placed, _ = apply_sonic_bridges(
            dicts, total_ms, env.target_duration_minutes * 60_000, seen_keys, seen_sigs,
            curation_mode=env.curation_mode, sonic_bridge_mode=_bridge_mode(env.origin), origin=env.origin,
        )
        cand.tracks = [StagedTrack.from_dict(d) for d in placed]
    _refresh(cand)
    return env
