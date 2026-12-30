"""
src/dj/anthropic_client.py
Anthropic Claude Messages API adapter (pure urllib, no SDK). Mirrors call_openai_chat.

Notes (verified against the Claude API docs):
- Auth: `x-api-key` + `anthropic-version: 2023-06-01`.
- Claude 5.5 models reject non-default sampling params and forced tool_choice, so neither is
  sent. JSON is requested via `output_config.format` (structured outputs) instead.
- Thinking is left at the model default; `output_config.effort` keeps latency and cost low.
- A response may begin with `thinking` blocks; only the first `text` block is parsed.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import logger as central_logger
from config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL, get_config
from dj.ledger import clear_llm_billing_failure, record_llm_billing_failure, record_llm_rate_limit_hit, record_llm_usage
from dj.llm_clients import build_curation_json_schema, curation_phase_enum
from dj.model_registry import ANTHROPIC_MODELS, DEFAULT_ANTHROPIC_MODEL

logger = central_logger.get_logger("anthropic", category="AI")

ANTHROPIC_API_BASE = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
CURATION_MAX_TOKENS = 16000  # thinking tokens count against this; 8000 truncated long playlists
CURATION_EFFORT = "medium"


def _headers(key: str) -> Dict[str, str]:
    return {
        "Content-Type": "application/json",
        "x-api-key": key,
        "anthropic-version": ANTHROPIC_VERSION,
    }


def _first_text(data: Dict[str, Any]) -> Optional[str]:
    """Returns the first text block, ignoring thinking blocks; None on refusal or no text."""
    if data.get("stop_reason") == "refusal":
        return None
    for block in data.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            return block.get("text", "")
    return None


def _record(data: Dict[str, Any], model: str, hdrs: Dict[str, Any], latency_ms: Optional[int] = None) -> None:
    usage = data.get("usage") or {}
    prompt = (
        int(usage.get("input_tokens", 0) or 0)
        + int(usage.get("cache_creation_input_tokens", 0) or 0)
        + int(usage.get("cache_read_input_tokens", 0) or 0)
    )
    record_llm_usage(
        provider="anthropic",
        model=model,
        prompt_tokens=prompt,
        completion_tokens=int(usage.get("output_tokens", 0) or 0),
        status="ok",
        rate_headers=hdrs,
        latency_ms=latency_ms,
    )


def _describe_http_error(code: int) -> str:
    if code == 529:
        return "overloaded (529)"
    if code >= 500:
        return f"server error ({code})"
    return f"HTTP {code}"


def _post(payload: Dict[str, Any], key: str, timeout: float) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    req = urllib.request.Request(
        ANTHROPIC_API_BASE,
        data=json.dumps(payload).encode("utf-8"),
        headers=_headers(key),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data, dict(getattr(resp, "headers", None) or {})


def call_anthropic_messages(
    system_instruction: str,
    user_query: str,
    key: Optional[str] = None,
    model: Optional[str] = None,
    is_workout: bool = False,
    include_warmup: bool = True,
    response_schema: Optional[Dict[str, Any]] = None,
    allow_fallback: bool = True,
    error_out: Optional[List[str]] = None,
    include_cooldown: bool = False,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Structured playlist curation via the Claude Messages API. Returns (parsed_json, model)."""
    target_key = (key or "").strip() or get_config("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY)
    if not target_key:
        return None, None
    target_model = (model or "").strip() or get_config("ANTHROPIC_MODEL", ANTHROPIC_MODEL) or DEFAULT_ANTHROPIC_MODEL

    schema = response_schema or build_curation_json_schema(is_workout, include_warmup, include_cooldown)
    if response_schema:
        hint = "Respond with valid JSON adhering strictly to the provided schema."
    else:
        hint = (
            f"Respond with valid JSON adhering to the schema. Allowed phase_name values: "
            f"{curation_phase_enum(is_workout, include_warmup, include_cooldown)}.\n"
            "IMPORTANT: Select enough items in target_phases to fully satisfy the REQUIRED TRACK COUNT "
            "and TARGET DURATION in the user prompt. Do not stop early."
        )

    system_blocks: List[Dict[str, Any]] = []
    if system_instruction:
        system_blocks.append({
            "type": "text",
            "text": system_instruction,
            "cache_control": {"type": "ephemeral"},
        })
    if hint:
        system_blocks.append({"type": "text", "text": hint})

    models_to_try = [target_model]
    if allow_fallback and target_model != DEFAULT_ANTHROPIC_MODEL:
        models_to_try.append(DEFAULT_ANTHROPIC_MODEL)

    for cur_model in models_to_try:
        payload = {
            "model": cur_model,
            "max_tokens": CURATION_MAX_TOKENS,
            "system": system_blocks,
            "messages": [{"role": "user", "content": user_query}],
            "output_config": {
                "effort": CURATION_EFFORT,
                "format": {"type": "json_schema", "schema": schema},
            },
        }
        try:
            t0 = time.time()
            data, hdrs = _post(payload, target_key, timeout=90)
            _record(data, cur_model, hdrs, int((time.time() - t0) * 1000))
            if data.get("stop_reason") == "max_tokens":
                logger.warning("Claude %s hit max_tokens (%d); the playlist JSON was truncated.", cur_model, CURATION_MAX_TOKENS)
                continue
            text = _first_text(data)
            if text:
                return json.loads(text), cur_model
            logger.warning("Claude %s returned no usable text (stop_reason=%s).", cur_model, data.get("stop_reason"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                record_llm_rate_limit_hit("anthropic", cur_model, str(e.reason))
            elif e.code == 402:
                record_llm_billing_failure("anthropic", cur_model, str(e.reason))
            logger.warning("Claude %s request failed: %s", cur_model, _describe_http_error(e.code))
            if error_out is not None:
                error_out.append(f"Claude {cur_model}: {_describe_http_error(e.code)}")
        except Exception as e:
            logger.warning("Claude %s call failed: %s", cur_model, e)
            if error_out is not None:
                error_out.append(f"Claude {cur_model}: {e}")
    return None, None


def call_anthropic_text(prompt: str, key: str, model: Optional[str] = None, max_tokens: int = 450) -> Optional[str]:
    """Short free-text completion (used for the A/B judge summary). Returns text or None."""
    target_model = (model or "").strip() or get_config("ANTHROPIC_MODEL", ANTHROPIC_MODEL) or DEFAULT_ANTHROPIC_MODEL
    payload = {
        "model": target_model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
        "output_config": {"effort": "low"},
    }
    try:
        data, hdrs = _post(payload, key, timeout=30)
        _record(data, target_model, hdrs)
        text = _first_text(data)
        return text.strip() if text else None
    except urllib.error.HTTPError as e:
        if e.code == 429:
            record_llm_rate_limit_hit("anthropic", target_model, str(e.reason))
    except Exception:
        pass
    return None


def test_anthropic_connection(key: Optional[str] = None, model: Optional[str] = None) -> Dict[str, Any]:
    """Tests the Claude API with a tiny request; same result shape as the other providers."""
    target_key = key.strip() if key is not None else get_config("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY).strip()
    if not target_key:
        return {"success": False, "error": "No Anthropic API key entered or configured."}
    target_model = (model or "").strip() or get_config("ANTHROPIC_MODEL", ANTHROPIC_MODEL) or DEFAULT_ANTHROPIC_MODEL
    payload = {
        "model": target_model,
        "max_tokens": 64,
        "messages": [{"role": "user", "content": "Reply with the single word: ok"}],
        "output_config": {"effort": "low"},
    }
    start = time.time()
    try:
        data, hdrs = _post(payload, target_key, timeout=15)
        latency_ms = int((time.time() - start) * 1000)
        _record(data, target_model, hdrs)
        if data.get("stop_reason") == "refusal":
            return {"success": False, "error": "Anthropic declined the test request."}
        clear_llm_billing_failure("anthropic")
        return {
            "success": True,
            "latency_ms": latency_ms,
            "model": target_model,
            "provider": "anthropic",
            "message": f"Connected to Claude {target_model} ({latency_ms}ms)",
        }
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8")
        except Exception:
            pass
        if e.code == 429:
            record_llm_rate_limit_hit("anthropic", target_model, body)
        elif e.code == 402:
            record_llm_billing_failure("anthropic", target_model, body)
        return {"success": False, "status_code": e.code, "error": f"Anthropic HTTP {e.code}: {e.reason} {body}"}
    except Exception as e:
        return {"success": False, "error": str(e)}
