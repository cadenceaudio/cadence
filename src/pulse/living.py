"""
src/pulse/living.py
Living Chameleon Pulse: Circadian daypart determination, active playback guards,
same-day-only catch-up evaluation, and in-place playlist mutation.
"""
from __future__ import annotations

from datetime import datetime, time as dtime, timedelta
import json
import time
from typing import Any, Dict, List, Optional, Tuple

import config
from config import get_config
from core import playlist_classes
from logger import get_logger
from pulse._compat import resolve_hook
from pulse.history import get_daily_pulse_history

logger = get_logger("living", category="PULSE")

# Default Circadian Daypart Time Windows
DEFAULT_MORNING_TIME = config.DEFAULT_MORNING_TIME
DEFAULT_AFTERNOON_TIME = config.DEFAULT_AFTERNOON_TIME
DEFAULT_EVENING_TIME = config.DEFAULT_EVENING_TIME

# Minimum gap between retries of the same failed daypart shift
SHIFT_RETRY_COOLDOWN_SECONDS = 600


def parse_daypart_time(time_str: str, default: str = "07:30") -> Tuple[int, int]:
    """Parses 'HH:MM' string into (hour, minute), defaulting safely."""
    try:
        clean = (time_str or default).strip()
        parts = clean.split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return (h, m)
    except Exception:
        clean_def = default.split(":")
        return (int(clean_def[0]), int(clean_def[1]))


def get_circadian_schedule() -> List[Dict[str, Any]]:
    """
    Returns the ordered daypart schedule: [{'phase', 'time' ('HH:MM'), 'enabled'}].
    Morning (DAILY_PULSE_TIME) is the daily ignition and is always enabled; Afternoon and
    Evening can be switched off with ENABLE_PULSE_AFTERNOON / ENABLE_PULSE_EVENING.
    """
    cfg_fn = resolve_hook("get_config", get_config)

    def _enabled(key: str) -> bool:
        return (cfg_fn(key, "true") or "true").strip().lower() in ("true", "1", "yes")

    rows = [
        ("morning", "DAILY_PULSE_TIME", DEFAULT_MORNING_TIME, True),
        ("afternoon", "PULSE_AFTERNOON_TIME", DEFAULT_AFTERNOON_TIME, _enabled("ENABLE_PULSE_AFTERNOON")),
        ("evening", "PULSE_EVENING_TIME", DEFAULT_EVENING_TIME, _enabled("ENABLE_PULSE_EVENING")),
    ]
    schedule = []
    for phase, key, default, enabled in rows:
        h, m = parse_daypart_time((cfg_fn(key, default) or default).strip(), default)
        schedule.append({"phase": phase, "time": f"{h:02d}:{m:02d}", "enabled": enabled})
    return schedule


def get_active_circadian_phase(dt: Optional[datetime] = None) -> str:
    """
    Evaluates current time against the enabled morning/afternoon/evening boundaries.
    A disabled phase extends the previous one (e.g. Afternoon off: Morning holds until Evening).
    Returns: 'morning', 'afternoon', 'evening', or 'pre_morning'.
    """
    now_time = (dt or datetime.now()).time()
    active = "pre_morning"  # Before the scheduled morning pulse
    for row in get_circadian_schedule():
        h, m = parse_daypart_time(row["time"])
        if row["enabled"] and now_time >= dtime(h, m):
            active = row["phase"]
    return active


