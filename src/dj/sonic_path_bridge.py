"""
src/dj/sonic_path_bridge.py
Optional "Song Path" bridge method: instead of asking for tracks that merely resemble one song,
ask AudioMuse-AI for a short acoustic path between the two songs on either side of a gap and use
its interior tracks as the bridge. Opt-in (SONIC_BRIDGE_METHOD=audiomuse_path) and only used when
AudioMuse is enabled; the standard similarity chain still runs whenever this finds nothing.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

import config
import library_db
from dj import audiomuse_client, track_filters
from dj.bridge_gap import shares_genre

METHOD_KEY = "SONIC_BRIDGE_METHOD"
METHOD_SIMILAR = "similar"
METHOD_PATH = "audiomuse_path"
MAX_PER_GAP = 2


_ORIGIN_KEYS = {
    "daily_pulse": "DAILY_PULSE_BRIDGE_METHOD",
    "cadence_fit": "CADENCE_FIT_BRIDGE_METHOD",
    "hevy": "CADENCE_FIT_BRIDGE_METHOD",
    "fitness": "CADENCE_FIT_BRIDGE_METHOD",
    "workout": "CADENCE_FIT_BRIDGE_METHOD",
}


def method_for_origin(origin: Optional[str] = None) -> str:
    """Bridge method for a playlist origin; an unset per-context key falls back to SONIC_BRIDGE_METHOD."""
    key = _ORIGIN_KEYS.get((origin or "").strip().lower())
    value = (config.get_config(key, "") or "").strip().lower() if key else ""
    return value or (config.get_config(METHOD_KEY, METHOD_SIMILAR) or METHOD_SIMILAR).strip().lower()


def path_bridges_enabled(origin: Optional[str] = None) -> bool:
    """True when this context chose the path method and AudioMuse-AI is switched on."""
    return method_for_origin(origin) == METHOD_PATH and bool(getattr(config, "AUDIOMUSE_ENABLED", False))


def _genre_ok(cand: Dict[str, Any], anchor: Dict[str, Any], nxt: Dict[str, Any], in_pool: bool) -> bool:
    """On-theme when the pick shares a genre with either neighbour; untagged picks only if already in the pool."""
    if shares_genre(cand, anchor) or shares_genre(cand, nxt):
        return True
    return in_pool and not (cand.get("genres") and (anchor.get("genres") or nxt.get("genres")))


def _usable(track: Optional[Dict[str, Any]]) -> bool:
    if not track or track.get("is_live") or track.get("is_holiday") or track_filters.is_instrumental_excluded(track):
        return False
    if not 90_000 <= (track.get("duration_ms") or 0) <= 330_000:  # no skits, no marathons
        return False
    return not 0 < float(track.get("user_rating") or 0.0) < 6.0


def try_path_bridges(
    anchor: Dict[str, Any],
    nxt: Dict[str, Any],
    seen_keys: Set[int],
    seen_signatures: Set[str],
    allowed_keys: Optional[Set[int]],
    budget: int,
) -> List[Dict[str, Any]]:
    """Returns up to min(budget, 2) bridge tracks from the AudioMuse path anchor -> nxt (empty if none fit)."""
    want = min(MAX_PER_GAP, budget)
    if want <= 0:
        return []
    try:
        path = audiomuse_client.find_sonic_path(
            start_song_id=anchor["rating_key"], end_song_id=nxt["rating_key"], max_steps=want + 2,
        )
    except Exception:
        return []
    ends = {int(anchor["rating_key"]), int(nxt["rating_key"])}
    anchor_meta = anchor if anchor.get("genres") else (library_db.get_track_by_rating_key(anchor["rating_key"]) or anchor)
    next_meta = nxt if nxt.get("genres") else (library_db.get_track_by_rating_key(nxt["rating_key"]) or nxt)

    bridges: List[Dict[str, Any]] = []
    for step in path:
        raw = step.get("item_id") if isinstance(step, dict) else step
        if not str(raw).isdigit() or int(raw) in ends or int(raw) in seen_keys:
            continue
        rk = int(raw)
        track = library_db.get_track_by_rating_key(rk)
        if not _usable(track) or not _genre_ok(track, anchor_meta, next_meta, allowed_keys is None or rk in allowed_keys):
            continue
        sig = library_db.canonical_track_signature(track["artist"], track["title"])
        if sig in seen_signatures:
            continue
        seen_keys.add(rk)
        seen_signatures.add(sig)
        bridges.append({
            "rating_key": rk,
            "title": track["title"],
            "artist": track["artist"],
            "album": track.get("album", ""),
            "duration_ms": track["duration_ms"],
            "phase": anchor.get("phase", "flow"),
            "reason": f"Path Bridge: AudioMuse song path from {anchor.get('title', '')} to {nxt.get('title', '')}",
            "is_sonic_bridge": True,
            "sonic_provider": "audiomuse",
            "sonic_anchor_title": anchor.get("title", ""),
            "loudness_lufs": track.get("loudness_lufs"),
            "user_rating": float(track.get("user_rating") or 0.0),
        })
        if len(bridges) >= want:
            break
    return bridges
