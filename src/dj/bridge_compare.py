"""Read-only comparison of the two bridge methods on a staged playlist.

For every gap that holds bridge tracks, ask both methods what they would put there and score the
result with measures that do not come from AudioMuse (`bridge_gap.transition_gap`: loudness, energy,
genre and mood distance). Nothing is written or staged. Lower step gaps mean a smoother route.
"""
from __future__ import annotations

import statistics
from typing import Any, Dict, List, Optional

import library_db
from dj import bridge_source, sonic_bridge
from dj.bridge_gap import shares_genre, transition_gap
from dj.sonic_path_bridge import try_path_bridges


def _full(track: Dict[str, Any]) -> Dict[str, Any]:
    row = library_db.get_track_by_rating_key(track["rating_key"]) if track.get("rating_key") else None
    return {**track, **{k: v for k, v in (row or {}).items() if k not in ("title", "artist")}}


def _score(anchor: Dict[str, Any], bridges: List[Dict[str, Any]], nxt: Dict[str, Any]) -> Dict[str, Any]:
    seq = [anchor] + [_full(b) for b in bridges] + [nxt]
    steps = [round(transition_gap(a, b), 2) for a, b in zip(seq, seq[1:])]
    on_theme = sum(1 for b in seq[1:-1] if shares_genre(b, anchor) or shares_genre(b, nxt))
    return {
        "tracks": [f"{b.get('title')} - {b.get('artist')}" for b in bridges],
        "steps": steps,
        "max_step": max(steps),
        "mean_step": round(statistics.mean(steps), 2),
        "on_theme": f"{on_theme}/{len(bridges)}",
    }


def _similar(anchor: Dict[str, Any], nxt: Dict[str, Any], origin: str) -> List[Dict[str, Any]]:
    """What the standard (similarity chain) method would insert, with Song Path forced off."""
    saved = sonic_bridge.path_bridges_enabled
    sonic_bridge.path_bridges_enabled = lambda _origin=None: False
    try:
        placed, _ = sonic_bridge.apply_sonic_bridges(
            [dict(anchor), dict(nxt)], 0, 10 ** 9, {anchor["rating_key"], nxt["rating_key"]}, set(),
            sonic_bridge_mode="subtle", origin=origin,
        )
    finally:
        sonic_bridge.path_bridges_enabled = saved
    return [t for t in placed if t.get("is_sonic_bridge")]


def compare_candidate(tracks: List[Dict[str, Any]], origin: str = "manual_dj") -> Dict[str, Any]:
    """Compare both methods for each gap that currently holds bridges in `tracks` (staged wire dicts)."""
    gaps = []
    base = [t for t in tracks if not t.get("is_sonic_bridge")]
    for i, t in enumerate(tracks):
        if t.get("is_sonic_bridge") or i + 1 >= len(tracks) or not tracks[i + 1].get("is_sonic_bridge"):
            continue
        j = i + 1
        while j < len(tracks) and tracks[j].get("is_sonic_bridge"):
            j += 1
        if j >= len(tracks):
            continue
        anchor, nxt = _full(t), _full(tracks[j])
        path: Optional[Dict[str, Any]] = None
        found = try_path_bridges(anchor, nxt, {anchor["rating_key"], nxt["rating_key"]}, set(), None, 2)
        if found:
            path = _score(anchor, found, nxt)
        similar = _similar(anchor, nxt, origin)
        gaps.append({
            "from": f"{anchor.get('title')} - {anchor.get('artist')}",
            "to": f"{nxt.get('title')} - {nxt.get('artist')}",
            "direct_gap": round(transition_gap(anchor, nxt), 2),
            "similar": _score(anchor, similar, nxt) if similar else None,
            "song_path": path,
            # Plex and AudioMuse candidates scored for this gap (what the "Both" bridge method weighs)
            "plex_audiomuse": bridge_source.choose_both(
                anchor, nxt, bridge_source._plex_keys(anchor["rating_key"], 8), bridge_source._audiomuse_keys(anchor["rating_key"], 8),
            )[: bridge_source.MAX_OPTIONS],
        })
    both = [g for g in gaps if g["similar"] and g["song_path"]]
    summary = {
        "gaps": len(gaps),
        "song_path_found": sum(1 for g in gaps if g["song_path"]),
        "similar_found": sum(1 for g in gaps if g["similar"]),
        "compared": len(both),
        "song_path_smoother": sum(1 for g in both if g["song_path"]["max_step"] < g["similar"]["max_step"]),
        "similar_smoother": sum(1 for g in both if g["similar"]["max_step"] < g["song_path"]["max_step"]),
        "base_tracks": len(base),
    }
    return {"summary": summary, "gaps": gaps}
