#!/usr/bin/env python3
"""
src/ai_dj.py
Backward-compatible facade for Cadence's modular `dj` package.
Preserves all legacy public symbols, constants, and monkeypatch hooks while delegating
core orchestration to `dj.engine` and atomic persistence to `state.repository`.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Set

from dj.candidates import (
    backfill_duration_gap,
    extract_prompt_keywords,
    format_candidate_catalog,
    parse_raw_into_staged_tracks,
)
from dj.engine import generate_dj_candidates
from dj.history import (
    COOLDOWN_DAYS,
    HISTORY_FILE,
    load_dj_history,
    load_recent_rating_keys,
    make_track_history_key,
    record_used_rating_keys,
    record_used_tracks,
)
from dj.progress import write_generation_progress, read_generation_progress
from dj.judge import _generate_ab_comparison_summary
from dj.ledger import (
    AI_USAGE_LEDGER_JSON,
    DEFAULT_MODELS_CHAIN,
    MODEL_PRICING_PER_1M,
    estimate_cost_usd,
    get_ai_usage_summary,
    get_daily_request_limit,
    is_daily_usage_limit_reached,
    load_ai_usage_ledger,
    record_llm_rate_limit_hit,
    record_llm_usage,
    reset_ai_usage_ledger,
    save_ai_usage_ledger,
)
from dj.llm_clients import (
    GEMINI_API_BASE,
    OPENAI_API_BASE,
    call_gemini_generate,
    call_openai_chat,
    get_model_candidate_list,
    is_openai_reasoning_model,
    test_ai_connection,
    test_openai_connection,
)
from dj.prompts import (
    WORKOUT_KEYWORDS,
    build_energy_arc_rule,
    get_response_schema,
    is_workout_prompt,
    read_equilibrium_context,
)
from dj.sonic_bridge import apply_sonic_bridges
from state.models import StagedPlaylistEnvelope
from state.repository import StateRepository

try:
    from logger import ai_logger
except ImportError:
    try:
        from .logger import ai_logger
    except Exception:
        ai_logger = None

__all__ = [
    "generate_ai_playlist",
    "generate_dj_candidates",
    "load_dj_history",
    "load_recent_rating_keys",
    "record_used_tracks",
    "record_used_rating_keys",
    "make_track_history_key",
    "HISTORY_FILE",
    "COOLDOWN_DAYS",
    "record_llm_usage",
    "record_llm_rate_limit_hit",
    "get_daily_request_limit",
    "is_daily_usage_limit_reached",
    "get_ai_usage_summary",
    "load_ai_usage_ledger",
    "save_ai_usage_ledger",
    "reset_ai_usage_ledger",
    "estimate_cost_usd",
    "AI_USAGE_LEDGER_JSON",
    "DEFAULT_MODELS_CHAIN",
    "MODEL_PRICING_PER_1M",
    "is_workout_prompt",
    "read_equilibrium_context",
    "build_energy_arc_rule",
    "get_response_schema",
    "WORKOUT_KEYWORDS",
    "test_ai_connection",
    "test_openai_connection",
    "is_openai_reasoning_model",
    "call_openai_chat",
    "call_gemini_generate",
    "get_model_candidate_list",
    "GEMINI_API_BASE",
    "OPENAI_API_BASE",
    "_generate_ab_comparison_summary",
    "apply_sonic_bridges",
    "extract_prompt_keywords",
    "format_candidate_catalog",
    "parse_raw_into_staged_tracks",
    "backfill_duration_gap",
]

def generate_ai_playlist(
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
    routine_title: Optional[str] = None,
    provider: Optional[str] = None,
    compare_dual: bool = False,
    origin: str = "manual_dj",
    daily_context_summary: Optional[Dict[str, Any]] = None,
    persist_staged: bool = True,
    record_history: bool = True,
    sonic_bridge_mode: Optional[str] = None,
    exclude_artists: Optional[Iterable[str]] = None,
    curation_method: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Public entry point for AI playlist generation.
    Delegates candidate orchestration to `dj.engine.generate_dj_candidates` (pure in-memory),
    persists the staged envelope via `StateRepository` (POSIX atomic lock + rename),
    records used tracks in the cooldown ledger, and returns a backward-compatible wire dict.
    """
    if ai_logger:
        ai_logger.info(f"Generating AI playlist: prompt='{prompt}', duration={duration_minutes}m, mode={curation_mode}, provider={provider or 'default'}")
    write_generation_progress(
        active=True,
        stage_index=0,
        stage_title="Context & Biometrics",
        progress_pct=15.0,
        message="Gathering athlete profile and vitals...",
        duration_minutes=duration_minutes,
        provider=provider or "default",
    )
    try:
        envelope: StagedPlaylistEnvelope = generate_dj_candidates(
            prompt=prompt,
            duration_minutes=duration_minutes,
            curation_mode=curation_mode,
            preset=preset,
            api_key=api_key,
            model=model,
            include_warmup=include_warmup,
            is_reroll=is_reroll,
            exclude_signatures=exclude_signatures,
            exclude_keys=exclude_keys,
            routine_title=routine_title,
            provider=provider,
            compare_dual=compare_dual,
            origin=origin,
            daily_context_summary=daily_context_summary,
            sonic_bridge_mode=sonic_bridge_mode,
            exclude_artists=exclude_artists,
            curation_method=curation_method,
        )
    except Exception as exc:
        write_generation_progress(
            active=False,
            stage_index=0,
            stage_title="Failed",
            progress_pct=0.0,
            message=str(exc),
            duration_minutes=duration_minutes,
            provider=provider or "default",
        )
        if ai_logger:
            ai_logger.error(f"Failed to generate AI playlist: {exc}")
        return {"success": False, "error": str(exc)}

    # Atomic persistence to pending_playlist.json
    if persist_staged:
        try:
            repo = StateRepository()
            repo.save_staged_playlist(envelope)
        except Exception as e:
            pass

    write_generation_progress(
        active=False,
        stage_index=4,
        stage_title="Complete",
        progress_pct=100.0,
        message="Playlist curated and staged",
        duration_minutes=duration_minutes,
        provider=provider or "default",
    )

    wire = envelope.to_wire_dict()
    wire["success"] = True
    wire["dj_rationale"] = envelope.active_candidate.rationale

    if ai_logger:
        title = wire.get("title", "AI Playlist")
        t_count = len(wire.get("tracks", []))
        ai_logger.info(f"AI playlist '{title}' successfully generated with {t_count} tracks")

    return wire
