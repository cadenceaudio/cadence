"""
src/dj/local_library_benchmark.py
Sequential LM Studio library benchmark: snapshot -> unload -> (load -> benchmark -> unload) -> restore.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List

from dj import lmstudio_lifecycle, local_llm_client, model_benchmark, model_catalog
from dj.progress import write_benchmark_progress
from logger import ai_logger


def _benchmarked_local_ids() -> set[str]:
    cat = model_catalog.catalog()
    raw_models = cat.get("models") or []
    if isinstance(raw_models, list):
        local_list = [m for m in raw_models if isinstance(m, dict) and str(m.get("provider") or "").lower() == "local"]
    elif isinstance(raw_models, dict):
        local_list = raw_models.get("local") or []
    else:
        local_list = []
    return {
        str(m.get("id") or "").strip()
        for m in local_list
        if m.get("id") and str(m.get("verdict") or "untested").lower() != "untested"
    }


def benchmark_local_library(
    only_untested: bool = False,
    duration_minutes: int = 60,
    context_length: int = 32768,
) -> Dict[str, Any]:
    """Loads, benchmarks, and unloads each downloaded LM Studio LLM safely, then restores original models."""
    if not (local_llm_client.is_local_llm_enabled() and local_llm_client.local_llm_base_url()):
        return {"success": False, "error": "Local LLM is not enabled or missing Base URL."}

    base_url = local_llm_client.local_llm_base_url()
    api_key = local_llm_client.local_llm_api_key()
    t0 = time.time()

    try:
        v1_models = lmstudio_lifecycle.fetch_v1_models(base_url=base_url, api_key=api_key)
    except Exception as exc:
        return {"success": False, "error": f"LM Studio v1 API unavailable at {base_url}: {exc}"}

    if not v1_models:
        return {"success": False, "error": "No downloaded LLM models found via LM Studio /api/v1/models."}

    snapshot = lmstudio_lifecycle.snapshot_loaded_instances(base_url=base_url, api_key=api_key)
    saved_ctx = {
        s["model"]: int((s.get("config") or {}).get("context_length") or context_length)
        for s in snapshot
    }

    all_keys = [m["key"] for m in v1_models]
    if only_untested:
        done_ids = _benchmarked_local_ids()
        targets = [k for k in all_keys if k not in done_ids]
    else:
        targets = all_keys

    if not targets:
        return {
            "success": True,
            "total": 0,
            "passed": 0,
            "failed": 0,
            "restored": [],
            "results": [],
            "message": "All downloaded LM Studio models are already benchmarked.",
        }

    # Free unified memory before loading large models sequentially.
    for entry in snapshot:
        lmstudio_lifecycle.unload_model(entry["instance_id"], base_url=base_url, api_key=api_key)

    results: List[Dict[str, Any]] = []
    passed = 0
    failed = 0
    restored: List[str] = []

    try:
        for idx, model_key in enumerate(targets, 1):
            pct = round(((idx - 1) / len(targets)) * 100.0, 1)
            write_benchmark_progress(
                True,
                stage_index=1,
                stage_title=f"Loading ({idx}/{len(targets)})",
                progress_pct=pct,
                message=f"[{idx}/{len(targets)}] Loading {model_key} into LM Studio…",
                model=model_key,
                elapsed_seconds=time.time() - t0,
            )
            inst_id = ""
            try:
                ctx_len = saved_ctx.get(model_key, context_length)
                inst_id = lmstudio_lifecycle.load_model(
                    model_key,
                    base_url=base_url,
                    api_key=api_key,
                    context_length=ctx_len,
                )
                res = model_benchmark.benchmark_single_model_and_save(
                    model_key,
                    duration_minutes=duration_minutes,
                )
                ok = bool(res.get("success"))
                if ok:
                    passed += 1
                else:
                    failed += 1
                results.append({
                    "model": model_key,
                    "success": ok,
                    "verdict": res.get("verdict", ""),
                    "tagline": res.get("tagline", ""),
                    "error": res.get("error", ""),
                })
            except Exception as exc:
                failed += 1
                ai_logger.warning("Library benchmark failed for %s: %s", model_key, exc)
                results.append({"model": model_key, "success": False, "error": str(exc)})
            finally:
                if inst_id:
                    write_benchmark_progress(
                        True,
                        stage_index=4,
                        stage_title=f"Unloading ({idx}/{len(targets)})",
                        progress_pct=round((idx / len(targets)) * 95.0, 1),
                        message=f"[{idx}/{len(targets)}] Unloading {model_key}…",
                        model=model_key,
                        elapsed_seconds=time.time() - t0,
                    )
                    lmstudio_lifecycle.unload_model(inst_id, base_url=base_url, api_key=api_key)
    finally:
        if snapshot:
            write_benchmark_progress(
                True,
                stage_index=4,
                stage_title="Restoring Models",
                progress_pct=97.0,
                message=f"Restoring {len(snapshot)} originally loaded LM Studio model(s)…",
                model="",
                elapsed_seconds=time.time() - t0,
            )
            restored = lmstudio_lifecycle.restore_loaded_instances(snapshot, base_url=base_url, api_key=api_key)
        write_benchmark_progress(
            False,
            stage_index=4,
            stage_title="Done",
            progress_pct=100.0,
            message=f"Library benchmark complete: {passed}/{len(targets)} passed",
            model="",
            elapsed_seconds=time.time() - t0,
        )

    cat = model_catalog.catalog(refresh=True)
    return {
        "success": True,
        "total": len(targets),
        "passed": passed,
        "failed": failed,
        "restored": restored,
        "results": results,
        "catalog": cat,
    }
