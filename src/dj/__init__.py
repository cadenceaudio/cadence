"""
src/dj package initialization.
Exports all core AI DJ components.
"""
from dj.candidates import (
    backfill_duration_gap,
    extract_prompt_keywords,
    format_candidate_catalog,
    parse_raw_into_staged_tracks,
)
from dj.engine import generate_dj_candidates
from dj.history import (
    HISTORY_FILE,
    load_dj_history,
    load_recent_rating_keys,
    make_track_history_key,
    record_used_rating_keys,
    record_used_tracks,
)
from dj.judge import _generate_ab_comparison_summary
from dj.ledger import (
    AI_USAGE_LEDGER_JSON,
    DEFAULT_MODELS_CHAIN,
    GEMINI_FREE_TIER_MODELS,
    GEMINI_FREE_TIER_RPD_CEILING,
    MODEL_PRICING_PER_1M,
    estimate_cost_usd,
    get_ai_usage_summary,
    get_daily_request_limit,
    is_daily_usage_limit_reached,
    is_gemini_free_tier_available,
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
from dj.sonic_bridge import apply_sonic_bridges, get_similar_tracks_multi_source, get_similar_tracks_unified

__all__ = [
    "generate_dj_candidates",
    "load_dj_history",
    "load_recent_rating_keys",
    "record_used_tracks",
    "record_used_rating_keys",
    "make_track_history_key",
    "HISTORY_FILE",
    "record_llm_usage",
    "record_llm_rate_limit_hit",
    "get_daily_request_limit",
    "is_daily_usage_limit_reached",
    "is_gemini_free_tier_available",
    "GEMINI_FREE_TIER_MODELS",
    "GEMINI_FREE_TIER_RPD_CEILING",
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
    "get_similar_tracks_multi_source",
    "get_similar_tracks_unified",
    "extract_prompt_keywords",
    "format_candidate_catalog",
    "parse_raw_into_staged_tracks",
    "backfill_duration_gap",
]
