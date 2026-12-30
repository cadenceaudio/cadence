"""
src/dj/providers.py
Pure provider-selection logic for the multi-LLM curator (Gemini, OpenAI, Claude).

Any enabled provider can be the default; a Dual Shootout queries at most two:
the default (slot A) plus one partner (slot B). No network or disk access here.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from dj.ledger import is_provider_billing_locked
from dj.model_registry import DEFAULT_ANTHROPIC_MODEL, DEFAULT_GEMINI_MODEL, DEFAULT_OPENAI_MODEL

PROVIDER_ORDER: Tuple[str, ...] = ("gemini", "openai", "anthropic", "local")
PROVIDER_LABELS: Dict[str, str] = {"gemini": "Google Gemini", "openai": "ChatGPT", "anthropic": "Claude", "local": "Local LLM"}


def _is_local_model_id(m_low: str) -> bool:
    if not m_low:
        return False
    if m_low == "local" or m_low.startswith(("local:", "ollama:", "lmstudio:")):
        return True
    try:
        from config import get_config
        cfg_m = str(get_config("LOCAL_LLM_MODEL", "") or "").strip().lower()
        if cfg_m and m_low == cfg_m:
            return True
        from dj.model_catalog import cached_local_model_ids
        if m_low in cached_local_model_ids():
            return True
    except Exception:
        pass
    return "/" in m_low and not m_low.startswith(("claude", "gemini", "gpt-", "o1", "o3", "chatgpt"))


def provider_of_model(model: Optional[str], default: str = "openai") -> str:
    """Maps a model id to its provider (claude-* -> anthropic, gemini-* -> gemini, local -> local, else default)."""
    m = (model or "").strip().lower()
    if m.startswith("claude"):
        return "anthropic"
    if "gemini" in m:
        return "gemini"
    if _is_local_model_id(m):
        return "local"
    return default


def provider_label(provider_or_model: Optional[str]) -> str:
    """Human label ('Gemini', 'ChatGPT', 'Claude', 'Local LLM') for a provider name or model id."""
    p = (provider_or_model or "").strip().lower()
    if p in PROVIDER_LABELS:
        return "Gemini" if p == "gemini" else PROVIDER_LABELS[p]
    if p.startswith("claude"):
        return "Claude"
    if "gemini" in p:
        return "Gemini"
    if _is_local_model_id(p):
        return "Local LLM"
    if "gpt" in p or p.startswith(("o1", "o3", "chatgpt")):
        return "ChatGPT"
    return provider_or_model or ""


def provider_order(active: Optional[str], keys: Dict[str, str]) -> List[str]:
    """Providers with usable keys, the active/default one first, the rest in fixed order.
    Locked providers (HTTP 402) are pushed to the end so healthy alternates curate without delay."""
    first = active if active in PROVIDER_ORDER else "gemini"
    all_usable = list(dict.fromkeys(p for p in (first, *PROVIDER_ORDER) if keys.get(p)))
    healthy = [p for p in all_usable if not is_provider_billing_locked(p)]
    locked = [p for p in all_usable if is_provider_billing_locked(p)]
    return (healthy + locked) if healthy else all_usable


def shootout_pair(active: Optional[str], keys: Dict[str, str], partner: Optional[str] = None) -> Optional[Tuple[str, str]]:
    """(slot A, slot B) for a Dual Shootout, or None when fewer than two providers are usable."""
    order = provider_order(active, keys)
    if len(order) < 2:
        return None
    a = order[0]
    wanted = (partner or "").strip().lower()
    b = wanted if (wanted in order and wanted != a) else next(p for p in order if p != a)
    return a, b


def pick_judge(
    pair: Tuple[str, str],
    keys: Dict[str, str],
    active: Optional[str] = None,
    prefer_local: Optional[bool] = None,
) -> Optional[Tuple[str, str]]:
    """Judge for the A/B summary: honors LOCAL_LLM_PREFER_AS_JUDGE, else prefers neutral cloud -> cloud -> local."""
    if prefer_local is None:
        try:
            from config import get_config
            prefer_local = str(get_config("LOCAL_LLM_PREFER_AS_JUDGE", "false") or "false").strip().lower() in ("true", "1", "yes")
        except Exception:
            prefer_local = False
    if prefer_local and keys.get("local"):
        return "local", keys["local"]
    cloud = ("gemini", "openai", "anthropic")
    third_cloud = [p for p in cloud if keys.get(p) and p not in pair]
    if third_cloud:
        return third_cloud[0], keys[third_cloud[0]]
    third = [p for p in PROVIDER_ORDER if keys.get(p) and p not in pair]
    if third:
        return third[0], keys[third[0]]
    if active in pair and active != "local" and keys.get(active):
        return active, keys[active]
    cloud_in_pair = [p for p in pair if p != "local" and keys.get(p)]
    if cloud_in_pair:
        return cloud_in_pair[0], keys[cloud_in_pair[0]]
    fallback = active if (active in pair) else pair[0]
    return fallback, keys[fallback]


PROVIDER_FACTS: Dict[str, Dict[str, Any]] = {
    "gemini": {"default_model": DEFAULT_GEMINI_MODEL, "free_tier": True, "key_url": "https://aistudio.google.com/app/apikey"},
    "openai": {"default_model": DEFAULT_OPENAI_MODEL, "free_tier": False, "key_url": "https://platform.openai.com/api-keys"},
    "anthropic": {"default_model": DEFAULT_ANTHROPIC_MODEL, "free_tier": False, "key_url": "https://console.anthropic.com"},
    "local": {"default_model": "", "free_tier": True, "key_url": ""},
}


def provider_scorecard(
    usage_summary: Dict[str, Any],
    shootout: Optional[Dict[str, Any]] = None,
    selected_models: Optional[Dict[str, str]] = None,
) -> List[Dict[str, Any]]:
    """
    Measured per-provider comparison built from the user's own 30-day ledger and shootout history.
    Averages are None until a provider has data; nothing here is a subjective quality claim.
    When usage data exists for the selected model, metrics reflect that model specifically.
    Otherwise, metrics fall back to the provider-wide average across historical models.
    """
    shootout = shootout or {}
    selected_models = selected_models or {}
    wins = {
        "gemini": int(shootout.get("gemini_wins", 0) or 0),
        "openai": int(shootout.get("chatgpt_wins", 0) or 0),
        "anthropic": int(shootout.get("claude_wins", 0) or 0),
        "local": int(shootout.get("local_wins", 0) or 0),
    }
    total_shootouts = int(shootout.get("total_shootouts", 0) or 0)
    live_rl = usage_summary.get("live_rate_limits", {})
    rows: List[Dict[str, Any]] = []
    for name in PROVIDER_ORDER:
        all_models = [m for m in usage_summary.get("models", []) if provider_of_model(m.get("model"), m.get("provider", "openai")) == name]
        chosen_model = (selected_models.get(name) or PROVIDER_FACTS[name]["default_model"])
        matching_models = [m for m in all_models if m.get("model") == chosen_model]
        has_chosen_usage = sum(int(m.get("requests", 0) or 0) for m in matching_models) > 0
        target_models = matching_models if has_chosen_usage else all_models

        requests = sum(int(m.get("requests", 0) or 0) for m in target_models)
        cost = sum(float(m.get("estimated_cost_usd", 0.0) or 0.0) for m in target_models)
        lat = [(m["avg_latency_ms"], int(m.get("requests", 0) or 0)) for m in target_models if m.get("avg_latency_ms") is not None]
        lat_w = sum(w for _, w in lat)
        rows.append({
            "provider": name,
            "label": PROVIDER_LABELS[name],
            **PROVIDER_FACTS[name],
            "default_model": chosen_model,
            "model_specific": has_chosen_usage,
            "requests_30d": requests,
            "avg_cost_per_call_usd": round(cost / requests, 6) if requests else None,
            "avg_latency_ms": int(sum(v * w for v, w in lat) / lat_w) if lat_w else None,
            "shootout_wins": wins[name],
            "shootout_win_rate_pct": round(100.0 * wins[name] / total_shootouts, 1) if total_shootouts else None,
            "billing_issue": bool(live_rl.get(name, {}).get("billing_issue", False)),
        })
    return rows
