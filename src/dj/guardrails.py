"""
src/dj/guardrails.py
Unified Artist Diversity & Repetition Guardrails for Cadence.
Applies consistently across AI DJ, Smart Local DJ, Daily Pulse, Quick Vibes, and Hevy Routine Sync.
"""
from __future__ import annotations

import os
from typing import Any, Dict, Optional

try:
    from config import get_config
except ImportError:
    try:
        from src.config import get_config
    except ImportError:
        def get_config(key, default=None):
            return os.environ.get(key, default)


def resolve_artist_guardrails(
    duration_minutes: int = 45,
    curation_mode: str = "balanced",
    policy_override: Optional[str] = None,
    spacing_override: Optional[int] = None,
    enable_cooldown_override: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Computes exact artist repetition limits, candidate pool caps, track separation,
    and prompt instructions based on user settings and playlist duration.

    Policies:
      - 'dynamic' (default):
          duration <= 60m:  max 1 track per artist
          duration <= 120m: max 2 tracks per artist (min 5 tracks apart)
          duration <= 240m: max 3 tracks per artist (min 8 tracks apart)
          duration <= 360m: max 4 tracks per artist (min 10 tracks apart)
          duration > 360m:  max 5 tracks per artist (min 12 tracks apart)
          * Discovery mode caps dynamic scaling at 2 tracks max.
      - 'strict': exactly 1 track per artist regardless of duration.
      - 'relaxed': allows up to 3 tracks per artist even on medium playlists.
      - 'unrestricted': no cap (999), but still enforces minimum spacing.
    """
    policy = (policy_override or get_config("ARTIST_CAP_POLICY", "dynamic") or "dynamic").strip().lower()
    norm_mode = (curation_mode or "balanced").strip().lower()
    if norm_mode == "deep_cuts":
        norm_mode = "discovery"

    # 1. Resolve Cooldown History Enabled flag
    if enable_cooldown_override is not None:
        cooldown_enabled = bool(enable_cooldown_override)
    else:
        cooldown_val = get_config("ENABLE_COOLDOWN_HISTORY", "true")
        cooldown_enabled = str(cooldown_val).strip().lower() in ("true", "1", "yes")

    # 2. Resolve Minimum Track Separation Spacing
    if spacing_override is not None and spacing_override >= 0:
        min_spacing = int(spacing_override)
    else:
        try:
            min_spacing = int(get_config("MIN_ARTIST_SEPARATION_TRACKS", "5") or "5")
        except Exception:
            min_spacing = 5

    # 3. Calculate Max Tracks per Artist and Pool Cap
    # Note: pool_cap is intentionally decoupled and relaxed (up to 4-5 tracks per artist)
    # so that the LLM candidate pool contains multiple options from prime anchor artists,
    # while max_per_artist in the final staged playlist enforces the user's strict repetition rules.
    if policy == "strict":
        max_per_artist = 1
        pool_cap = 3
        min_spacing = 0  # Not applicable when max 1
    elif policy == "relaxed":
        max_per_artist = 3 if duration_minutes > 45 else 2
        pool_cap = max(4, max_per_artist + 2)
        if norm_mode == "discovery":
            max_per_artist = min(max_per_artist, 2)
            pool_cap = 3
    elif policy == "unrestricted":
        max_per_artist = 999
        pool_cap = 6
        min_spacing = max(1, min_spacing)
    else:
        # Default: 'dynamic'
        if duration_minutes <= 60:
            max_per_artist = 1
            pool_cap = 3
            min_spacing = 0
        elif duration_minutes <= 120:
            max_per_artist = 2
            pool_cap = 4
            min_spacing = min(min_spacing, 5)
        elif duration_minutes <= 240:
            max_per_artist = 3
            pool_cap = 5
            min_spacing = min(min_spacing, 8)
        elif duration_minutes <= 360:
            max_per_artist = 4
            pool_cap = 5
            min_spacing = min(min_spacing, 10)
        else:
            max_per_artist = 5
            pool_cap = 6
            min_spacing = min(min_spacing, 12)

        # Discovery mode guardrail: cap at max 2 in final playlist, max 3 in candidate pool
        if norm_mode == "discovery":
            max_per_artist = min(max_per_artist, 2)
            pool_cap = min(pool_cap, 3)

    # 4. Format Prompt Rule for LLM (Zero ambiguity)
    if max_per_artist == 1:
        prompt_rule = (
            "4. SONIC COHESION, ERA HARMONY & ARTIST DIVERSITY:\n"
            "   - Anchor the playlist around a cohesive sonic palette (1-2 complementary genres/styles) tailored to the workout intent.\n"
            "   - Transition smoothly between adjacent tracks: avoid jarring genre or era leaps.\n"
            "   - Sequence adjacent tracks by compatible tempo/BPM, rhythmic feel, and instrumentation.\n"
            "   - MAXIMUM 1 TRACK PER ARTIST across the entire playlist (strict requirement).\n"
            "   - ABSOLUTELY ZERO DUPLICATE SONGS: Never select two tracks with the same song title."
        )
    elif max_per_artist < 999:
        prompt_rule = (
            f"4. SONIC COHESION, ERA HARMONY & ARTIST DIVERSITY:\n"
            f"   - Anchor the playlist around a cohesive sonic palette (1-2 complementary genres/styles) tailored to the workout intent.\n"
            f"   - Transition smoothly between adjacent tracks: avoid jarring genre or era leaps.\n"
            f"   - Sequence adjacent tracks by compatible tempo/BPM, rhythmic feel, and instrumentation.\n"
            f"   - MAXIMUM {max_per_artist} NON-CONSECUTIVE TRACKS PER ARTIST across this extended session.\n"
            f"   - MINIMUM SPACING: When repeating an artist, separate their songs by at least {min_spacing} intervening tracks by different artists.\n"
            f"   - ABSOLUTELY ZERO DUPLICATE SONGS: Never select two tracks with the same song title."
        )
    else:
        prompt_rule = (
            "4. SONIC COHESION, ERA HARMONY & ARTIST DIVERSITY:\n"
            "   - Anchor the playlist around a cohesive sonic palette tailored to the workout intent.\n"
            "   - Transition smoothly between adjacent tracks: avoid jarring genre or era leaps.\n"
            "   - ABSOLUTELY ZERO BACK-TO-BACK TRACKS BY THE SAME ARTIST: When featuring an artist multiple times, separate appearances by at least 4 intervening songs.\n"
            "   - ABSOLUTELY ZERO DUPLICATE SONGS: Never select two tracks with the same song title."
        )

    return {
        "policy": policy,
        "cooldown_enabled": cooldown_enabled,
        "max_per_artist": max_per_artist,
        "max_per_artist_in_pool": pool_cap,
        "min_artist_spacing": min_spacing,
        "prompt_rule_text": prompt_rule,
    }
