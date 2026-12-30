"""
src/pulse/orchestrator.py
Single Source of Truth Daily Pulse workflow orchestrator.
Coordinates context aggregation, in-memory candidate generation, and single atomic state commit.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
import uuid

import config
import genre_picks
from logger import get_logger
from config import (
    DAILY_PULSE_DURATION,
    DAILY_PULSE_STATE_JSON,
    PENDING_PLAYLIST_JSON,
    get_config,
    reload_config,
)
from dj.engine import generate_dj_candidates
from dj.history import record_used_tracks
from pulse._compat import resolve_hook
from dj import curation_methods, model_catalog
import wearable_sync
from pulse import daily_context, methods as pulse_methods, staged_guard
from pulse.context import compose_daily_pulse_prompt
from pulse.adoption import record_active_playlist_id
from pulse.living import get_active_circadian_phase
from pulse.history import DAILY_PULSE_HISTORY_FILE
from pulse.retention import _execute_daily_pulse_push
from pulse.scheduler import (
    atomic_write_json,
    load_daily_pulse_state,
    parse_schedule_time,
    read_state_safe,
    save_daily_pulse_state,
)
from state.models import (
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)
from state.repository import StateRepository

logger = get_logger("orchestrator", category="PULSE")


class DuplicatePulseAbortError(RuntimeError):
    """Raised when the pre-push idempotency gate detects a completed push or lost lease."""


def same_day_phases_completed(state: dict, today_str: str) -> list:
    """Phases already pushed on `today_str`; empty when the ledger belongs to an earlier date."""
    if state.get("last_completed_date") == today_str:
        return list(state.get("phases_completed", []))
    return []


def _verify_pre_push_idempotency_and_mark_pushing(
    today_str: str,
    run_token: Optional[str] = None,
    manual_override: bool = False,
    state_file_path: Optional[str] = None,
    history_file_path: Optional[str] = None,
    phase_shift: Optional[str] = None,
    target_phase: Optional[str] = None,
) -> None:
    """
    Pre-Push Compare-and-Swap (CAS) Gate.
    Verifies right before network push to Plex/Navidrome that:
    1. Our run_token still owns the active lease in daily_pulse_state.json.
    2. No other process completed a push for `today_str` while we were generating.
    3. `daily_pulse_history.json` does not already contain a pushed auto-pulse for `today_str`.
    For a Living Pulse `phase_shift`, checks 2-3 are replaced by a per-phase check:
    today's state must not already list `phase_shift` in `phases_completed`.
    """
    state_path = Path(state_file_path or DAILY_PULSE_STATE_JSON).resolve()
    history_path = Path(history_file_path or DAILY_PULSE_HISTORY_FILE).resolve()
    push_lock_path = state_path.parent / ".daily_pulse_push.lock"
    push_lock_path.parent.mkdir(parents=True, exist_ok=True)

    lock_fd = os.open(str(push_lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        st = read_state_safe(state_path)

        # 1. Verify Run Token Ownership (CAS check)
        active_token = st.get("in_flight_run_token")
        if active_token and run_token and active_token != run_token:
            raise DuplicatePulseAbortError(
                f"Lease token mismatch before push (expected={run_token}, found={active_token}). Aborting zombie push."
            )

        if phase_shift:
            # 2'. Living Pulse in-place shift: same-day pushes are expected, duplicates are per phase
            if st.get("last_completed_date") == today_str and phase_shift in (st.get("phases_completed") or []):
                raise DuplicatePulseAbortError(
                    f"Phase '{phase_shift}' already pushed for {today_str}. Aborting duplicate shift."
                )
        elif not manual_override:
            # 2. Verify State Completion Date
            if st.get("last_completed_date") == today_str:
                raise DuplicatePulseAbortError(
                    f"State already shows last_completed_date={today_str}. Aborting duplicate push."
                )

            # 3. Verify History Feed for Today's Auto-Pulse
            if history_path.exists():
                try:
                    with open(history_path, "r", encoding="utf-8") as f:
                        history_entries = json.load(f)
                except Exception:
                    history_entries = []

                enable_living = str(get_config("ENABLE_LIVING_PULSE", "true") or "true").strip().lower() in ("true", "1", "yes")
                sched_h, sched_m = parse_schedule_time((get_config("DAILY_PULSE_TIME", "07:00") or "07:00").strip())
                blocking = staged_guard.find_blocking_history_entry(
                    history_entries,
                    today_str=today_str,
                    sched_h=sched_h,
                    sched_m=sched_m,
                    enable_living=enable_living,
                    target_phase=target_phase,
                )
                if blocking is not None:
                    raise DuplicatePulseAbortError(
                        f"History already contains pushed Daily Pulse for {today_str} "
                        f"(id={blocking.get('id')}, playlist_id={blocking.get('playlist_id')}). Aborting."
                    )

        # Transition state to PUSHING and extend lease by 120s for network I/O
        st["status"] = "pushing"
        st["lease_expires_epoch"] = time.time() + 120
        atomic_write_json(state_path, st)
    finally:
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
        except OSError:
            pass
        os.close(lock_fd)


def _enrich_candidate_narrative(
    cand: ModelCandidatePayload,
    title: str,
    ctx: Dict[str, Any],
    weather_badge: str,
    bio_badge: str,
    now_dt: datetime,
    method_badge: str = "",
) -> ModelCandidatePayload:
    dj_text = cand.rationale or ""
    parts = dj_text.split("\n\n")
    if parts and parts[0].strip() and not parts[0].strip().startswith(("🧭", "🤖", "⚡", "📅", "🌤️", "•", "Source", "Cadence")):
        dj_text = parts[0].strip()

    summary_lines = []
    if dj_text:
        summary_lines.extend([dj_text, ""])
    summary_lines.append(f"Cadence Daily Soundtrack for {ctx['day_name']} ({ctx['date_str']}).")
    summary_lines.append(f"Source Prompt: \"{ctx['prompt']}\"")
    summary_lines.append("")
    summary_lines.append(weather_badge)
    if bio_badge:
        summary_lines.append(bio_badge)
    if cand.model_id:
        summary_lines.append(f"• Curator: {cand.model_id}")
    if method_badge:
        summary_lines.append(method_badge)
    summary_lines.append(f"• Generated: {now_dt.strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')} • Cadence")

    return ModelCandidatePayload(
        model_id=cand.model_id,
        provider=cand.provider,
        playlist_title=title,
        rationale="\n".join(summary_lines),
        tracks=cand.tracks,
        track_count=cand.track_count,
        duration_minutes=cand.duration_minutes,
        latency_ms=cand.latency_ms,
        estimated_cost_usd=cand.estimated_cost_usd,
    )


def generate_daily_pulse(
    duration_minutes: Optional[int] = None,
    curation_mode: Optional[str] = None,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
    push_immediately: bool = True,
    dual_compare: bool = False,
    run_token: Optional[str] = None,
    phase_shift: Optional[str] = None,
    manual_push: bool = False,
    handoff_seed: Optional[List[int]] = None,
    previous_signals: Optional[List[Dict[str, Any]]] = None,
    same_day_exclude_artists: Optional[List[str]] = None,
    same_day_downweight_genres: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Curates today's [Pulse Daily] playlist and optionally pushes directly to Plex/Navidrome.
    When phase_shift is set (Living Pulse daypart shift), the pre-push gate permits a
    same-day push as long as that phase has not already been pushed today.
    When dual_compare is True (manual trigger): runs dual shootout (Gemini vs OpenAI)
    with an unbiased comparison summary and stages for review.
    When dual_compare is False (auto-create): uses the configured DAILY_PULSE_MODEL.

    Guarantees the SINGLE ATOMIC COMMIT invariant: exactly one write to StateRepository
    at the conclusion of generation, preserving both candidate slots and judge review.
    """
    cfg_fn = resolve_hook("get_config", get_config)
    compose_fn = resolve_hook("compose_daily_pulse_prompt", compose_daily_pulse_prompt)
    load_state_fn = resolve_hook("load_daily_pulse_state", load_daily_pulse_state)
    save_state_fn = resolve_hook("save_daily_pulse_state", save_daily_pulse_state)
    push_exec_fn = resolve_hook("_execute_daily_pulse_push", _execute_daily_pulse_push)
    record_used_fn = resolve_hook("record_used_tracks", record_used_tracks)

    reload_config()
    start_t = time.time()
    now_dt = datetime.now()
    today_str = now_dt.strftime("%Y-%m-%d")

    if not curation_mode or not str(curation_mode).strip():
        curation_mode = (
            cfg_fn("DAILY_PULSE_CURATION_MODE", getattr(config, "DAILY_PULSE_CURATION_MODE", "balanced"))
            or "balanced"
        ).strip().lower()
    else:
        curation_mode = str(curation_mode).strip().lower()

    if not duration_minutes or duration_minutes <= 0:
        try:
            duration_minutes = int(cfg_fn("DAILY_PULSE_DURATION", str(DAILY_PULSE_DURATION)) or 60)
        except Exception:
            duration_minutes = 60

    # The scheduled Living Pulse phase drives the prompt's time-of-day cue (a forced
    # pre-schedule run is the morning ignition).
    prompt_phase = phase_shift or get_active_circadian_phase(now_dt)
    if prompt_phase == "pre_morning":
        prompt_phase = "morning"
    wearable_sync.ensure_fresh_wearables(force=True, include_hevy=True)
    try:
        ctx = compose_fn(dt=now_dt, phase=prompt_phase, previous_signals=previous_signals)
    except TypeError:
        ctx = compose_fn(dt=now_dt, phase=prompt_phase)
    day_summary = daily_context.prepare(
        ctx,
        curation_mode,
        now_dt,
        handoff_seed,
        downweight_genres=same_day_downweight_genres,
    )
    cfg_m, res_m, m_reason, m_pre = pulse_methods.resolve_pulse_method(now_dt=now_dt)
    m_plan = pulse_methods.apply_daily_method(ctx, day_summary, now_dt, res_m, cfg_m, m_reason, prefetched=m_pre)

    target_provider = None
    target_model = None
    if not dual_compare:
        pulse_model = (cfg_fn("DAILY_PULSE_MODEL", getattr(config, "DAILY_PULSE_MODEL", "default")) or "default").strip()
        pulse_model_low = pulse_model.lower()
        if pulse_model_low and pulse_model_low != "default":
            if pulse_model_low == "local":
                target_provider = "smart_local"
            elif model_catalog.provider_of(pulse_model):
                target_provider = model_catalog.provider_of(pulse_model)
                target_model = pulse_model

    # Scheduled/auto runs are always single-model. A global AI_PROVIDER of "both"/"compare" would
    # otherwise make the engine run a dual shootout and push both candidates.
    if not dual_compare and target_provider is None:
        configured = (cfg_fn("AI_PROVIDER", "") or "").strip().lower()
        if configured in ("both", "compare"):
            target_provider = "gemini"  # engine falls back to the next usable provider if no key

    # Check if a test monkeypatched `generate_ai_playlist`
    pick_seed = None
    custom_gen_ai = resolve_hook("generate_ai_playlist", None)
    if custom_gen_ai is not None:
        raw_res = custom_gen_ai(
            prompt=ctx["prompt"],
            duration_minutes=duration_minutes,
            curation_mode=curation_mode,
            routine_title=None,
            provider=target_provider,
            model=target_model,
            compare_dual=dual_compare,
        )
        if not raw_res.get("success"):
            st = load_state_fn()
            st["status"] = "idle"
            st["last_attempt_epoch"] = int(time.time())
            st["last_status"] = "generation_failed"
            save_state_fn(st)
            return raw_res
        envelope = StagedPlaylistEnvelope.from_dict(raw_res)
    else:
        # Standard pure in-memory candidate orchestration (ZERO disk writes)
        pick_seed = genre_picks.peek_next_continuous_seed()
        seed_kwargs = (
            {"seed_pool_keys": pick_seed.get("rating_keys"), "seed_pool_genre": pick_seed.get("genre")}
            if pick_seed else
            ({"seed_pool_keys": m_plan["seed_pool_keys"], "seed_pool_genre": m_plan.get("seed_pool_genre")} if m_plan.get("seed_pool_keys") else {})
        )
        pulse_bridge_mode = cfg_fn("DAILY_PULSE_BRIDGE_MODE", getattr(config, "DAILY_PULSE_BRIDGE_MODE", "balanced"))
        try:
            envelope = generate_dj_candidates(
                prompt=ctx["prompt"],
                duration_minutes=duration_minutes,
                curation_mode=curation_mode,
                routine_title=None,
                provider=target_provider,
                model=target_model,
                compare_dual=dual_compare,
                origin="daily_pulse",
                daily_context_summary=day_summary,
                sonic_bridge_mode=pulse_bridge_mode,
                exclude_artists=same_day_exclude_artists,
                curation_method=m_plan.get("engine_method"),
                **seed_kwargs,
            )
        except Exception as exc:
            st = load_state_fn()
            st["status"] = "idle"
            st["last_attempt_epoch"] = int(time.time())
            st["last_status"] = "generation_failed"
            save_state_fn(st)
            return {"success": False, "error": str(exc)}

    envelope, energy_report, arc_notes = daily_context.apply_arc(envelope, day_summary)

    # Force the standardized [Pulse Daily] <Day> title
    title = ctx["title"]

    # Enrich summary with Weather & Health badges
    w = ctx.get("weather")
    weather_badge = f"• Weather: {w.get('temp_f', 65)}°F {w.get('condition', '')} • {w.get('season', '')} in {w.get('city', 'Local')}" if (w and w.get("temp_f") is not None) else ""
    bio_badge = f"• Health: {ctx['readiness_summary']}" if ctx.get("readiness_summary") else ""
    method_badge = curation_methods.format_daily_method_line(res_m, cfg_m)

    enriched_cand_a = _enrich_candidate_narrative(
        envelope.candidate_a, title, ctx, weather_badge, bio_badge, now_dt, method_badge=method_badge
    )
    enriched_cand_b = (
        _enrich_candidate_narrative(envelope.candidate_b, title, ctx, weather_badge, bio_badge, now_dt, method_badge=method_badge)
        if envelope.candidate_b is not None
        else None
    )

    final_summary = daily_context.finalize(day_summary, envelope.curation_provenance, energy_report, arc_notes)
    final_envelope = replace(
        envelope,
        origin="daily_pulse",
        prompt_used=ctx["prompt"],
        candidate_a=enriched_cand_a,
        candidate_b=enriched_cand_b,
        judge_evaluation=envelope.judge_evaluation,
        daily_context_summary=final_summary,
        curation_provenance=daily_context.with_why(envelope.curation_provenance, final_summary),
    )

    p_data = final_envelope.to_wire_dict()

    effective_push_immediately = push_immediately and not dual_compare
    push_result = None
    pruned: List[str] = []
    queued_for_online_push = False

    st = load_state_fn()
    st["last_attempt_epoch"] = int(time.time())

    if effective_push_immediately:
        try:
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=today_str,
                run_token=run_token,
                manual_override=manual_push,
                phase_shift=phase_shift,
                target_phase=phase_shift or get_active_circadian_phase(now_dt),
            )
        except DuplicatePulseAbortError as dup_err:
            logger.warning("Pre-push idempotency gate caught duplicate attempt: %s", dup_err)
            st["last_status"] = "aborted_duplicate"
            st["status"] = "idle"
            save_state_fn(st)
            return {
                "success": True,
                "action": "aborted_duplicate",
                "reason": str(dup_err),
                "title": title,
                "day": ctx["day_name"],
                "track_count": enriched_cand_a.track_count,
                "duration_minutes": enriched_cand_a.duration_minutes,
                "model": enriched_cand_a.model_id,
                "elapsed_seconds": round(time.time() - start_t, 2),
            }

    # SINGLE ATOMIC PERSISTENCE: commit to StateRepository after idempotency gate passes
    repo = StateRepository()
    repo.save_staged_playlist(final_envelope)
    if pick_seed and pick_seed.get("rating_keys") and final_envelope.candidate_a.provider != "smart_local":
        genre_picks.consume_next_continuous_seed()
    pulse_methods.record_pulse_method_used(res_m)

    if effective_push_immediately:

        push_result, pruned = push_exec_fn(
            title=title,
            base_url=base_url,
            token=token,
        )
        if push_result and push_result.get("success"):
            # Reload to preserve active_playlist_id(s) saved inside push_exec_fn, then apply completion fields.
            attempt_epoch = st.get("last_attempt_epoch")
            st = load_state_fn()
            if attempt_epoch is not None:
                st["last_attempt_epoch"] = attempt_epoch
            # Strict same-day ledger: a push on a new date must not inherit yesterday's phases,
            # otherwise today's Morning/Afternoon/Evening shifts all look already done.
            carried_phases = same_day_phases_completed(st, today_str)
            st["last_completed_date"] = today_str
            st["last_completed_title"] = title
            st["last_completed_at"] = now_dt.isoformat(timespec="seconds")
            active_p = phase_shift or get_active_circadian_phase(now_dt)
            completed_phases = carried_phases
            if not manual_push and active_p != "pre_morning" and active_p not in completed_phases:
                completed_phases.append(active_p)
            st["phases_completed"] = completed_phases
            st["last_phase"] = active_p
            st["status"] = "idle"
            st["pending_push_date"] = ""
            st["pending_push_playlist"] = None
            st["last_status"] = "pushed"
            rk_val = push_result.get("rating_key") or push_result.get("playlist_id") or push_result.get("id")
            if rk_val:
                record_active_playlist_id(st, title, rk_val, phase=active_p)
            save_state_fn(st)
            try:
                repo.clear_staged_playlist()
            except Exception:
                pass
        else:
            # Target server offline: queue for automatic push upon reconnection
            err = (push_result or {}).get("error", "no result")
            logger.warning("Daily Pulse push failed (%s shift); queued for retry: %s", phase_shift or "scheduled", err)
            st["status"] = "idle"
            st["last_error"] = f"push failed: {err}"[:300]
            queued_for_online_push = True
            st["pending_push_date"] = today_str
            st["pending_push_playlist"] = p_data
            st["last_status"] = "queued_offline_push"
            save_state_fn(st)
    else:
        st["status"] = "idle"
        st["last_status"] = "staged"
        save_state_fn(st)

    elapsed_s = round(time.time() - start_t, 2)
    return {
        "success": True,
        "title": title,
        "day": ctx["day_name"],
        "curation_mode": final_envelope.curation_mode,
        "track_count": enriched_cand_a.track_count,
        "duration_minutes": enriched_cand_a.duration_minutes,
        "weather": w,
        "readiness": ctx["readiness"],
        "model": enriched_cand_a.model_id,
        "push_result": push_result,
        "pruned_playlists": pruned,
        "queued_for_online_push": queued_for_online_push,
        "elapsed_seconds": elapsed_s,
        "comparison_summary": p_data.get("comparison_summary"),
        "alternative": p_data.get("alternative"),
    }
