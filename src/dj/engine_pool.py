"""
src/dj/engine_pool.py
Candidate pool preparation, local smart-DJ envelope builder, routine context & title formatting for dj.engine.
"""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import config
from core import playlist_classes
import hevy_bridge
import library_bpm
import library_db
import logger
import smart_dj
from dj import clap_seed, cohesion, curation_methods, movements, pool_plan, pool_rank, prompt_hygiene, tempo_flow
from dj.candidates import (
    extract_musical_taxonomy_from_prompt,
    extract_prompt_keywords,
    format_candidate_catalog,
)
from dj.guardrails import resolve_artist_guardrails
from dj.judge import extract_or_build_routine_delta_audit
from dj.prompts import build_energy_arc_rule, get_response_schema, is_workout_prompt
from dj.providers import provider_of_model
from state.models import (
    JudgeEvaluation,
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)
from state.repository import StateRepository

_WORKOUT_TAG_RE = re.compile(r"^\[([^\]]+)\]\s*([^(\n]+)")
_WORKOUT_TAGS = ("gym", "dumbbell", "peloton", "hevy", "strength", "machine", "core")


def load_reroll_exclusions(
    pending_path: str,
    routine_title: Optional[str],
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    hard_exclude_artists: Set[str],
) -> Tuple[Optional[str], List[str]]:
    """Extracts track keys, signatures, and artists from the staged draft when re-rolling."""
    reroll_track_titles: List[str] = []
    if not os.path.exists(pending_path):
        return routine_title, reroll_track_titles
    try:
        env = StateRepository(Path(os.path.dirname(pending_path))).load_staged_playlist()
        if env:
            if not routine_title and env.routine_title:
                routine_title = env.routine_title
            for pt in env.active_tracks:
                hard_exclude_keys.add(int(pt.rating_key))
                hard_exclude_sigs.add(library_db.canonical_track_signature(pt.artist, pt.title))
                art_norm = library_db.normalize_artist_name(pt.artist)
                if art_norm:
                    hard_exclude_artists.add(art_norm)
                if pt.artist and pt.title:
                    reroll_track_titles.append(f"{pt.artist} - {pt.title}")
            return routine_title, reroll_track_titles
        with open(pending_path, "r", encoding="utf-8") as f:
            prev_draft = json.load(f)
        if not routine_title and prev_draft.get("routine_title"):
            routine_title = prev_draft["routine_title"]
        for pt in prev_draft.get("tracks", []):
            if "rating_key" in pt:
                hard_exclude_keys.add(int(pt["rating_key"]))
            hard_exclude_sigs.add(library_db.canonical_track_signature(pt.get("artist"), pt.get("title")))
            art_norm = library_db.normalize_artist_name(pt.get("artist"))
            if art_norm:
                hard_exclude_artists.add(art_norm)
            if pt.get("artist") and pt.get("title"):
                reroll_track_titles.append(f"{pt['artist']} - {pt['title']}")
    except Exception:
        pass
    return routine_title, reroll_track_titles


def build_local_smart_envelope(
    clean_prompt: str,
    duration_minutes: int,
    curation_mode: str,
    include_warmup: bool,
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    hard_exclude_artists: Set[str],
    routine_title: Optional[str],
    origin: str,
    daily_context_summary: Optional[Dict[str, Any]],
    start_t: float,
    fallback_reason: Optional[str],
    use_sonic: bool,
    curation_method: Optional[str] = None,
) -> StagedPlaylistEnvelope:
    """Runs local smart DJ fallback and wraps the result in a StagedPlaylistEnvelope."""
    local_res = smart_dj.generate_local_smart_playlist(
        prompt=clean_prompt,
        duration_minutes=duration_minutes,
        fallback_reason=fallback_reason,
        use_sonic=use_sonic,
        include_warmup=include_warmup,
        curation_mode=curation_mode,
        exclude_keys=hard_exclude_keys,
        exclude_signatures=hard_exclude_sigs,
        exclude_artists=hard_exclude_artists,
        routine_title=routine_title,
        persist_staged=False,
        curation_method=curation_method,
    )
    return StagedPlaylistEnvelope.from_dict({
        "title": local_res.get("playlist_title", "Local Smart Mix"),
        "routine_title": routine_title,
        "prompt": clean_prompt,
        "curation_mode": curation_mode,
        "target_duration_minutes": duration_minutes,
        "duration_minutes": local_res.get("duration_minutes", duration_minutes),
        "track_count": local_res.get("track_count", 0),
        "model": "smart_local",
        "provider": "smart_local",
        "elapsed_seconds": round(time.time() - start_t, 2),
        "rationale": local_res.get("dj_rationale", "Local catalog selection."),
        "dj_rationale": local_res.get("dj_rationale", "Local catalog selection."),
        "tracks": local_res.get("tracks", []),
        "origin": origin,
        "daily_context_summary": daily_context_summary,
    })


