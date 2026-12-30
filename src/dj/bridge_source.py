"""
src/dj/bridge_source.py
Which backend picks the bridge track for a gap, per playlist context.

The "Bridge Method" setting (SONIC_BRIDGE_METHOD / DAILY_PULSE_BRIDGE_METHOD / CADENCE_FIT_BRIDGE_METHOD)
holds one of:
  similar         Automatic: AudioMuse, then Plex, then Navidrome, then Last.fm / ListenBrainz (default)
  plex_sonic      Plex Sonic Analysis only
  both            ask Plex AND AudioMuse, score every candidate against the gap's two neighbours, keep the best
  audiomuse_path  AudioMuse song path (handled by dj.sonic_path_bridge)
Navidrome has no acoustic similarity of its own (AudioMuse is what analyses a Navidrome library), so it is not a
choice here; a stored legacy value "navidrome" behaves as Automatic.
Strict choices never silently switch backend; if the chosen one has nothing, the local midpoint bridge still runs.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import library_db
from dj.bridge_gap import transition_gap
from dj.sonic_path_bridge import method_for_origin

AGREEMENT_BONUS = 0.5   # a track both servers suggest beats an equally smooth single-source pick
MAX_OPTIONS = 4

ENGINE_LABELS = {
    "audiomuse": "AudioMuse-AI Sound Match",
    "navidrome": "Navidrome Acoustic Similarity",  # Automatic chain only
    "listenbrainz": "ListenBrainz Collaborative Match",
    "lastfm": "Last.fm Collaborative Match",
    "local": "Local Library Acoustic Bridge",
    "plex+audiomuse": "Plex + AudioMuse Agreement",
}
_DEFAULT_LABEL = "Plex Sonic Analysis"

_PROVIDER_FOR: Dict[int, str] = {}
_OPTIONS: Dict[int, List[Dict[str, Any]]] = {}


def engine_label(provider: str) -> str:
    return ENGINE_LABELS.get(provider, _DEFAULT_LABEL)


def provider_mode(origin: Optional[str] = None) -> str:
    """'auto' | 'plex' | 'both' for this playlist origin."""
    return {"plex_sonic": "plex", "both": "both"}.get(method_for_origin(origin), "auto")


def _plex_keys(rating_key: int, limit: int) -> List[int]:
    try:
        import plex_client
        return [int(k) for k in plex_client.get_sonically_similar_tracks(rating_key, limit=limit) if str(k).isdigit()]
    except Exception:
        return []


def _audiomuse_keys(rating_key: int, limit: int) -> List[int]:
    try:
        from dj import audiomuse_client
        return [int(k) for k in audiomuse_client.get_sonically_similar_tracks(rating_key, limit=limit) if str(k).isdigit()]
    except Exception:
        return []


def _gap_cost(cand: Dict[str, Any], anchor: Dict[str, Any], nxt: Optional[Dict[str, Any]]) -> float:
    cost = transition_gap(anchor, cand)
    return max(cost, transition_gap(cand, nxt)) if nxt else cost


def choose_both(anchor: Dict[str, Any], nxt: Optional[Dict[str, Any]], plex: List[int], muse: List[int]) -> List[Dict[str, Any]]:
    """Every Plex/AudioMuse candidate scored for the gap, best (lowest cost) first."""
    scored = []
    for rk in dict.fromkeys(plex + muse):
        row = library_db.get_track_by_rating_key(rk)
        if not row:
            continue
        both = rk in plex and rk in muse
        cost = _gap_cost(row, anchor, nxt) - (AGREEMENT_BONUS if both else 0.0)
        scored.append({
            "rating_key": rk, "title": row.get("title", ""), "artist": row.get("artist", ""),
            "provider": "plex+audiomuse" if both else ("plex" if rk in plex else "audiomuse"),
            "score": round(cost, 2), "chosen": False,
        })
    return sorted(scored, key=lambda o: o["score"])


def similar_with_provider(
    anchor: Dict[str, Any], nxt: Optional[Dict[str, Any]], curation_mode: str, origin: Optional[str], limit: int = 8,
) -> Tuple[List[int], str]:
    """Drop-in for sonic_bridge.get_similar_tracks_with_provider honouring the Bridge Method setting."""
    mode = provider_mode(origin)
    rk = int(anchor["rating_key"])
    if mode == "auto":
        from dj import sonic_bridge
        return sonic_bridge.get_similar_tracks_with_provider(rk, limit=limit, curation_mode=curation_mode)
    if mode == "plex":
        keys = _plex_keys(rk, limit)
        provider = "plex"
    else:
        options = choose_both(anchor, nxt, _plex_keys(rk, limit), _audiomuse_keys(rk, limit))
        _OPTIONS[rk] = options[:MAX_OPTIONS]
        for o in options:
            _PROVIDER_FOR[o["rating_key"]] = o["provider"]
        keys = [o["rating_key"] for o in options]
        provider = options[0]["provider"] if options else "none"
    for k in keys:
        _PROVIDER_FOR.setdefault(k, provider)
    return keys, (provider if keys else "none")


def provider_for(rating_key: int, default: str) -> str:
    return _PROVIDER_FOR.get(int(rating_key), default)


def pop_options(anchor_key: int, chosen_key: int) -> List[Dict[str, Any]]:
    """Options considered for the gap after `anchor_key` (Both mode), with the winner flagged. Empty otherwise."""
    options = _OPTIONS.pop(int(anchor_key), [])
    for o in options:
        o["chosen"] = o["rating_key"] == int(chosen_key)
    return options
