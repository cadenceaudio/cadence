"""
src/dj/cooldown.py
Time-windowed artist cooldown calculation, bypass list resolution, and provenance formatting.
"""
from __future__ import annotations

import os
import time
from typing import Any, Dict, Iterable, List, Optional, Set

import config
from dj.history_store import MAX_COOLDOWN_DAYS, load_and_migrate_history_data
import library_db

DEFAULT_COOLDOWN_DAYS: int = 21
MIN_COOLDOWN_DAYS: int = 1
ARTIST_HARD_PACING_DAYS: int = 2


def clamp_cooldown_days(value: Any) -> int:
    """Clamps ARTIST_COOLDOWN_DAYS strictly to the integer range [1, 90]."""
    try:
        parsed = int(str(value).strip())
    except (ValueError, TypeError):
        return DEFAULT_COOLDOWN_DAYS
    return max(MIN_COOLDOWN_DAYS, min(MAX_COOLDOWN_DAYS, parsed))


def get_cooldown_days() -> int:
    """Reads ARTIST_COOLDOWN_DAYS from config, defaulting to 21 (clamped 1-90)."""
    raw = config.get_config("ARTIST_COOLDOWN_DAYS", str(DEFAULT_COOLDOWN_DAYS))
    return clamp_cooldown_days(raw)


def get_bypass_artists_list() -> List[str]:
    """Returns the configured list of cooldown-bypassed artist names (lowercased, deduplicated)."""
    raw = str(config.get_config("COOLDOWN_BYPASS_ARTISTS", "") or "")
    items = [a.strip().lower() for a in raw.split(",") if a.strip()]
    return list(dict.fromkeys(items))


def normalize_bypass_set(bypass: Optional[Iterable[str]] = None) -> Set[str]:
    """Returns a set containing both normalized and lowercased forms of bypassed artists."""
    source = get_bypass_artists_list() if bypass is None else bypass
    out: Set[str] = set()
    for item in source:
        s = str(item or "").strip()
        if not s:
            continue
        out.add(s.lower())
        norm = library_db.normalize_artist_name(s)
        if norm:
            out.add(norm)
    return out


def is_artist_bypassed(artist: Optional[str], bypass: Optional[Iterable[str]] = None) -> bool:
    """Returns True if the artist matches the cooldown bypass set."""
    if not artist:
        return False
    bypass_set = normalize_bypass_set(bypass)
    if not bypass_set:
        return False
    raw_low = str(artist).strip().lower()
    norm = library_db.normalize_artist_name(artist)
    return raw_low in bypass_set or (bool(norm) and norm in bypass_set)


def active_cooldown_artists(
    days: Optional[int] = None,
    bypass: Optional[Iterable[str]] = None,
    history_file: Optional[str] = None,
    now: Optional[float] = None,
    respect_toggle: bool = True,
) -> Set[str]:
    """
    Returns normalized artist names used within `days` that are not in the `bypass` set.
    """
    if respect_toggle and days is None and bypass is None:
        enabled = str(config.get_config("ENABLE_COOLDOWN_HISTORY", "true")).strip().lower() in ("true", "1", "yes")
        if not enabled:
            return set()

    effective_days = clamp_cooldown_days(days if days is not None else get_cooldown_days())
    now_ts = float(now if now is not None else time.time())
    cutoff = now_ts - (effective_days * 86400.0)
    bypass_set = normalize_bypass_set(bypass)

    data = load_and_migrate_history_data(history_file=history_file, days=effective_days, now=now_ts)
    last_used = data.get("artist_last_used", {})

    active: Set[str] = set()
    for a_norm, info in last_used.items():
        if not isinstance(info, dict):
            continue
        try:
            ts = float(info.get("ts", 0))
        except (TypeError, ValueError):
            continue
        if ts <= cutoff:
            continue
        disp = str(info.get("display") or a_norm).strip()
        disp_norm = library_db.normalize_artist_name(disp)
        if a_norm in bypass_set or disp.lower() in bypass_set or (disp_norm and disp_norm in bypass_set):
            continue
        active.add(a_norm)
    return active


def hard_pacing_artists(
    days: int = ARTIST_HARD_PACING_DAYS,
    bypass: Optional[Iterable[str]] = None,
    history_file: Optional[str] = None,
    now: Optional[float] = None,
    respect_toggle: bool = True,
) -> Set[str]:
    """
    Returns normalized artist names used within the hard pacing window (default 2 days / 48 hours).
    Used to prevent back-to-back day artist repetition while allowing smooth soft damping
    for older cooldown history.
    """
    return active_cooldown_artists(
        days=days,
        bypass=bypass,
        history_file=history_file,
        now=now,
        respect_toggle=respect_toggle,
    )


def build_skip_cooldown_provenance(quarantined_count: int) -> Dict[str, str]:
    """Builds Smart Skip Protection & Cooldown provenance strings using active settings."""
    cooldown_enabled = str(config.get_config("ENABLE_COOLDOWN_HISTORY", "true")).strip().lower() in ("true", "1", "yes")
    days = get_cooldown_days()
    bypass_list = get_bypass_artists_list()
    bypass_note = f" Bypassed: {', '.join(bypass_list)}." if bypass_list else ""

    if quarantined_count > 0:
        skip_label = "Smart Skip Protection Active"
        skip_summary = f"{quarantined_count} frequently skipped songs benched from today's mix.{bypass_note}"
        if cooldown_enabled:
            skip_data_returned = (
                f"Safeguarded against {quarantined_count} high-skip tracks; "
                f"enforced {days}-day artist cooldowns.{bypass_note}"
            )
        else:
            skip_data_returned = (
                f"Safeguarded against {quarantined_count} high-skip tracks; "
                f"cooldown history disabled by user policy."
            )
    else:
        skip_label = "Standard Library Safeguards"
        if cooldown_enabled:
            skip_summary = f"Fresh tracks selected with {days}-day artist cooldown safeguards.{bypass_note}"
            skip_data_returned = (
                f"All library tracks eligible; 0 skipped tracks in quarantine; "
                f"{days}-day cooldown spacing enforced.{bypass_note}"
            )
        else:
            skip_summary = "Fresh tracks selected with cooldown safeguards disabled."
            skip_data_returned = "All library tracks eligible; 0 skipped tracks in quarantine; cooldown history disabled."

    if cooldown_enabled:
        skip_input_summary = f"Enforced {days}-day artist cooldown history and negative skip feedback filters.{bypass_note}"
    else:
        skip_input_summary = "Negative skip feedback filters active (cooldown history disabled by user policy)."

    return {
        "skip_label": skip_label,
        "skip_summary": skip_summary,
        "skip_data_returned": skip_data_returned,
        "skip_input_summary": skip_input_summary,
    }