def prepare_candidate_pool(
    clean_prompt: str,
    duration_minutes: int,
    curation_mode: str,
    include_warmup: bool,
    daily_context_summary: Optional[Dict[str, Any]],
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    hard_exclude_artists: Set[str],
    seed_pool_keys: Optional[List[Any]],
    seed_pool_genre: Optional[str],
    routine_title: Optional[str],
    curation_method: Optional[str],
    origin: str,
    active_provider: str,
    excluded_genres_default: List[str],
    query_pool_fn: Callable[..., List[Dict[str, Any]]],
    get_config_fn: Callable[[str, Any], Any],
    report_stage_fn: Callable[..., None],
) -> Dict[str, Any]:
    """Queries, filters, enriches, ranks, and segments the candidate pool for AI curation."""
    taxonomy, pool_notes = pool_plan.plan_taxonomy(clean_prompt, extract_musical_taxonomy_from_prompt)
    hygiene = prompt_hygiene.extract_prompt_hygiene(clean_prompt) if origin == "manual_dj" else None
    prompt_hygiene.apply_hygiene_to_taxonomy(taxonomy, hygiene)
    keywords = taxonomy.get("clean_keywords") or extract_prompt_keywords(pool_plan.search_text(clean_prompt))
    try:
        guardrails = resolve_artist_guardrails(duration_minutes=duration_minutes, curation_mode=curation_mode)
    except Exception:
        guardrails = {
            "max_per_artist": 1 if duration_minutes <= 60 else (2 if duration_minutes <= 180 else 3),
            "max_per_artist_in_pool": 1 if duration_minutes <= 90 else 2,
            "min_artist_spacing": 4,
            "prompt_rule_text": "4. MAXIMUM 1 TRACK PER ARTIST across the entire playlist.\n",
        }
    max_per_artist_in_pool = guardrails["max_per_artist_in_pool"]

    target_pool_limit = 1000 if duration_minutes <= 45 else (1500 if duration_minutes <= 120 else (2000 if duration_minutes <= 240 else 2500))
    report_stage_fn(1, "Library & Sonic Bridges", 35.0, "Evaluating candidate pool and acoustic bridges...", duration_minutes, active_provider)
    candidates, floor_notes = pool_plan.query_with_floor(query_pool_fn, dict(
        keywords=keywords,
        boost_terms=taxonomy.get("boost_terms"), **pool_plan.pool_overrides(daily_context_summary),
        genres=taxonomy.get("genres"),
        styles=taxonomy.get("styles"),
        moods=taxonomy.get("moods"),
        energy_min=taxonomy.get("energy_min"),
        energy_max=taxonomy.get("energy_max"),
        era_range=taxonomy.get("era_range"),
        seed_artists=taxonomy.get("seed_artists"),
        deep_cuts_requested=taxonomy.get("deep_cuts_requested", False),
        exclude_holiday=taxonomy.get("exclude_holiday"),
        pool_limit=target_pool_limit,
        max_per_artist_in_pool=max_per_artist_in_pool,
        curation_mode=curation_mode,
        exclude_keys=hard_exclude_keys,
        exclude_signatures=hard_exclude_sigs,
        exclude_artists=hard_exclude_artists,
    ))
    pool_notes += floor_notes
    if seed_pool_keys:
        candidates, seed_notes = pool_plan.inject_pick_seed_tracks(
            candidates, seed_pool_keys, seed_pool_genre,
            exclude_keys=hard_exclude_keys, exclude_signatures=hard_exclude_sigs, exclude_artists=hard_exclude_artists,
        )
        pool_notes += seed_notes

    excluded_genres_list = [g.strip().lower() for g in str(get_config_fn("EXCLUDED_GENRES", "") or "").split(",") if g.strip()] or list(excluded_genres_default)
    candidates = prompt_hygiene.apply_hygiene_exclusions(candidates, hygiene, excluded_genres_list, pool_notes)
    fit_excl_m = re.search(r"Strictly exclude tracks in genres:\s*([^.]+)", clean_prompt, re.IGNORECASE)
    if fit_excl_m:
        fit_excl = [g.strip().lower() for g in fit_excl_m.group(1).split(",") if g.strip()]
        excluded_genres_list.extend(fit_excl)
        candidates = [
            c for c in candidates
            if not any(
                any(eg in tg.lower() for eg in fit_excl)
                for tg in (library_db.parse_tag_list(c.get("genres")) + library_db.parse_tag_list(c.get("styles")))
            )
        ]

    if getattr(config, "AUDIOMUSE_ENABLED", False):
        try:
            clap_seed.inject(
                candidates, clean_prompt, hard_exclude_keys,
                exclude_signatures=hard_exclude_sigs,
                exclude_artists=hard_exclude_artists,
                excluded_genres=excluded_genres_list,
            )
        except Exception as e:
            logger.debug("CLAP candidate injection notice: %s", e)

    if not candidates:
        raise ValueError("No matching tracks found in local Plex library.")

    configured_method, active_method, rot_reason = curation_methods.resolve_ai_method_with_rotation(curation_method)
    if configured_method == "rotate" and rot_reason:
        pool_notes.append(rot_reason)
        if origin not in ("daily_pulse", "cadence_fit"):
            curation_methods.record_ai_method_used(active_method)
    candidates, m_notes = curation_methods.enrich_and_steer_candidates(
        candidates, active_method, clean_prompt, taxonomy, daily_context_summary,
        hard_exclude_keys, exclude_signatures=hard_exclude_sigs,
        exclude_artists=hard_exclude_artists, excluded_genres=excluded_genres_list,
    )
    pool_notes += m_notes
    try:
        library_bpm.lazy_hydrate_candidates_deezer(candidates, max_items=15, budget_s=2.5)
    except Exception:
        pass
    candidates, tempo_note = tempo_flow.apply_corridor_bias(
        candidates, prompt=clean_prompt, origin=origin, curation_method=active_method,
    )
    if tempo_note:
        pool_notes.append(tempo_note)
    cov_info = tempo_flow.evaluate_pool_coverage(candidates)
    tw = tempo_flow.resolve_tempo_weight(
        prompt=clean_prompt, taxonomy=taxonomy, origin=origin,
        curation_method=active_method, coverage_tier=cov_info["tier"],
    )
    coh = cohesion.plan(
        clean_prompt, daily_context_summary, taxonomy, origin=origin,
        curation_mode=curation_mode, duration_minutes=duration_minutes,
        routine_title=routine_title, exclude=(hard_exclude_keys, hard_exclude_sigs, hard_exclude_artists),
    )
    coh = replace(coh, tempo_weight=tw)
    candidates, rank_notes = pool_rank.rank_pool(candidates, daily_context_summary, taxonomy, clean_prompt, plan=coh)
    pool_notes += rank_notes

    ranked_pool = list(candidates)
    catalog_text, lookup = movements.movement_catalog(candidates, clean_prompt, daily_context_summary, plan=coh) or format_candidate_catalog(candidates, shuffle=True)
    is_workout = is_workout_prompt(clean_prompt, routine_title=routine_title)
    enable_cooldown = is_workout and (
        str(get_config_fn("ENABLE_FIT_COOLDOWN_TAPER", "false")).lower() in ("true", "1", "yes")
        or "cooldown" in clean_prompt.lower()
    )
    arc_rule = build_energy_arc_rule(is_workout, include_warmup, clean_prompt, include_cooldown=enable_cooldown)
    if tw > 0:
        arc_rule += "\n   - TEMPO & HARMONIC ALIGNMENT: Keep adjacent tracks within a tight BPM corridor (or smooth progressive ramp) and prefer compatible Camelot keys (K:) when annotated."
    return {
        "candidates": candidates,
        "ranked_pool": ranked_pool,
        "taxonomy": taxonomy,
        "pool_notes": pool_notes,
        "guardrails": guardrails,
        "coh": coh,
        "active_method": active_method,
        "m_notes": m_notes,
        "excluded_genres_list": excluded_genres_list,
        "catalog_text": catalog_text,
        "lookup": lookup,
        "target_prof": pool_rank.target_profile(daily_context_summary, taxonomy, prompt=clean_prompt),
        "is_workout": is_workout,
        "enable_cooldown": enable_cooldown,
        "response_schema": get_response_schema(is_workout=is_workout, include_warmup=include_warmup, include_cooldown=enable_cooldown),
        "arc_rule": arc_rule,
    }


