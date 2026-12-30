"""Shared mastering, dynamic range, rating, and skip-friction quality scoring for candidate ranking."""
from __future__ import annotations

from typing import Any, Dict

COMPILATION_KEYWORDS = frozenset({
    "compilation", "greatest hits", "best of", "collection", "anthology",
    "the very best", "essential", "singles", "the best of",
})


def is_compilation(track: Dict[str, Any]) -> bool:
    """True when release metadata or album title marks a compilation/hits package."""
    fmt = str(track.get("release_format") or "").strip().lower()
    if fmt == "compilation":
        return True
    alb = str(track.get("album") or "").strip().lower()
    if not alb:
        return False
    return any(kw in alb for kw in COMPILATION_KEYWORDS)


def quality_score(
    track: Dict[str, Any],
    *,
    curation_mode: str = "balanced",
    high_energy: bool = False,
) -> float:
    """Returns a bounded quality adjustment in [-0.85, +1.55].

    NULL-safe on missing fields (minimal dicts return 0.0) so unanalyzed tracks
    and existing ranking fixtures remain unaffected.
    """
    score = 0.0

    lra = track.get("lra_lu")
    if lra is not None:
        try:
            lra_val = float(lra)
            if lra_val >= 9.0:
                score += 0.50
            elif lra_val >= 5.5:
                score += 0.25
            elif lra_val < 2.5:
                score -= 0.35
        except (TypeError, ValueError):
            pass

    lufs = track.get("loudness_lufs")
    if lufs is not None:
        try:
            lufs_val = float(lufs)
            if -16.5 <= lufs_val <= -8.0:
                score += 0.25
            elif lufs_val > -6.5 and not high_energy:
                score -= 0.30
        except (TypeError, ValueError):
            pass

    if is_compilation(track):
        score -= 0.35

    is_disc = str(curation_mode or "").strip().lower() in ("discovery", "deep_cuts")
    try:
        ur = float(track.get("user_rating") or 0.0)
    except (TypeError, ValueError):
        ur = 0.0
    if ur >= 9.0:
        score += 0.35 if is_disc else 0.70
    elif ur >= 8.0:
        score += 0.20 if is_disc else 0.45

    try:
        skips = int(track.get("skip_count") or 0)
        plays = int(track.get("organic_plays") or track.get("view_count") or 0)
    except (TypeError, ValueError):
        skips, plays = 0, 0
    if skips >= 2 and skips > plays:
        score -= 0.25

    return round(max(-0.85, min(1.55, score)), 3)
