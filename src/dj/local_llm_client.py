"""
src/dj/local_llm_client.py
OpenAI-compatible Local LLM client (LM Studio, Ollama /v1, vLLM, llama.cpp) using stdlib urllib.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import get_config
from core import tls_policy
from dj import lmstudio_lifecycle
from dj.ledger import record_llm_usage
from dj.llm_clients import build_curation_json_schema, curation_phase_enum
from logger import ai_logger

_HEALTH_LOCK = threading.Lock()
_HEALTH_CACHE: Dict[str, Tuple[bool, str, float]] = {}


def reset_health_cache() -> None:
    """Clears the cached local LLM health probe (for tests and reconnects)."""
    with _HEALTH_LOCK:
        _HEALTH_CACHE.clear()


def is_local_llm_enabled() -> bool:
    return str(get_config("ENABLE_LOCAL_LLM", "false") or "false").strip().lower() in ("true", "1", "yes")


def _normalize_base_url(raw: Optional[str]) -> str:
    url = str(raw or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = f"http://{url}"
    if not url.endswith("/v1"):
        url = f"{url}/v1"
    return url


def local_llm_base_url(override: Optional[str] = None) -> str:
    raw = override if override is not None else get_config("LOCAL_LLM_BASE_URL", "")
    return _normalize_base_url(raw)


def local_llm_model(override: Optional[str] = None) -> str:
    raw = override if override is not None else get_config("LOCAL_LLM_MODEL", "")
    return str(raw or "").strip()


def local_llm_api_key(override: Optional[str] = None) -> str:
    raw = override if override is not None else get_config("LOCAL_LLM_API_KEY", "")
    return str(raw or "").strip()


def local_llm_timeout() -> float:
    try:
        val = int(float(get_config("LOCAL_LLM_TIMEOUT", "150") or 150))
    except (TypeError, ValueError):
        val = 150
    return float(max(30, min(300, val)))


def local_llm_candidate_cap() -> int:
    try:
        val = int(float(get_config("LOCAL_LLM_CANDIDATE_CAP", "120") or 120))
    except (TypeError, ValueError):
        val = 120
    return max(40, min(300, val))


VALID_REASONING_EFFORTS = ("off", "low", "medium", "high", "default")


def local_llm_reasoning_effort(override: Optional[str] = None) -> str:
    """Returns normalized reasoning effort ('off', 'low', 'medium', 'high', or 'default') for local LLMs."""
    raw = override if override is not None else get_config("LOCAL_LLM_REASONING_EFFORT", "low")
    norm = str(raw or "").strip().lower()
    if norm == "none":
        norm = "off"
    return norm if norm in VALID_REASONING_EFFORTS else "low"


def _reasoning_payload_fields(effort: str) -> Dict[str, Any]:
    """Builds OpenAI/LM Studio/Jinja reasoning control fields for a normalized effort level."""
    if effort == "off":
        return {"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}
    if effort in ("low", "medium", "high"):
        return {"reasoning_effort": effort}
    if effort == "on":
        return {"chat_template_kwargs": {"enable_thinking": True}}
    return {}


def is_local_llm_configured() -> bool:
    return is_local_llm_enabled() and bool(local_llm_base_url()) and bool(local_llm_model())


def _headers(api_key: str) -> Dict[str, str]:
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        hdrs["Authorization"] = f"Bearer {api_key}"
    return hdrs


def _fetch_models_raw(base_url: str, api_key: str, timeout: float = 4.0) -> List[str]:
    origin = base_url[:-3] if base_url.endswith("/v1") else base_url
    try:
        req0 = urllib.request.Request(f"{origin}/api/v0/models", headers=_headers(api_key), method="GET")
        with tls_policy.urlopen(req0, timeout=timeout, allow_self_signed=True) as resp0:
            data0 = json.loads(resp0.read().decode("utf-8"))
        rows = data0.get("data")
        if isinstance(rows, list):
            loaded: List[str] = []
            for item in rows:
                mid = str(item.get("id") or "").strip()
                mtype = str(item.get("type") or "").strip().lower()
                state = str(item.get("state") or "").strip().lower()
                if mid and state == "loaded" and mtype != "embeddings" and "embed" not in mid.lower():
                    loaded.append(mid)
            return loaded
    except Exception:
        pass

    req = urllib.request.Request(f"{base_url}/models", headers=_headers(api_key), method="GET")
    with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out: List[str] = []
    for item in data.get("data") or []:
        mid = str(item.get("id") or "").strip()
        if mid and "embed" not in mid.lower():
            out.append(mid)
    return out


def trim_catalog_user_query(user_query: str, max_tracks: Optional[int] = None) -> str:
    """Caps candidate track lines in a 4-movement user_query proportionally to keep local prefill fast."""
    cap = max_tracks if max_tracks is not None else local_llm_candidate_cap()
    lines = user_query.splitlines()
    track_indices = [i for i, ln in enumerate(lines) if ln and ln[0].isdigit() and "|" in ln]
    if len(track_indices) <= cap:
        return user_query

    # Partition track lines by movement header so all 4 movements stay represented.
    sections: List[List[int]] = []
    cur: List[int] = []
    for i, ln in enumerate(lines):
        if ln.startswith("== "):
            if cur:
                sections.append(cur)
                cur = []
        elif ln and ln[0].isdigit() and "|" in ln:
            cur.append(i)
    if cur:
        sections.append(cur)

    keep: set[int] = set()
    if len(sections) > 1:
        total = sum(len(s) for s in sections)
        for sec in sections:
            take = max(1, round(cap * (len(sec) / max(1, total))))
            keep.update(sec[:take])
    else:
        keep.update(track_indices[:cap])

    out_lines = [ln for i, ln in enumerate(lines) if (i not in track_indices or i in keep)]
    return "\n".join(out_lines)


def check_local_llm_health(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    ttl: float = 60.0,
) -> Tuple[bool, str]:
    """Fast 2.5s cached /models probe so an unreachable local server fails over immediately."""
    url = local_llm_base_url(base_url)
    if not url:
        return False, "No Local LLM URL configured"
    now = time.monotonic()
    with _HEALTH_LOCK:
        cached = _HEALTH_CACHE.get(url)
        if cached and (now - cached[2]) < ttl:
            return cached[0], cached[1]
    key = local_llm_api_key(api_key)
    try:
        models = _fetch_models_raw(url, key, timeout=2.5)
        ok, msg = (True, f"{len(models)} models ready") if models else (True, "Connected")
    except Exception as exc:
        ok, msg = False, f"{type(exc).__name__}: {exc}"
    with _HEALTH_LOCK:
        _HEALTH_CACHE[url] = (ok, msg, time.monotonic())
    return ok, msg


def list_local_models(base_url: Optional[str] = None, api_key: Optional[str] = None) -> List[str]:
    """Lists currently loaded (LM Studio) or available chat models from the Local LLM server."""
    url = local_llm_base_url(base_url)
    if not url:
        return []
    key = local_llm_api_key(api_key)
    return _fetch_models_raw(url, key, timeout=5.0)


def test_local_llm_connection(
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Tests connectivity and model availability against the Local LLM server."""
    url = local_llm_base_url(base_url)
    if not url:
        return {"success": False, "error": "Enter a Local LLM Base URL (e.g. http://macstudio.home.internal:1234/v1)."}
    key = local_llm_api_key(api_key)
    target_model = local_llm_model(model)
    t0 = time.time()
    try:
        models = _fetch_models_raw(url, key, timeout=5.0)
        latency_ms = int((time.time() - t0) * 1000)
        with _HEALTH_LOCK:
            _HEALTH_CACHE[url] = (True, f"{len(models)} models ready", time.monotonic())
        if target_model and models and target_model not in models:
            return {
                "success": True,
                "latency_ms": latency_ms,
                "model": target_model,
                "provider": "local",
                "models": models,
                "message": f"Connected ({latency_ms}ms), {len(models)} models found — '{target_model}' is not currently loaded.",
            }
        label = target_model or (models[0] if models else "Local LLM")
        return {
            "success": True,
            "latency_ms": latency_ms,
            "model": label,
            "provider": "local",
            "models": models,
            "message": f"Connected to {label} ({latency_ms}ms, {len(models)} models available)",
        }
    except Exception as exc:
        return {"success": False, "error": f"Could not reach Local LLM at {url}: {exc}"}