def resolve_routine_context(
    clean_prompt: str, routine_title: Optional[str]
) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]], Optional[str]]:
    """Fetches Hevy routine delta and previous playlist tracks when curating a workout routine."""
    target_routine_query = (routine_title or "").strip()
    if not target_routine_query:
        m_rt = _WORKOUT_TAG_RE.match(clean_prompt)
        if m_rt and any(tag in m_rt.group(1).lower() for tag in _WORKOUT_TAGS):
            target_routine_query = clean_prompt
    if not target_routine_query:
        return None, [], None
    try:
        rt_ctx = hevy_bridge.get_routine_context_and_delta(target_routine_query)
        if rt_ctx:
            r_delta = rt_ctx.get("routine_delta") or {}
            r_dict = rt_ctx.get("routine") or {}
            return r_delta or None, rt_ctx.get("previous_playlist_tracks") or [], r_delta.get("existing_playlist_id") or r_dict.get("existing_playlist_id")
    except Exception:
        pass
    return None, [], None


def format_ai_playlist_title(
    raw_title: str, clean_prompt: str, routine_title: Optional[str]
) -> str:
    """Formats AI or Cadence Fit playlist titles consistently."""
    if routine_title and routine_title.strip():
        return hevy_bridge.format_hevy_playlist_title(routine_title, engine_prefix="Cadence Fit")
    m_routine = _WORKOUT_TAG_RE.match(clean_prompt)
    if m_routine and any(tag in m_routine.group(1).lower() for tag in _WORKOUT_TAGS):
        return hevy_bridge.format_hevy_playlist_title(clean_prompt, engine_prefix="Cadence Fit")
    clean_sub = re.sub(r"^\[.*?\]\s*(-|\s)*", "", raw_title or "Custom Cadence Mix").strip()
    return playlist_classes.normalize_title(f"[Continuum AI] - {clean_sub}")


