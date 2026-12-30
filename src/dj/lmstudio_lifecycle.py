"""
src/dj/lmstudio_lifecycle.py
LM Studio REST API v1 lifecycle & reasoning-capability helpers (stdlib-only).

Note: load_model() and unload_model() are strictly reserved for benchmarking
tools (local_library_benchmark.py). Runtime, background, and spike tasks must
only use already-loaded models via get_loaded_local_models() / snapshot_loaded_instances().
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from config import get_config
from core import tls_policy

_CAP_LOCK = threading.Lock()
_CAP_CACHE: Dict[str, Tuple[Dict[str, Optional[Dict[str, Any]]], float]] = {}
_CAP_TTL = 60.0


def reset_capability_cache() -> None:
    """Clears the cached LM Studio v1 reasoning capabilities (for tests)."""
    with _CAP_LOCK:
        _CAP_CACHE.clear()


def _normalize_v1(base_url: Optional[str] = None) -> str:
    raw = base_url if base_url is not None else get_config("LOCAL_LLM_BASE_URL", "")
    url = str(raw or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = f"http://{url}"
    if not url.endswith("/v1"):
        url = f"{url}/v1"
    return url


def _origin(base_url: Optional[str] = None) -> str:
    url = _normalize_v1(base_url)
    return url[:-3] if url.endswith("/v1") else url


def _headers(api_key: Optional[str] = None) -> Dict[str, str]:
    key = str(api_key if api_key is not None else get_config("LOCAL_LLM_API_KEY", "") or "").strip()
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        hdrs["Authorization"] = f"Bearer {key}"
    return hdrs


def fetch_v1_models(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: float = 6.0,
) -> List[Dict[str, Any]]:
    """Queries LM Studio GET /api/v1/models, skipping embeddings, and caches reasoning caps."""
    origin = _origin(base_url)
    if not origin:
        return []
    req = urllib.request.Request(f"{origin}/api/v1/models", headers=_headers(api_key), method="GET")
    with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    out: List[Dict[str, Any]] = []
    caps_map: Dict[str, Optional[Dict[str, Any]]] = {}
    for item in data.get("models") or []:
        key = str(item.get("key") or "").strip()
        mtype = str(item.get("type") or "").strip().lower()
        if not key or mtype == "embedding" or "embed" in key.lower():
            continue
        caps = item.get("capabilities") or {}
        reasoning = caps.get("reasoning") if isinstance(caps, dict) else None
        caps_map[key.lower()] = reasoning
        instances = item.get("loaded_instances") or []
        for inst in instances:
            iid = str(inst.get("id") or "").strip().lower()
            if iid:
                caps_map[iid] = reasoning
        out.append({
            "key": key,
            "display_name": str(item.get("display_name") or key),
            "format": str(item.get("format") or ""),
            "size_bytes": int(item.get("size_bytes") or 0),
            "max_context_length": int(item.get("max_context_length") or 32768),
            "loaded_instances": instances,
            "reasoning": reasoning,
        })

    with _CAP_LOCK:
        _CAP_CACHE[origin] = (caps_map, time.monotonic())
    return out


def resolve_model_reasoning_effort(
    model_id: str,
    requested_effort: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> str:
    """Maps requested effort ('off', 'low', 'default') to what the LM Studio model supports."""
    req = (requested_effort or "low").strip().lower()
    if req == "default" or not model_id:
        return "default"
    origin = _origin(base_url)
    if not origin:
        return req

    now = time.monotonic()
    caps_map: Optional[Dict[str, Optional[Dict[str, Any]]]] = None
    with _CAP_LOCK:
        entry = _CAP_CACHE.get(origin)
        if entry and (now - entry[1]) < _CAP_TTL:
            caps_map = entry[0]

    if caps_map is None:
        try:
            fetch_v1_models(base_url=base_url, api_key=api_key, timeout=2.0)
            with _CAP_LOCK:
                entry = _CAP_CACHE.get(origin)
                caps_map = entry[0] if entry else None
        except Exception:
            caps_map = None

    mid = model_id.strip().lower()
    if not caps_map or mid not in caps_map:
        return req

    reasoning = caps_map[mid]
    if not isinstance(reasoning, dict):
        return "default"

    allowed = [str(x).strip().lower() for x in (reasoning.get("allowed_options") or [])]
    if not allowed:
        return req
    if req == "low":
        for opt in ("low", "off"):
            if opt in allowed:
                return opt
        return "default"
    if req == "medium":
        for opt in ("medium", "high", "low", "on"):
            if opt in allowed:
                return opt
        return "default"
    if req == "high":
        for opt in ("high", "medium", "low", "on"):
            if opt in allowed:
                return opt
        return "default"
    if req == "off":
        for opt in ("off", "low"):
            if opt in allowed:
                return opt
        return "default"
    return req


def get_loaded_local_models(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: float = 3.0,
) -> List[str]:
    """Returns IDs of models already loaded in LM Studio (read-only; never JIT-loads)."""
    origin = _origin(base_url)
    if not origin:
        return []
    try:
        loaded: List[str] = []
        for m in fetch_v1_models(base_url=base_url, api_key=api_key, timeout=timeout):
            for inst in m.get("loaded_instances") or []:
                iid = str(inst.get("id") or "").strip()
                if iid and iid not in loaded:
                    loaded.append(iid)
            if not (m.get("loaded_instances") or []):
                continue
        if loaded:
            return loaded
    except Exception:
        pass
    try:
        req0 = urllib.request.Request(f"{origin}/api/v0/models", headers=_headers(api_key), method="GET")
        with tls_policy.urlopen(req0, timeout=timeout, allow_self_signed=True) as resp0:
            data0 = json.loads(resp0.read().decode("utf-8"))
        out: List[str] = []
        for item in data0.get("data") or []:
            if str(item.get("state") or "").strip().lower() == "loaded":
                mid = str(item.get("id") or "").strip()
                if mid and "embed" not in mid.lower() and mid not in out:
                    out.append(mid)
        return out
    except Exception:
        return []


def snapshot_loaded_instances(
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Returns currently loaded LM Studio instances with their model key, instance_id, and config."""
    snap: List[Dict[str, Any]] = []
    for m in fetch_v1_models(base_url=base_url, api_key=api_key):
        for inst in m.get("loaded_instances") or []:
            iid = str(inst.get("id") or "").strip()
            if iid:
                snap.append({
                    "model": m["key"],
                    "instance_id": iid,
                    "config": dict(inst.get("config") or {}),
                })
    return snap


