"""
src/dj/engine.py
Pure in-memory AI DJ orchestration pipeline.
Constructs and evaluates single-model or dual A/B shootout playlists without writing to disk.
"""
from __future__ import annotations

import contextvars
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Set, Tuple

from config import (
    AI_MODEL, AI_PROVIDER, ENABLE_OLLAMA, EXCLUDED_GENRES, GEMINI_API_KEY,
    OPENAI_API_KEY, OPENAI_MODEL, PENDING_PLAYLIST_JSON, PREFER_SONIC_ANALYSIS, get_config,
)
import config
import hevy_bridge
import library_db
import logger
import smart_dj
from dj.progress import report_stage
from dj import cohesion, curation_methods, flow_order, local_llm_client, movements, pool_plan, pool_rank
from dj.backfill import backfill_duration_gap, finalize_staged_tracks
from dj.engine_pool import (
    assemble_candidates_and_judge, attempt_local_llm_failover, build_local_smart_envelope,
    format_ai_playlist_title, load_reroll_exclusions, prepare_candidate_pool, resolve_routine_context,
)
from dj.engine_prompt import (
    STATIC_SYSTEM_INSTRUCTION,
    build_curation_prompts,
    maybe_retry_for_flow,
)
from dj.engine_provenance import build_engine_provenance
from dj.model_catalog import provider_of
from dj.provenance import summarize_llm_usage, track_curation_llm_usage
from dj.candidates import (
    extract_musical_taxonomy_from_prompt,
    extract_prompt_keywords,
    format_candidate_catalog,
    parse_raw_into_staged_tracks,
)
from dj.anthropic_client import call_anthropic_messages
from dj.providers import pick_judge, provider_label, provider_of_model, provider_order, shootout_pair
from dj.cooldown import active_cooldown_artists, build_skip_cooldown_provenance, hard_pacing_artists
from dj.history import COOLDOWN_DAYS, load_dj_history
from dj.judge import (
    _generate_ab_comparison_summary,
    extract_or_build_routine_delta_audit,
)
from dj.ledger import (
    DEFAULT_MODELS_CHAIN,
    GEMINI_FREE_TIER_MODELS,
    get_daily_request_limit,
    is_daily_usage_limit_reached,
    is_gemini_free_tier_available,
)
from dj.llm_clients import (
    call_gemini_generate,
    call_openai_chat,
    get_model_candidate_list,
)
from dj.prompts import (
    build_energy_arc_rule,
    get_response_schema,
    is_workout_prompt,
)
from dj import pick_guards
from dj.sonic_bridge import apply_sonic_bridges, smooth_loudness_transitions
from state.models import (
    JudgeEvaluation,
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)