def assemble_candidates_and_judge(
    staged_tracks: List[Dict[str, Any]],
    total_dur_ms: int,
    successful_model: Optional[str],
    playlist_title: str,
    dj_rationale: str,
    clean_prompt: str,
    elapsed_s: float,
    alternative_payload: Optional[Dict[str, Any]],
    comparison_summary: Optional[str],
    routine_delta: Optional[Dict[str, Any]],
    previous_playlist_tracks: List[Dict[str, Any]],
    judge_pick: Optional[Tuple[str, str]],
) -> Tuple[ModelCandidatePayload, Optional[ModelCandidatePayload], Optional[JudgeEvaluation]]:
    """Builds typed candidate A, candidate B, and judge evaluation payloads."""
    enriched_summary = smart_dj.format_playlist_summary(
        dj_rationale,
        prompt=clean_prompt,
        duration_minutes=round(total_dur_ms / 60000, 1),
        curator_model=successful_model,
    )
    primary_candidate = ModelCandidatePayload(
        model_id=str(successful_model or "gemini"),
        provider=provider_of_model(str(successful_model or "gemini")),
        playlist_title=playlist_title,
        rationale=enriched_summary,
        tracks=[StagedTrack.from_dict(t) for t in staged_tracks],
        track_count=len(staged_tracks),
        duration_minutes=round(total_dur_ms / 60000, 1),
        latency_ms=int(elapsed_s * 1000),
    )
    candidate_b_payload: Optional[ModelCandidatePayload] = None
    if alternative_payload:
        candidate_b_payload = ModelCandidatePayload(
            model_id=str(alternative_payload.get("model") or "gpt-4o-mini"),
            provider=str(alternative_payload.get("provider") or "openai"),
            playlist_title=str(alternative_payload.get("title") or "[Continuum AI] - ChatGPT Alternative"),
            rationale=str(alternative_payload.get("rationale") or ""),
            tracks=[StagedTrack.from_dict(t) for t in alternative_payload.get("tracks", [])],
            track_count=int(alternative_payload.get("track_count") or 0),
            duration_minutes=float(alternative_payload.get("duration_minutes") or 0.0),
        )
    cleaned_comp, routine_delta_summary = extract_or_build_routine_delta_audit(
        comparison_summary=comparison_summary,
        routine_delta=routine_delta,
        new_tracks=staged_tracks,
        previous_playlist_tracks=previous_playlist_tracks,
    )
    judge_eval: Optional[JudgeEvaluation] = None
    if cleaned_comp or routine_delta_summary:
        judge_eval = JudgeEvaluation(
            judge_model=(judge_pick[0] if judge_pick else "gemini"),
            judge_rationale=cleaned_comp or "",
            routine_delta_summary=routine_delta_summary,
        )
    return primary_candidate, candidate_b_payload, judge_eval


def attempt_local_llm_failover(
    system_instruction: str,
    user_query: str,
    is_workout: bool,
    include_warmup: bool,
    include_cooldown: bool,
    reason: str,
) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str]]:
    """Tier-2 failover to $0 Local LLM when enabled and healthy (zero JIT)."""
    from dj import local_llm_client

    if not local_llm_client.is_local_llm_configured():
        return None, None, None
    ok, _ = local_llm_client.check_local_llm_health()
    if not ok:
        return None, None, None
    trimmed = local_llm_client.trim_catalog_user_query(user_query)
    raw_data, used_model = local_llm_client.call_local_llm_chat(
        system_instruction=system_instruction,
        user_query=trimmed,
        is_workout=is_workout,
        include_warmup=include_warmup,
        include_cooldown=include_cooldown,
    )
    if not raw_data:
        return None, None, None
    note = f"• [Fallback: Local LLM ({used_model}) — {reason}]\n"
    return raw_data, used_model, note