def load_model(
    model_key: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    context_length: int = 32768,
    flash_attention: bool = True,
    offload_kv_cache_to_gpu: bool = True,
    timeout: float = 120.0,
) -> str:
    """Loads a model via POST /api/v1/models/load and returns its instance_id."""
    origin = _origin(base_url)
    payload = {
        "model": model_key,
        "context_length": int(context_length or 32768),
        "flash_attention": bool(flash_attention),
        "offload_kv_cache_to_gpu": bool(offload_kv_cache_to_gpu),
    }
    req = urllib.request.Request(
        f"{origin}/api/v1/models/load",
        data=json.dumps(payload).encode("utf-8"),
        headers=_headers(api_key),
        method="POST",
    )
    with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("instance_id") or model_key)


def unload_model(
    instance_id: str,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
    timeout: float = 30.0,
) -> bool:
    """Unloads an LM Studio instance via POST /api/v1/models/unload."""
    origin = _origin(base_url)
    if not origin or not instance_id:
        return False
    req = urllib.request.Request(
        f"{origin}/api/v1/models/unload",
        data=json.dumps({"instance_id": instance_id}).encode("utf-8"),
        headers=_headers(api_key),
        method="POST",
    )
    try:
        with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as resp:
            resp.read()
        return True
    except Exception:
        return False


def restore_loaded_instances(
    snapshot: List[Dict[str, Any]],
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> List[str]:
    """Reloads originally-loaded models after a batch library benchmark."""
    restored: List[str] = []
    for entry in snapshot or []:
        mkey = str(entry.get("model") or "").strip()
        if not mkey:
            continue
        cfg = entry.get("config") or {}
        try:
            load_model(
                mkey,
                base_url=base_url,
                api_key=api_key,
                context_length=int(cfg.get("context_length") or 32768),
                flash_attention=bool(cfg.get("flash_attention", True)),
                offload_kv_cache_to_gpu=bool(cfg.get("offload_kv_cache_to_gpu", True)),
            )
            restored.append(mkey)
        except Exception:
            pass
    return restored
