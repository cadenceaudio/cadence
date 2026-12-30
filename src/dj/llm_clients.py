"""
src/dj/llm_clients.py
Transport layer and HTTP client adapters for Gemini, OpenAI, and Ollama APIs (Claude lives in dj/anthropic_client.py) using pure urllib.
"""
from __future__ import annotations

import json
import os
import socket
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import (
    AI_MODEL,
    AI_PROVIDER,
    ENABLE_OLLAMA,
    GEMINI_API_KEY,
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    get_config,
)
from core import tls_policy
from logger import ai_logger
from dj.ledger import (
    DEFAULT_MODELS_CHAIN,
    clear_llm_billing_failure,
    record_llm_billing_failure,
    record_llm_rate_limit_hit,
    record_llm_usage,
)
from dj.model_registry import DEFAULT_GEMINI_MODEL, DEFAULT_OPENAI_MODEL

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
OPENAI_API_BASE = "https://api.openai.com/v1/chat/completions"

def is_openai_reasoning_model(model_name: Optional[str]) -> bool:
    """Returns True if the OpenAI model belongs to the o-series reasoning family (e.g. o3-mini, o1)."""
    m = (model_name or "").lower().strip()
    return m.startswith("o1") or m.startswith("o3")

def _omits_openai_temperature(model_name: Optional[str]) -> bool:
    """Returns True if the OpenAI model rejects explicit non-default temperature (o-series, gpt-5*, gpt-6*)."""
    m = (model_name or "").lower().strip()
    return is_openai_reasoning_model(m) or m.startswith("gpt-5") or m.startswith("gpt-6")

def curation_phase_enum(is_workout: bool, include_warmup: bool = True, include_cooldown: bool = False) -> List[str]:
    """Allowed phase_name values for the curation response schema."""
    if is_workout:
        if include_cooldown:
            return ["warmup", "peak", "cooldown"] if include_warmup else ["peak", "cooldown"]
        return ["warmup", "peak"] if include_warmup else ["peak"]
    return ["intro", "flow", "discovery", "outro"]

