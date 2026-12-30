"""src/pulse/adoption.py — rules for adopting externally pushed playlists and reporting completion."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from core import playlist_classes
from pulse.living import get_active_circadian_phase


def adopted_phases(updated_at: datetime) -> List[str]:
    """Phase ledger for an adopted playlist; a pre-morning touch is not a completed shift."""
    phase = get_active_circadian_phase(updated_at)
    return [] if phase == "pre_morning" else [phase]


def record_active_playlist_id(
    st: Dict[str, Any],
    title: str,
    playlist_id: Any,
    phase: Optional[str] = None,
) -> None:
    """Records active playlist ID globally and per Continuous daypart slot when applicable."""
    rk = str(playlist_id or "").strip()
    if not rk:
        return
    st["active_playlist_id"] = rk
    slot = playlist_classes.continuous_slot(title)
    key = slot if slot in ("morning", "afternoon", "evening") else (
        phase if phase in ("morning", "afternoon", "evening") else None
    )
    if key:
        ids = dict(st.get("active_playlist_ids") or {})
        ids[key] = rk
        st["active_playlist_ids"] = ids


def adopt_plex_playlists(
    playlists: List[Dict[str, Any]],
    st: Dict[str, Any],
    scheduled_dt: datetime,
    today_str: str,
    today_day_name: str,
) -> bool:
    """Adopts today's already-pushed Plex Daily/Continuous playlist(s) into state; returns True if adopted."""
    matches: List[tuple[datetime, Dict[str, Any], str]] = []
    for pl in playlists or []:
        pl_title = pl.get("title", "")
        if not playlist_classes.is_daily_pulse(pl_title):
            continue
        is_cont = playlist_classes.is_continuous(pl_title)
        if not is_cont and today_day_name.lower() not in pl_title.lower():
            continue
        up_epoch = int(pl.get("updated_at") or pl.get("added_at") or 0)
        if up_epoch <= 0:
            continue
        up_dt = datetime.fromtimestamp(up_epoch)
        if up_dt.strftime("%Y-%m-%d") != today_str:
            continue
        if is_cont and up_dt < scheduled_dt:
            continue
        matches.append((up_dt, pl, pl_title))

    if not matches:
        return False

    matches.sort(key=lambda item: item[0])
    phases: List[str] = []
    for up_dt, pl, pl_title in matches:
        for p in adopted_phases(up_dt):
            if p not in phases:
                phases.append(p)
        slot = playlist_classes.continuous_slot(pl_title)
        if slot in ("morning", "afternoon", "evening") and slot not in phases:
            phases.append(slot)
        record_active_playlist_id(st, pl_title, pl.get("rating_key"), phase=slot)

    latest_dt, _, latest_title = matches[-1]
    st["last_completed_date"] = today_str
    st["last_completed_title"] = latest_title
    st["last_completed_at"] = latest_dt.isoformat(timespec="seconds")
    st["last_status"] = "pushed"
    st["phases_completed"] = phases
    return True


def adopt_navidrome_playlists(
    playlists: List[Dict[str, Any]],
    st: Dict[str, Any],
    scheduled_dt: datetime,
    today_str: str,
    today_day_name: str,
    now: datetime,
) -> bool:
    """Adopts today's already-pushed Navidrome Daily/Continuous playlist(s) into state; returns True if adopted."""
    matches: List[tuple[datetime, Dict[str, Any], str]] = []
    for pl in playlists or []:
        pl_name = pl.get("name", "")
        if not playlist_classes.is_daily_pulse(pl_name):
            continue
        is_cont = playlist_classes.is_continuous(pl_name)
        if not is_cont and today_day_name.lower() not in pl_name.lower():
            continue
        if navidrome_adoptable(pl, today_str, now, scheduled_dt):
            matches.append((navidrome_changed_at(pl) or now, pl, pl_name))

    if not matches:
        return False

    matches.sort(key=lambda item: item[0])
    phases: List[str] = []
    for nd_at, pl, pl_name in matches:
        for p in adopted_phases(nd_at):
            if p not in phases:
                phases.append(p)
        slot = playlist_classes.continuous_slot(pl_name)
        if slot in ("morning", "afternoon", "evening") and slot not in phases:
            phases.append(slot)
        record_active_playlist_id(st, pl_name, pl.get("id"), phase=slot)

    latest_at, _, latest_name = matches[-1]
    st["last_completed_date"] = today_str
    st["last_completed_title"] = latest_name
    st["last_completed_at"] = latest_at.isoformat(timespec="seconds")
    st["last_status"] = "pushed"
    st["phases_completed"] = phases
    return True


