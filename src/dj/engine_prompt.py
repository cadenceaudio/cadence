"""
src/dj/engine_prompt.py
Prompt assembly, directive formatting, and automatic flow-continuity retry helpers for dj.engine.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

import logger
from dj import curation_methods, flow_order, track_filters
from dj.backfill import finalize_staged_tracks
from dj.candidates import parse_raw_into_staged_tracks
from dj.provenance import summarize_llm_usage, track_curation_llm_usage

STATIC_SYSTEM_INSTRUCTION = (
    "You are Cadence's master AI Music Curator and DJ. Your job is to curate an exceptional, "
    "energy-arc music playlist tailored to the user's prompt using ONLY songs from the provided catalog.\n\n"
    "STRICT RULES:\n"
    "1. ZERO HALLUCINATION: You may ONLY return rating_key numbers that appear in the candidate list. Never guess external songs.\n"
    "2. STRICT GENRE & VIBE COHERENCE (NON-NEGOTIABLE):\n"
    "   - Every track you select MUST fit the requested musical genre family, aesthetic texture, and energy level.\n"
    "   - Consult the '|Genres|Moods|' metadata in each candidate line before selecting.\n"
    "   - CRITICAL VIBE GUARDRAIL: Do NOT select upbeat dance-pop, disco, funk, contemporary R&B, or acoustic ballad tracks "
    "unless the user prompt explicitly requests them.\n"
    "   - Never sacrifice mood immersion or atmospheric energy for generic 'variety'.\n"
    "   - NEVER insert clashing or jarring genres (e.g. absolutely NO gentle folk ballads, acoustic pop, disco, or mellow soul into a heavy rock/goth/industrial mix) merely to fill a phase or satisfy deep-cut variety."
)


def build_curation_prompts(
    clean_prompt: str,
    candidates: List[Dict[str, Any]],
    catalog_text: str,
    duration_minutes: int,
    curation_mode: str,
    is_reroll: bool,
    reroll_track_titles: List[str],
    guardrails: Dict[str, Any],
    arc_rule: str,
    coh: Any,
    active_method: str,
    excluded_genres_list: List[str],
    taxonomy: Dict[str, Any],
    response_schema: Dict[str, Any],
    static_system_instruction: str,
) -> Tuple[str, str, Dict[str, Any], float]:
    """Builds user_query, static system_instruction, Gemini payload, and OpenAI temperature."""
    _durs = [c["duration_ms"] for c in candidates if (c.get("duration_ms") or 0) > 0]
    _avg_min = max(2.8, min(5.2, (sum(_durs) / len(_durs) / 60000.0))) if _durs else 3.7
    expected_tracks = max(3, min(145, round(duration_minutes / _avg_min)))
    min_tracks = max(3, round(expected_tracks * 0.94))
    max_tracks = max(min_tracks + 2, round(expected_tracks * 1.16))

    dur_rule = (
        f"3. DURATION & STRICT TRACK COUNT TARGET:\n"
        f"   - Target session duration: ~{duration_minutes} minutes total runtime.\n"
        f"   - MANDATORY COUNT: You MUST return between {min_tracks} and {max_tracks} tracks (target: ~{expected_tracks} songs) in 'target_phases'.\n"
        f"   - Under no circumstances should you stop early or return fewer than {min_tracks} tracks.\n"
        f"   - Do not return more than {max_tracks} tracks."
    )
    max_artist_rule = guardrails["prompt_rule_text"].strip()

    mode_flavors = {
        "favorites": "5. CURATION MODE (CROWD PLEASERS): Prioritize high-impact, recognizable anthems and beloved staples within the chosen genre family.",
        "discovery": (
            "5. CURATION MODE (DEEP CUTS / DISCOVERY):\n"
            "   - PREFER DEEP CATALOG CUTS WITHIN MATCHING GENRE: Strongly penalize overplayed mainstream radio staples.\n"
            "   - When choosing between a famous household-name hit and an indie/deep-cut in the candidate pool that fits the requested Genre and Mood tags, bias at least 80% toward the deep cut.\n"
            "   - Genre and Mood fit is a STRICT PREREQUISITE: only select deep cuts that firmly belong to the requested genre family."
        ),
        "balanced": (
            "5. CURATION MODE (BALANCED):\n"
            "   - Blend recognizable favorites (~30-40%) with fresh mid-catalog and deep-cut discoveries (~60-70%) that match the requested genre.\n"
            "   - Actively weave in lesser-known artists and album cuts that match the Genre and Mood tags."
        ),
    }
    norm_mode = (curation_mode or "balanced").lower()
    if norm_mode == "deep_cuts":
        norm_mode = "discovery"
    mode_instruction = mode_flavors.get(norm_mode, mode_flavors["balanced"])

    reroll_directive = ""
    if is_reroll:
        reroll_directive = (
            "\n6. RE-ROLL REQUESTED: The user requested a fresh re-roll. "
            "Avoid the previous selection and explore different sonic textures, sub-genres, and artists "
            "while respecting the workout energy arc."
        )
        if reroll_track_titles:
            sample_avoid = ", ".join(reroll_track_titles[:10])
            reroll_directive += f" Specifically pivot away from the previous draft ({sample_avoid})."

    genre_exclusion_rule = ""
    if excluded_genres_list:
        dedup_ex = list(dict.fromkeys(excluded_genres_list))
        genre_exclusion_rule = f"\n6. STRICT GENRE EXCLUSIONS: Absolutely do not select tracks from these genres: {', '.join(dedup_ex)}."
    if track_filters.exclude_instrumental_versions_enabled() and not track_filters.prompt_requests_instrumental(clean_prompt, active_method):
        genre_exclusion_rule += "\n7. NO INSTRUMENTAL / KARAOKE VERSIONS: Do not select tracks titled '(Instrumental)', '[Instrumental]', or 'Instrumental Version'."

    genre_boundary_rule = ""
    bound_items = list(dict.fromkeys((taxonomy.get("genres") or [])[:6] + (taxonomy.get("styles") or [])[:6]))
    if bound_items:
        genre_boundary_rule = (
            f"\n\nCRITICAL GENRE & STYLE BOUNDARY (NON-NEGOTIABLE):\n"
            f"The user prompt explicitly requires the following genres/styles: {', '.join(bound_items)}.\n"
            f"Every single song in 'target_phases' MUST strictly belong to these requested genres/styles.\n"
            f"Selecting songs from clashing genres (e.g. disco, EDM, soft rock, dub) is STRICTLY PROHIBITED, "
            f"even if their titles match a word chain or gimmick."
        )

    directives = [dur_rule, max_artist_rule, mode_instruction]
    for d in (
        arc_rule,
        coh.prompt_rule,
        curation_methods.prompt_directive_for_method(active_method),
        genre_exclusion_rule,
        genre_boundary_rule,
        reroll_directive,
    ):
        if d:
            directives.append(d.strip())
    directives_block = "\n\n".join(directives)

    user_query = (
        f"USER REQUEST: {clean_prompt}\n"
        f"TARGET DURATION: {duration_minutes} minutes\n"
        f"REQUIRED TRACK COUNT: Between {min_tracks} and {max_tracks} tracks (Mandatory: do not return fewer than {min_tracks} tracks)\n"
        f"CURATION MODE: {curation_mode}\n\n"
        f"SESSION DIRECTIVES:\n{directives_block}\n"
        f"\nOWNED TRACK CANDIDATES ({len(candidates)} tracks available):\n{catalog_text}\n\nCurate the playlist now."
    )

    dynamic_temp = 0.85 if is_reroll else 0.70
    openai_temp = 0.35 if is_reroll else 0.20
    payload = {
        "contents": [{"role": "user", "parts": [{"text": user_query}]}],
        "systemInstruction": {"parts": [{"text": static_system_instruction}]},
        "generationConfig": {
            "temperature": dynamic_temp,
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        },
    }
    return user_query, static_system_instruction, payload, openai_temp


def should_retry_for_flow(tracks: Sequence[Dict[str, Any]], coh: Any) -> Tuple[bool, Dict[str, Any]]:
    """Returns (True, flow_report) when a cohesive mix still has poor transition continuity."""
    if os.environ.get("CADENCE_FLOW_RETRY", "1") == "0":
        return False, {}
    if not getattr(coh, "enabled", False) or len(tracks) < 8:
        return False, {}
    report = flow_order.flow_report(tracks)
    transitions = int(report.get("transitions") or 0)
    jumps = int(report.get("jumps") or 0)
    mean_step = float(report.get("mean_step") or 0.0)
    needs_retry = transitions >= 7 and mean_step >= 0.68 and (jumps / transitions) >= 0.45
    return needs_retry, report


def build_flow_retry_directive(report: Dict[str, Any]) -> str:
    """Appends targeted transition guidance naming the roughest jumps in draft 1."""
    worst = report.get("worst") or []
    examples = f" Worst jumps in draft 1: {'; '.join(worst[:2])}." if worst else ""
    return (
        "\n\nFLOW CONTINUITY RETRY:\n"
        "Your first draft had too many abrupt genre/mood/era jumps between adjacent tracks."
        f"{examples} Re-select from the same catalog with smoother track-to-track transitions "
        "inside each movement while keeping the target duration and track count."
    )


def maybe_retry_for_flow(
    call_fn: Callable[..., Tuple[Optional[Dict[str, Any]], Optional[str]]],
    provider_keys: Dict[str, str],
    winning_prov: Optional[str],
    staged_tracks: List[Dict[str, Any]],
    total_dur_ms: int,
    successful_model: Optional[str],
    dj_rationale: str,
    llm_summary: Dict[str, Any],
    curation_llm_records: List[Dict[str, Any]],
    user_query: str,
    payload: Dict[str, Any],
    coh: Any,
    lookup: Dict[int, Dict[str, Any]],
    hard_exclude_keys: Set[int],
    hard_exclude_sigs: Set[str],
    duration_minutes: int,
    is_workout: bool,
    curation_mode: str,
    candidates: List[Dict[str, Any]],
    ranked_pool: List[Dict[str, Any]],
    target_prof: Any,
    target_ms: int,
    soft_cooldown_artists: Set[str],
    effective_bridge_mode: str,
    origin: str,
) -> Tuple[List[Dict[str, Any]], int, Optional[str], str, Dict[str, Any]]:
    """Performs at most one retry when a cohesive single-provider draft has rough flow."""
    if not winning_prov or winning_prov not in provider_keys:
        return staged_tracks, total_dur_ms, successful_model, dj_rationale, llm_summary
    retry_needed, flow_rep = should_retry_for_flow(staged_tracks, coh)
    if not retry_needed:
        return staged_tracks, total_dur_ms, successful_model, dj_rationale, llm_summary

    retry_query = user_query + build_flow_retry_directive(flow_rep)
    retry_payload = dict(payload, contents=[{"role": "user", "parts": [{"text": retry_query}]}])
    with track_curation_llm_usage() as retry_llm_records:
        retry_raw, retry_mod = call_fn(winning_prov, provider_keys[winning_prov], retry_query, retry_payload)
    if not retry_raw:
        return staged_tracks, total_dur_ms, successful_model, dj_rationale, llm_summary

    r_tracks, r_dur = parse_raw_into_staged_tracks(
        retry_raw, lookup, hard_exclude_keys, hard_exclude_sigs,
        duration_minutes, is_workout=is_workout, curation_mode=curation_mode,
    )
    r_tracks, r_dur = finalize_staged_tracks(
        r_tracks, r_dur, candidates, ranked_pool, target_prof, coh, target_ms,
        duration_minutes, hard_exclude_keys, hard_exclude_sigs, soft_cooldown_artists,
        curation_mode, effective_bridge_mode, origin, is_workout=is_workout,
    )
    r_rep = flow_order.flow_report(r_tracks)
    if r_tracks and float(r_rep.get("mean_step", 9.9)) < float(flow_rep.get("mean_step", 9.9)):
        logger.info("Flow retry improved mean_step %.2f -> %.2f", flow_rep.get("mean_step", 0.0), r_rep.get("mean_step", 0.0))
        return (
            r_tracks,
            r_dur,
            retry_mod,
            retry_raw.get("dj_rationale", dj_rationale),
            summarize_llm_usage(curation_llm_records + retry_llm_records),
        )
    return staged_tracks, total_dur_ms, successful_model, dj_rationale, llm_summary
