"""
src/dj/ledger.py
Token cost accounting, usage ledger persistence, rate limit tracking, and quota monitoring.
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

try:
    from web import alerts
except Exception:
    alerts = None

from dj.model_registry import (
    DEFAULT_MODELS_CHAIN,
    GEMINI_FREE_TIER_MODELS,
    MODEL_PRICING_PER_1M,
    estimate_cost_usd,
)
from config import (
    AI_DAILY_REQUEST_LIMIT,
    AI_USAGE_LEDGER_JSON,
    get_config,
)

GEMINI_FREE_TIER_RPD_CEILING = 1500

def _resolve_ledger_file(explicit_path: Optional[str] = None) -> str:
    """
    Resolves the ledger file path dynamically to respect monkeypatching on `src.ai_dj` or `ai_dj`
    during tests.
    """
    if explicit_path:
        return explicit_path
    for mod_name in ("src.ai_dj", "ai_dj"):
        mod = sys.modules.get(mod_name)
        if mod is not None and hasattr(mod, "AI_USAGE_LEDGER_JSON"):
            return getattr(mod, "AI_USAGE_LEDGER_JSON")
    return AI_USAGE_LEDGER_JSON


def _default_usage_ledger() -> Dict[str, Any]:
    return {
        "updated_at": None,
        "daily_buckets": {},
        "per_model_30d": {},
        "live_rate_limits": {
            "openai": {},
            "anthropic": {},
            "gemini": {
                "reference_rpd_limit": 500,
                "last_429_model": None,
                "last_429_at": None,
            },
        },
    }

def load_ai_usage_ledger(ledger_file: Optional[str] = None) -> Dict[str, Any]:
    """Loads ai_usage_ledger.json safely, pruning daily buckets older than 35 days."""
    target_file = _resolve_ledger_file(ledger_file)
    try:
        if os.path.exists(target_file):
            with open(target_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    base = _default_usage_ledger()
                    base.update(data)
                    return base
    except Exception:
        pass
    return _default_usage_ledger()

def save_ai_usage_ledger(ledger: Dict[str, Any], ledger_file: Optional[str] = None) -> None:
    """Persists ai_usage_ledger.json and prunes daily buckets older than 35 days."""
    target_file = _resolve_ledger_file(ledger_file)
    try:
        os.makedirs(os.path.dirname(target_file), exist_ok=True)
        cutoff = (datetime.now() - timedelta(days=35)).strftime("%Y-%m-%d")
        buckets = ledger.get("daily_buckets", {})
        for d_key in list(buckets.keys()):
            if d_key < cutoff:
                buckets.pop(d_key, None)
        ledger["updated_at"] = datetime.now().isoformat(timespec="seconds")
        with open(target_file, "w", encoding="utf-8") as f:
            json.dump(ledger, f, indent=2)
    except Exception:
        pass

def reset_ai_usage_ledger(ledger_file: Optional[str] = None) -> Dict[str, Any]:
    """Clears all usage counters and rate-limit snapshots in ai_usage_ledger.json."""
    fresh = _default_usage_ledger()
    save_ai_usage_ledger(fresh, ledger_file=ledger_file)
    return get_ai_usage_summary(ledger_file=ledger_file)

def record_llm_usage(
    provider: str,
    model: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    status: str = "ok",
    rate_headers: Optional[Dict[str, Any]] = None,
    ledger_file: Optional[str] = None,
    is_free_tier: bool = False,
    latency_ms: Optional[int] = None,
) -> None:
    """Records a completed LLM API call, token usage, estimated cost, latency, and live HTTP rate-limit headers."""
    try:
        ledger = load_ai_usage_ledger(ledger_file=ledger_file)
        today_str = datetime.now().strftime("%Y-%m-%d")
        p_tok = max(0, int(prompt_tokens or 0))
        c_tok = max(0, int(completion_tokens or 0))
        t_tok = p_tok + c_tok
        prov = str(provider or "").strip().lower()
        is_local = (prov == "local")
        cost = 0.0 if (is_free_tier or is_local) else estimate_cost_usd(model, p_tok, c_tok)

        try:
            from dj.provenance import record_curation_llm_call
            record_curation_llm_call(provider, model, p_tok, c_tok, t_tok, cost, is_free_tier, latency_ms)
        except Exception:
            pass

        buckets = ledger.setdefault("daily_buckets", {})
        day_b = buckets.setdefault(today_str, {
            "requests": 0,
            "primary_requests": 0,
            "free_tier_requests": 0,
            "local_requests": 0,
            "local_tokens": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "rate_limit_hits_429": 0,
            "local_fallbacks": 0,
        })
        day_b["requests"] = int(day_b.get("requests", 0)) + 1
        if is_free_tier:
            day_b["free_tier_requests"] = int(day_b.get("free_tier_requests", 0)) + 1
        elif is_local:
            day_b["local_requests"] = int(day_b.get("local_requests", 0)) + 1
            day_b["local_tokens"] = int(day_b.get("local_tokens", 0)) + t_tok
        else:
            day_b["primary_requests"] = int(day_b.get("primary_requests", 0)) + 1
        day_b["prompt_tokens"] = int(day_b.get("prompt_tokens", 0)) + p_tok
        day_b["completion_tokens"] = int(day_b.get("completion_tokens", 0)) + c_tok
        day_b["total_tokens"] = int(day_b.get("total_tokens", 0)) + t_tok
        day_b["estimated_cost_usd"] = round(float(day_b.get("estimated_cost_usd", 0.0)) + cost, 6)

        models_map = ledger.setdefault("per_model_30d", {})
        m_entry = models_map.setdefault(model, {
            "provider": provider,
            "requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "last_used_at": None,
            "last_status": "ok",
        })
        m_entry["provider"] = provider
        m_entry["requests"] = int(m_entry.get("requests", 0)) + 1
        m_entry["prompt_tokens"] = int(m_entry.get("prompt_tokens", 0)) + p_tok
        m_entry["completion_tokens"] = int(m_entry.get("completion_tokens", 0)) + c_tok
        m_entry["total_tokens"] = int(m_entry.get("total_tokens", 0)) + t_tok
        m_entry["estimated_cost_usd"] = round(float(m_entry.get("estimated_cost_usd", 0.0)) + cost, 6)
        m_entry["last_used_at"] = datetime.now().isoformat(timespec="seconds")
        m_entry["last_status"] = status
        if latency_ms is not None and latency_ms >= 0:
            m_entry["latency_ms_total"] = int(m_entry.get("latency_ms_total", 0)) + int(latency_ms)
            m_entry["latency_samples"] = int(m_entry.get("latency_samples", 0)) + 1

        live_rl = ledger.setdefault("live_rate_limits", {})
        if provider == "openai" and rate_headers:
            h_low = {str(k).lower(): str(v) for k, v in rate_headers.items()}
            lim_req = h_low.get("x-ratelimit-limit-requests")
            rem_req = h_low.get("x-ratelimit-remaining-requests")
            rst_req = h_low.get("x-ratelimit-reset-requests")
            lim_tok = h_low.get("x-ratelimit-limit-tokens")
            rem_tok = h_low.get("x-ratelimit-remaining-tokens")
            rst_tok = h_low.get("x-ratelimit-reset-tokens")
            if any([lim_req, rem_req, lim_tok, rem_tok]):
                live_rl["openai"] = {
                    "model": model,
                    "limit_requests": int(lim_req) if (lim_req and lim_req.isdigit()) else 0,
                    "remaining_requests": int(rem_req) if (rem_req and rem_req.isdigit()) else 0,
                    "reset_requests": rst_req or "",
                    "limit_tokens": int(lim_tok) if (lim_tok and lim_tok.isdigit()) else 0,
                    "remaining_tokens": int(rem_tok) if (rem_tok and rem_tok.isdigit()) else 0,
                    "reset_tokens": rst_tok or "",
                    "captured_at": datetime.now().isoformat(timespec="seconds"),
                }
        elif provider == "anthropic" and rate_headers:
            h_low = {str(k).lower(): str(v) for k, v in rate_headers.items()}
            rem_req = h_low.get("anthropic-ratelimit-requests-remaining")
            rem_tok = h_low.get("anthropic-ratelimit-tokens-remaining")
            if rem_req or rem_tok:
                live_rl["anthropic"] = {
                    "model": model,
                    "limit_requests": int(h_low.get("anthropic-ratelimit-requests-limit", "0") or 0),
                    "remaining_requests": int(rem_req) if (rem_req and rem_req.isdigit()) else 0,
                    "reset_requests": h_low.get("anthropic-ratelimit-requests-reset", ""),
                    "limit_tokens": int(h_low.get("anthropic-ratelimit-tokens-limit", "0") or 0),
                    "remaining_tokens": int(rem_tok) if (rem_tok and rem_tok.isdigit()) else 0,
                    "reset_tokens": h_low.get("anthropic-ratelimit-tokens-reset", ""),
                    "captured_at": datetime.now().isoformat(timespec="seconds"),
                }
        elif prov == "gemini":
            g_rl = live_rl.setdefault("gemini", {})
            g_rl["active_model"] = model
            g_rl["reference_rpd_limit"] = 500
            g_rl["captured_at"] = datetime.now().isoformat(timespec="seconds")
        elif is_local:
            l_rl = live_rl.setdefault("local", {})
            l_rl["active_model"] = model
            l_rl["captured_at"] = datetime.now().isoformat(timespec="seconds")

        save_ai_usage_ledger(ledger, ledger_file=ledger_file)
    except Exception:
        pass

def record_llm_rate_limit_hit(
    provider: str,
    model: str,
    error_detail: str = "",
    ledger_file: Optional[str] = None,
) -> None:
    """Records an HTTP 429 rate-limit / quota exhaustion event."""
    try:
        ledger = load_ai_usage_ledger(ledger_file=ledger_file)
        today_str = datetime.now().strftime("%Y-%m-%d")
        buckets = ledger.setdefault("daily_buckets", {})
        day_b = buckets.setdefault(today_str, {
            "requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "rate_limit_hits_429": 0,
            "local_fallbacks": 0,
        })
        day_b["rate_limit_hits_429"] = int(day_b.get("rate_limit_hits_429", 0)) + 1

        models_map = ledger.setdefault("per_model_30d", {})
        m_entry = models_map.setdefault(model, {
            "provider": provider,
            "requests": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated_cost_usd": 0.0,
            "last_used_at": None,
            "last_status": "rate_limited",
        })
        m_entry["last_status"] = "rate_limited"
        m_entry["last_used_at"] = datetime.now().isoformat(timespec="seconds")

        live_rl = ledger.setdefault("live_rate_limits", {})
        if provider == "gemini":
            day_b["gemini_429_cooldown_until"] = time.time() + 900.0  # 15-minute cooldown
            g_rl = live_rl.setdefault("gemini", {})
            g_rl["last_429_model"] = model
            g_rl["last_429_at"] = datetime.now().isoformat(timespec="seconds")
            g_rl["last_429_detail"] = (error_detail or "")[:160]
        save_ai_usage_ledger(ledger, ledger_file=ledger_file)
    except Exception:
        pass


def record_llm_billing_failure(
    provider: str,
    model: str,
    error_detail: str = "",
    ledger_file: Optional[str] = None,
) -> None:
    """Records an HTTP 402 payment/billing issue, puts the provider in cooldown, and raises an in-app alert."""
    try:
        ledger = load_ai_usage_ledger(ledger_file=ledger_file)
        today_str = datetime.now().strftime("%Y-%m-%d")
        buckets = ledger.setdefault("daily_buckets", {})
        day_b = buckets.setdefault(today_str, {
            "requests": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
            "estimated_cost_usd": 0.0, "rate_limit_hits_429": 0, "local_fallbacks": 0,
        })
        day_b[f"{provider}_402_cooldown_until"] = time.time() + 1800.0  # 30-minute billing cooldown

        models_map = ledger.setdefault("per_model_30d", {})
        m_entry = models_map.setdefault(model, {
            "provider": provider, "requests": 0, "prompt_tokens": 0, "completion_tokens": 0,
            "total_tokens": 0, "estimated_cost_usd": 0.0, "last_used_at": None, "last_status": "billing_issue",
        })
        m_entry["last_status"] = "billing_issue"
        m_entry["last_used_at"] = datetime.now().isoformat(timespec="seconds")

        live_rl = ledger.setdefault("live_rate_limits", {})
        p_rl = live_rl.setdefault(provider, {})
        p_rl["billing_issue"] = True
        p_rl["last_402_model"] = model
        p_rl["last_402_at"] = datetime.now().isoformat(timespec="seconds")
        p_rl["last_402_detail"] = (error_detail or "")[:160]

        save_ai_usage_ledger(ledger, ledger_file=ledger_file)

        if alerts is not None:
            p_label = "Gemini" if provider == "gemini" else ("ChatGPT" if provider == "openai" else "Claude")
            alerts.add(
                "ai_billing",
                f"{p_label} returned HTTP 402 (Payment Required). Curation fell back to your alternate provider.",
            )
    except Exception:
        pass


def clear_llm_billing_failure(provider: str, ledger_file: Optional[str] = None) -> None:
    """Clears HTTP 402 billing cooldown and live flag (e.g. after a successful test or key update)."""
    try:
        ledger = load_ai_usage_ledger(ledger_file=ledger_file)
        today_str = datetime.now().strftime("%Y-%m-%d")
        buckets = ledger.setdefault("daily_buckets", {})
        day_b = buckets.get(today_str, {})
        day_b.pop(f"{provider}_402_cooldown_until", None)

        live_rl = ledger.setdefault("live_rate_limits", {})
        if provider in live_rl:
            live_rl[provider]["billing_issue"] = False

        save_ai_usage_ledger(ledger, ledger_file=ledger_file)
    except Exception:
        pass


def is_provider_billing_locked(provider: str, ledger_file: Optional[str] = None) -> bool:
    """Returns True if the provider is currently locked due to HTTP 402 Payment Required."""
    try:
        ledger = load_ai_usage_ledger(ledger_file=ledger_file)
        today_str = datetime.now().strftime("%Y-%m-%d")
        bucket = ledger.get("daily_buckets", {}).get(today_str, {})
        cooldown_until = float(bucket.get(f"{provider}_402_cooldown_until", 0.0))
        return time.time() < cooldown_until
    except Exception:
        return False


def get_daily_request_limit() -> int:
    """Returns configured AI_DAILY_REQUEST_LIMIT (0 = unlimited)."""
    try:
        raw = get_config("AI_DAILY_REQUEST_LIMIT", str(AI_DAILY_REQUEST_LIMIT))
        return max(0, int(raw))
    except Exception:
        return 100

def is_daily_usage_limit_reached(ledger_file: Optional[str] = None) -> bool:
    """
    Returns True if today's primary cloud LLM requests have reached AI_DAILY_REQUEST_LIMIT (> 0).
    Free-tier fallback requests do not count against the primary daily cap.
    """
    limit = get_daily_request_limit()
    if limit <= 0:
        return False
    ledger = load_ai_usage_ledger(ledger_file=ledger_file)
    today_str = datetime.now().strftime("%Y-%m-%d")
    bucket = ledger.get("daily_buckets", {}).get(today_str, {})
    # Count primary requests (excluding explicit free-tier fallbacks)
    primary_reqs = int(bucket.get("primary_requests", bucket.get("requests", 0)))
    return primary_reqs >= limit

def is_gemini_free_tier_available(
    gemini_key: Optional[str] = None,
    ledger_file: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Determines whether Gemini Free-Tier can be used as Tier-2 fallback.
    Returns (is_available, reason).
    """
    from config import GEMINI_API_KEY
    target_key = gemini_key if gemini_key is not None else get_config("GEMINI_API_KEY", GEMINI_API_KEY)
    if not target_key or not str(target_key).strip():
        return False, "Gemini API key not configured"

    ledger = load_ai_usage_ledger(ledger_file=ledger_file)
    today_str = datetime.now().strftime("%Y-%m-%d")
    bucket = ledger.get("daily_buckets", {}).get(today_str, {})

    billing_until = float(bucket.get("gemini_402_cooldown_until", 0.0))
    if time.time() < billing_until:
        return False, "Gemini billing required (HTTP 402)"

    cooldown_until = float(bucket.get("gemini_429_cooldown_until", 0.0))
    if time.time() < cooldown_until:
        remaining_m = max(1, int((cooldown_until - time.time()) / 60))
        return False, f"Gemini Free-Tier in rate-limit cooldown ({remaining_m}m remaining)"

    free_reqs = int(bucket.get("free_tier_requests", 0))
    if free_reqs >= GEMINI_FREE_TIER_RPD_CEILING:
        return False, f"Gemini Free-Tier RPD ceiling ({GEMINI_FREE_TIER_RPD_CEILING}) reached"

    return True, "available"

