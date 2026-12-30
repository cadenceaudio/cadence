"""
src/pulse/scheduler.py
Persistent state management, time-window calculation, catch-up scheduling, and auto-generation daemon hooks.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import errno
import fcntl
import json
import os
from pathlib import Path
import signal
import tempfile
import time
from typing import Any, Dict, Iterator, Optional, Tuple
import uuid

import config
from config import (
    DAILY_PULSE_DURATION,
    DAILY_PULSE_STATE_JSON,
    DAILY_PULSE_TIME,
    DAILY_PULSE_WINDOW,
    PENDING_PLAYLIST_JSON,
    get_config,
    reload_config,
)
from core import playlist_classes
from pulse.adoption import (
    adopt_navidrome_playlists,
    adopt_plex_playlists,
    adopted_phases,
    complete_push_state,
    living_completed_today,
    navidrome_adoptable,
    navidrome_changed_at,
    record_active_playlist_id,
    sync_and_heal_phases,
)
from pulse._compat import resolve_hook
from logger import get_logger
from pulse import outcomes, retention_jellyfin, staged_guard
from pulse.living import (
    calculate_shift_duration,
    evaluate_living_pulse_decision,
    execute_living_daypart_shift,
    get_active_circadian_phase,
)
from pulse.scheduler_trace import traced
from state.models import StagedPlaylistEnvelope
from state.repository import StateRepository
from pulse.retention import (
    TITLE_CADENCE_CONTINUOUS,
    is_daily_pulse_title,
)

logger = get_logger("scheduler", category="PULSE")

LEASE_TTL_SECONDS = 300  # 5 minutes hard lease timeout for worker generation
RETRY_COOLDOWN_SECONDS = 90


def atomic_write_json(path: Path | str, payload: Any) -> None:
    """Atomically writes JSON via sibling temporary file + fsync + POSIX os.replace."""
    target_path = Path(path).resolve()
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(target_path.parent),
        prefix=f".{target_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, str(target_path))
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def read_state_safe(state_path: Path | str) -> Dict[str, Any]:
    """Safely reads state JSON from disk returning fallback dict on failure."""
    p = Path(state_path)
    if not p.exists():
        return {"status": "idle"}
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {"status": "idle"}
    except Exception as exc:
        logger.error("Failed reading state from %s: %s", p, exc)
        return {"status": "idle"}


def _is_pid_alive(pid: int) -> bool:
    """Checks if a process with given PID exists on macOS/POSIX."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError as exc:
        if exc.errno == errno.ESRCH:
            return False
        if exc.errno == errno.EPERM:
            return True
        return False


def _terminate_hung_process(pid: int) -> None:
    """Safely terminates a hung worker process that exceeded its lease."""
    if pid <= 0 or pid == os.getpid() or not _is_pid_alive(pid):
        return
    logger.warning("Terminating hung Daily Pulse worker PID %d (lease expired)", pid)
    try:
        os.kill(pid, signal.SIGTERM)
        for _ in range(20):
            time.sleep(0.1)
            if not _is_pid_alive(pid):
                return
        os.kill(pid, signal.SIGKILL)
    except OSError as exc:
        logger.warning("Could not terminate stale PID %d: %s", pid, exc)


