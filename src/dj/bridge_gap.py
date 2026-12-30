"""
src/dj/bridge_gap.py
How abrupt the step between two adjacent staged tracks is (drives where sonic bridges go).
"""
from __future__ import annotations

import json
from typing import Any, Dict, Set, Tuple


def _tag_set(value: Any) -> Set[str]:
    """Normalizes a genres/moods field (JSON list string, comma string, or list) to a lowercase set."""
    if not value:
        return set()
    if isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        text = str(value).strip()
        try:
            items = json.loads(text) if text.startswith("[") else text.split(",")
        except Exception:
            items = text.split(",")
    return {str(i).strip().lower() for i in items if str(i).strip()}


# Top-level tags that most of a library carries; sharing one says nothing about how two tracks sound.
GENERIC_TAGS = frozenset({"pop/rock", "r&b", "electronic", "jazz", "rock", "international", "vocal", "classical"})
PLACEHOLDER_ENERGY = 0.5  # flat 0.5 default for tracks lacking acoustic energy analysis


def specific_tags(value: Any) -> Set[str]:
    """Sub-genre tags only; falls back to all tags when a track has nothing but generic ones."""
    tags = _tag_set(value)
    return (tags - GENERIC_TAGS) or tags


def comparable_tags(value_a: Any, value_b: Any) -> Tuple[Set[str], Set[str]]:
    """Tag sets to compare two tracks: sub-genres when both have some, otherwise every tag (so a track tagged only
    'Electronic' can still match 'Electronic, Ambient')."""
    ta, tb = _tag_set(value_a), _tag_set(value_b)
    sa, sb = ta - GENERIC_TAGS, tb - GENERIC_TAGS
    return (sa, sb) if sa and sb else (ta, tb)


def _tag_distance(a: Set[str], b: Set[str]) -> float:
    """Jaccard distance in [0, 1]; 0 when either side has no tags (no evidence of a gap)."""
    if not a or not b:
        return 0.0
    return 1.0 - len(a & b) / len(a | b)


def shares_genre(t_a: Dict[str, Any], t_b: Dict[str, Any]) -> bool:
    """True when two tracks share at least one sub-genre tag (used to keep bridges on-theme).
    A shared top-level tag such as Pop/Rock alone does not count."""
    ta, tb = comparable_tags(t_a.get("genres"), t_b.get("genres"))
    return bool(ta & tb)


def transition_gap(t_a: Dict[str, Any], t_b: Dict[str, Any]) -> float:
    """
    How abrupt the step from track A to track B is. Loudness and energy only exist for a small
    fraction of most libraries (energy is a flat placeholder for the rest), so genre/mood distance
    and phase changes carry the signal when those are missing.
    """
    delta = 0.0
    l_a, l_b = t_a.get("loudness_lufs"), t_b.get("loudness_lufs")
    if l_a is not None and l_b is not None:
        try:
            delta += abs(float(l_a) - float(l_b))
        except Exception:
            pass
    e_a, e_b = t_a.get("acoustic_energy_score"), t_b.get("acoustic_energy_score")
    if e_a is not None and e_b is not None:
        try:
            fa, fb = float(e_a), float(e_b)
            if abs(fa - PLACEHOLDER_ENERGY) > 1e-6 and abs(fb - PLACEHOLDER_ENERGY) > 1e-6:
                delta += abs(fa - fb) * 5.0
        except Exception:
            pass
    delta += 3.0 * _tag_distance(*comparable_tags(t_a.get("genres"), t_b.get("genres")))
    delta += 1.5 * _tag_distance(_tag_set(t_a.get("moods")), _tag_set(t_b.get("moods")))
    if t_a.get("phase") and t_b.get("phase") and t_a.get("phase") != t_b.get("phase"):
        delta += 0.5
    return delta