def _parse_json_content(raw_text: str) -> Optional[Dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return None
    if text.startswith("<think>") and "</think>" in text:
        text = text.split("</think>", 1)[1].strip()
    if not text:
        return None
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        pass
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if m:
        try:
            obj = json.loads(m.group(1))
            return obj if isinstance(obj, dict) else None
        except ValueError:
            pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(text[start : end + 1])
            return obj if isinstance(obj, dict) else None
        except ValueError:
            pass
    return None


def _extract_or_estimate_tokens(usage: Dict[str, Any], prompt_text: str, completion_text: str) -> Tuple[int, int]:
    """Reads token counts from OpenAI-compatible `usage` or estimates (~4 chars/token) when omitted."""
    p = max(0, int((usage or {}).get("prompt_tokens") or 0))
    c = max(0, int((usage or {}).get("completion_tokens") or 0))
    if p == 0 and prompt_text:
        p = max(1, len(prompt_text) // 4)
    if c == 0 and completion_text:
        c = max(1, len(completion_text) // 4)
    return p, c


def call_local_llm_chat(
    system_instruction: str,
    user_query: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    temperature: float = 0.2,
    is_workout: bool = False,
    include_warmup: bool = True,
    include_cooldown: bool = False,
    response_schema: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
    error_out: Optional[List[str]] = None,
    reasoning_effort: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """Executes structured chat completion against an OpenAI-compatible Local LLM server."""
    url = local_llm_base_url(base_url)
    target_model = local_llm_model(model)
    if not url or not target_model:
        if error_out is not None:
            error_out.append("Local LLM URL or model not configured")
        return None, None

    key = local_llm_api_key(api_key)
    req_timeout = float(timeout) if timeout is not None else local_llm_timeout()
    requested_effort = local_llm_reasoning_effort(reasoning_effort)
    effort = lmstudio_lifecycle.resolve_model_reasoning_effort(target_model, requested_effort, base_url=url, api_key=key)
    reasoning_fields = _reasoning_payload_fields(effort)
    phase_enum = curation_phase_enum(is_workout, include_warmup, include_cooldown)
    strict_schema = response_schema or {
        "name": "playlist_curation",
        "strict": True,
        "schema": build_curation_json_schema(is_workout, include_warmup, include_cooldown),
    }
    if response_schema is None:
        schema_hint = (
            f"\nYou MUST respond with valid JSON adhering to the strict schema. Allowed phase_name values: {phase_enum}.\n"
            "IMPORTANT: You MUST select enough items in target_phases to fully satisfy the REQUIRED TRACK COUNT and TARGET DURATION specified in the user prompt. Do not stop early."
        )
    else:
        schema_hint = "\nYou MUST respond with valid JSON matching the requested schema."
    if effort in ("off", "low"):
        schema_hint += "\nRespond directly with the JSON object; keep any internal reasoning brief."

    base_payload: Dict[str, Any] = {
        "model": target_model,
        "messages": [
            {"role": "system", "content": system_instruction + schema_hint},
            {"role": "user", "content": user_query},
        ],
        "temperature": temperature,
        "max_tokens": 8192,
    }

    use_schema = True
    use_reasoning = bool(reasoning_fields)
    for _ in range(4):
        payload = dict(base_payload)
        if use_schema:
            payload["response_format"] = {"type": "json_schema", "json_schema": strict_schema}
        if use_reasoning:
            payload.update(reasoning_fields)
        t0 = time.time()
        try:
            req = urllib.request.Request(
                f"{url}/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers=_headers(key),
                method="POST",
            )
            with tls_policy.urlopen(req, timeout=req_timeout, allow_self_signed=True) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            latency_ms = int((time.time() - t0) * 1000)
            choices = data.get("choices") or []
            msg_obj = (choices[0].get("message") or {}) if choices else {}
            content = msg_obj.get("content") or ""
            reasoning = msg_obj.get("reasoning_content") or msg_obj.get("reasoning") or ""
            p_tok, c_tok = _extract_or_estimate_tokens(
                data.get("usage") or {}, system_instruction + user_query, content or reasoning,
            )
            record_llm_usage(
                provider="local",
                model=target_model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                status="ok",
                latency_ms=latency_ms,
            )
            parsed = _parse_json_content(content)
            if parsed is None and reasoning:
                cand = _parse_json_content(reasoning)
                if cand is not None and (response_schema is not None or "target_phases" in cand):
                    parsed = cand
            if parsed is not None:
                return parsed, target_model
            msg = f"Local LLM {target_model} returned empty or invalid JSON content"
            ai_logger.warning(msg)
            if error_out is not None:
                error_out.append(msg)
            return None, None
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            if e.code == 400:
                err_low = err_body.lower()
                if use_reasoning and any(k in err_low for k in ("reasoning", "chat_template", "enable_thinking", "extra_body", "additional")):
                    ai_logger.info("Local LLM %s rejected reasoning params (HTTP 400); retrying without", target_model)
                    use_reasoning = False
                    continue
                if use_schema:
                    ai_logger.info("Local LLM %s rejected response_format json_schema (HTTP 400); retrying prompt-only", target_model)
                    use_schema = False
                    continue
                if use_reasoning:
                    ai_logger.info("Local LLM %s rejected payload (HTTP 400); retrying without reasoning params", target_model)
                    use_reasoning = False
                    continue
            msg = f"Local LLM HTTP {e.code}: {err_body[:200]}"
            ai_logger.warning(msg)
            if error_out is not None:
                error_out.append(msg)
            return None, None
        except Exception as exc:
            msg = f"Local LLM error ({target_model}): {type(exc).__name__}: {exc}"
            ai_logger.warning(msg)
            if error_out is not None:
                error_out.append(msg)
            return None, None
    return None, None


def call_local_llm_text(
    prompt: str,
    base_url: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    max_tokens: int = 512,
    timeout: float = 30.0,
    reasoning_effort: Optional[str] = "off",
) -> Optional[str]:
    """Lightweight free-text completion against the Local LLM server (judge fallback)."""
    url = local_llm_base_url(base_url)
    target_model = local_llm_model(model)
    if not url or not target_model:
        return None
    key = local_llm_api_key(api_key)
    requested_effort = local_llm_reasoning_effort(reasoning_effort)
    eff = lmstudio_lifecycle.resolve_model_reasoning_effort(target_model, requested_effort, base_url=url, api_key=key)
    reasoning_fields = _reasoning_payload_fields(eff)
    base_payload: Dict[str, Any] = {
        "model": target_model,
        "messages": [
            {"role": "system", "content": "You are an impartial music curator. Follow the output format exactly."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    for use_reasoning in ([True, False] if reasoning_fields else [False]):
        payload = dict(base_payload)
        if use_reasoning:
            payload.update(reasoning_fields)
        t0 = time.time()
        try:
            req = urllib.request.Request(
                f"{url}/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers=_headers(key),
                method="POST",
            )
            with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            latency_ms = int((time.time() - t0) * 1000)
            choices = data.get("choices") or []
            content = ((choices[0].get("message") or {}).get("content") or "").strip() if choices else ""
            p_tok, c_tok = _extract_or_estimate_tokens(data.get("usage") or {}, prompt, content)
            record_llm_usage(
                provider="local",
                model=target_model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                status="ok",
                latency_ms=latency_ms,
            )
            if content.startswith("<think>") and "</think>" in content:
                content = content.split("</think>", 1)[1].strip()
            return content or None
        except urllib.error.HTTPError as e:
            if e.code == 400 and use_reasoning:
                continue
            return None
        except Exception:
            return None
    return None