@contextmanager
def acquire_pulse_execution_lease(
    state_file_path: Optional[str] = None,
    today_str: Optional[str] = None,
    force_retry: bool = False,
    manual_override: bool = False,
) -> Iterator[Optional[Dict[str, Any]]]:
    """
    Acquires an exclusive kernel flock + writes an atomic execution lease to daily_pulse_state.json.
    Yields the updated state dict (including 'in_flight_run_token') if execution is permitted,
    or yields None if another process is active or today's pulse is already completed.
    """
    state_path = Path(state_file_path or DAILY_PULSE_STATE_JSON).resolve()
    lock_path = state_path.parent / ".daily_pulse.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    acquired_flock = False
    run_token = str(uuid.uuid4())
    now = time.time()
    cur_today = today_str or datetime.now().strftime("%Y-%m-%d")

    try:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired_flock = True
        except (BlockingIOError, OSError):
            st = read_state_safe(state_path)
            lease_exp = float(st.get("lease_expires_epoch", 0) or 0)
            in_flight_pid = int(st.get("in_flight_pid", 0) or 0)
            if lease_exp > 0 and now > lease_exp and in_flight_pid > 0:
                _terminate_hung_process(in_flight_pid)
                try:
                    fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired_flock = True
                except (BlockingIOError, OSError):
                    pass

        if not acquired_flock:
            logger.info("Daily Pulse lock held by active worker process; skipping concurrent execution.")
            yield None
            return

        st = read_state_safe(state_path)
        status = st.get("status", "idle")
        in_flight_pid = int(st.get("in_flight_pid", 0) or 0)
        lease_exp = float(st.get("lease_expires_epoch", 0) or 0)

        # Recover stale state if previous process died without cleaning JSON
        if status in ("generating", "pushing"):
            if now < lease_exp and _is_pid_alive(in_flight_pid) and in_flight_pid != os.getpid():
                logger.info("Active lease found for PID %d until %s; skipping.", in_flight_pid, lease_exp)
                yield None
                return
            else:
                logger.warning(
                    "Recovering stale '%s' lease from PID %d (alive=%s, expired=%s)",
                    status,
                    in_flight_pid,
                    _is_pid_alive(in_flight_pid),
                    now >= lease_exp,
                )
                st["status"] = "failed"
                st["last_error"] = "Recovered from stale/crashed worker lease"

        # Check completion & cooldown invariants for automated runs
        if not manual_override:
            if st.get("last_completed_date") == cur_today:
                logger.debug("Daily Pulse already completed for %s; skipping.", cur_today)
                yield None
                return

            last_attempt = float(st.get("last_attempt_epoch", 0) or 0)
            if not force_retry and (now - last_attempt) < RETRY_COOLDOWN_SECONDS:
                logger.info(
                    "Daily Pulse cooldown active (%.1fs < %ds); skipping.",
                    now - last_attempt,
                    RETRY_COOLDOWN_SECONDS,
                )
                yield None
                return

        # Atomically claim the lease BEFORE releasing control to the slow LLM pipeline
        st.update({
            "status": "generating",
            "in_flight_pid": os.getpid(),
            "in_flight_run_token": run_token,
            "in_flight_target_date": cur_today,
            "lease_acquired_epoch": now,
            "lease_expires_epoch": now + LEASE_TTL_SECONDS,
            "last_attempt_epoch": now,
        })
        atomic_write_json(state_path, st)

        yield st

    finally:
        if acquired_flock:
            try:
                fcntl.flock(lock_fd, fcntl.LOCK_UN)
            except OSError:
                pass
        try:
            os.close(lock_fd)
        except OSError:
            pass


