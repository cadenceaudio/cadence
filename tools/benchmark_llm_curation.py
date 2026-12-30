#!/usr/bin/env python3
"""
tools/benchmark_llm_curation.py
Stage-only, low-token, zero-side-effect benchmark harness for Cadence LLM music curation.

Delegates core benchmark logic to `src/dj/model_benchmark.py` and provides a multi-model
parallel CLI runner with CSV output.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import json
import os
import sys
from typing import Any, Dict, List

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from dj.model_benchmark import (  # noqa: E402,F401 - re-exported for callers
    _isolated_usage_ledger,
    _synthetic_candidate_pool,
    benchmark_single_model_and_save,
    build_shared_prompt_context,
    format_benchmark_annotation,
    run_one_model,
    score_curation_output,
)

DEFAULT_BENCHMARK_MODELS = [
    "gemini-3.5-flash", "claude-haiku-5-5",
    "claude-fable-5", "claude-fable-5-1", "claude-fable-5-2",
    "o3-mini", "gpt-5.4-mini", "gpt-5.4", "gpt-5.5",
    "gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Benchmark LLM models on a shared Daily Cadence shortlist")
    parser.add_argument("--models", default=None, help="Comma-separated list of models to test")
    parser.add_argument("--minutes", type=int, default=60, help="Target playlist duration in minutes (default: 60)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker count")
    parser.add_argument("--reasoning-effort", choices=["off", "low", "default"], default=None, help="Reasoning/thinking effort for local LLM models")
    parser.add_argument("--csv-out", default=os.path.join(ROOT, "data", "llm_curation_benchmarks.csv"))
    args = parser.parse_args()

    with _isolated_usage_ledger():
        ctx = build_shared_prompt_context(duration_minutes=args.minutes)
        models = [m.strip() for m in args.models.split(",") if m.strip()] if args.models else list(DEFAULT_BENCHMARK_MODELS)
        print(f"Benchmarking {len(models)} models on {args.minutes}m Daily Cadence (archetype={ctx['archetype']}, candidates={len(ctx['candidates'])})...", file=sys.stderr)

        results: List[Dict[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            fut_map = {pool.submit(run_one_model, m, ctx, reasoning_effort=args.reasoning_effort): m for m in models}
            for fut in concurrent.futures.as_completed(fut_map):
                r = fut.result()
                results.append(r)
                print(
                    f"  [{r['provider']:9s}] {r['model']:22s} -> status={r['status']:6s} tracks={r['valid_tracks']:2d}/{ctx['expected_tracks']} "
                    f"mono={r['section_monotonic']:.2f} step={r['mean_step']:.2f} theme={r['on_theme']:.2f} score={r['score']:3d} "
                    f"verdict={r['verdict']:11s} ({r['elapsed_s']}s, ~{r['cost_cents']}¢) {r['error']}", file=sys.stderr,
                )

        order_map = {m: i for i, m in enumerate(models)}
        results.sort(key=lambda r: order_map.get(r["model"], 999))
        if args.csv_out:
            os.makedirs(os.path.dirname(args.csv_out), exist_ok=True)
            fields = [
                "provider", "model", "reasoning_effort", "status", "score", "verdict", "elapsed_s", "cost_cents", "raw_picks",
                "valid_tracks", "guarded_tracks", "hallucinated", "section_monotonic", "section_a_share",
                "on_theme", "opposed", "mean_step", "jump_share", "section_seq", "title", "error",
            ]
            with open(args.csv_out, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                for r in results:
                    w.writerow({k: r.get(k, "") for k in fields})

        print(json.dumps({"duration_minutes": args.minutes, "expected_tracks": ctx["expected_tracks"], "results": results}, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
