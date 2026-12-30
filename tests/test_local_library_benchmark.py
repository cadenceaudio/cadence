import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import lmstudio_lifecycle, local_library_benchmark  # noqa: E402


class _DummyHTTPResp:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class TestLMStudioLifecycleAndLibraryBenchmark(unittest.TestCase):
    def setUp(self):
        lmstudio_lifecycle.reset_capability_cache()

    def test_capability_aware_reasoning_mapping(self):
        v1_payload = {
            "models": [
                {
                    "key": "google/gemma-4-26b-a4b-qat",
                    "type": "llm",
                    "capabilities": {"reasoning": {"allowed_options": ["off", "on"], "default": "on"}},
                },
                {
                    "key": "openai/gpt-oss-20b",
                    "type": "llm",
                    "capabilities": {"reasoning": {"allowed_options": ["low", "medium", "high"], "default": "low"}},
                },
                {
                    "key": "qwen/qwen3-next-80b",
                    "type": "llm",
                    "capabilities": {"vision": False, "trained_for_tool_use": True},
                },
                {
                    "key": "qwen/qwen4-35b-a3b",
                    "type": "llm",
                    "capabilities": {"reasoning": {"allowed_options": ["off", "low", "high"], "default": "high"}},
                },
                {
                    "key": "text-embedding-nomic",
                    "type": "embedding",
                },
            ]
        }
        with mock.patch("dj.lmstudio_lifecycle.tls_policy.urlopen", return_value=_DummyHTTPResp(v1_payload)):
            models = lmstudio_lifecycle.fetch_v1_models(base_url="http://127.0.0.1:1234/v1")

        self.assertEqual(len(models), 4)
        # Binary-toggle Gemma 4 maps requested "low" -> "off"
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("google/gemma-4-26b-a4b-qat", "low", base_url="http://127.0.0.1:1234/v1"),
            "off",
        )
        # GPT-OSS has no "off", so requested "off" -> "low"
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("openai/gpt-oss-20b", "off", base_url="http://127.0.0.1:1234/v1"),
            "low",
        )
        # Non-thinking Qwen3-Next omits reasoning fields -> "default"
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("qwen/qwen3-next-80b", "low", base_url="http://127.0.0.1:1234/v1"),
            "default",
        )
        # Full-range Qwen4 keeps "low", "medium", "high", and "off"
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("qwen/qwen4-35b-a3b", "low", base_url="http://127.0.0.1:1234/v1"),
            "low",
        )
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("qwen/qwen4-35b-a3b", "medium", base_url="http://127.0.0.1:1234/v1"),
            "high",
        )
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("qwen/qwen4-35b-a3b", "high", base_url="http://127.0.0.1:1234/v1"),
            "high",
        )
        # Binary-toggle Gemma 4 maps requested "high" -> "on"
        self.assertEqual(
            lmstudio_lifecycle.resolve_model_reasoning_effort("google/gemma-4-26b-a4b-qat", "high", base_url="http://127.0.0.1:1234/v1"),
            "on",
        )
        # Read-only get_loaded_local_models returns only loaded instances without JIT loading
        with mock.patch("dj.lmstudio_lifecycle.tls_policy.urlopen", return_value=_DummyHTTPResp(v1_payload)):
            self.assertEqual(lmstudio_lifecycle.get_loaded_local_models(base_url="http://127.0.0.1:1234/v1"), [])
        loaded_payload = {
            "models": [
                {"key": "qwen/qwen4-35b-a3b", "type": "llm", "loaded_instances": [{"id": "qwen/qwen4-35b-a3b"}]},
                {"key": "google/gemma-4-26b-a4b-qat", "type": "llm", "loaded_instances": []},
            ]
        }
        with mock.patch("dj.lmstudio_lifecycle.tls_policy.urlopen", return_value=_DummyHTTPResp(loaded_payload)):
            self.assertEqual(
                lmstudio_lifecycle.get_loaded_local_models(base_url="http://127.0.0.1:1234/v1"),
                ["qwen/qwen4-35b-a3b"],
            )

    def test_benchmark_local_library_snapshots_unloads_loads_tests_and_restores(self):
        events = []
        v1_models = [
            {"key": "model/a", "loaded_instances": [{"id": "inst-a", "config": {"context_length": 32768}}]},
            {"key": "model/b", "loaded_instances": []},
        ]
        snapshot = [{"model": "model/a", "instance_id": "inst-a", "config": {"context_length": 32768}}]

        def fake_load(mkey, **kw):
            events.append(("load", mkey, kw.get("context_length")))
            return f"inst-{mkey}"

        def fake_unload(iid, **kw):
            events.append(("unload", iid))
            return True

        def fake_bench(mkey, **kw):
            events.append(("bench", mkey))
            if mkey == "model/b":
                raise RuntimeError("simulated OOM")
            return {"success": True, "verdict": "ok", "tagline": "Benchmarked"}

        def fake_restore(snap, **kw):
            events.append(("restore", [s["model"] for s in snap]))
            return [s["model"] for s in snap]

        with mock.patch("dj.local_llm_client.is_local_llm_enabled", return_value=True), \
             mock.patch("dj.local_llm_client.local_llm_base_url", return_value="http://127.0.0.1:1234/v1"), \
             mock.patch("dj.local_llm_client.local_llm_api_key", return_value=""), \
             mock.patch("dj.lmstudio_lifecycle.fetch_v1_models", return_value=v1_models), \
             mock.patch("dj.lmstudio_lifecycle.snapshot_loaded_instances", return_value=snapshot), \
             mock.patch("dj.lmstudio_lifecycle.load_model", side_effect=fake_load), \
             mock.patch("dj.lmstudio_lifecycle.unload_model", side_effect=fake_unload), \
             mock.patch("dj.lmstudio_lifecycle.restore_loaded_instances", side_effect=fake_restore), \
             mock.patch("dj.model_benchmark.benchmark_single_model_and_save", side_effect=fake_bench), \
             mock.patch("dj.local_library_benchmark.write_benchmark_progress"), \
             mock.patch("dj.model_catalog.catalog", return_value={"models": {"local": []}}):
            out = local_library_benchmark.benchmark_local_library(only_untested=False)

        self.assertTrue(out["success"])
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["passed"], 1)
        self.assertEqual(out["failed"], 1)
        self.assertEqual(out["restored"], ["model/a"])
        self.assertEqual(
            events,
            [
                ("unload", "inst-a"),
                ("load", "model/a", 32768),
                ("bench", "model/a"),
                ("unload", "inst-model/a"),
                ("load", "model/b", 32768),
                ("bench", "model/b"),
                ("unload", "inst-model/b"),
                ("restore", ["model/a"]),
            ],
        )

    def test_benchmark_local_library_only_untested_with_real_catalog_list_shape(self):
        events = []
        v1_models = [
            {"key": "model/a", "loaded_instances": []},
            {"key": "model/b", "loaded_instances": []},
        ]
        real_catalog = {
            "models": [
                {"provider": "local", "id": "model/a", "verdict": "ok"},
                {"provider": "local", "id": "model/b", "verdict": "untested"},
            ]
        }

        def fake_load(mkey, **kw):
            events.append(("load", mkey))
            return f"inst-{mkey}"

        def fake_bench(mkey, **kw):
            events.append(("bench", mkey))
            return {"success": True, "verdict": "ok", "tagline": "Benchmarked"}

        with mock.patch("dj.local_llm_client.is_local_llm_enabled", return_value=True), \
             mock.patch("dj.local_llm_client.local_llm_base_url", return_value="http://127.0.0.1:1234/v1"), \
             mock.patch("dj.local_llm_client.local_llm_api_key", return_value=""), \
             mock.patch("dj.lmstudio_lifecycle.fetch_v1_models", return_value=v1_models), \
             mock.patch("dj.lmstudio_lifecycle.snapshot_loaded_instances", return_value=[]), \
             mock.patch("dj.lmstudio_lifecycle.load_model", side_effect=fake_load), \
             mock.patch("dj.lmstudio_lifecycle.unload_model", return_value=True), \
             mock.patch("dj.model_benchmark.benchmark_single_model_and_save", side_effect=fake_bench), \
             mock.patch("dj.local_library_benchmark.write_benchmark_progress"), \
             mock.patch("dj.model_catalog.catalog", return_value=real_catalog):
            out = local_library_benchmark.benchmark_local_library(only_untested=True)

        self.assertTrue(out["success"])
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["passed"], 1)
        self.assertEqual(events, [("load", "model/b"), ("bench", "model/b")])

    def test_format_benchmark_annotation_reports_specific_caution_cause(self):
        from dj import model_benchmark
        t_jumps, _, _ = model_benchmark.format_benchmark_annotation({
            "provider": "local", "status": "ok", "verdict": "caution",
            "elapsed_s": 40, "section_monotonic": 0.52, "section_a_share": 0.4, "score": 60,
        })
        self.assertIn("Jumps across movement sections (mono 0.52)", t_jumps)

        t_cluster, _, _ = model_benchmark.format_benchmark_annotation({
            "provider": "local", "status": "ok", "verdict": "caution",
            "elapsed_s": 40, "section_monotonic": 0.90, "section_a_share": 0.88, "score": 65,
        })
        self.assertIn("Clusters in opening movement", t_cluster)

        t_low, _, _ = model_benchmark.format_benchmark_annotation({
            "provider": "local", "status": "ok", "verdict": "caution",
            "elapsed_s": 40, "section_monotonic": 0.90, "section_a_share": 0.40, "score": 66,
        })
        self.assertIn("Low score (66/100)", t_low)


if __name__ == "__main__":
    unittest.main()
