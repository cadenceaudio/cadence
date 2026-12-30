"""
src/dj/model_catalog.py
The models this setup can actually use, listed live from each provider you have a key for.

Settings menus used a hard-coded list that went stale (it offered Gemini 2.5 while 3.5 was current and omitted Claude
entirely). `catalog()` asks each enabled provider for its model list, keeps only chat models suitable for curation,
and annotates benchmarked models. Results are cached for 12 hours;
a failed or offline provider falls back to its last good list, then to the known models, never to an empty menu.
"""
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

import config
from dj.model_registry import OPENAI_RETIRED_MODELS

CACHE_TTL_S = 12 * 3600
ORDER = ("gemini", "openai", "anthropic", "local")
LABELS = {"gemini": "Google Gemini", "openai": "OpenAI", "anthropic": "Anthropic Claude", "local": "Local LLM"}

# verdict: recommended | ok | short_mixes (returned too few tracks on 3 h mixes) | caution | untested
KNOWN: Dict[str, Dict[str, str]] = {
    # Google Gemini
    "gemini-3.5-flash": {"tagline": "Recommended • full-length mixes", "cost": "~0.7¢/mix", "verdict": "recommended"},
    "gemini-3.5-flash-lite": {"tagline": "Caution • Fast — may return fewer tracks on long mixes", "cost": "~0.3¢/mix", "verdict": "short_mixes"},
    "gemini-2.5-pro": {"tagline": "Deep reasoning • slower", "cost": "~0.6¢/mix", "verdict": "ok"},
    # Anthropic Claude
    "claude-fable-5-2": {"tagline": "Recommended • fast (~11s) & exact movement order", "cost": "~0.9¢/mix", "verdict": "recommended"},
    "claude-sonnet-5-5": {"tagline": "Strong all-rounder", "cost": "~1.1¢/mix", "verdict": "ok"},
    "claude-haiku-5-5": {"tagline": "Budget & fast", "cost": "~0.4¢/mix", "verdict": "ok"},
    "claude-fable-5": {"tagline": "Exact movement order • ~29s", "cost": "~1.0¢/mix", "verdict": "ok"},
    "claude-fable-5-1": {"tagline": "Exact movement order • slower (~38s)", "cost": "~1.0¢/mix", "verdict": "ok"},
    "claude-opus-5-5": {"tagline": "Flagship • slowest", "cost": "~1.0¢/mix", "verdict": "ok"},
    # OpenAI ChatGPT (retiring Dec 11, 2026: gpt-5, gpt-5-mini, gpt-5-nano, gpt-5-pro, o3, o3-pro; o3-mini deprecated)
    "gpt-5.4-mini": {"tagline": "Recommended • fast (~6s) & budget-friendly", "cost": "~0.5¢/mix", "verdict": "recommended"},
    "gpt-6.1-terra": {"tagline": "Newest generation • follows movement order (~38s)", "cost": "~2.7¢/mix", "verdict": "ok"},
    "gpt-6.1-sol": {"tagline": "Newest generation • smooth transitions (~37s)", "cost": "~2.8¢/mix", "verdict": "ok"},
    "gpt-5.4": {"tagline": "Fast (~12s) • clusters picks in two sections", "cost": "~2.3¢/mix", "verdict": "ok"},
    "gpt-6-astra": {"tagline": "Caution • Slow (~45s) — jumps across movement sections", "cost": "~2.9¢/mix", "verdict": "caution"},
    "gpt-4.1": {"tagline": "Caution • Returned too few tracks in tests", "cost": "~0.5¢/mix", "verdict": "short_mixes"},
    "gpt-4o": {"tagline": "Caution • Returned too few tracks in tests", "cost": "~0.5¢/mix", "verdict": "short_mixes"},
    "gpt-4o-mini": {"tagline": "Caution • Cheapest — returns few tracks on long mixes", "cost": "~0.15¢/mix", "verdict": "short_mixes"},
    "gpt-5.5": {"tagline": "Caution • Timed out (>60s) on large candidate catalogs", "cost": "~2.5¢/mix", "verdict": "caution"},
}
_VERDICT_RANK = {"recommended": 0, "ok": 1, "untested": 2, "short_mixes": 3, "caution": 4}
_CAUTION_VERDICTS = frozenset({"caution", "short_mixes"})


def format_tagline(tagline: str, verdict: str) -> str:
    """Ensures caution/short_mixes taglines always carry an explicit leading Caution label."""
    tag = (tagline or "").strip()
    if (verdict or "").strip().lower() in _CAUTION_VERDICTS and not tag.lower().startswith("caution"):
        return f"Caution • {tag}" if tag else "Caution"
    return tag

