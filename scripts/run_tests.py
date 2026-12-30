#!/usr/bin/env python3
"""Stdlib-only parallel Python unit test runner for Cadence."""
from __future__ import annotations

import argparse
import concurrent.futures
import io
import os
import shutil
import sys
import tempfile
import time
import unittest
from typing import List, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
TESTS_DIR = os.path.join(REPO_ROOT, "tests")
TOOLS_DIR = os.path.join(REPO_ROOT, "tools")


def _run_shard(
    modules: List[str], run_network_guard: bool, verbosity: int
) -> Tuple[int, int, int, int, float, str]:
    """Runs a shard of test modules in an isolated hermetic worker process."""
    t0 = time.monotonic()
    app_support_dir = tempfile.mkdtemp(prefix="cadence_test_shard_")
    try:
        os.environ["CADENCE_ENV"] = "test"
        os.environ["CADENCE_APP_SUPPORT_DIR"] = app_support_dir
        for p in (TESTS_DIR, SRC_DIR, TOOLS_DIR, REPO_ROOT):
            if p not in sys.path:
                sys.path.insert(0, p)

        # Install hermetic guard before importing any Cadence module or test
        import _hermetic  # noqa: E402

        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        for mod_name in modules:
            suite.addTests(loader.loadTestsFromName(mod_name))
        if run_network_guard:
            suite.addTests(loader.loadTestsFromName("test_zz_network_guard"))

        buf = io.StringIO()
        runner = unittest.TextTestRunner(stream=buf, verbosity=verbosity)
        result = runner.run(suite)

        blocked = list(_hermetic.BLOCKED)
        output = buf.getvalue()
        errors = len(result.errors)
        if blocked:
            errors += 1
            output += f"\nERROR: Hermetic network guard blocked {len(blocked)} host(s): {blocked}\n"

        failures = len(result.failures)
        skipped = len(result.skipped)
        failure_output = output if (failures or errors) else ""
        return (result.testsRun, failures, errors, skipped, time.monotonic() - t0, failure_output)
    finally:
        shutil.rmtree(app_support_dir, ignore_errors=True)


def discover_test_modules() -> List[str]:
    """Returns sorted test_* module names excluding bootstrap/network-guard sentinels."""
    names: List[str] = []
    for entry in sorted(os.listdir(TESTS_DIR)):
        if not (entry.startswith("test_") and entry.endswith(".py")):
            continue
        mod = entry[:-3]
        if mod in ("test_00_hermetic_bootstrap", "test_zz_network_guard"):
            continue
        names.append(mod)
    return names


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Cadence Python unit tests in parallel.")
    parser.add_argument("-q", "--quiet", action="store_true", help="Minimal output")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose worker output")
    default_workers = int(os.environ.get("CADENCE_TEST_WORKERS", "") or min(os.cpu_count() or 4, 8))
    parser.add_argument("--workers", type=int, default=max(1, default_workers), help="Worker processes")
    args = parser.parse_args()

    verbosity = 0 if args.quiet else (2 if args.verbose else 1)
    modules = discover_test_modules()
    workers = max(1, min(args.workers, len(modules) or 1))
    shards: List[List[str]] = [[] for _ in range(workers)]
    for idx, mod in enumerate(modules):
        shards[idx % workers].append(mod)

    t0 = time.monotonic()
    total_run = total_fail = total_err = total_skip = 0
    failure_outputs: List[str] = []

    with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(_run_shard, shard, idx == 0, verbosity)
            for idx, shard in enumerate(shards)
            if shard or idx == 0
        ]
        for fut in concurrent.futures.as_completed(futures):
            run_n, fail_n, err_n, skip_n, _, out = fut.result()
            total_run += run_n
            total_fail += fail_n
            total_err += err_n
            total_skip += skip_n
            if out:
                failure_outputs.append(out)

    elapsed = time.monotonic() - t0
    for out in failure_outputs:
        sys.stderr.write(out)
        if not out.endswith("\n"):
            sys.stderr.write("\n")

    ok = (total_fail == 0 and total_err == 0)
    status = "OK" if ok else f"FAILED (failures={total_fail}, errors={total_err})"
    skip_note = f", skipped={total_skip}" if total_skip else ""
    print(f"Ran {total_run} tests in {elapsed:.2f}s ({workers} workers{skip_note}) — {status}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
