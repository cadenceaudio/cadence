"""Pure merge rules for the Plex <-> Navidrome ratings sync (no network, no globals).

Canonical value is 0-10 (see core/ratings.py); 0 = unrated. Each paired track has a snapshot
`base` (the last agreed canonical value). Comparing both sides with the snapshot tells which side
changed, so lowering or clearing a rating propagates instead of being reverted.

decide() returns (action, value_10, reason):
  none      nothing to write
  to_nav    write value_10 to Navidrome (0 clears)
  to_plex   write value_10 to Plex (0 clears)
  conflict  unresolved, nothing written (first run, both rated, different)
"""
import json
import os
import re
import tempfile
import unicodedata
from typing import Any, Dict, Optional, Tuple

from core import ratings

NONE, TO_NAV, TO_PLEX, CONFLICT = "none", "to_nav", "to_plex", "conflict"
DURATION_TOLERANCE_S = 2.0


def decide(plex_10, nav_stars, base: Optional[float] = None, plex_ts=None, nav_ts=None) -> Tuple[str, float, str]:
    p = ratings.clamp(plex_10)
    ns = int(nav_stars or 0)
    n = ratings.from_stars(ns)
    if abs(p - n) < 0.01 or (p > 0 and ratings.is_approx_equal("navidrome", p, ns)):
        return NONE, p, "in_sync"
    if base is None:  # no history: fill the missing side, never overwrite a real rating
        if p > 0 and ns == 0:
            return TO_NAV, p, "fill_nav"
        if ns > 0 and p == 0:
            return TO_PLEX, n, "fill_plex"
        return CONFLICT, p, "unpaired_conflict"
    plex_changed = abs(p - base) > 0.01
    nav_changed = not ratings.is_approx_equal("navidrome", base, ns)
    if plex_changed and not nav_changed:
        return TO_NAV, p, "plex_changed"
    if nav_changed and not plex_changed:
        return TO_PLEX, n, "nav_changed"
    if plex_changed and nav_changed:
        if plex_ts and nav_ts and float(nav_ts) > float(plex_ts):
            return TO_PLEX, n, "both_changed_nav_newer"
        return TO_NAV, p, "both_changed_plex_wins"
    return NONE, p, "stale_snapshot"


def _norm(text: Any) -> str:
    s = unicodedata.normalize("NFKD", str(text or "")).lower()
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", s)).strip()


def accept_match(nav: Dict[str, Any], plex: Dict[str, Any]) -> bool:
    """Metadata-only match guard: identical normalized title and artist (so no remix/live/other-artist
    hits), same album when both have one, duration within 2 s when both are known."""
    if not _norm(nav.get("title")) or _norm(nav.get("title")) != _norm(plex.get("title")):
        return False
    if _norm(nav.get("artist")) != _norm(plex.get("grandparentTitle") or plex.get("originalTitle")):
        return False
    n_alb, p_alb = _norm(nav.get("album")), _norm(plex.get("parentTitle"))
    if n_alb and p_alb and n_alb != p_alb:
        return False
    n_dur, p_dur = float(nav.get("duration") or 0), float(plex.get("duration") or 0) / 1000.0
    return not (n_dur and p_dur and abs(n_dur - p_dur) > DURATION_TOLERANCE_S)


def load_pairs(path: str) -> Dict[str, Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_pairs(path: str, pairs: Dict[str, Dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(pairs, f)
    os.replace(tmp, path)