_GEMINI_SKIP = ("embedding", "image", "tts", "audio", "live", "vision", "robotics", "aqa", "imagen", "veo", "learnlm", "gemma",
                "computer-use", "transcribe", "banana", "omni", "argon")
_OPENAI_SKIP = ("audio", "realtime", "transcribe", "tts", "image", "embedding", "moderation", "search", "whisper", "dall", "sora",
                "instruct", "davinci", "babbage", "codex", "live", "o3-mini")
# OpenAI API sunset on December 11, 2026: exclude these exact model IDs
_OPENAI_RETIRED = OPENAI_RETIRED_MODELS
EXTRA_FEATURED = 3          # newest untested models shown per provider when newer than all benchmarked models
_DATED = re.compile(r"-\d{4}-\d{2}-\d{2}$|-\d{8}$")


def _http_json(url: str, headers: Optional[Dict[str, str]] = None, timeout: float = 8.0) -> Dict[str, Any]:
    req = urllib.request.Request(url, headers=headers or {}, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _gemini_models(key: str) -> List[str]:
    data = _http_json(f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=200&key={key}")
    out = []
    for m in data.get("models", []):
        mid = str(m.get("name", "")).split("/")[-1]
        if mid.startswith("gemini") and not mid.endswith("-latest") and "generateContent" in (m.get("supportedGenerationMethods") or ["generateContent"]) \
                and not any(x in mid for x in _GEMINI_SKIP) and not _DATED.search(mid) and "exp" not in mid and "preview" not in mid:
            out.append(mid)
    return sorted(set(out))


def _openai_models(key: str) -> List[str]:
    data = _http_json("https://api.openai.com/v1/models", {"Authorization": f"Bearer {key}"})
    out = []
    for m in data.get("data", []):
        mid = str(m.get("id", ""))
        if mid in _OPENAI_RETIRED:
            continue
        if re.match(r"^(gpt-|o\d|chatgpt-)", mid) and not any(x in mid for x in _OPENAI_SKIP) and not _DATED.search(mid) and "preview" not in mid:
            out.append(mid)
    return sorted(set(out))


def _anthropic_models(key: str) -> List[str]:
    data = _http_json("https://api.anthropic.com/v1/models?limit=100", {"x-api-key": key, "anthropic-version": "2023-06-01"})
    out = []
    for m in data.get("data", []):
        mid = str(m.get("id", ""))
        if mid.startswith("claude") and not mid.startswith("claude-3") and not _DATED.search(mid):
            out.append(mid)
    return sorted(set(out))


def _local_models(base_url: str) -> List[str]:
    from dj.local_llm_client import list_local_models
    return list_local_models(base_url=base_url)


_LISTERS = {"gemini": _gemini_models, "openai": _openai_models, "anthropic": _anthropic_models, "local": _local_models}


def _truthy(key: str, default: str = "true") -> bool:
    return str(config.get_config(key, default) or default).strip().lower() in ("true", "1", "yes")


def enabled_providers() -> Dict[str, str]:
    """{provider: api key or local base URL} for every provider that is configured and switched on."""
    spec = (("gemini", "GEMINI_API_KEY", "ENABLE_GEMINI"), ("openai", "OPENAI_API_KEY", "ENABLE_OPENAI"),
            ("anthropic", "ANTHROPIC_API_KEY", "ENABLE_ANTHROPIC"))
    out = {}
    for name, key_name, flag in spec:
        key = str(config.get_config(key_name, "") or "").strip()
        if key and _truthy(flag):
            out[name] = key
    from dj.local_llm_client import is_local_llm_enabled, local_llm_base_url
    if is_local_llm_enabled() and local_llm_base_url():
        out["local"] = local_llm_base_url()
    return out


def cached_local_model_ids() -> set:
    """Lowercased model IDs last fetched from the Local LLM /v1/models endpoint."""
    ids = ((_read_cache().get("lists") or {}).get("local") or {}).get("ids") or []
    return {str(x).strip().lower() for x in ids if str(x).strip()}


def provider_of(model_id: str) -> str:
    """Provider for a model id: claude* -> anthropic, gemini* -> gemini, gpt*/o<digit>*/chatgpt* -> openai, else local if configured or cached."""
    m = (model_id or "").strip().lower()
    if m.startswith("claude"):
        return "anthropic"
    if m.startswith("gemini"):
        return "gemini"
    if re.match(r"^(gpt|chatgpt|o\d)", m):
        return "openai"
    from dj.local_llm_client import local_llm_model
    cfg_m = local_llm_model().lower()
    if (cfg_m and m == cfg_m) or ("/" in m) or (m in cached_local_model_ids()):
        return "local"
    return ""


def _label(model_id: str) -> str:
    """claude-haiku-5-5 -> Claude Haiku 5.5, gpt-4o-mini -> GPT-4o Mini, gemini-3.5-flash-lite -> Gemini 3.5 Flash Lite."""
    m = re.sub(r"(?<=\d)-(?=\d)", ".", model_id)
    if m.startswith("gpt-"):
        head, _, rest = m[4:].partition("-")
        return "GPT-" + head + ("".join(" " + w.capitalize() for w in rest.split("-")) if rest else "")
    return " ".join(w.capitalize() if not w[:1].isdigit() else w for w in m.split("-"))


def _version_key(model_id: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", re.sub(r"-\d{8}$", "", model_id))[:3])


def _entry(provider: str, model_id: str, featured: bool = True, user_benchmarks: Optional[Dict[str, Dict[str, str]]] = None) -> Dict[str, Any]:
    known = (user_benchmarks or {}).get(model_id) or KNOWN.get(model_id, {})
    verdict = known.get("verdict", "untested")
    return {"provider": provider, "id": model_id, "label": _label(model_id),
            "featured": featured or model_id in KNOWN or model_id in (user_benchmarks or {}),
            "tagline": format_tagline(known.get("tagline", "Not benchmarked"), verdict), "cost": known.get("cost", ""), "verdict": verdict}


def _cache_path() -> str:
    return os.path.join(config.APP_SUPPORT_CACHE_DIR, "model_catalog.json")


def _read_cache() -> Dict[str, Any]:
    try:
        with open(_cache_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_cache(data: Dict[str, Any]) -> None:
    try:
        d = os.path.dirname(_cache_path())
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".model_catalog.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as tf:
            json.dump(data, tf)
        os.replace(tmp, _cache_path())
    except OSError:
        pass


def save_user_benchmark(
    model_id: str,
    tagline: str,
    cost: str,
    verdict: str,
    capabilities: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Persists a user-measured single-model benchmark result into model_catalog.json and returns the updated catalog."""
    cache = _read_cache()
    ub = dict(cache.get("user_benchmarks") or {})
    entry: Dict[str, Any] = {"tagline": format_tagline(tagline, verdict), "cost": cost, "verdict": verdict, "at": int(time.time())}
    if isinstance(capabilities, dict) and capabilities:
        entry["capabilities"] = capabilities
    ub[model_id] = entry
    cache["user_benchmarks"] = ub
    _write_cache(cache)
    return catalog()


def catalog(refresh: bool = False) -> Dict[str, Any]:
    """{providers, models, errors, fetched_at}: models only for providers with a key; stale data beats an empty menu."""
    keys = enabled_providers()
    cache = _read_cache()
    now = time.time()
    models: List[Dict[str, str]] = []
    errors: Dict[str, str] = {}
    cached_lists = cache.get("lists", {})
    user_benchmarks = dict(cache.get("user_benchmarks") or {})
    all_known = {**KNOWN, **user_benchmarks}
    for provider in ORDER:
        if provider not in keys:
            continue
        entry = cached_lists.get(provider) or {}
        fresh = entry.get("ids") and now - float(entry.get("at", 0)) < CACHE_TTL_S
        ids: List[str] = list(entry.get("ids") or []) if (fresh and not refresh) else []
        if not ids:
            try:
                ids = _LISTERS[provider](keys[provider])
                cached_lists[provider] = {"ids": ids, "at": now}
            except (urllib.error.URLError, OSError, ValueError, KeyError) as exc:
                errors[provider] = f"{type(exc).__name__}: {exc}"[:160]
                ids = list(entry.get("ids") or []) or [m for m in all_known if provider_of(m) == provider]
        for mid in ids:
            models.append(_entry(provider, mid, featured=True, user_benchmarks=user_benchmarks))
    models.sort(key=lambda m: (ORDER.index(m["provider"]), _VERDICT_RANK.get(m["verdict"], 9), tuple(-n for n in _version_key(m["id"])), m["id"]))
    _write_cache({"lists": cached_lists, "pinned": cache.get("pinned", []), "user_benchmarks": user_benchmarks})
    return {"success": True, "providers": [p for p in ORDER if p in keys], "models": models, "errors": errors,
            "fetched_at": int(now)}
