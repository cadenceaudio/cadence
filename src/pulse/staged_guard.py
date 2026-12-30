"""Hold the automatic daypart shift while the user is reviewing a mix they staged by hand.

A staged-but-unpushed Daily Pulse mix does not mark its daypart as done, so every auto-check (window focus, Save,
wake, timer) saw the shift as still due, started a second generation (progress popup) and would then push it over
the mix being reviewed. A mix staged for the due daypart today holds the auto shift for a few hours.
"""
import json
import os
from datetime import datetime
import re
from typing import Any, Dict, Optional

import config

HOLD_HOURS = 6.0
_VALID_PHASES = ("morning", "afternoon", "evening")
_TITLE_PHASE_RE = re.compile(r"(?:[·•\-]|\()\s*(morning|afternoon|evening)\)?\s*$", re.IGNORECASE)


def extract_payload_phase(payload: Optional[Dict[str, Any]]) -> Optional[str]:
    """Extracts normalized circadian daypart ('morning'/'afternoon'/'evening') from a pulse payload or history entry."""
    if not isinstance(payload, dict):
        return None
    candidates = [
        payload.get("phase"),
        ((payload.get("daily_context_summary") or {}).get("pulse_context") or {}).get("daypart"),
        (payload.get("pulse_context") or {}).get("daypart"),
    ]
    for raw in candidates:
        norm = str(raw or "").strip().lower()
        if norm in _VALID_PHASES:
            return norm
    title = str(payload.get("title") or "").strip()
    if title:
        match = _TITLE_PHASE_RE.search(title)
        if match:
            return match.group(1).lower()
    return None