def generate_dj_candidates(
    prompt: str,
    duration_minutes: int = 45,
    curation_mode: str = "balanced",
    preset: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    include_warmup: bool = True,
    is_reroll: bool = False,
    exclude_signatures: Optional[Set[str]] = None,
    exclude_keys: Optional[Set[int]] = None,
    exclude_artists: Optional[Iterable[str]] = None,
    routine_title: Optional[str] = None,
    provider: Optional[str] = None,
    compare_dual: bool = False,
    origin: str = "manual_dj",
    daily_context_summary: Optional[Dict[str, Any]] = None,
    sonic_bridge_mode: Optional[str] = None,
    seed_pool_keys: Optional[List[Any]] = None, seed_pool_genre: Optional[str] = None,
    curation_method: Optional[str] = None,
) -> StagedPlaylistEnvelope:
    """
    Pure in-memory orchestration pipeline returning a typed StagedPlaylistEnvelope.
    Guaranteed to execute with ZERO direct disk writes to pending_playlist.json.
    """
    start_t = time.time()

    from pulse.vibe_archetypes import get_vibe_archetype
    vibe = get_vibe_archetype(preset) if preset else None
    user_p = (prompt or "").strip()
    if vibe:
        clean_prompt = f"Vibe Archetype: {vibe.name} ({vibe.prompt_modifier}). Aesthetic / Musical Direction: {user_p}" if user_p else f"Vibe Archetype: {vibe.name} ({vibe.prompt_modifier})"
    else:
        clean_prompt = user_p if user_p else "Upbeat, driving workout mix"

    target_ms = duration_minutes * 60 * 1000

    # Resolve effective sonic bridge mode
    effective_bridge_mode = sonic_bridge_mode
    if not effective_bridge_mode:
        if origin == "daily_pulse":
            effective_bridge_mode = get_config("DAILY_PULSE_BRIDGE_MODE", getattr(config, "DAILY_PULSE_BRIDGE_MODE", "balanced"))
        elif origin in ("cadence_fit", "hevy", "fitness", "workout"):
            effective_bridge_mode = get_config("CADENCE_FIT_BRIDGE_MODE", getattr(config, "CADENCE_FIT_BRIDGE_MODE", "subtle"))
        else:
            effective_bridge_mode = get_config("SONIC_BRIDGE_MODE", getattr(config, "SONIC_BRIDGE_MODE", "balanced"))
    effective_bridge_mode = (effective_bridge_mode or "balanced").strip().lower()
    if get_config("SONIC_BRIDGES_ENABLED", "true").strip().lower() in ("false", "0", "no", "off"):
        effective_bridge_mode = "off"  # master switch keeps the chosen mode but inserts nothing

    enable_gemini = get_config("ENABLE_GEMINI", "true").lower() in ("true", "1", "yes")
    enable_openai = get_config("ENABLE_OPENAI", "true").lower() in ("true", "1", "yes")

    raw_key = (api_key or "").strip() or get_config("GEMINI_API_KEY", GEMINI_API_KEY)
    key = raw_key.strip() if (raw_key and enable_gemini) else None

    raw_openai_key = get_config("OPENAI_API_KEY", OPENAI_API_KEY)
    openai_key = raw_openai_key.strip() if (raw_openai_key and enable_openai) else None

    raw_anthropic_key = get_config("ANTHROPIC_API_KEY", "")
    enable_anthropic = get_config("ENABLE_ANTHROPIC", "true").lower() in ("true", "1", "yes")
    anthropic_key = raw_anthropic_key.strip() if (raw_anthropic_key and enable_anthropic) else None
    provider_keys = {n: k for n, k in (("gemini", key), ("openai", openai_key), ("anthropic", anthropic_key)) if k}
    if local_llm_client.is_local_llm_configured():
        loc_ok, loc_reason = local_llm_client.check_local_llm_health()
        if loc_ok:
            provider_keys["local"] = local_llm_client.local_llm_base_url()
        else:
            logger.info("⚡ Local LLM unavailable (%s); skipping for this run.", loc_reason)

    if provider and str(provider).strip():
        active_provider = str(provider).strip().lower()
    else:
        active_provider = (get_config("AI_PROVIDER", AI_PROVIDER) or "gemini").lower()

    # Load persistent cooldown history
    history = load_dj_history()
    hard_exclude_keys = set(history["recent_keys"])
    hard_exclude_sigs = set(history["recent_signatures"])
    hard_exclude_artists = hard_pacing_artists()
    soft_cooldown_artists = active_cooldown_artists()

    if exclude_keys:
        hard_exclude_keys.update(int(k) for k in exclude_keys if str(k).isdigit())
    if exclude_signatures:
        hard_exclude_sigs.update(exclude_signatures)
    if exclude_artists:
        hard_exclude_artists.update(library_db.normalize_artist_name(str(a)) or str(a).strip().lower() for a in exclude_artists if a)

    reroll_track_titles: List[str] = []
    if is_reroll:
        routine_title, reroll_track_titles = load_reroll_exclusions(
            PENDING_PLAYLIST_JSON, routine_title, hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists,
        )

    # Fallback or Explicit Local Smart DJ Mode
    has_primary_ai = bool(provider_keys)
    cap_reached = is_daily_usage_limit_reached()
    gemini_free_ok, gemini_free_reason = is_gemini_free_tier_available(key)

    use_gemini_free_fallback = False
    fallback_trigger_reason: Optional[str] = None

    resolved_method = curation_methods.resolve_ai_method(curation_method)
    if curation_mode == "smart_local" or resolved_method == "beatmatch_local":
        return build_local_smart_envelope(
            clean_prompt, duration_minutes, curation_mode, include_warmup,
            hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists,
            routine_title, origin, daily_context_summary, start_t,
            fallback_reason=None, use_sonic=PREFER_SONIC_ANALYSIS, curation_method=resolved_method,
        )

    if cap_reached:
        fallback_trigger_reason = f"Daily Cloud DJ cap ({get_daily_request_limit()}/day) reached"
        if gemini_free_ok:
            use_gemini_free_fallback = True
            logger.info("⚡ Primary cap reached. Falling back to Tier-2 Gemini Free-Tier.")
        elif local_llm_client.is_local_llm_configured() and local_llm_client.check_local_llm_health()[0]:
            logger.info("⚡ Primary cap reached & Gemini Free-Tier unavailable. Falling back to Local LLM.")
        else:
            logger.info("⚡ Primary cap reached & Gemini Free-Tier unavailable (%s). Using Local Sonic DJ.", gemini_free_reason)
            return build_local_smart_envelope(
                clean_prompt, duration_minutes, curation_mode, include_warmup,
                hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists,
                routine_title, origin, daily_context_summary, start_t,
                fallback_reason=f"{fallback_trigger_reason}; {gemini_free_reason}", use_sonic=PREFER_SONIC_ANALYSIS,
                curation_method=resolved_method,
            )
    elif not has_primary_ai:
        return build_local_smart_envelope(
            clean_prompt, duration_minutes, curation_mode, include_warmup,
            hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists,
            routine_title, origin, daily_context_summary, start_t,
            fallback_reason="No AI key configured", use_sonic=PREFER_SONIC_ANALYSIS, curation_method=resolved_method,
        )

    pool_ctx = prepare_candidate_pool(
        clean_prompt=clean_prompt, duration_minutes=duration_minutes, curation_mode=curation_mode,
        include_warmup=include_warmup, daily_context_summary=daily_context_summary,
        hard_exclude_keys=hard_exclude_keys, hard_exclude_sigs=hard_exclude_sigs,
        hard_exclude_artists=hard_exclude_artists, seed_pool_keys=seed_pool_keys,
        seed_pool_genre=seed_pool_genre, routine_title=routine_title,
        curation_method=curation_method, origin=origin, active_provider=active_provider,
        excluded_genres_default=list(EXCLUDED_GENRES),
        query_pool_fn=library_db.query_candidate_pool, get_config_fn=get_config, report_stage_fn=report_stage,
    )
    candidates, ranked_pool = pool_ctx["candidates"], pool_ctx["ranked_pool"]
    taxonomy, pool_notes = pool_ctx["taxonomy"], pool_ctx["pool_notes"]
    guardrails, coh = pool_ctx["guardrails"], pool_ctx["coh"]
    active_method, m_notes = pool_ctx["active_method"], pool_ctx["m_notes"]
    excluded_genres_list, catalog_text, lookup = pool_ctx["excluded_genres_list"], pool_ctx["catalog_text"], pool_ctx["lookup"]
    target_prof, is_workout, enable_cooldown = pool_ctx["target_prof"], pool_ctx["is_workout"], pool_ctx["enable_cooldown"]
    response_schema, arc_rule = pool_ctx["response_schema"], pool_ctx["arc_rule"]

    user_query, system_instruction, payload, openai_temp = build_curation_prompts(
        clean_prompt=clean_prompt,
        candidates=candidates,
        catalog_text=catalog_text,
        duration_minutes=duration_minutes,
        curation_mode=curation_mode,
        is_reroll=is_reroll,
        reroll_track_titles=reroll_track_titles,
        guardrails=guardrails,
        arc_rule=arc_rule,
        coh=coh,
        active_method=active_method,
        excluded_genres_list=excluded_genres_list,
        taxonomy=taxonomy,
        response_schema=response_schema,
        static_system_instruction=STATIC_SYSTEM_INSTRUCTION,
    )

    candidate_models = get_model_candidate_list(model)
    raw_data = None
    successful_model = None
    alternative_payload: Optional[Dict[str, Any]] = None
    comparison_summary: Optional[str] = None

    routine_delta, previous_playlist_tracks, replace_playlist_id = resolve_routine_context(clean_prompt, routine_title)
    cfg_model = model or (get_config("DAILY_PULSE_MODEL", "") if origin == "daily_pulse" else (get_config("CADENCE_FIT_MODEL", "") if origin == "cadence_fit" else ""))

    def _call(name: str, k: str, custom_query: Optional[str] = None, custom_payload: Optional[Dict[str, Any]] = None):
        q_text = custom_query if custom_query is not None else user_query
        q_payload = custom_payload if custom_payload is not None else payload
        tgt = cfg_model if (cfg_model and cfg_model != "default" and (not provider_of(cfg_model) or provider_of(cfg_model) == name)) else None
        if name == "gemini":
            return call_gemini_generate(get_model_candidate_list(tgt) if tgt else candidate_models, q_payload, k)
        if name == "openai":
            return call_openai_chat(
                system_instruction=system_instruction, user_query=q_text, key=k,
                model=tgt or get_config("OPENAI_MODEL", getattr(config, "OPENAI_MODEL", "gpt-5.4-mini")), temperature=openai_temp,
                is_workout=is_workout, include_warmup=include_warmup, include_cooldown=enable_cooldown,
            )
        if name == "local":
            local_q = local_llm_client.trim_catalog_user_query(q_text)
            return local_llm_client.call_local_llm_chat(
                system_instruction=system_instruction, user_query=local_q, base_url=k,
                model=tgt or local_llm_client.local_llm_model(), temperature=0.2,
                is_workout=is_workout, include_warmup=include_warmup, include_cooldown=enable_cooldown,
            )
        return call_anthropic_messages(
            system_instruction, q_text, key=k,
            model=tgt or get_config("ANTHROPIC_MODEL", getattr(config, "ANTHROPIC_MODEL", "claude-sonnet-5-5")),
            is_workout=is_workout, include_warmup=include_warmup, include_cooldown=enable_cooldown,
        )

    winning_prov: Optional[str] = None
    shootout_fallback_note: Optional[str] = None
    with track_curation_llm_usage() as curation_llm_records:
        # Parallel Shootout: the default provider (A) plus one partner (B), at most two queried
        wants_dual = compare_dual or active_provider in ("both", "compare")
        pair = shootout_pair(active_provider, provider_keys, get_config("AI_SHOOTOUT_PARTNER", "")) if wants_dual else None
        judge_pick = None
        report_stage(2, "Dual-Model Shootout" if pair else "AI DJ Curation Arc", 65.0, "Synthesizing arc...", duration_minutes, active_provider)
        if pair:
            prov_a, prov_b = pair
            judge_pick = pick_judge(pair, provider_keys, active_provider)

            def _safe_arm(fut, prov_name: str):
                try:
                    return fut.result()
                except Exception as exc:
                    logger.warning("⚡ Shootout arm %s failed cleanly: %s", prov_name, exc)
                    return None, None

            with ThreadPoolExecutor(max_workers=2) as executor:
                f_a = executor.submit(contextvars.copy_context().run, _call, prov_a, provider_keys[prov_a])
                f_b = executor.submit(contextvars.copy_context().run, _call, prov_b, provider_keys[prov_b])
                raw_a, mod_a = _safe_arm(f_a, prov_a)
                raw_b, mod_b = _safe_arm(f_b, prov_b)

            if raw_a and raw_b:
                raw_data = raw_a
                successful_model = mod_a

                # Symmetric parsing and post-processing for Candidate B
                alt_tracks, alt_dur = parse_raw_into_staged_tracks(
                    raw_b, lookup, hard_exclude_keys, hard_exclude_sigs, duration_minutes, is_workout=is_workout, curation_mode=curation_mode
                )
                alt_tracks, alt_dur = finalize_staged_tracks(
                    alt_tracks, alt_dur, candidates, ranked_pool, target_prof, coh, target_ms,
                    duration_minutes, hard_exclude_keys, hard_exclude_sigs, soft_cooldown_artists,
                    curation_mode, effective_bridge_mode, origin, is_workout=is_workout,
                )

                alt_summary = smart_dj.format_playlist_summary(
                    raw_b.get("dj_rationale", "Curated for energy and flow."),
                    prompt=clean_prompt,
                    duration_minutes=round(alt_dur / 60000, 1),
                    curator_model=mod_b,
                )

                # Primary tracks for Candidate A
                primary_tracks, prim_dur = parse_raw_into_staged_tracks(
                    raw_a, lookup, hard_exclude_keys, hard_exclude_sigs, duration_minutes, is_workout=is_workout, curation_mode=curation_mode
                )
                report_stage(3, "Acoustic Mastering", 88.0, "Harmonizing sonic bridges and loudness...", duration_minutes, active_provider)
                primary_tracks, prim_dur = finalize_staged_tracks(
                    primary_tracks, prim_dur, candidates, ranked_pool, target_prof, coh, target_ms,
                    duration_minutes, hard_exclude_keys, hard_exclude_sigs, soft_cooldown_artists,
                    curation_mode, effective_bridge_mode, origin, is_workout=is_workout,
                )

                try:
                    comparison_summary = _generate_ab_comparison_summary(
                        draft_a_tracks=primary_tracks,
                        draft_a_model=mod_a or provider_label(prov_a),
                        draft_b_tracks=alt_tracks,
                        draft_b_model=mod_b or provider_label(prov_b),
                        prompt=clean_prompt,
                        gemini_key=key,
                        judge=judge_pick,
                        routine_delta=routine_delta,
                        previous_playlist_tracks=previous_playlist_tracks,
                    )
                except Exception as exc:
                    logger.warning("⚡ Shootout judge summary skipped: %s", exc)
                    comparison_summary = None
                alt_title = format_ai_playlist_title(raw_b.get("playlist_title", "Custom Cadence Mix"), clean_prompt, routine_title)

                alternative_payload = {
                    "title": alt_title,
                    "model": mod_b,
                    "provider": prov_b,
                    "rationale": alt_summary,
                    "dj_rationale": raw_b.get("dj_rationale", "Curated for energy and flow."),
                    "track_count": len(alt_tracks),
                    "duration_minutes": round(alt_dur / 60000, 1),
                    "tracks": alt_tracks,
                    "comparison_summary": comparison_summary,
                }
            elif raw_a:
                raw_data = raw_a
                successful_model = mod_a
                winning_prov = prov_a
                shootout_fallback_note = f"• [Shootout fallback: {provider_label(prov_b)} unavailable — delivered {provider_label(prov_a)} mix]\n"
            elif raw_b:
                raw_data = raw_b
                successful_model = mod_b
                winning_prov = prov_b
                shootout_fallback_note = f"• [Shootout fallback: {provider_label(prov_a)} unavailable — delivered {provider_label(prov_b)} mix]\n"
        else:
            if cap_reached and not use_gemini_free_fallback:
                raw_data, successful_model = None, None
            elif use_gemini_free_fallback and key:
                # Direct Tier-2 Gemini Free-Tier execution (due to primary daily cap)
                raw_data, successful_model = call_gemini_generate(
                    GEMINI_FREE_TIER_MODELS, payload, key, is_free_tier=True
                )
            else:
                # Sequential path: default provider first, then the other enabled providers as failover
                for _prov in provider_order(active_provider, provider_keys):
                    raw_data, successful_model = _call(_prov, provider_keys[_prov])
                    if raw_data:
                        winning_prov = _prov
                        if _prov != active_provider:
                            logger.info("⚡ AI DJ fell back from %s to %s (%s)", active_provider, _prov, successful_model)
                        break

            # In-Flight Tier-2 Failover: If primary AI failed, attempt Gemini Free-Tier before offline fallback
            if not raw_data and not use_gemini_free_fallback and key:
                gemini_free_ok, gemini_free_reason = is_gemini_free_tier_available(key)
                if gemini_free_ok:
                    logger.info("🔄 Primary AI provider offline or failed. Attempting Tier-2 Gemini Free-Tier fallback...")
                    use_gemini_free_fallback = True
                    fallback_trigger_reason = "Primary AI provider offline or rate-limited"
                    raw_data, successful_model = call_gemini_generate(
                        GEMINI_FREE_TIER_MODELS, payload, key, is_free_tier=True
                    )

    llm_summary = summarize_llm_usage(curation_llm_records)

    if not raw_data and winning_prov != "local":
        fb_raw, fb_model, fb_note = attempt_local_llm_failover(
            STATIC_SYSTEM_INSTRUCTION, payload, is_workout, include_warmup, enable_cooldown,
            fallback_trigger_reason or "Cloud AI unavailable",
        )
        if fb_raw:
            raw_data, successful_model, winning_prov = fb_raw, fb_model, "local"
            shootout_fallback_note = f"{shootout_fallback_note or ''}{fb_note}"

    if not raw_data:
        final_reason = fallback_trigger_reason or "AI service offline or rate-limited"
        return build_local_smart_envelope(
            clean_prompt, duration_minutes, curation_mode, include_warmup,
            hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists,
            routine_title, origin, daily_context_summary, start_t,
            fallback_reason=final_reason, use_sonic=PREFER_SONIC_ANALYSIS, curation_method=active_method,
        )

    playlist_title = format_ai_playlist_title(raw_data.get("playlist_title", "Custom Cadence Mix"), clean_prompt, routine_title)

    dj_rationale = raw_data.get("dj_rationale", "Curated for energy and flow.")
    if shootout_fallback_note:
        dj_rationale = f"{shootout_fallback_note}{dj_rationale}"
    if use_gemini_free_fallback:
        fb_note = f"• [Fallback: Gemini Free-Tier ({fallback_trigger_reason or 'Daily Cloud Cap'})]\n"
        dj_rationale = f"{fb_note}{dj_rationale}"
    report_stage(3, "Acoustic Mastering", 88.0, "Harmonizing sonic bridges and loudness...", duration_minutes, active_provider)

    # Validate and hydrate primary staged tracks via shared guardrail parser
    staged_tracks, total_dur_ms = parse_raw_into_staged_tracks(
        raw_data, lookup, hard_exclude_keys, hard_exclude_sigs,
        duration_minutes, is_workout=is_workout, curation_mode=curation_mode,
    )

    # Post-pick guards, sonic bridges, post-bridge cleanup, duration backfill, loudness smoothing
    staged_tracks, total_dur_ms = finalize_staged_tracks(
        staged_tracks, total_dur_ms, candidates, ranked_pool, target_prof, coh, target_ms,
        duration_minutes, hard_exclude_keys, hard_exclude_sigs, soft_cooldown_artists,
        curation_mode, effective_bridge_mode, origin, is_workout=is_workout,
    )

    if not pair and not is_reroll and not use_gemini_free_fallback:
        staged_tracks, total_dur_ms, successful_model, dj_rationale, llm_summary = maybe_retry_for_flow(
            _call, provider_keys, winning_prov, staged_tracks, total_dur_ms, successful_model,
            dj_rationale, llm_summary, curation_llm_records, user_query, payload, coh, lookup,
            hard_exclude_keys, hard_exclude_sigs, duration_minutes, is_workout, curation_mode,
            candidates, ranked_pool, target_prof, target_ms, soft_cooldown_artists, effective_bridge_mode, origin,
        )

    elapsed_s = round(time.time() - start_t, 2)
    primary_candidate, candidate_b_payload, judge_eval = assemble_candidates_and_judge(
        staged_tracks, total_dur_ms, successful_model, playlist_title, dj_rationale, clean_prompt,
        elapsed_s, alternative_payload, comparison_summary, routine_delta, previous_playlist_tracks, judge_pick,
    )

    provenance_payload = build_engine_provenance(
        staged_tracks=staged_tracks,
        primary_candidate=primary_candidate,
        candidates=candidates,
        ranked_pool=ranked_pool,
        clean_prompt=clean_prompt,
        duration_minutes=duration_minutes,
        curation_mode=curation_mode,
        origin=origin,
        start_t=start_t,
        active_provider=active_provider,
        active_method=active_method,
        m_notes=m_notes,
        pool_notes=pool_notes,
        coh=coh,
        llm_summary=llm_summary,
        daily_context_summary=daily_context_summary,
    )

    # Return pure in-memory StagedPlaylistEnvelope
    return StagedPlaylistEnvelope(
        candidate_a=primary_candidate,
        candidate_b=candidate_b_payload,
        judge_evaluation=judge_eval,
        origin=origin,
        prompt_used=clean_prompt,
        routine_title=routine_title,
        replace_playlist_id=replace_playlist_id,
        target_duration_minutes=duration_minutes,
        curation_mode=curation_mode,
        active_slot="A",
        daily_context_summary=daily_context_summary,
        curation_provenance=provenance_payload,
    )