def load_daily_pulse_state() -> Dict[str, Any]:
    """Loads persistent Daily Pulse scheduler state from disk."""
    if os.path.exists(DAILY_PULSE_STATE_JSON):
        try:
            with open(DAILY_PULSE_STATE_JSON, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {
        "last_completed_date": "",
        "last_completed_title": "",
        "last_completed_at": "",
        "pending_push_date": "",
        "pending_push_playlist": None,
        "last_attempt_epoch": 0,
        "last_status": "idle",
    }


def save_daily_pulse_state(state: Dict[str, Any]) -> None:
    """Persists Daily Pulse scheduler state to disk atomically."""
    try:
        atomic_write_json(DAILY_PULSE_STATE_JSON, state)
    except Exception:
        pass

def parse_schedule_time(time_str: str) -> Tuple[int, int]:
    """Parses 'HH:MM' 24-hour string into (hour, minute), defaulting to (7, 0)."""
    try:
        clean = (time_str or "07:00").strip()
        parts = clean.split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return (h, m)
    except Exception:
        return (7, 0)

def get_daily_pulse_status(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Returns current Daily Pulse configuration and completion state for UI telemetry."""
    cfg_fn = resolve_hook("get_config", get_config)
    load_state_fn = resolve_hook("load_daily_pulse_state", load_daily_pulse_state)
    save_state_fn = resolve_hook("save_daily_pulse_state", save_daily_pulse_state)

    reload_config()
    dt = now or datetime.now()
    today_str = dt.strftime("%Y-%m-%d")
    st = load_state_fn()
    enabled = cfg_fn("ENABLE_DAILY_PULSE", "true").lower() in ("true", "1", "yes")
    try:
        dur = int(cfg_fn("DAILY_PULSE_DURATION", str(DAILY_PULSE_DURATION)) or 60)
    except Exception:
        dur = 60
    sched_time = (cfg_fn("DAILY_PULSE_TIME", DAILY_PULSE_TIME) or "07:00").strip()
    try:
        win = int(cfg_fn("DAILY_PULSE_WINDOW", str(DAILY_PULSE_WINDOW)) or 5)
    except Exception:
        win = 5

    completed_today = (st.get("last_completed_date") == today_str)
    pending_pl = st.get("pending_push_playlist")
    pending_offline_push = st.get("pending_push_date") == today_str and (not pending_pl or staged_guard.is_payload_for_today(pending_pl, dt))
    model = (cfg_fn("DAILY_PULSE_MODEL", "default") or "default").strip()
    curation_mode = (
        cfg_fn("DAILY_PULSE_CURATION_MODE", "balanced")
        or "balanced"
    ).strip().lower()

    # Living Pulse phase tracking
    from pulse.living import get_active_circadian_phase, get_circadian_schedule, get_next_circadian_phase
    active_phase = get_active_circadian_phase(dt)
    next_phase = get_next_circadian_phase(dt)
    phases_completed = sync_and_heal_phases(st, dt, save_state_fn)
    completed_today = living_completed_today(completed_today, cfg_fn("ENABLE_LIVING_PULSE", "true"), phases_completed)
    lifecycle_model = (cfg_fn("CADENCE_LIFECYCLE_MODEL", "evergreen") or "evergreen").strip().lower()

    return {
        "enabled": enabled,
        "duration_minutes": dur,
        "schedule_time": sched_time,
        "model": model,
        "curation_mode": curation_mode,
        "window_days": win,
        "lifecycle_model": lifecycle_model,
        "completed_today": completed_today,
        "last_completed_date": st.get("last_completed_date", ""),
        "last_completed_title": st.get("last_completed_title", ""),
        "last_completed_at": st.get("last_completed_at", ""),
        "pending_offline_push": pending_offline_push,
        "last_status": st.get("last_status", "idle"),
        "living_mode_enabled": cfg_fn("ENABLE_LIVING_PULSE", "true").lower() in ("true", "1", "yes"),
        "active_circadian_phase": active_phase,
        "phases_completed": phases_completed,
        "circadian_schedule": get_circadian_schedule(),
        "next_phase": (next_phase or {}).get("phase", ""),
        "next_phase_time": (next_phase or {}).get("time", ""),
        "last_phase": st.get("last_phase", "morning") if completed_today else "none",
        "history": (lambda: (__import__("pulse.history", fromlist=["get_daily_pulse_history"]).get_daily_pulse_history()))(),
        "ratings_summary": (lambda: (__import__("pulse.mix_ratings", fromlist=["get_mix_ratings_summary"]).get_mix_ratings_summary()))(),
    }

@traced
def check_and_run_auto_daily_pulse(
    force_retry: bool = False,
    now: Optional[datetime] = None,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Evaluates whether today's Daily Pulse needs to be auto-curated or auto-pushed.
    Handles:
      1. Normal scheduled execution when current local time >= DAILY_PULSE_TIME.
      2. Wake-from-sleep catch-up if the Mac was asleep at DAILY_PULSE_TIME and woke up later today.
      3. Offline-to-online catch-up if the playlist was curated while offline and queued in pending_push_date.
    """
    try:  # after-play scoring of pushes that are now 24h+ old (never blocks the scheduler)
        outcomes.run_due_outcomes()
    except Exception as exc:
        logger.debug("Pulse outcome scoring skipped: %s", exc)
    from pulse.orchestrator import generate_daily_pulse
    from pulse.retention import _execute_daily_pulse_push

    cfg_fn = resolve_hook("get_config", get_config)
    load_state_fn = resolve_hook("load_daily_pulse_state", load_daily_pulse_state)
    save_state_fn = resolve_hook("save_daily_pulse_state", save_daily_pulse_state)
    push_exec_fn = resolve_hook("_execute_daily_pulse_push", _execute_daily_pulse_push)
    gen_pulse_fn = resolve_hook("generate_daily_pulse", generate_daily_pulse)
    get_status_fn = resolve_hook("get_daily_pulse_status", get_daily_pulse_status)

    reload_config()
    enabled = cfg_fn("ENABLE_DAILY_PULSE", "true").lower() in ("true", "1", "yes")
    if not enabled:
        return {"success": True, "action": "disabled", "status": get_status_fn(now=now)}

    dt = now or datetime.now()
    today_str = dt.strftime("%Y-%m-%d")

    # Step 0: Self-healing duplicate reconciliation check
    try:
        from pulse.retention import reconcile_duplicate_daily_pulses
        reconcile_duplicate_daily_pulses()
    except Exception as exc:
        logger.debug("Duplicate reconciliation non-fatal notice: %s", exc)

    st = load_state_fn()

    # Living Chameleon Pulse: Check for in-place daypart shift or initial morning creation
    enable_living = cfg_fn("ENABLE_LIVING_PULSE", "true").lower() in ("true", "1", "yes")
    active_phase = get_active_circadian_phase(dt)
    staged_guard.prune_stale_pending_state(st, dt, save_state_fn, active_phase=active_phase, enable_living=enable_living)
    staged_guard.prune_stale_staged_file(dt, path=PENDING_PLAYLIST_JSON)
    sched_str = (cfg_fn("DAILY_PULSE_TIME", DAILY_PULSE_TIME) or "07:00").strip()
    sched_h, sched_m = parse_schedule_time(sched_str)
    scheduled_dt = dt.replace(hour=sched_h, minute=sched_m, second=0, microsecond=0)

    # If state recorded today's completion earlier than scheduled_dt (e.g. at 00:00:05 before 08:00 AM)
    # and phases_completed is empty, treat as stale pre-schedule record and self-heal
    if st.get("last_completed_date") == today_str and dt >= scheduled_dt and playlist_classes.is_continuous(st.get("last_completed_title") or ""):
        last_comp_at_str = st.get("last_completed_at", "")
        phases_done = list(st.get("phases_completed", []))
        if last_comp_at_str and not phases_done:
            try:
                comp_dt = datetime.fromisoformat(last_comp_at_str)
                if comp_dt < scheduled_dt:
                    logger.info(
                        "Self-healing pre-schedule completion timestamp (%s < %s); resetting for scheduled morning ignition.",
                        comp_dt,
                        scheduled_dt,
                    )
                    st["last_completed_date"] = ""
                    st["last_completed_at"] = ""
                    st["phases_completed"] = []
                    save_state_fn(st)
            except Exception:
                pass

    if enable_living and st.get("last_completed_date") == today_str and st.get("pending_push_date") != today_str:
        sync_and_heal_phases(st, dt, save_state_fn)
        decision = evaluate_living_pulse_decision(st, now=dt, force_retry=force_retry)
        if decision.get("should_run"):
            if not decision.get("is_initial"):
                target_phase = decision.get("phase", "afternoon")
                held = staged_guard.staged_for_phase(target_phase, dt)
                if held:  # the user staged this daypart's mix by hand and is reviewing it: no second generation
                    return {"success": True, "action": "staged_awaiting_review", "phase": target_phase,
                            "title": held.get("title", ""), "status": get_status_fn(now=dt)}
                shift_res = execute_living_daypart_shift(
                    phase=target_phase,
                    target_date=today_str,
                    base_url=base_url,
                    token=token,
                    force_retry=force_retry,
                )
                shift_res["status"] = get_status_fn(now=dt)
                return shift_res
            else:
                # is_initial is True even though last_completed_date == today_str
                # This occurs if phases_completed is empty. Reset last_completed_date to allow generation.
                logger.info("Living pulse requires initial creation today; resetting stale completed date.")
                st["last_completed_date"] = ""
                st["phases_completed"] = []
                save_state_fn(st)

    # 1. Check if we have a pending offline push from earlier today
    if st.get("pending_push_date") == today_str:
        last_attempt = int(st.get("last_attempt_epoch") or 0)
        if not force_retry and (time.time() - last_attempt) < 45:
            return {"success": True, "action": "cooldown", "status": get_status_fn(now=dt)}

        st["last_attempt_epoch"] = int(time.time())
        save_state_fn(st)

        # Ensure pending_playlist.json has the queued daily pulse payload
        saved_pl = st.get("pending_push_playlist")
        if saved_pl and isinstance(saved_pl, dict):
            try:
                envelope = StagedPlaylistEnvelope.from_dict(saved_pl)
                StateRepository().save_staged_playlist(envelope)
            except Exception as exc:
                logger.debug("Failed saving staged playlist: %s", exc)

        title_to_push = (saved_pl or {}).get("title") or TITLE_CADENCE_CONTINUOUS
        push_res, pruned = push_exec_fn(
            title=title_to_push,
            base_url=base_url,
            token=token,
        )
        if push_res and push_res.get("success"):
            st = load_state_fn()
            pl_phase = (saved_pl or {}).get("phase") or (
                ((saved_pl or {}).get("daily_context_summary") or {}).get("pulse_context") or {}
            ).get("daypart")
            complete_push_state(st, title_to_push, dt, pl_phase)
            save_state_fn(st)
            if os.path.exists(PENDING_PLAYLIST_JSON):
                try:
                    os.remove(PENDING_PLAYLIST_JSON)
                except Exception:
                    pass
            return {
                "success": True,
                "action": "pushed_pending",
                "title": title_to_push,
                "push_result": push_res,
                "destinations": (push_res or {}).get("destinations", ["Plex"]),
                "destination_summary": (push_res or {}).get("destination_summary", "Plex"),
                "pruned_playlists": pruned,
                "status": get_status_fn(now=dt),
            }
        else:
            return {
                "success": False,
                "action": "pending_push_still_offline",
                "error": (push_res or {}).get("error", "Target server still unreachable"),
                "status": get_status_fn(now=dt),
            }

    # 2. If already completed today, nothing to do
    if st.get("last_completed_date") == today_str:
        return {
            "success": True,
            "action": "already_completed",
            "status": get_status_fn(now=dt),
        }

    # 2b. Check if today's Daily Pulse was already pushed to Plex or Navidrome manually or externally today
    today_day_name = dt.strftime("%A")
    try:
        from core import servers as _servers
        if _servers.is_enabled("plex", cfg_fn):
            import plex_client
            plex_c = resolve_hook("plex_client", plex_client)
            existing = plex_c.get_ai_playlists(base_url=base_url, token=token)
            if existing.get("success") and adopt_plex_playlists(
                existing.get("playlists", []), st, scheduled_dt, today_str, today_day_name
            ):
                save_state_fn(st)
                return {
                    "success": True,
                    "action": "already_completed",
                    "status": get_status_fn(now=dt),
                }
    except Exception:
        pass

    # Check Navidrome if enabled
    try:
        enable_nav = cfg_fn("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
        if enable_nav:
            import navidrome_client
            nd_pls = navidrome_client.get_navidrome_playlists()
            if nd_pls.get("success") and adopt_navidrome_playlists(
                nd_pls.get("playlists", []), st, scheduled_dt, today_str, today_day_name, dt
            ):
                save_state_fn(st)
                return {
                    "success": True,
                    "action": "already_completed",
                    "status": get_status_fn(now=dt),
                }
    except Exception:
        pass

    # Check Jellyfin
    done = retention_jellyfin.adopt_if_done(st, dt, scheduled_dt, today_str, cfg_fn, save_state_fn, get_status_fn)
    if done:
        return done

    # 3. Check if current local time >= scheduled DAILY_PULSE_TIME
    sched_str = (cfg_fn("DAILY_PULSE_TIME", DAILY_PULSE_TIME) or "07:00").strip()
    sched_h, sched_m = parse_schedule_time(sched_str)
    scheduled_dt = dt.replace(hour=sched_h, minute=sched_m, second=0, microsecond=0)

    if dt < scheduled_dt:
        return {
            "success": True,
            "action": "waiting_for_schedule",
            "scheduled_time": sched_str,
            "status": get_status_fn(now=dt),
        }

    # Current time >= scheduled_dt and not completed today!
    last_attempt = int(st.get("last_attempt_epoch") or 0)
    if not force_retry and (time.time() - last_attempt) < 90:
        return {"success": True, "action": "cooldown", "status": get_status_fn(now=dt)}

    # 4. Check if a Daily Pulse playlist is ALREADY staged on disk for today
    staged_pl = None
    is_today_staged = False
    if os.path.exists(PENDING_PLAYLIST_JSON):
        try:
            with open(PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                staged_pl = json.load(f)
            if isinstance(staged_pl, dict) and not (staged_pl.get("candidate_b") or staged_pl.get("alternative")):
                if (not staged_guard.staged_for_phase(active_phase, dt)
                        and is_daily_pulse_title(staged_pl.get("title", ""))
                        and staged_guard.is_staged_for_current_shift(staged_pl, dt, active_phase, enable_living)):
                    is_today_staged = True
        except Exception:
            is_today_staged = False

    if is_today_staged and staged_pl:
        st["last_attempt_epoch"] = int(time.time())
        save_state_fn(st)
        title_to_push = staged_pl.get("title") or TITLE_CADENCE_CONTINUOUS
        push_res, pruned = push_exec_fn(
            title=title_to_push,
            base_url=base_url,
            token=token,
        )
        if push_res and push_res.get("success"):
            st = load_state_fn()
            pl_phase = (staged_pl or {}).get("phase") or (
                ((staged_pl or {}).get("daily_context_summary") or {}).get("pulse_context") or {}
            ).get("daypart")
            complete_push_state(st, title_to_push, dt, pl_phase)
            save_state_fn(st)
            if os.path.exists(PENDING_PLAYLIST_JSON):
                try:
                    os.remove(PENDING_PLAYLIST_JSON)
                except Exception:
                    pass
            return {
                "success": True,
                "action": "pushed_pending",
                "title": title_to_push,
                "push_result": push_res,
                "destinations": (push_res or {}).get("destinations", ["Plex"]),
                "destination_summary": (push_res or {}).get("destination_summary", "Plex"),
                "pruned_playlists": pruned,
                "status": get_status_fn(now=dt),
            }
        else:
            # Target server offline: queue for automatic push upon reconnection
            st["pending_push_date"] = today_str
            st["pending_push_playlist"] = staged_pl
            st["last_status"] = "queued_offline_push"
            save_state_fn(st)
            return {
                "success": False,
                "action": "queued_offline_push",
                "title": title_to_push,
                "error": (push_res or {}).get("error", "Target server offline"),
                "status": get_status_fn(now=dt),
            }

    try:
        if enable_living:
            target_dur = calculate_shift_duration("morning" if active_phase == "pre_morning" else active_phase, now_dt=dt, cfg_fn=cfg_fn)
        else:
            target_dur = int(cfg_fn("DAILY_PULSE_DURATION", str(DAILY_PULSE_DURATION)) or 60)
    except Exception:
        target_dur = 60

    pulse_mode = (
        cfg_fn("DAILY_PULSE_CURATION_MODE", "balanced")
        or "balanced"
    ).strip().lower()

    # Step 5: Acquire strict kernel flock + atomic execution lease
    with acquire_pulse_execution_lease(
        today_str=today_str,
        force_retry=force_retry,
        manual_override=False,
    ) as lease_state:
        if lease_state is None:
            return {
                "success": True,
                "action": "already_completed_or_in_flight",
                "status": get_status_fn(now=dt),
            }

        run_token = lease_state.get("in_flight_run_token")

        gen_res = gen_pulse_fn(
            duration_minutes=target_dur,
            curation_mode=pulse_mode,
            base_url=base_url,
            token=token,
            push_immediately=True,
            run_token=run_token,
        )
        if gen_res.get("action") != "aborted_duplicate":
            gen_res["action"] = "queued_offline_push" if gen_res.get("queued_for_online_push") else (
                "generated_and_pushed" if gen_res.get("success") else "generation_failed"
            )
        gen_res["status"] = get_status_fn(now=dt)
        return gen_res
