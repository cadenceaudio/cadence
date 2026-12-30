#!/usr/bin/env python3
"""Unit tests for Phase 2: Tier-2 Local LLM failover, $0 judge preference, and capability probes."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from unittest import mock

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_SRC_DIR = os.path.join(_REPO_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from dj import engine_pool, judge, local_task_benchmarks, model_benchmark, model_catalog, providers  # noqa: E402


class Phase2LocalLLMTests(unittest.TestCase):
    def test_attempt_local_llm_failover_succeeds_when_healthy_and_skips_when_offline(self):
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(False, "offline")):
            raw, mod, note = engine_pool.attempt_local_llm_failover("sys", "usr", False, True, False, "Cloud cap")
        self.assertIsNone(raw)
        self.assertIsNone(mod)
        self.assertIsNone(note)

        fake_raw = {"playlist_title": "Local Rescue", "target_phases": [{"rating_key": 1, "phase_name": "main", "reason": "ok"}]}
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(True, "ok")), \
             mock.patch("dj.local_llm_client.trim_catalog_user_query", side_effect=lambda q: q), \
             mock.patch("dj.local_llm_client.call_local_llm_chat", return_value=(fake_raw, "gemma-4-26b-a4b-it-mlx")):
            raw, mod, note = engine_pool.attempt_local_llm_failover("sys", "usr", False, True, False, "Cloud 429")
        self.assertEqual(raw, fake_raw)
        self.assertEqual(mod, "gemma-4-26b-a4b-it-mlx")
        self.assertIn("Local LLM (gemma-4-26b-a4b-it-mlx)", note)
        self.assertIn("Cloud 429", note)

    def test_pick_judge_honors_local_preference_and_forwards_reasoning(self):
        keys = {"gemini": "g-key", "openai": "o-key", "anthropic": "a-key", "local": "http://127.0.0.1:1234/v1"}
        self.assertEqual(providers.pick_judge(("gemini", "openai"), keys, prefer_local=False)[0], "anthropic")
        self.assertEqual(providers.pick_judge(("gemini", "openai"), keys, prefer_local=True), ("local", "http://127.0.0.1:1234/v1"))

        with mock.patch("dj.judge.get_config", return_value="medium"), \
             mock.patch("dj.local_llm_client.call_local_llm_text", return_value="Option A wins.") as m_txt:
            out = judge._judge_text("local", "http://127.0.0.1:1234/v1", "Compare A vs B", 300)
        self.assertEqual(out, "Option A wins.")
        self.assertEqual(m_txt.call_args.kwargs["reasoning_effort"], "medium")

    def test_capability_probes_all_pass_and_catch_hallucinations(self):
        responses = [
            ({"bpm_min": 80, "bpm_max": 95, "moods": ["chill"], "genres": ["jazz"], "unplayed_days": 30}, "m"),
            ({"hard_exclusions": ["rock", "country"], "named_artists": ["Nas"], "soft_vibe": "upbeat 90s hip-hop"}, "m"),
            ({"track_ids": ["101", "201", "103", "104"]}, "m"),
            ({"tracks": [{"id": "1", "energy": 0.85, "confidence": "high"}, {"id": "2", "energy": None, "confidence": "low"}]}, "m"),
        ]
        with mock.patch("dj.local_llm_client.call_local_llm_chat", side_effect=responses), \
             mock.patch("dj.local_llm_client.call_local_llm_text", return_value="Miles Davis opens with cool modal jazz before Bill Evans drifts inward."):
            res = local_task_benchmarks.run_local_capability_probes("gemma-4-26b-a4b-it-mlx")
        self.assertEqual(res["passed_count"], 5)
        self.assertEqual(res["total_count"], 5)
        self.assertEqual(res["score_pct"], 100.0)

        # Hallucinated track ID in staged_refine fails
        with mock.patch("dj.local_llm_client.call_local_llm_chat", return_value=({"track_ids": ["101", "999", "103", "104"]}, "m")):
            ok, detail = local_task_benchmarks.probe_staged_refine("gemma-4-26b-a4b-it-mlx")
        self.assertFalse(ok)
        self.assertIn("hallucinated", detail)

    def test_benchmark_single_model_and_save_persists_capabilities(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat_path = os.path.join(tmp, "model_catalog.json")
            fake_bench = {"status": "ok", "elapsed_s": 4.2, "section_monotonic": 1.0, "score": 92, "valid_tracks": 16}
            fake_caps = {"passed_count": 4, "total_count": 5, "score_pct": 80.0, "elapsed_s": 3.1, "probes": {}}
            with mock.patch("dj.model_catalog._cache_path", return_value=cat_path), \
                 mock.patch("dj.model_catalog.enabled_providers", return_value={"local": "http://127.0.0.1:1234/v1"}), \
                 mock.patch("dj.model_catalog._LISTERS", {"local": lambda _k: ["gemma-4-26b-a4b-it-mlx"]}), \
                 mock.patch("dj.model_catalog.provider_of", return_value="local"), \
                 mock.patch("dj.model_benchmark.build_shared_prompt_context", return_value={"candidates": [{"id": 1}]}), \
                 mock.patch("dj.model_benchmark.run_one_model", return_value=fake_bench), \
                 mock.patch("dj.local_task_benchmarks.run_local_capability_probes", return_value=fake_caps), \
                 mock.patch("dj.model_benchmark.write_benchmark_progress"):
                out = model_benchmark.benchmark_single_model_and_save("gemma-4-26b-a4b-it-mlx")
            self.assertTrue(out["success"])
            self.assertIn("Tasks 4/5", out["tagline"])
            with open(cat_path, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["user_benchmarks"]["gemma-4-26b-a4b-it-mlx"]["capabilities"]["passed_count"], 4)


if __name__ == "__main__":
    unittest.main()
