"""Variety across days: keep consecutive Daily Pulse mixes from sounding the same."""
from collections import Counter
from typing import Any, Dict, List, Optional

import library_db

# Only tags carried by most of a library: "Rock", "Jazz" or "Electronic" repeating across days is a real sameness.
LIBRARY_WIDE_TAGS = frozenset({"pop/rock", "international"})

GENRE_SHARE_LIMIT = 0.35
WINDOW = 7


def _recent(entries: Optional[List[Dict[str, Any]]], n: int = WINDOW) -> List[Dict[str, Any]]:
    if entries is None:
        from pulse.history import get_daily_pulse_history
        entries = get_daily_pulse_history(limit=n)
    return [e for e in entries if isinstance(e.get("mix_profile"), dict)][:n]


def resolve_variety(archetype: str, entries: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Looks at the last 7 mix profiles (newest first).

    Returns {downweight_genres, archetype_repeat, notes, prompt_line}. A genre whose average
    share is above 35% gets a soft down-weight; the prompt gets one line saying so.
    """
    recent = _recent(entries)
    out: Dict[str, Any] = {"downweight_genres": [], "archetype_repeat": False, "notes": [], "prompt_line": None}
    if not recent:
        return out
    share: Counter = Counter()
    for e in recent:
        for g, s in (e["mix_profile"].get("genres") or {}).items():
            if str(g).lower() not in LIBRARY_WIDE_TAGS:  # Pop/Rock is on most tracks and says nothing about sound
                share[str(g).lower()] += float(s)
    heavy = sorted((g for g, total in share.items() if total / len(recent) > GENRE_SHARE_LIMIT),
                   key=lambda g: -share[g])
    if heavy:
        out["downweight_genres"] = heavy
        out["notes"].append(f"Last {len(recent)} mixes leaned on {', '.join(heavy)} (>{int(GENRE_SHARE_LIMIT * 100)}%): down-weighted today")
        out["prompt_line"] = f"Variety: recent mixes leaned heavily on {', '.join(heavy)}; lean toward a different sound today while staying within the archetype."
    last3 = [str(e.get("archetype", "")) for e in recent[:3]]
    if archetype and last3.count(archetype) >= 2:
        out["archetype_repeat"] = True
        out["notes"].append(f"{archetype} appeared in {last3.count(archetype)} of the last {len(last3)} mixes")
    return out


def mix_profile(tracks: List[Dict[str, Any]], top: int = 5) -> Dict[str, Dict[str, float]]:
    """Top-N genre and mood share of a pushed mix (shares sum to <= 1 per dimension)."""
    out: Dict[str, Dict[str, float]] = {}
    for dim in ("genres", "moods"):
        counts: Counter = Counter()
        for t in tracks:
            raw = t.get(dim) if isinstance(t, dict) else getattr(t, dim, None)
            counts.update(str(x).lower() for x in library_db.parse_tag_list(raw)[:2])
        total = sum(counts.values()) or 1
        out[dim] = {k: round(v / total, 3) for k, v in counts.most_common(top)}
    return out
