"""
tests/test_provider_scorecard.py
Latency tracking in the usage ledger and the measured per-provider scorecard.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import anthropic_client
from dj.ledger import get_ai_usage_summary, record_llm_usage
from dj.providers import provider_scorecard


class TestLatencyLedger(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "ledger.json")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_average_latency_per_model_and_missing_samples(self):
        record_llm_usage("anthropic", "claude-sonnet-5-5", 100, 50, latency_ms=1000, ledger_file=self.path)
        record_llm_usage("anthropic", "claude-sonnet-5-5", 100, 50, latency_ms=3000, ledger_file=self.path)
        record_llm_usage("gemini", "gemini-3.5-flash", 100, 50, ledger_file=self.path)  # no latency recorded
        models = {m["model"]: m for m in get_ai_usage_summary(ledger_file=self.path)["models"]}
        self.assertEqual(models["claude-sonnet-5-5"]["avg_latency_ms"], 2000)
        self.assertIsNone(models["gemini-3.5-flash"]["avg_latency_ms"])

    def test_old_ledger_without_latency_fields_loads(self):
        with open(self.path, "w") as f:
            json.dump({"per_model_30d": {"gpt-4o-mini": {"provider": "openai", "requests": 2, "estimated_cost_usd": 0.01}}}, f)
        models = get_ai_usage_summary(ledger_file=self.path)["models"]
        self.assertIsNone(models[0]["avg_latency_ms"])


class TestScorecard(unittest.TestCase):
    USAGE = {"models": [
        {"model": "gemini-3.5-flash", "provider": "gemini", "requests": 10, "estimated_cost_usd": 0.10, "avg_latency_ms": 1000},
        {"model": "gemini-3.5-flash-lite", "provider": "gemini", "requests": 30, "estimated_cost_usd": 0.30, "avg_latency_ms": 2000},
        {"model": "claude-sonnet-5-5", "provider": "gemini", "requests": 4, "estimated_cost_usd": 0.20, "avg_latency_ms": None},
        {"model": "claude-haiku-5-5", "provider": "anthropic", "requests": 6, "estimated_cost_usd": 0.06, "avg_latency_ms": 800},
    ]}

    def test_selected_model_filters_metrics(self):
        # Default Gemini model is gemini-3.5-flash-lite (30 requests @ $0.30 -> $0.01/call, 2000ms)
        rows = {r["provider"]: r for r in provider_scorecard(self.USAGE, {}, {"gemini": "gemini-3.5-flash-lite", "anthropic": "claude-haiku-5-5"})}
        g = rows["gemini"]
        self.assertEqual(g["default_model"], "gemini-3.5-flash-lite")
        self.assertEqual(g["requests_30d"], 30)
        self.assertAlmostEqual(g["avg_cost_per_call_usd"], 0.01)
        self.assertEqual(g["avg_latency_ms"], 2000)
        self.assertTrue(g["model_specific"])

        c = rows["anthropic"]
        self.assertEqual(c["default_model"], "claude-haiku-5-5")
        self.assertEqual(c["requests_30d"], 6)
        self.assertAlmostEqual(c["avg_cost_per_call_usd"], 0.01)
        self.assertEqual(c["avg_latency_ms"], 800)
        self.assertTrue(c["model_specific"])

    def test_fallback_when_selected_model_has_no_requests(self):
        # When selecting an uncalled model, falls back to provider-wide aggregate
        rows = {r["provider"]: r for r in provider_scorecard(self.USAGE, {}, {"gemini": "gemini-pro-future"})}
        g = rows["gemini"]
        self.assertEqual(g["default_model"], "gemini-pro-future")
        self.assertEqual(g["requests_30d"], 40)  # 10 + 30
        self.assertAlmostEqual(g["avg_cost_per_call_usd"], 0.01)  # 0.40 / 40
        self.assertEqual(g["avg_latency_ms"], 1750)  # (10*1000 + 30*2000) / 40
        self.assertFalse(g["model_specific"])

    def test_groups_by_model_not_stored_provider(self):
        # claude-* model mislabelled as "gemini" in the ledger still maps to Claude
        rows = {r["provider"]: r for r in provider_scorecard(self.USAGE, {}, {"anthropic": "claude-sonnet-5-5"})}
        c = rows["anthropic"]
        self.assertEqual(c["requests_30d"], 4)
        self.assertAlmostEqual(c["avg_cost_per_call_usd"], 0.05)
        self.assertIsNone(c["avg_latency_ms"])
        self.assertTrue(c["model_specific"])

    def test_unused_provider_has_nulls_not_division_errors(self):
        rows = {r["provider"]: r for r in provider_scorecard({"models": []}, {})}
        self.assertEqual(rows["openai"]["requests_30d"], 0)
        self.assertIsNone(rows["openai"]["avg_cost_per_call_usd"])
        self.assertIsNone(rows["openai"]["shootout_win_rate_pct"])
        self.assertEqual(rows["gemini"]["default_model"], "gemini-3.5-flash")
        self.assertTrue(rows["gemini"]["free_tier"])

    def test_shootout_wins_attributed_per_provider(self):
        telem = {"total_shootouts": 8, "gemini_wins": 2, "chatgpt_wins": 2, "claude_wins": 4}
        rows = {r["provider"]: r for r in provider_scorecard({"models": []}, telem)}
        self.assertEqual(rows["anthropic"]["shootout_wins"], 4)
        self.assertEqual(rows["anthropic"]["shootout_win_rate_pct"], 50.0)
        self.assertEqual(rows["openai"]["shootout_win_rate_pct"], 25.0)

    def test_scorecard_surfaces_billing_issue(self):
        summary = {
            "models": [],
            "live_rate_limits": {
                "gemini": {"billing_issue": True},
                "openai": {"billing_issue": False},
            },
        }
        rows = {r["provider"]: r for r in provider_scorecard(summary, {})}
        self.assertTrue(rows["gemini"]["billing_issue"])
        self.assertFalse(rows["openai"]["billing_issue"])


class TestClientPassesLatency(unittest.TestCase):
    def test_anthropic_curation_records_latency(self):
        body = {"content": [{"type": "text", "text": json.dumps({"playlist_title": "t", "dj_rationale": "r", "target_phases": []})}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}}
        resp = MagicMock()
        resp.read.return_value = json.dumps(body).encode("utf-8")
        resp.headers = {}
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with patch("urllib.request.urlopen", return_value=resp), patch("dj.anthropic_client.record_llm_usage") as rec:
            anthropic_client.call_anthropic_messages("s", "q", key="k")
        self.assertIsInstance(rec.call_args.kwargs["latency_ms"], int)


if __name__ == "__main__":
    unittest.main()
