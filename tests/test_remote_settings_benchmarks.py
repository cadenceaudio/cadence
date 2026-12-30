import io
import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from commands import cli_settings  # noqa: E402
from dj import model_benchmark, model_catalog  # noqa: E402
from web import companion_events, companion_routes  # noqa: E402


class RemoteSettingsAndBenchmarkTests(unittest.TestCase):
    def setUp(self):
        companion_events.reset_for_tests()

    def test_benchmark_single_model_without_tools_on_sys_path(self):
        # Simulate bundled Mac Host / Docker environment where tools/ is not shipped.
        cleaned_path = [p for p in sys.path if not p.endswith("/tools") and not p.endswith("\\tools")]
        fake_ctx = {"candidates": [{"rating_key": 1}], "expected_tracks": 16}
        fake_res = {
            "status": "ok",
            "elapsed_s": 4.2,
            "section_monotonic": 1.0,
            "valid_tracks": 16,
            "score": 92,
            "verdict": "ok",
            "cost_cents": 0.4,
            "error": "",
        }
        with mock.patch.object(sys, "path", cleaned_path), \
             mock.patch.object(model_benchmark, "write_benchmark_progress"), \
             mock.patch.object(model_benchmark, "build_shared_prompt_context", return_value=fake_ctx), \
             mock.patch.object(model_benchmark, "run_one_model", return_value=fake_res):
            out = model_benchmark.benchmark_single_model_and_save("gemini-3.5-flash")

        self.assertTrue(out["success"])
        self.assertEqual(out["verdict"], "ok")
        self.assertIn("exact movement order", out["tagline"])

        cache_file = model_catalog._cache_path()
        self.assertTrue(os.path.exists(cache_file))
        with open(cache_file, "r", encoding="utf-8") as fh:
            saved = json.load(fh)
        ub = saved.get("user_benchmarks", {})
        self.assertIn("gemini-3.5-flash", ub)
        self.assertEqual(ub["gemini-3.5-flash"]["verdict"], "ok")

    def test_cli_settings_run_benchmark_model_uses_src_module(self):
        args = SimpleNamespace(benchmark_model="gpt-5.4-mini")
        buf = io.StringIO()
        with mock.patch.object(model_benchmark, "benchmark_single_model_and_save", return_value={"success": True, "model": "gpt-5.4-mini"}) as m_bench, \
             mock.patch("sys.stdout", buf):
            handled = cli_settings.run_benchmark_model(args)
        self.assertTrue(handled)
        m_bench.assert_called_once_with("gpt-5.4-mini")
        self.assertTrue(json.loads(buf.getvalue())["success"])

    def test_companion_rpc_publishes_sse_on_settings_and_benchmark(self):
        class _DummyHandler:
            command = "POST"
            headers = {"Authorization": "Bearer tok", "Content-Length": "0"}
            rfile = io.BytesIO(b"")
            def __init__(self, body_bytes):
                self.headers = {"Authorization": "Bearer tok", "Content-Length": str(len(body_bytes))}
                self.rfile = io.BytesIO(body_bytes)
                self.responses = []
            def _log(self, *a, **kw):
                pass
            def _json(self, code, payload):
                self.responses.append((code, payload))

        cfg = {"host_mode": True, "companion_enabled": True}
        dev = {"id": "dev-1", "name": "Laptop"}
        throttle = SimpleNamespace(ok=lambda *a: None)
        with mock.patch.object(companion_routes, "is_transport_secure", return_value=True), \
             mock.patch.object(companion_routes.companion_devices, "verify", return_value=dev), \
             mock.patch.object(companion_routes, "_run_rpc", return_value={"success": True, "exit_code": 0, "stdout": "{}", "stderr": "", "duration_ms": 5}), \
             mock.patch.object(companion_routes.read_cache, "clear") as m_clear:
            h1 = _DummyHandler(json.dumps({"argv": ["--set-env-batch"]}).encode("utf-8"))
            companion_routes.handle_companion(h1, "companion/rpc", SimpleNamespace(query=""), cfg, "127.0.0.1", "127.0.0.1", "", throttle, lambda: {})
            h2 = _DummyHandler(json.dumps({"argv": ["--benchmark-model", "gemini-3.5-flash"]}).encode("utf-8"))
            companion_routes.handle_companion(h2, "companion/rpc", SimpleNamespace(query=""), cfg, "127.0.0.1", "127.0.0.1", "", throttle, lambda: {})

        self.assertEqual(m_clear.call_count, 2)
        events = companion_events.recent_since(0)
        self.assertEqual([e["kind"] for e in events], ["settings_updated", "model_catalog_updated"])
