"""Live model catalog: provider listing filters, merge/sort, cache, offline fallback, routing by id (no network)."""
import os
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

import config
from dj import model_catalog as mc

GEMINI = {"models": [
    {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-2.5-flash-preview-05-20", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-embedding-001", "supportedGenerationMethods": ["embedContent"]},
    {"name": "models/gemini-3.5-flash-tts", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.9-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemma-3-27b", "supportedGenerationMethods": ["generateContent"]},
]}
OPENAI = {"data": [{"id": i} for i in ("gpt-4o", "gpt-4o-2024-08-06", "gpt-4o-mini", "gpt-4o-realtime-preview", "text-embedding-3-small",
                                         "whisper-1", "o3", "o3-pro", "o3-mini", "gpt-5", "gpt-5-mini", "gpt-5-nano", "gpt-5-pro",
                                         "gpt-5.4-mini", "gpt-6.1-terra", "gpt-5-codex", "dall-e-3", "chatgpt-4o-latest")]}
ANTHROPIC = {"data": [{"id": i} for i in ("claude-sonnet-5-5", "claude-haiku-5-5", "claude-opus-5-5", "claude-opus-6")]}


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class CatalogBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.calls = []

        def fake_http(url, headers=None, timeout=8.0):
            self.calls.append(url)
            if "generativelanguage" in url:
                return GEMINI
            if "openai" in url:
                return OPENAI
            return ANTHROPIC

        for p in (patch.object(config, "APP_SUPPORT_CACHE_DIR", self.tmp.name), patch.object(mc, "_http_json", side_effect=fake_http),
                  patch.object(mc, "enabled_providers", return_value={"gemini": "g", "openai": "o", "anthropic": "a"})):
            p.start()
            self.addCleanup(p.stop)


class TestListers(CatalogBase):
    def test_gemini_keeps_chat_models_only(self):
        self.assertEqual(mc._gemini_models("k"), ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.9-flash"])

    def test_openai_drops_audio_embedding_dated_and_codex(self):
        self.assertEqual(mc._openai_models("k"), ["chatgpt-4o-latest", "gpt-4o", "gpt-4o-mini", "gpt-5.4-mini", "gpt-6.1-terra"])

    def test_anthropic_lists_claude_models(self):
        self.assertEqual(mc._anthropic_models("k"), ["claude-haiku-5-5", "claude-opus-5-5", "claude-opus-6", "claude-sonnet-5-5"])


class TestCatalog(CatalogBase):
    def test_merges_providers_marks_benchmarked_and_features_the_newest_untested(self):
        cat = mc.catalog()
        by_id = {m["id"]: m for m in cat["models"]}
        self.assertEqual(cat["providers"], ["gemini", "openai", "anthropic"])
        self.assertEqual(by_id["gemini-3.5-flash"]["verdict"], "recommended")
        self.assertEqual(by_id["gemini-3.5-flash-lite"]["verdict"], "short_mixes")
        self.assertEqual(by_id["claude-opus-6"]["verdict"], "untested")
        self.assertTrue(by_id["claude-opus-6"]["featured"])
        self.assertTrue(by_id["gemini-3.9-flash"]["featured"])
        self.assertEqual(by_id["claude-haiku-5-5"]["label"], "Claude Haiku 5.5")
        self.assertEqual(by_id["gpt-4o-mini"]["label"], "GPT-4o Mini")
        order = [m["id"] for m in cat["models"] if m["provider"] == "gemini"]
        self.assertEqual(order[0], "gemini-3.5-flash")        # recommended first

    def test_only_providers_with_keys_appear(self):
        with patch.object(mc, "enabled_providers", return_value={"anthropic": "a"}):
            cat = mc.catalog()
        self.assertEqual({m["provider"] for m in cat["models"]}, {"anthropic"})
        self.assertEqual(cat["providers"], ["anthropic"])

    def test_cache_is_used_until_refresh(self):
        mc.catalog()
        n = len(self.calls)
        mc.catalog()
        self.assertEqual(len(self.calls), n)
        mc.catalog(refresh=True)
        self.assertGreater(len(self.calls), n)

    def test_offline_provider_falls_back_to_last_good_list_then_known_models(self):
        mc.catalog()
        with patch.object(mc, "_http_json", side_effect=urllib.error.URLError("offline")):
            cat = mc.catalog(refresh=True)
            self.assertIn("gemini", cat["errors"])
            self.assertIn("gemini-3.9-flash", {m["id"] for m in cat["models"]})   # last good list
        os.remove(os.path.join(self.tmp.name, "model_catalog.json"))
        with patch.object(mc, "_http_json", side_effect=urllib.error.URLError("offline")):
            ids = {m["id"] for m in mc.catalog()["models"]}
        self.assertIn("gemini-3.5-flash", ids)                                     # known models: never an empty menu
        self.assertIn("claude-sonnet-5-5", ids)

    def test_save_user_benchmark_overrides_untested_model(self):
        mc.catalog()
        mc.save_user_benchmark("gemini-3.9-flash", "41 picks • 61m • 6.2s", "~0.4¢/mix", "good")
        cat = mc.catalog()
        m = next(x for x in cat["models"] if x["id"] == "gemini-3.9-flash")
        self.assertEqual(m["verdict"], "good")
        self.assertEqual(m["cost"], "~0.4¢/mix")
        self.assertIn("41 picks", m["tagline"])

    def test_caution_and_short_mixes_models_always_carry_caution_label(self):
        import json
        import benchmark_llm_curation as bmk

        cat = mc.catalog()
        by_id = {m["id"]: m for m in cat["models"]}
        self.assertTrue(by_id["gemini-3.5-flash-lite"]["tagline"].startswith("Caution • "))
        self.assertTrue(by_id["gpt-4o"]["tagline"].startswith("Caution • "))

        # Legacy cached user benchmark without a Caution prefix gets normalized cleanly (without double prefix)
        cache_path = mc._cache_path()
        with open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        data["user_benchmarks"] = {
            "gemini-4-hydrogen": {"tagline": "Jumps across movement sections • ~18s", "cost": "~0.21¢/mix", "verdict": "caution", "at": 1},
            "gemini-3.9-flash": {"tagline": "Caution • Already prefixed", "cost": "~0.2¢/mix", "verdict": "caution", "at": 1},
        }
        data["lists"]["gemini"]["ids"].extend(["gemini-4-hydrogen", "gemini-3.9-flash"])
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        by_id2 = {m["id"]: m for m in mc.catalog()["models"]}
        self.assertEqual(by_id2["gemini-4-hydrogen"]["tagline"], "Caution • Jumps across movement sections • ~18s")
        self.assertEqual(by_id2["gemini-3.9-flash"]["tagline"], "Caution • Already prefixed")

        t_caut, _, v_caut = bmk.format_benchmark_annotation({"status": "ok", "verdict": "caution", "elapsed_s": 18, "section_monotonic": 0.5, "cost_cents": 0.21})
        self.assertEqual(v_caut, "caution")
        self.assertTrue(t_caut.startswith("Caution • "))
        t_short, _, v_short = bmk.format_benchmark_annotation({"status": "ok", "verdict": "short_mixes", "elapsed_s": 9, "valid_tracks": 10})
        self.assertEqual(v_short, "short_mixes")
        self.assertTrue(t_short.startswith("Caution • "))
        t_err, _, v_err = bmk.format_benchmark_annotation({"status": "error", "error": "timeout"})
        self.assertEqual(v_err, "caution")
        self.assertTrue(t_err.startswith("Caution • "))


class TestRouting(unittest.TestCase):
    def test_provider_of_model_ids(self):
        for model, provider in (("claude-haiku-5-5", "anthropic"), ("gemini-3.5-flash", "gemini"), ("gpt-4o", "openai"),
                                ("o3-mini", "openai"), ("o3", "openai"), ("chatgpt-4o-latest", "openai"), ("local", ""), ("default", "")):
            self.assertEqual(mc.provider_of(model), provider, model)

    def test_orchestrator_routes_any_listed_model_by_id(self):
        import inspect
        from pulse import orchestrator
        src = inspect.getsource(orchestrator.generate_daily_pulse)
        self.assertIn("model_catalog.provider_of(pulse_model)", src)
        self.assertNotIn('"gpt" in pulse_model', src)

    def test_labels(self):
        self.assertEqual(mc._label("gemini-3.5-flash-lite"), "Gemini 3.5 Flash Lite")
        self.assertEqual(mc._label("claude-sonnet-5-5"), "Claude Sonnet 5.5")
        self.assertEqual(mc._label("o3-mini"), "O3 Mini")


class TestBenchmarkSingleModel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p1 = patch.object(config, "APP_SUPPORT_CACHE_DIR", self.tmp.name)
        p2 = patch.object(config, "GEMINI_API_KEY", "test-gemini-key")
        p1.start()
        p2.start()
        self.addCleanup(p1.stop)
        self.addCleanup(p2.stop)

    def test_benchmark_gemini_success_saves_to_catalog(self):
        import benchmark_llm_curation as bmk

        fake_gemini_output = {
            "playlist_title": "[Cadence AI] - Morning Awakening",
            "dj_rationale": "Energizing progression across acoustic textures.",
            "target_phases": [
                {"phase_name": "flow", "rating_key": 90000 + i, "reason": f"Track {i}"}
                for i in range(1, 17)
            ],
        }

        with patch("dj.llm_clients.call_gemini_generate", return_value=(fake_gemini_output, "gemini-3.5-flash")):
            res = bmk.benchmark_single_model_and_save("gemini-3.5-flash", duration_minutes=60)

        self.assertTrue(res["success"], res.get("error"))
        self.assertEqual(res["model"], "gemini-3.5-flash")
        self.assertIn("Benchmarked", res["tagline"])
        self.assertTrue(res["catalog"]["success"])

    def test_benchmark_reports_error_when_missing_api_key(self):
        import benchmark_llm_curation as bmk

        with patch.object(config, "get_config", return_value=""):
            res = bmk.benchmark_single_model_and_save("gemini-3.5-flash", duration_minutes=60)

        self.assertFalse(res["success"])
        self.assertIn("GEMINI_API_KEY", res["error"])

    def test_gemini_thinking_config(self):
        from dj.llm_clients import _gemini_thinking_config
        self.assertEqual(_gemini_thinking_config("gemini-3.8-flash"), {"thinkingLevel": "LOW"})
        self.assertEqual(_gemini_thinking_config("gemini-3.5-flash"), {"thinkingLevel": "LOW"})
        self.assertEqual(_gemini_thinking_config("gemini-3.5-flash-lite"), {"thinkingLevel": "MINIMAL"})
        self.assertIsNone(_gemini_thinking_config("gemini-2.5-flash"))

    def test_call_gemini_generate_retries_503_overload(self):
        from dj.llm_clients import call_gemini_generate
        import io, json

        calls = []
        statuses = []
        def fake_urlopen(req, timeout=120):
            calls.append(req.full_url)
            if len(calls) < 2:
                fp = io.BytesIO(b'{"error":{"code":503,"message":"high demand"}}')
                raise urllib.error.HTTPError(req.full_url, 503, "Service Unavailable", {}, fp)
            resp = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}], "usageMetadata": {}}).encode())
            resp.read = resp.getvalue
            return resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            raw, model = call_gemini_generate(
                ["gemini-3.8-flash"],
                {"generationConfig": {"responseMimeType": "application/json"}},
                key="test-key",
                status_callback=statuses.append,
            )
        self.assertEqual(raw, {"ok": True})
        self.assertEqual(model, "gemini-3.8-flash")
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(any("503" in s for s in statuses))

    def test_call_gemini_generate_timeout_fails_over(self):
        from dj.llm_clients import call_gemini_generate
        import io, json, socket

        calls = []
        def fake_urlopen(req, timeout=120):
            calls.append(req.full_url)
            if "gemini-3.8-flash" in req.full_url:
                raise socket.timeout("timed out")
            resp = io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": "{\"fallback\": true}"}]}}], "usageMetadata": {}}).encode())
            resp.read = resp.getvalue
            return resp

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            raw, model = call_gemini_generate(
                ["gemini-3.8-flash", "gemini-3.5-flash-lite"],
                {"generationConfig": {"responseMimeType": "application/json"}},
                key="test-key",
            )
        self.assertEqual(raw, {"fallback": True})
        self.assertEqual(model, "gemini-3.5-flash-lite")
        # Retries the timed out model once before falling back
        self.assertEqual(sum(1 for u in calls if "gemini-3.8-flash" in u), 2)


if __name__ == "__main__":
    unittest.main()