def build_curation_json_schema(is_workout: bool, include_warmup: bool = True, include_cooldown: bool = False) -> Dict[str, Any]:
    """Standard JSON Schema for a curated playlist (shared by OpenAI strict mode and Claude)."""
    return {
        "type": "object",
        "properties": {
            "playlist_title": {"type": "string", "description": "Engaging, descriptive playlist title prefixed with [AI]"},
            "dj_rationale": {"type": "string", "description": "2-3 sentences explaining vibe and curation rationale."},
            "target_phases": {
                "type": "array",
                "description": "Ordered track phases satisfying target duration and track count.",
                "items": {
                    "type": "object",
                    "properties": {
                        "phase_name": {"type": "string", "enum": curation_phase_enum(is_workout, include_warmup, include_cooldown)},
                        "rating_key": {"type": "integer", "description": "Exact ratingKey integer from candidate list."},
                        "reason": {"type": "string", "description": "Short musical rationale for track placement."},
                    },
                    "required": ["phase_name", "rating_key", "reason"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["playlist_title", "dj_rationale", "target_phases"],
        "additionalProperties": False,
    }

def get_model_candidate_list(preferred_model: Optional[str] = None) -> List[str]:
    """Builds prioritized list of candidate models with fallback options for transient spikes."""
    candidates = []
    if preferred_model and preferred_model.strip():
        candidates.append(preferred_model.strip())
    cur_ai = get_config("AI_MODEL", AI_MODEL)
    if cur_ai and cur_ai.strip() and cur_ai.strip() not in candidates:
        candidates.append(cur_ai.strip())
    for m in DEFAULT_MODELS_CHAIN:
        if m not in candidates:
            candidates.append(m)
    return candidates

def test_openai_connection(
    key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Tests connection to OpenAI ChatGPT API using stdlib urllib."""
    target_key = key.strip() if key is not None else get_config("OPENAI_API_KEY", OPENAI_API_KEY).strip()
    if not target_key:
        return {"success": False, "error": "No OpenAI API key entered or configured."}

    target_model = (model or "").strip() or get_config("OPENAI_MODEL", OPENAI_MODEL) or DEFAULT_OPENAI_MODEL
    is_reasoning = is_openai_reasoning_model(target_model)
    omit_temp = _omits_openai_temperature(target_model)
    payload: Dict[str, Any] = {
        "model": target_model,
        "messages": [{"role": "user", "content": "Reply with exact JSON: {\"status\": \"ok\", \"app\": \"Cadence\"}"}],
        "response_format": {"type": "json_object"},
    }
    if is_reasoning:
        payload.update({"reasoning_effort": "low", "max_completion_tokens": 500})
    elif omit_temp:
        payload["max_completion_tokens"] = 200
    else:
        payload.update({"max_tokens": 20, "temperature": 0.1})

    start_time = time.time()
    try:
        req = urllib.request.Request(
            OPENAI_API_BASE,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {target_key}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            latency_ms = int((time.time() - start_time) * 1000)
            usage = data.get("usage", {})
            hdrs = dict(getattr(resp, "headers", None) or {})
            record_llm_usage(
                provider="openai",
                model=target_model,
                prompt_tokens=usage.get("prompt_tokens", 15),
                completion_tokens=usage.get("completion_tokens", 10),
                status="ok",
                rate_headers=hdrs,
            )
            choices = data.get("choices", [])
            if choices and choices[0].get("message"):
                clear_llm_billing_failure("openai")
                msg = f"Connected to OpenAI {target_model} ({latency_ms}ms)"
                return {
                    "success": True,
                    "latency_ms": latency_ms,
                    "model": target_model,
                    "provider": "openai",
                    "message": msg,
                }
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8")
        except Exception:
            pass
        if e.code == 429:
            record_llm_rate_limit_hit("openai", target_model, err_body)
        elif e.code == 402:
            record_llm_billing_failure("openai", target_model, err_body)
        return {"success": False, "status_code": e.code, "error": f"OpenAI HTTP {e.code}: {e.reason} {err_body}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

    return {"success": False, "error": "Could not connect to OpenAI service."}

def call_openai_chat(
    system_instruction: str,
    user_query: str,
    key: Optional[str] = None,
    model: Optional[str] = None,
    temperature: float = 0.7,
    is_workout: bool = False,
    include_warmup: bool = True,
    response_schema: Optional[Dict[str, Any]] = None,
    allow_fallback: bool = True,
    error_out: Optional[List[str]] = None,
    include_cooldown: bool = False,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Executes structured chat completion against OpenAI ChatGPT API using strict JSON Schema."""
    target_key = (key or "").strip() or get_config("OPENAI_API_KEY", OPENAI_API_KEY)
    if not target_key:
        return None, None

    target_model = (model or "").strip() or get_config("OPENAI_MODEL", OPENAI_MODEL) or DEFAULT_OPENAI_MODEL

    phase_enum = curation_phase_enum(is_workout, include_warmup, include_cooldown)
    strict_schema = response_schema or {
        "name": "playlist_curation",
        "strict": True,
        "schema": build_curation_json_schema(is_workout, include_warmup, include_cooldown),
    }

    if response_schema:
        schema_hint = "\nYou MUST respond with valid JSON adhering strictly to the provided schema.\n"
    else:
        schema_hint = (
            f"\nYou MUST respond with valid JSON adhering to the strict schema. Allowed phase_name values: {phase_enum}.\n"
            "IMPORTANT: You MUST select enough items in target_phases to fully satisfy the REQUIRED TRACK COUNT and TARGET DURATION specified in the user prompt. Do not stop early."
        )

    models_to_try = [target_model]
    if allow_fallback and target_model != "gpt-4o-mini":
        models_to_try.append("gpt-4o-mini")

    for cur_model in models_to_try:
        is_reasoning = is_openai_reasoning_model(cur_model)
        omit_temp = _omits_openai_temperature(cur_model)
        payload = {
            "model": cur_model,
            "messages": [
                {"role": "system", "content": system_instruction + schema_hint},
                {"role": "user", "content": user_query},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": strict_schema,
            },
        }
        if is_reasoning:
            payload["reasoning_effort"] = "low"
        elif not omit_temp:
            payload["temperature"] = temperature

        for _attempt in range(2):
            try:
                req = urllib.request.Request(
                    OPENAI_API_BASE,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "Authorization": f"Bearer {target_key}",
                    },
                    method="POST",
                )
                t0 = time.time()
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    usage = data.get("usage", {})
                    hdrs = dict(getattr(resp, "headers", None) or {})
                    record_llm_usage(
                        provider="openai",
                        model=cur_model,
                        prompt_tokens=usage.get("prompt_tokens", 0),
                        completion_tokens=usage.get("completion_tokens", 0),
                        status="ok",
                        rate_headers=hdrs,
                        latency_ms=int((time.time() - t0) * 1000),
                    )
                    choices = data.get("choices", [])
                    if choices and choices[0].get("message"):
                        raw_text = choices[0]["message"].get("content", "")
                        raw_data = json.loads(raw_text)
                        return raw_data, cur_model
                break
            except urllib.error.HTTPError as e:
                err_body = ""
                try:
                    err_body = e.read().decode("utf-8", errors="ignore")
                except Exception:
                    pass
                if e.code == 400 and "temperature" in err_body.lower() and "temperature" in payload:
                    del payload["temperature"]
                    continue
                if e.code == 429:
                    record_llm_rate_limit_hit("openai", cur_model, str(e.reason))
                elif e.code == 402:
                    record_llm_billing_failure("openai", cur_model, err_body)
                ai_logger.warning("OpenAI %s HTTP %s: %s", cur_model, e.code, err_body[:160] or e.reason)
                if error_out is not None:
                    error_out.append(f"OpenAI {cur_model} HTTP {e.code}: {e.reason}")
                break
            except Exception as e:
                ai_logger.warning("OpenAI %s request failed: %s", cur_model, e)
                if error_out is not None:
                    error_out.append(f"OpenAI {cur_model}: {e}")
                break
    return None, None

GEMINI_CURATION_TIMEOUT = 120  # long mixes on full Flash routinely take 30-90 s; 45 s silently demoted them to Lite
_RETRYABLE_HTTP = (500, 502, 503, 504)


def _gemini_thinking_config(model_name: str) -> Optional[Dict[str, str]]:
    m = (model_name or "").lower().strip()
    if "flash-lite" in m or m.startswith("gemini-3-flash"):
        return {"thinkingLevel": "MINIMAL"}
    if any(m.startswith(p) for p in ("gemini-3.5", "gemini-3.6", "gemini-3.7", "gemini-3.8", "gemini-4")):
        return {"thinkingLevel": "LOW"}
    return None


def _gemini_attempt(target_model: str, payload: Dict[str, Any], key: str, timeout: int,
                    is_free_tier: bool, allow_thinking: bool = True) -> Tuple[Optional[Dict[str, Any]], str, str]:
    tcfg = _gemini_thinking_config(target_model) if allow_thinking else None
    if tcfg and isinstance(payload.get("generationConfig"), dict) and "thinkingConfig" not in payload["generationConfig"]:
        payload = dict(payload, generationConfig=dict(payload["generationConfig"], thinkingConfig=tcfg))
    url = f"{GEMINI_API_BASE}/{target_model}:generateContent?key={key}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            pass
        if allow_thinking and e.code == 400 and "thinking" in err_body.lower() and "thinkingConfig" in payload.get("generationConfig", {}):
            payload_no_think = dict(payload, generationConfig=dict(payload["generationConfig"]))
            payload_no_think["generationConfig"].pop("thinkingConfig", None)
            return _gemini_attempt(target_model, payload_no_think, key, timeout, is_free_tier, allow_thinking=False)
        if e.code == 429:
            record_llm_rate_limit_hit("gemini", target_model, str(e.reason))
        elif e.code == 402:
            record_llm_billing_failure("gemini", target_model, err_body or str(e.reason))
        ai_logger.warning("Gemini %s HTTP %s after %.1fs", target_model, e.code, time.time() - t0)
        if e.code == 429:
            detail = f"{target_model}: rate-limited (429 - free tier daily limit reached)" if "free tier" in err_body.lower() else f"{target_model}: rate-limited (429)"
        elif e.code in _RETRYABLE_HTTP:
            detail = f"{target_model}: HTTP {e.code} (Google high demand / overloaded)" if e.code == 503 else f"{target_model}: HTTP {e.code}"
        elif e.code == 404:
            detail = f"{target_model}: HTTP 404 (model unavailable)"
        elif e.code == 402:
            detail = f"{target_model}: HTTP 402 (Payment Required)"
        else:
            detail = f"{target_model}: HTTP {e.code}"
        return None, "retryable" if e.code in _RETRYABLE_HTTP else "fatal", detail
    except (TimeoutError, socket.timeout) as e:
        ai_logger.warning("Gemini %s timed out after %.1fs (limit %ss): %s", target_model, time.time() - t0, timeout, e)
        return None, "retryable", f"{target_model}: timed out after {timeout}s"
    except Exception as e:
        ai_logger.warning("Gemini %s request failed after %.1fs: %s", target_model, time.time() - t0, e)
        is_to = isinstance(getattr(e, "reason", None), (TimeoutError, socket.timeout))
        return None, "retryable" if is_to else "fatal", f"{target_model}: {e}"

    u_meta = data.get("usageMetadata", {})
    record_llm_usage(
        provider="gemini",
        model=target_model,
        prompt_tokens=u_meta.get("promptTokenCount", 0),
        completion_tokens=u_meta.get("candidatesTokenCount", 0),
        status="ok",
        is_free_tier=is_free_tier,
        latency_ms=int((time.time() - t0) * 1000),
    )
    try:
        raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(raw_text), "", ""
    except (KeyError, IndexError, TypeError, ValueError) as e:
        reason = (data.get("candidates") or [{}])[0].get("finishReason", "?") if isinstance(data, dict) else "?"
        ai_logger.warning("Gemini %s returned unusable output (finishReason=%s): %s", target_model, reason, e)
        return None, "fatal", f"{target_model}: unusable response (finishReason={reason})"


def call_gemini_generate(
    candidate_models: List[str],
    payload: Dict[str, Any],
    key: str,
    timeout: int = GEMINI_CURATION_TIMEOUT,
    is_free_tier: bool = False,
    error_out: Optional[List[str]] = None,
    status_callback: Optional[Any] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Tries candidate Gemini models in order. Overload (5xx) retries with backoff; timeouts fail over."""
    detail = ""
    for idx, target_model in enumerate(candidate_models):
        raw, kind, detail = _gemini_attempt(target_model, payload, key, timeout, is_free_tier)
        if kind == "retryable":
            if "HTTP 503" in detail:
                for attempt_idx, delay in enumerate((1.5, 3.0), start=1):
                    if status_callback:
                        status_callback(f"{target_model}: HTTP 503 high demand, retrying ({attempt_idx}/2)...")
                    if os.environ.get("CADENCE_ENV") != "test":
                        time.sleep(delay)
                    raw, kind, detail = _gemini_attempt(target_model, payload, key, timeout, is_free_tier)
                    if not kind:
                        break
            else:
                if os.environ.get("CADENCE_ENV") != "test":
                    time.sleep(1.5)
                raw, kind, detail = _gemini_attempt(target_model, payload, key, timeout, is_free_tier)
        if not kind:
            if idx > 0:
                ai_logger.warning("Gemini curation fell back from %s to %s", candidate_models[0], target_model)
            return raw, target_model
        if "HTTP 402" in detail:
            ai_logger.warning("Gemini key locked with HTTP 402; fast-failing %d candidate model(s)", len(candidate_models) - idx - 1)
            break
    ai_logger.error("All Gemini models failed: %s", ", ".join(candidate_models))
    if error_out is not None and detail:
        error_out.append(detail)
    return None, None

def test_ai_connection(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Tests connection to active AI provider (Google Gemini, OpenAI ChatGPT, or local Ollama).
    """
    if ENABLE_OLLAMA:
        url = f"{OLLAMA_BASE_URL}/api/tags"
        req = urllib.request.Request(url, headers={"Accept": "application/json"}, method="GET")
        start = time.time()
        try:
            with tls_policy.urlopen(req, timeout=5, allow_self_signed=True) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                latency = int((time.time() - start) * 1000)
                return {
                    "success": True,
                    "model": f"Ollama ({OLLAMA_MODEL})",
                    "latency_ms": latency,
                    "message": f"Connected to local Ollama ({latency}ms)",
                }
        except Exception as e:
            return {"success": False, "error": f"Could not reach Ollama at {OLLAMA_BASE_URL}: {e}"}

    active_prov = (provider or "").strip().lower() or (get_config("AI_PROVIDER", AI_PROVIDER) or "gemini").lower()
    raw_key = (api_key or "").strip()

    if active_prov == "local":
        from dj.local_llm_client import test_local_llm_connection; return test_local_llm_connection(model=model)
    if active_prov == "anthropic" or raw_key.startswith("sk-ant-"):
        from dj.anthropic_client import test_anthropic_connection; return test_anthropic_connection(key=api_key, model=model)
    if active_prov == "openai" or (raw_key and raw_key.startswith("sk-")):
        return test_openai_connection(key=api_key, model=model)

    key = raw_key or get_config("GEMINI_API_KEY", GEMINI_API_KEY)
    if key:
        key = key.strip()
    if not key:
        return {"success": False, "error": "No Gemini API key configured. Get one free at https://aistudio.google.com"}

    candidate_models = get_model_candidate_list(model)
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": "Reply with exact JSON: {\"status\": \"ok\", \"app\": \"Cadence\"}"}]}
        ],
        "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
    }

    last_error = None
    for idx, target_model in enumerate(candidate_models):
        url = f"{GEMINI_API_BASE}/{target_model}:generateContent?key={key}"
        start_time = time.time()
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                latency_ms = int((time.time() - start_time) * 1000)
                u_meta = data.get("usageMetadata", {})
                record_llm_usage(
                    provider="gemini",
                    model=target_model,
                    prompt_tokens=u_meta.get("promptTokenCount", 15),
                    completion_tokens=u_meta.get("candidatesTokenCount", 10),
                    status="ok",
                )
                candidates = data.get("candidates", [])
                if candidates and candidates[0].get("content"):
                    clear_llm_billing_failure("gemini")
                    msg = f"Connected to {target_model} ({latency_ms}ms)"
                    if idx > 0:
                        msg += f" (Fell back from {candidate_models[0]})"
                    return {
                        "success": True,
                        "latency_ms": latency_ms,
                        "model": target_model,
                        "provider": "gemini",
                        "message": msg,
                    }
        except urllib.error.HTTPError as e:
            last_error = f"HTTP {e.code}: {e.reason}"
            if e.code == 429:
                record_llm_rate_limit_hit("gemini", target_model, last_error)
            elif e.code == 402:
                record_llm_billing_failure("gemini", target_model, last_error)
            if e.code in (400, 401, 402, 403):
                return {"success": False, "status_code": e.code, "error": last_error}
            continue
        except Exception as e:
            last_error = str(e)
            continue

    return {"success": False, "error": last_error or "Could not connect to Gemini service."}