def heal_ghost_phases(st: Dict[str, Any], now: datetime) -> List[str]:
    """Prune stale ghost phases carried over from earlier days.

    If state records phases whose scheduled time is after last_completed_at on today's date
    (e.g. afternoon or evening listed as completed when last_completed_at was 08:02 AM),
    those subsequent phases are ghosts from a previous day's ledger.
    """
    today = now.strftime("%Y-%m-%d")
    if st.get("last_completed_date") != today:
        return []

    phases = [p for p in st.get("phases_completed", []) if isinstance(p, str)]
    if not phases:
        return []

    last_comp_str = st.get("last_completed_at")
    if not last_comp_str:
        return phases

    try:
        last_dt = datetime.fromisoformat(str(last_comp_str))
        if last_dt.tzinfo is not None:
            last_dt = last_dt.astimezone().replace(tzinfo=None)
    except Exception:
        return phases

    if last_dt.date() != now.date():
        return []

    from pulse.living import get_circadian_schedule
    sched_list = get_circadian_schedule()
    sched_map = {row["phase"]: row["time"] for row in sched_list if isinstance(row, dict) and "phase" in row}

    skipped = set(st.get("skipped_phases", []))
    valid: List[str] = []
    for p in phases:
        if p in skipped:
            valid.append(p)
            continue
        sched_time_str = sched_map.get(p)
        if not sched_time_str:
            valid.append(p)
            continue
        try:
            sh, sm = [int(x) for x in sched_time_str.split(":", 1)]
            sched_dt = now.replace(hour=sh, minute=sm, second=0, microsecond=0)
        except Exception:
            valid.append(p)
            continue

        # If the shift's scheduled time is more than 30 minutes after last_dt,
        # it cannot have completed at last_dt.
        if sched_dt - timedelta(minutes=30) > last_dt:
            continue
        valid.append(p)

    return valid


def sync_and_heal_phases(st: Dict[str, Any], now: datetime, save_fn: Optional[Any] = None) -> List[str]:
    """Sanitize phase ledger against ghost phases and persist healed state if modified."""
    today = now.strftime("%Y-%m-%d")
    if st.get("last_completed_date") != today:
        return []
    healed = heal_ghost_phases(st, now)
    if healed != list(st.get("phases_completed", [])):
        st["phases_completed"] = healed
        if st.get("last_phase") and st.get("last_phase") not in healed:
            st["last_phase"] = healed[-1] if healed else "morning"
        if callable(save_fn):
            save_fn(st)
    return healed


def stamp_completed_push(st: Dict[str, Any], title: str, now: datetime, phase: Optional[str] = None) -> None:
    """Record a completed push without inheriting an earlier day's phase ledger.

    Strict same-day boundary: stamping today's date on yesterday's ledger would make every shift
    look done and block subsequent afternoon/evening evolution.
    """
    today = now.strftime("%Y-%m-%d")
    phases = list(st.get("phases_completed", [])) if st.get("last_completed_date") == today else []
    if phase and phase != "pre_morning" and phase not in phases:
        phases.append(phase)
    st["phases_completed"] = phases
    if phase and phase != "pre_morning":
        st["last_phase"] = phase
    st["last_completed_date"] = today
    st["last_completed_title"] = title
    st["last_completed_at"] = now.isoformat(timespec="seconds")


