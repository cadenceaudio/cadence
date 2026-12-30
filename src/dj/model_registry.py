"""
src/dj/model_registry.py
Central registry for default LLM model IDs, fallback chains, retired OpenAI IDs, and per-1M token pricing.
"""
from __future__ import annotations

from typing import Dict, FrozenSet, List, Tuple

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-5-5"
ANTHROPIC_MODELS: Tuple[str, ...] = ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5")

GEMINI_FREE_TIER_MODELS: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
    "gemini-2.5-flash",
    "gemini-2.0-flash",
    "gemini-1.5-flash",
]

DEFAULT_MODELS_CHAIN: List[str] = [
    "gemini-3.5-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.8-flash",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
]

# OpenAI API sunset on December 11, 2026: exclude these exact model IDs
OPENAI_RETIRED_MODELS: FrozenSet[str] = frozenset({
    "gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5-pro", "o3", "o3-pro",
})

# USD per 1,000,000 tokens: (Input USD, Output USD)
MODEL_PRICING_PER_1M: Dict[str, Tuple[float, float]] = {
    "gemini-3.5-flash-lite": (0.075, 0.30),
    "gemini-3.1-flash-lite": (0.075, 0.30),
    "gemini-2.5-flash-lite": (0.075, 0.30),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-3.6-flash": (0.15, 0.60),
    "gemini-3.7-flash": (0.15, 0.60),
    "gemini-3.8-flash": (0.15, 0.60),
    "gemini-4-carbon": (0.15, 0.60),
    "gemini-flash-lite-latest": (0.075, 0.30),
    "gemini-flash-latest": (0.15, 0.60),
    "gemini-pro-latest": (1.25, 10.00),
    "gemini-2.5-pro": (1.25, 10.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "o3-mini": (1.10, 4.40),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "chatgpt-4o-latest": (5.00, 15.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-5.4-nano": (0.15, 0.60),
    "gpt-5.4-mini": (0.40, 1.60),
    "gpt-5.4": (2.00, 8.00),
    "gpt-5.5": (2.00, 8.00),
    "gpt-5.6-luna": (2.00, 8.00),
    "gpt-5.6-sol": (2.00, 8.00),
    "gpt-5.6-terra": (2.00, 8.00),
    "gpt-6-astra": (2.50, 10.00),
    "gpt-6-luna": (2.50, 10.00),
    "gpt-6-sol": (2.50, 10.00),
    "gpt-6.1-sol": (2.50, 10.00),
    "gpt-6.1-terra": (2.50, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
    "claude-opus-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5": (0.80, 4.00),
    "claude-fable-5-1": (0.80, 4.00),
    "claude-fable-5-2": (0.80, 4.00),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Calculates estimated USD cost for an LLM call using per-1M token pricing."""
    m_key = (model or "").strip().lower()
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(m_key, (0.15, 0.60))
    cost = ((max(0, int(prompt_tokens or 0)) / 1_000_000.0) * in_rate) + (
        (max(0, int(completion_tokens or 0)) / 1_000_000.0) * out_rate
    )
    return round(cost, 6)