def is_payload_for_today(payload: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> bool:
    """True only if `payload` was created on `now`'s local calendar date (or carries today's explicit full date)."""
    if not isinstance(payload, dict):
        return False
    dt = now or datetime.now()
    dt_local = dt.astimezone() if dt.tzinfo is not None else dt
    today_date = dt_local.date()

    raw_iso = payload.get("created_at_iso")
    if raw_iso:
        try:
            created = datetime.fromisoformat(str(raw_iso).strip().replace("Z", "+00:00"))
            if created.tzinfo is not None:
                created = created.astimezone(dt.tzinfo) if dt.tzinfo is not None else created.astimezone()
            return created.date() == today_date
        except (ValueError, TypeError):
            return False

    # Fallback only for minimal test fixtures lacking created_at_iso: require full date, never bare weekday or title.
    today_str = dt_local.strftime("%Y-%m-%d")
    mon_padded = dt_local.strftime("%b %d, %Y")
    mon_unpadded = f"{dt_local.strftime('%b')} {dt_local.day}, {dt_local.year}"
    text = " ".join(str(payload.get(k) or "") for k in ("rationale", "prompt_used", "prompt"))
    return any(tok in text for tok in (today_str, mon_padded, mon_unpadded))


def is_staged_for_current_shift(
    payload: Optional[Dict[str, Any]],
    now: Optional[datetime] = None,
    active_phase: Optional[str] = None,
    enable_living: bool = False,
) -> bool:
    """True when `payload` belongs to today AND (in Living mode) matches `active_phase` if phase-tagged."""
    if not is_payload_for_today(payload, now=now):
        return False
    if enable_living and active_phase and active_phase.lower() != "pre_morning":
        p_phase = extract_payload_phase(payload)
        if p_phase is not None and p_phase != active_phase.lower():
            return False
    return True


def prune_stale_pending_state(
    state: Dict[str, Any],
    now: Optional[datetime] = None,
    save_fn: Any = None,
    active_phase: Optional[str] = None,
    enable_living: bool = False,
) -> bool:
    """Clears `pending_push_*` from prior days or superseded shifts so wake catch-up never retries stale mixes."""
    if not isinstance(state, dict):
        return False
    pending_date = state.get("pending_push_date")
    pending_pl = state.get("pending_push_playlist")
    if not pending_date and not pending_pl:
        return False

    dt = now or datetime.now()
    today_str = dt.strftime("%Y-%m-%d")
    has_provenance = isinstance(pending_pl, dict) and bool(
        pending_pl.get("created_at_iso")
        or any(pending_pl.get(k) for k in ("rationale", "prompt_used", "prompt"))
    )
    if pending_date != today_str:
        stale = True
    elif isinstance(pending_pl, dict) and has_provenance:
        stale = not is_staged_for_current_shift(pending_pl, dt, active_phase, enable_living)
    elif isinstance(pending_pl, dict) and enable_living and active_phase and active_phase.lower() != "pre_morning":
        p_phase = extract_payload_phase(pending_pl)
        stale = p_phase is not None and p_phase != active_phase.lower()
    else:
        stale = False
    if not stale:
        return False

    state["pending_push_date"] = ""
    state["pending_push_playlist"] = None
    if state.get("last_status") == "queued_offline_push":
        state["last_status"] = "idle"
    if callable(save_fn):
        save_fn(state)
    return True


def prune_stale_staged_file(now: Optional[datetime] = None, path: Optional[str] = None) -> bool:
    """Removes `pending_playlist.json` if it is a past-day automated `daily_pulse` staging file."""
    target = path or config.PENDING_PLAYLIST_JSON
    if not target or not os.path.exists(target):
        return False
    try:
        with open(target, "r", encoding="utf-8") as f:
            env = json.load(f)
    except (OSError, ValueError, TypeError):
        return False
    if not isinstance(env, dict) or str(env.get("origin") or "") != "daily_pulse":
        return False
    raw_iso = env.get("created_at_iso")
    if not raw_iso:
        return False
    dt = now or datetime.now()
    dt_local = dt.astimezone() if dt.tzinfo is not None else dt
    try:
        created = datetime.fromisoformat(str(raw_iso).strip().replace("Z", "+00:00"))
        if created.tzinfo is not None:
            created = created.astimezone(dt.tzinfo) if dt.tzinfo is not None else created.astimezone()
    except (ValueError, TypeError):
        return False
    if created.date() < dt_local.date():
        try:
            os.remove(target)
            return True
        except OSError:
            return False
    return False


def find_blocking_history_entry(
    history_entries: Any,
    today_str: str,
    sched_h: int = 7,
    sched_m: int = 0,
    enable_living: bool = True,
    target_phase: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the first history entry that blocks a push on `today_str`, else None.

    Ignores late-night pushes logged on `today_str` prior to `sched_h:sched_m` (e.g. a 00:53 AM push
    of yesterday's Evening mix) and, in Living mode, ignores entries from a different daypart phase.
    """
    if not isinstance(history_entries, list):
        return None
    norm_target_phase = str(target_phase or "").strip().lower()
    for entry in history_entries:
        if not isinstance(entry, dict):
            continue
        raw_entry_date = entry.get("date") or entry.get("completed_date") or ""
        entry_date = raw_entry_date
        parsed_dt = None
        pushed_at = str(entry.get("timestamp") or entry.get("pushed_at") or "")
        if pushed_at:
            try:
                parsed = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    parsed = parsed.astimezone()
                parsed_dt = parsed
            except ValueError:
                parsed_dt = None
        if not entry_date:
            if parsed_dt is not None:
                entry_date = parsed_dt.strftime("%Y-%m-%d")
            else:
                entry_date = pushed_at[:10] if pushed_at.startswith(today_str) else ""

        title = str(entry.get("title", ""))
        if not (
            entry_date == today_str
            and (title.startswith("[Continuum]") or title.startswith("[Cadence]") or title.startswith("[Pulse Daily]"))
            and entry.get("playlist_id")
        ):
            continue
        if (
            not raw_entry_date
            and parsed_dt is not None
            and parsed_dt.strftime("%Y-%m-%d") == today_str
            and parsed_dt < parsed_dt.replace(hour=sched_h, minute=sched_m, second=0, microsecond=0)
        ):
            continue
        if enable_living and norm_target_phase and norm_target_phase != "pre_morning":
            entry_phase = extract_payload_phase(entry)
            if entry_phase is not None and entry_phase != norm_target_phase:
                continue
        return entry
    return None


def staged_for_phase(phase: Optional[str], now: Optional[datetime] = None, path: Optional[str] = None,
                     hold_hours: float = HOLD_HOURS) -> Optional[Dict[str, Any]]:
    """The staged Daily Pulse envelope (dict) that should hold an auto shift into `phase`, else None."""
    path = path or config.PENDING_PLAYLIST_JSON
    now = (now or datetime.now()).astimezone()
    try:
        with open(path, "r", encoding="utf-8") as f:
            env = json.load(f)
        if not isinstance(env, dict) or str(env.get("origin") or "") != "daily_pulse":
            return None
        created = datetime.fromisoformat(str(env.get("created_at_iso"))).astimezone()
    except (OSError, ValueError, TypeError):
        return None
    age_h = (now - created).total_seconds() / 3600.0
    if created.date() != now.date() or age_h < 0 or age_h > hold_hours:
        return None
    daypart = str((((env.get("daily_context_summary") or {}).get("pulse_context")) or {}).get("daypart") or "").lower()
    if daypart and phase and daypart != str(phase).lower():
        return None  # staged for another part of the day: this shift is still wanted
    return env
