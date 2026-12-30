"""
tests/test_anthropic_provider.py
Claude (Anthropic Messages API) as a third curator: client payloads, provider selection,
ledger pricing, and engine shootout routing. No network: urlopen and engine calls are mocked.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ai_dj
from dj import anthropic_client, providers
from dj.engine import generate_dj_candidates
from dj.ledger import estimate_cost_usd

POOL = [
    {"rating_key": 201, "title": "Track Alpha", "artist": "Artist 1", "duration_ms": 180000, "genres": '["Electronic"]', "moods": '["Hypnotic"]'},
    {"rating_key": 202, "title": "Track Beta", "artist": "Artist 2", "duration_ms": 200000, "genres": '["Electronic"]', "moods": '["Focus"]'},
    {"rating_key": 203, "title": "Track Gamma", "artist": "Artist 3", "duration_ms": 210000, "genres": '["Electronic"]', "moods": '["Drive"]'},
]


def _resp(body):
    r = MagicMock()
    r.read.return_value = json.dumps(body).encode("utf-8")
    r.headers = {}
    r.__enter__.return_value = r
    r.__exit__.return_value = False
    return r


def _raw(title, keys):
    return {
        "playlist_title": title,
        "dj_rationale": "Because.",
        "target_phases": [{"phase_name": "flow", "rating_key": k, "reason": "fit"} for k in keys],
    }


class TestProviderSelection(unittest.TestCase):
    KEYS = {"gemini": "g", "openai": "o", "anthropic": "a"}

    def test_model_to_provider_and_label(self):
        self.assertEqual(providers.provider_of_model("claude-sonnet-5-5"), "anthropic")
        self.assertEqual(providers.provider_of_model("gemini-3.5-flash"), "gemini")
        self.assertEqual(providers.provider_of_model("gpt-4o-mini"), "openai")
        self.assertEqual(providers.provider_label("claude-haiku-5-5"), "Claude")
        self.assertEqual(providers.provider_label("anthropic"), "Claude")

    def test_default_comes_first_and_missing_keys_are_skipped(self):
        self.assertEqual(providers.provider_order("anthropic", self.KEYS), ["anthropic", "gemini", "openai"])
        self.assertEqual(providers.provider_order("openai", {"gemini": "g", "anthropic": "a"}), ["gemini", "anthropic"])
        self.assertEqual(providers.provider_order("smart_local", self.KEYS)[0], "gemini")

    def test_shootout_queries_at_most_two(self):
        self.assertEqual(providers.shootout_pair("gemini", self.KEYS), ("gemini", "openai"))
        self.assertEqual(providers.shootout_pair("anthropic", self.KEYS), ("anthropic", "gemini"))
        self.assertEqual(providers.shootout_pair("gemini", self.KEYS, partner="anthropic"), ("gemini", "anthropic"))
        # a partner equal to the default or not enabled is ignored
        self.assertEqual(providers.shootout_pair("gemini", self.KEYS, partner="gemini"), ("gemini", "openai"))
        self.assertIsNone(providers.shootout_pair("gemini", {"gemini": "g"}))

    def test_judge_prefers_neutral_third_provider(self):
        pair = ("gemini", "anthropic")
        self.assertEqual(providers.pick_judge(pair, self.KEYS), ("openai", "o"))
        two = {"gemini": "g", "anthropic": "a"}
        self.assertEqual(providers.pick_judge(pair, two, active="anthropic"), ("anthropic", "a"))


class TestAnthropicClient(unittest.TestCase):
    def test_payload_has_schema_no_sampling_params_and_parses_after_thinking_block(self):
        captured = []
        body = {
            "content": [
                {"type": "thinking", "thinking": ""},
                {"type": "text", "text": json.dumps(_raw("[AI] Claude", [201]))},
            ],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }

        def fake_urlopen(req, timeout=None):
            captured.append((req, json.loads(req.data.decode("utf-8"))))
            return _resp(body)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen), \
                patch("dj.anthropic_client.record_llm_usage") as rec:
            data, model = anthropic_client.call_anthropic_messages("System", "Query", key="sk-ant-test")

        self.assertEqual(model, "claude-sonnet-5-5")
        self.assertEqual(data["playlist_title"], "[AI] Claude")
        req, payload = captured[0]
        self.assertEqual(req.get_header("X-api-key"), "sk-ant-test")
        self.assertEqual(req.get_header("Anthropic-version"), "2023-06-01")
        for banned in ("temperature", "top_p", "top_k", "thinking", "tool_choice"):
            self.assertNotIn(banned, payload)
        self.assertEqual(payload["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(payload["output_config"]["format"]["schema"]["required"][0], "playlist_title")
        self.assertIn("max_tokens", payload)
        self.assertIsInstance(payload["system"], list)
        self.assertEqual(payload["system"][0]["text"], "System")
        self.assertEqual(payload["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertEqual(rec.call_args.kwargs["provider"], "anthropic")
        self.assertEqual(rec.call_args.kwargs["prompt_tokens"], 100)

    def test_refusal_and_missing_key_return_none(self):
        body = {"content": [], "stop_reason": "refusal", "usage": {}}
        with patch("urllib.request.urlopen", return_value=_resp(body)), \
                patch("dj.anthropic_client.record_llm_usage"):
            self.assertEqual(anthropic_client.call_anthropic_messages("s", "q", key="k"), (None, None))
        with patch("dj.anthropic_client.get_config", return_value=""):
            self.assertEqual(anthropic_client.call_anthropic_messages("s", "q"), (None, None))

    def test_connection_test_reports_success_and_http_errors(self):
        ok = {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}
        with patch("urllib.request.urlopen", return_value=_resp(ok)), patch("dj.anthropic_client.record_llm_usage"):
            res = anthropic_client.test_anthropic_connection(key="k", model="claude-haiku-5-5")
        self.assertTrue(res["success"])
        self.assertEqual(res["provider"], "anthropic")
        self.assertFalse(anthropic_client.test_anthropic_connection(key="  ")["success"])

    def test_claude_pricing_is_known(self):
        self.assertAlmostEqual(estimate_cost_usd("claude-sonnet-5-5", 1_000_000, 1_000_000), 12.0)
        self.assertAlmostEqual(estimate_cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000), 0.6)


class TestEngineShootoutRouting(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.orig = (ai_dj.HISTORY_FILE, ai_dj.AI_USAGE_LEDGER_JSON)
        ai_dj.HISTORY_FILE = os.path.join(self.dir, "ai_dj_history.json")
        ai_dj.AI_USAGE_LEDGER_JSON = os.path.join(self.dir, "ai_usage_ledger.json")

    def tearDown(self):
        ai_dj.HISTORY_FILE, ai_dj.AI_USAGE_LEDGER_JSON = self.orig
        shutil.rmtree(self.dir, ignore_errors=True)

    def _run(self, config_map, **kwargs):
        def fake_config(key, default=None):
            return config_map.get(key, default)

        with patch("dj.engine.library_db.query_candidate_pool", return_value=POOL), \
                patch("dj.engine.call_gemini_generate", return_value=(_raw("[AI] G", [201, 202]), "gemini-3.5-flash")) as g, \
                patch("dj.engine.call_openai_chat", return_value=(_raw("[AI] O", [202, 203]), "gpt-4o-mini")) as o, \
                patch("dj.engine.call_anthropic_messages", return_value=(_raw("[AI] C", [201, 203]), "claude-sonnet-5-5")) as c, \
                patch("dj.engine._generate_ab_comparison_summary", return_value="• **The Trade-off**: x") as j, \
                patch("dj.engine.get_config", side_effect=fake_config):
            env = generate_dj_candidates(prompt="Deep electronic", duration_minutes=15, **kwargs)
        return env, g, o, c, j

    def test_gemini_default_with_claude_partner_queries_only_two(self):
        cfg = {"GEMINI_API_KEY": "g", "OPENAI_API_KEY": "o", "ANTHROPIC_API_KEY": "a", "AI_SHOOTOUT_PARTNER": "anthropic"}
        env, g, o, c, j = self._run(cfg, compare_dual=True)
        self.assertEqual(env.candidate_a.provider, "gemini")
        self.assertEqual(env.candidate_b.provider, "anthropic")
        self.assertEqual(env.candidate_b.model_id, "claude-sonnet-5-5")
        self.assertTrue(g.called and c.called)
        self.assertFalse(o.called)
        # neutral third provider (OpenAI) judges
        self.assertEqual(j.call_args.kwargs["judge"][0], "openai")
        self.assertEqual(env.judge_evaluation.judge_model, "openai")

    def test_claude_as_default_runs_first_and_fails_over(self):
        cfg = {"GEMINI_API_KEY": "g", "ANTHROPIC_API_KEY": "a", "AI_PROVIDER": "anthropic"}
        env, g, o, c, _ = self._run(cfg)
        self.assertEqual(env.candidate_a.provider, "anthropic")
        self.assertTrue(c.called)
        self.assertFalse(g.called)

    def test_claude_failure_falls_over_to_next_enabled_provider(self):
        cfg = {"GEMINI_API_KEY": "g", "ANTHROPIC_API_KEY": "a", "AI_PROVIDER": "anthropic"}
        with patch("dj.engine.library_db.query_candidate_pool", return_value=POOL), \
                patch("dj.engine.call_gemini_generate", return_value=(_raw("[AI] G", [201, 202]), "gemini-3.5-flash")) as g, \
                patch("dj.engine.call_anthropic_messages", return_value=(None, None)) as c, \
                patch("dj.engine.get_config", side_effect=lambda k, d=None: cfg.get(k, d)):
            env = generate_dj_candidates(prompt="Deep electronic", duration_minutes=15)
        self.assertTrue(c.called and g.called)
        self.assertEqual(env.candidate_a.provider, "gemini")


if __name__ == "__main__":
    unittest.main()