def get_ai_usage_summary(ledger_file: Optional[str] = None) -> Dict[str, Any]:
    """Computes a structured summary of Today's usage, 30-Day totals, per-model breakdown, and live rate limits."""
    ledger = load_ai_usage_ledger(ledger_file=ledger_file)
    today_str = datetime.now().strftime("%Y-%m-%d")
    cutoff_30d = (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d")

    buckets = ledger.get("daily_buckets", {})
    today_b = buckets.get(today_str, {})

    today_requests = int(today_b.get("requests", 0))
    today_primary_requests = int(today_b.get("primary_requests", today_requests))
    today_local_requests = int(today_b.get("local_requests", 0))
    today_local_tokens = int(today_b.get("local_tokens", 0))
    today_tokens = int(today_b.get("total_tokens", 0))
    today_cost = round(float(today_b.get("estimated_cost_usd", 0.0)), 6)
    today_429s = int(today_b.get("rate_limit_hits_429", 0))

    days30_requests = 0
    days30_local_requests = 0
    days30_local_tokens = 0
    days30_tokens = 0
    days30_cost = 0.0
    days30_429s = 0
    for d_key, b_val in buckets.items():
        if d_key >= cutoff_30d and isinstance(b_val, dict):
            days30_requests += int(b_val.get("requests", 0))
            days30_local_requests += int(b_val.get("local_requests", 0))
            days30_local_tokens += int(b_val.get("local_tokens", 0))
            days30_tokens += int(b_val.get("total_tokens", 0))
            days30_cost += float(b_val.get("estimated_cost_usd", 0.0))
            days30_429s += int(b_val.get("rate_limit_hits_429", 0))

    models_list = []
    for m_name, m_info in ledger.get("per_model_30d", {}).items():
        if isinstance(m_info, dict):
            models_list.append({
                "model": m_name,
                "provider": m_info.get("provider", "gemini"),
                "requests": int(m_info.get("requests", 0)),
                "prompt_tokens": int(m_info.get("prompt_tokens", 0)),
                "completion_tokens": int(m_info.get("completion_tokens", 0)),
                "total_tokens": int(m_info.get("total_tokens", 0)),
                "estimated_cost_usd": round(float(m_info.get("estimated_cost_usd", 0.0)), 6),
                "last_used_at": m_info.get("last_used_at") or "",
                "last_status": m_info.get("last_status", "ok"),
                "avg_latency_ms": (
                    int(m_info.get("latency_ms_total", 0)) // int(m_info["latency_samples"])
                    if int(m_info.get("latency_samples", 0) or 0) > 0 else None
                ),
            })
    models_list.sort(key=lambda x: x["requests"], reverse=True)

    daily_limit = get_daily_request_limit()
    return {
        "today_requests": today_requests,
        "today_local_requests": today_local_requests,
        "today_local_tokens": today_local_tokens,
        "today_tokens": today_tokens,
        "today_cost_usd": today_cost,
        "today_429_hits": today_429s,
        "days30_requests": days30_requests,
        "days30_local_requests": days30_local_requests,
        "days30_local_tokens": days30_local_tokens,
        "days30_tokens": days30_tokens,
        "days30_cost_usd": round(days30_cost, 6),
        "days30_429_hits": days30_429s,
        "daily_limit": daily_limit,
        "limit_reached": (daily_limit > 0 and today_primary_requests >= daily_limit),
        "models": models_list,
        "live_rate_limits": ledger.get("live_rate_limits", {}),
    }