def complete_push_state(st: Dict[str, Any], title: str, now: datetime, phase: Optional[str] = None) -> None:
    """Convenience helper to record push completion, prune pending state, and set status to pushed."""
    if not phase:
        from pulse.living import get_active_circadian_phase
        phase = get_active_circadian_phase(now)
    stamp_completed_push(st, title, now, phase=phase)
    st["status"] = "idle"
    st["pending_push_date"] = ""
    st["pending_push_playlist"] = None
    st["last_status"] = "pushed"


def skip_next_shift(st: Dict[str, Any], now: datetime, apply: bool = True) -> Optional[Dict[str, Any]]:
    """Mark the next scheduled daypart shift today as done so the auto run skips it once.

    Returns {'phase', 'time'} for the skipped (or, with apply=False, skippable) shift, or None when
    no shift remains today.
    """
    from pulse.living import get_next_circadian_phase
    nxt = get_next_circadian_phase(now)
    if nxt is None:
        return None
    if apply:
        today = now.strftime("%Y-%m-%d")
        same_day = st.get("last_completed_date") == today
        phases = list(st.get("phases_completed", [])) if same_day else []
        skipped = list(st.get("skipped_phases", [])) if same_day else []
        if nxt["phase"] not in phases:
            phases.append(nxt["phase"])
        if nxt["phase"] not in skipped:
            skipped.append(nxt["phase"])
        st["phases_completed"] = phases
        st["skipped_phases"] = skipped
        st["last_completed_date"] = today
    return nxt


def _local_naive(ts: Any) -> Optional[datetime]:
    """Parse a Subsonic ISO timestamp (UTC 'Z' or offset) into naive local time."""
    try:
        dt = datetime.fromisoformat(str(ts or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone().replace(tzinfo=None) if dt.tzinfo else dt


def navidrome_changed_at(pl: Dict[str, Any]) -> Optional[datetime]:
    return _local_naive(pl.get("changed") or pl.get("created"))


def navidrome_adoptable(pl: Dict[str, Any], today_str: str, now: datetime, scheduled_dt: datetime) -> bool:
    """True when a Navidrome playlist counts as today's completed push.

    An evergreen Continuous playlist must have changed on/after today's first scheduled shift.
    """
    changed = navidrome_changed_at(pl)
    if changed is None or changed.strftime("%Y-%m-%d") != today_str:
        return False
    if playlist_classes.is_continuous(pl.get("name") or ""):
        return now >= scheduled_dt and changed >= scheduled_dt
    return True


def jellyfin_changed_at(pl: Dict[str, Any]) -> Optional[datetime]:
    """Last change of a Jellyfin playlist item (DateLastSaved, else DateCreated), in naive local time."""
    raw = str(pl.get("DateLastSaved") or pl.get("DateCreated") or "")
    head, dot, frac = raw.rstrip("Z").partition(".")  # Jellyfin sends 7 fractional digits; older Pythons accept at most 6
    stamp = f"{head}{dot}{frac[:6]}{'Z' if raw.endswith('Z') else ''}" if raw else ""
    return _local_naive(stamp)


def jellyfin_adoptable(pl: Dict[str, Any], today_str: str, now: datetime, scheduled_dt: datetime) -> bool:
    """True when a Jellyfin playlist counts as today's completed push (same rule as Navidrome)."""
    changed = jellyfin_changed_at(pl)
    if changed is None or changed.strftime("%Y-%m-%d") != today_str:
        return False
    if playlist_classes.is_continuous(pl.get("Name") or ""):
        return now >= scheduled_dt and changed >= scheduled_dt
    return True


def living_completed_today(completed: bool, living_flag: str, phases_completed: List[str]) -> bool:
    """In living mode the day only counts as pushed once a real shift has completed."""
    if str(living_flag).lower() in ("true", "1", "yes") and not phases_completed:
        return False
    return completed