def get_next_circadian_phase(dt: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    """Returns the next enabled daypart still ahead today ({'phase', 'time'}), or None."""
    now_time = (dt or datetime.now()).time()
    for row in get_circadian_schedule():
        h, m = parse_daypart_time(row["time"])
        if row["enabled"] and dtime(h, m) > now_time:
            return {"phase": row["phase"], "time": row["time"]}
    return None


def get_phase_window(
    phase: str,
    dt: Optional[datetime] = None,
    cfg_fn: Any = get_config,
) -> Tuple[datetime, datetime]:
    """Returns (start_dt, end_dt) for the given circadian phase."""
    now_dt = dt or datetime.now()
    schedule = get_circadian_schedule()
    norm_phase = "morning" if phase == "pre_morning" else phase

    phase_row = next((r for r in schedule if r["phase"] == norm_phase), None)
    default_start = DEFAULT_MORNING_TIME if norm_phase == "morning" else (
        DEFAULT_AFTERNOON_TIME if norm_phase == "afternoon" else DEFAULT_EVENING_TIME
    )
    start_time_str = phase_row["time"] if phase_row else default_start
    sh, sm = parse_daypart_time(start_time_str, default_start)
    start_dt = now_dt.replace(hour=sh, minute=sm, second=0, microsecond=0)

    phases = [r["phase"] for r in schedule]
    idx = phases.index(norm_phase) if norm_phase in phases else -1
    next_phase_row = None
    if idx >= 0:
        for r in schedule[idx + 1:]:
            if r.get("enabled"):
                next_phase_row = r
                break

    if next_phase_row:
        eh, em = parse_daypart_time(next_phase_row["time"])
    else:
        end_time_str = (
            cfg_fn("PULSE_EVENING_END_TIME", cfg_fn("BASELINE_BEDTIME", "23:00")) or "23:00"
        ).strip()
        eh, em = parse_daypart_time(end_time_str, default="23:00")

    end_dt = now_dt.replace(hour=eh, minute=em, second=0, microsecond=0)
    if end_dt <= start_dt:
        end_dt += timedelta(days=1)

    return (start_dt, end_dt)


def calculate_shift_duration(
    phase: str,
    now_dt: Optional[datetime] = None,
    cfg_fn: Any = get_config,
) -> int:
    """
    Calculates shift duration in minutes: gap until the next enabled shift boundary
    (evening: until PULSE_EVENING_END_TIME or BASELINE_BEDTIME, default 23:00),
    clamped to 45 min–DAILY_PULSE_DURATION.
    """
    current_dt = now_dt or datetime.now()
    _, end_dt = get_phase_window(phase, dt=current_dt, cfg_fn=cfg_fn)
    gap_minutes = int((end_dt - current_dt).total_seconds() / 60)
    try:
        max_dur = int(cfg_fn("DAILY_PULSE_DURATION", str(config.DAILY_PULSE_DURATION)) or 60)
    except Exception:
        max_dur = 60
    max_dur = max(45, max_dur)
    return max(45, min(max_dur, gap_minutes))


def evaluate_living_pulse_decision(
    state: Dict[str, Any],
    now: Optional[datetime] = None,
    force_retry: bool = False,
) -> Dict[str, Any]:
    """
    Deterministically evaluates whether today's Living Pulse needs initial creation,
    a daypart shift (Morning -> Afternoon or Afternoon -> Evening), or should hold.

    INVARIANT ENFORCED: Same-day-only catchup.
    If state['last_completed_date'] != today_str, any past-day records are completely
    ignored for catchup. It only curates for today's active phase.
    """
    dt = now or datetime.now()
    today_str = dt.strftime("%Y-%m-%d")
    current_phase = get_active_circadian_phase(dt)

    # If it's pre-morning and not forced, wait for morning schedule
    if current_phase == "pre_morning" and not force_retry:
        return {
            "should_run": False,
            "reason": "waiting_for_morning_schedule",
            "phase": current_phase,
            "target_date": today_str,
        }

    # Evaluate against today's completed state
    last_completed_date = state.get("last_completed_date", "")
    phases_completed = list(state.get("phases_completed", []))

    # Reset phase ledger if last completed was a previous day (strict same-day boundary)
    if last_completed_date != today_str:
        phases_completed = []

    # Map pre_morning when force_retry is True to morning phase
    effective_phase = "morning" if current_phase == "pre_morning" else current_phase

    # If the active phase has already run today, nothing to do
    if effective_phase in phases_completed:
        return {
            "should_run": False,
            "reason": f"phase_{effective_phase}_already_completed",
            "phase": effective_phase,
            "target_date": today_str,
            "phases_completed": phases_completed,
        }

    # Missed shift check: if asleep past a shift time, run on wake only when > 50% window remains
    if not force_retry:
        start_dt, end_dt = get_phase_window(effective_phase, dt=dt)
        total_window = (end_dt - start_dt).total_seconds()
        if total_window > 0 and dt > start_dt:
            remaining = (end_dt - dt).total_seconds()
            if remaining <= (total_window / 2.0):
                return {
                    "should_run": False,
                    "reason": f"missed_shift_{effective_phase}_less_than_half_window_remains",
                    "phase": effective_phase,
                    "target_date": today_str,
                    "phases_completed": phases_completed,
                }

    # Determine whether this is an initial creation or an in-place shift
    is_initial = (last_completed_date != today_str or not phases_completed)
    action_type = "initial_creation" if is_initial else f"shift_to_{effective_phase}"

    return {
        "should_run": True,
        "action_type": action_type,
        "phase": effective_phase,
        "target_date": today_str,
        "is_initial": is_initial,
        "phases_completed": phases_completed,
        "existing_playlist_title": state.get("last_completed_title", ""),
    }


def shift_attempt_crashed(state: Dict[str, Any], pid_alive: Any) -> bool:
    """True when the last shift attempt was killed rather than failed (app quit/kill -9, crash).

    A killed worker leaves status 'generating'/'pushing' with a dead pid (or was already marked as a
    recovered stale lease). Such an attempt did no LLM work worth protecting, so it must not trigger
    the failed-shift retry cooldown.
    """
    status = state.get("status")
    pid = int(state.get("in_flight_pid", 0) or 0)
    if status in ("generating", "pushing") and pid > 0 and not pid_alive(pid):
        return True
    return status == "failed" and "stale/crashed" in str(state.get("last_error", ""))


def is_active_playback_playing(
    rating_key: Optional[str] = None,
    playlist_title: Optional[str] = None,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> bool:
    """
    Active Playback Guard: Queries Plex /status/sessions to determine if the
    specified playlist (or any track within it) is currently streaming.
    Returns True if actively playing (so mutation should be deferred).
    """
    cfg_fn = resolve_hook("get_config", get_config)
    guard_enabled = str(cfg_fn("ENABLE_PLAYBACK_GUARD", "true")).lower() in ("true", "1", "yes")
    if not guard_enabled:
        return False

    try:
        import plex_client
        res = plex_client.test_connection(base_url=base_url, token=token)
        if not res.get("success"):
            return False

        b_url = res.get("base_url") or ""
        headers = plex_client._make_headers(token=token)
        resp_bytes, _ = plex_client._send_resilient_request(
            f"{b_url}/status/sessions",
            headers=headers,
            timeout=4,
            max_retries=1,
            base_url=b_url,
        )
        data = json.loads(resp_bytes.decode("utf-8"))
        sessions = data.get("MediaContainer", {}).get("Metadata", [])
        if not sessions:
            return False

        target_rk = str(rating_key or "").strip()
        target_title = str(playlist_title or "").strip().lower()
        if not target_rk and not target_title:
            return False

        for s in sessions:
            s_keys = {
                str(s.get("ratingKey") or "").strip(),
                str(s.get("parentRatingKey") or "").strip(),
                str(s.get("grandparentRatingKey") or "").strip(),
                str(s.get("playlistRatingKey") or "").strip(),
                str(s.get("playlistID") or "").strip(),
            }
            p_key = str(s.get("playlistKey") or "").strip()
            if p_key:
                s_keys.add(p_key.split("/")[-1])
                s_keys.add(p_key)
            s_keys.discard("")
            if target_rk and target_rk in s_keys:
                return True
            if target_title:
                s_title = str(s.get("playlistTitle") or s.get("title") or "").strip().lower()
                if s_title and s_title == target_title:
                    return True
        return False
    except Exception as exc:
        logger.debug("Active playback check non-fatal notice: %s", exc)
        return False


def execute_living_daypart_shift(
    phase: str,
    target_date: str,
    duration_minutes: Optional[int] = None,
    curation_mode: Optional[str] = None,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
    force_retry: bool = False,
) -> Dict[str, Any]:
    """
    Executes a living in-place daypart shift (e.g. into Afternoon or Evening).
    Checks active playback guard to avoid disrupting streaming listeners.
    Curates fresh tracks matching the afternoon/evening circadian archetype,
    and updates today's existing [Pulse Daily] playlist in-place.
    duration_minutes / curation_mode default to the configured Daily Pulse values.
    """
    from pulse.orchestrator import generate_daily_pulse
    from pulse.scheduler import (
        _is_pid_alive,
        acquire_pulse_execution_lease,
        load_daily_pulse_state,
        save_daily_pulse_state,
    )

    state = load_daily_pulse_state()
    cfg_fn = resolve_hook("get_config", get_config)
    lifecycle_model = (cfg_fn("CADENCE_LIFECYCLE_MODEL", "evergreen") or "evergreen").strip().lower()
    if lifecycle_model == "evergreen_shifts":
        existing_title = playlist_classes.continuous_title_for(lifecycle_model, phase)
        existing_rk = (state.get("active_playlist_ids") or {}).get(phase)
    else:
        existing_title = state.get("last_completed_title", "")
        existing_rk = state.get("active_playlist_id")

    # 0. Shift duration: size to gap until next enabled shift, clamped to 45 min–DAILY_PULSE_DURATION
    if not duration_minutes or duration_minutes <= 0:
        duration_minutes = calculate_shift_duration(phase, now_dt=datetime.now())

    # 0b. Retry cooldown: a failed shift stays open, so throttle re-curation (LLM spend)
    last_try = state.get("last_shift_attempt") or {}
    if shift_attempt_crashed(state, _is_pid_alive):
        logger.warning("Previous %s shift worker died mid-run (pid %s); retrying now instead of waiting out the cooldown",
                       last_try.get("phase"), state.get("in_flight_pid"))
        last_try = {}
    if (
        not force_retry
        and last_try.get("phase") == phase
        and last_try.get("date") == target_date
        and (time.time() - float(last_try.get("epoch") or 0)) < SHIFT_RETRY_COOLDOWN_SECONDS
    ):
        return {"success": True, "action": "shift_retry_cooldown", "phase": phase}

    # 1. Active Playback Guard check
    if is_active_playback_playing(
        rating_key=existing_rk,
        playlist_title=existing_title,
        base_url=base_url,
        token=token,
    ):
        logger.info(
            "Living Pulse %s shift deferred: User is actively playing playlist '%s'",
            phase,
            existing_title,
        )
        return {
            "success": True,
            "action": "deferred_active_playback",
            "phase": phase,
            "reason": "user_actively_playing_playlist",
        }

    # 2. Acquire execution lease for this phase shift
    with acquire_pulse_execution_lease(
        today_str=target_date,
        force_retry=force_retry,
        manual_override=True,  # manual_override allows same-day phase shift
    ) as lease_state:
        if lease_state is None:
            return {
                "success": False,
                "action": "lease_locked",
                "phase": phase,
            }

        run_token = lease_state.get("in_flight_run_token")
        st = load_daily_pulse_state()
        st["last_shift_attempt"] = {"phase": phase, "date": target_date, "epoch": time.time()}
        save_daily_pulse_state(st)

        # 3. Same-day shift feedback and handoff:
        handoff_seed: List[int] = []
        previous_signals: Optional[List[Dict[str, Any]]] = None
        exclude_artists: Optional[List[str]] = None
        downweight_genres: Optional[List[str]] = None

        try:
            from pulse import variety as pulse_variety
            from pulse.shift_feedback import get_same_day_shift_feedback
            history = get_daily_pulse_history(limit=8)

            def _local_entry_date(entry: Dict[str, Any]) -> str:
                raw_ts = str(entry.get("timestamp") or "")
                try:
                    dt_val = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    if dt_val.tzinfo is not None:
                        dt_val = dt_val.astimezone()
                    return dt_val.strftime("%Y-%m-%d")
                except Exception:
                    return raw_ts[:10]

            same_day_entries = [e for e in history if _local_entry_date(e) == target_date]
            prev_entry = next((e for e in same_day_entries if e.get("track_keys")), None)
            if prev_entry:
                prev_keys = [int(k) for k in prev_entry.get("track_keys", []) if str(k).isdigit()]
                prev_ctx = prev_entry.get("pulse_context") or {}
                previous_signals = prev_ctx.get("signals")

                ts_str = prev_entry.get("timestamp", "")
                try:
                    push_epoch = datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp()
                except Exception:
                    push_epoch = time.time() - 86400

                feedback = get_same_day_shift_feedback(prev_keys, push_epoch)
                handoff_seed = feedback.get("handoff_seed", [])
                exclude_artists = feedback.get("skipped_artists")
                downweight_genres = list(feedback.get("skipped_genres") or [])

            earlier_genres: List[str] = []
            for entry in same_day_entries:
                mg = ((entry.get("mix_profile") or {}).get("genres") or {})
                for g_name in sorted(mg, key=lambda k: -float(mg.get(k) or 0.0)):
                    g_low = str(g_name).strip().lower()
                    if g_low and g_low not in pulse_variety.LIBRARY_WIDE_TAGS and g_low not in earlier_genres:
                        earlier_genres.append(g_low)
                        if len(earlier_genres) >= 3:
                            break
            if earlier_genres:
                downweight_genres = list(dict.fromkeys(list(downweight_genres or []) + earlier_genres))
        except Exception as exc:
            logger.debug("Failed extracting same-day shift feedback: %s", exc)
            handoff_seed = []

        gen_res = generate_daily_pulse(
            duration_minutes=duration_minutes,
            curation_mode=curation_mode,
            base_url=base_url,
            token=token,
            push_immediately=True,
            run_token=run_token,
            phase_shift=phase,
            handoff_seed=handoff_seed,
            previous_signals=previous_signals,
            same_day_exclude_artists=exclude_artists,
            same_day_downweight_genres=downweight_genres,
        )

        # A confirmed push (or an offline-queued one, which the scheduler's pending-push path
        # delivers on reconnect) completes the phase. Aborted/failed shifts stay open for retry.
        push_ok = bool((gen_res.get("push_result") or {}).get("success"))
        queued = bool(gen_res.get("queued_for_online_push"))
        if gen_res.get("success") and (push_ok or queued):
            # Update state with this phase completion
            st = load_daily_pulse_state()
            completed = list(st.get("phases_completed", []))
            if phase not in completed:
                completed.append(phase)
            st["phases_completed"] = completed
            st["last_phase"] = phase
            st["living_mode"] = True
            save_daily_pulse_state(st)

        return gen_res

