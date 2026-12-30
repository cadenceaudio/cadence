"""Unit tests for the Gemini failure-reason plumbing in dj.llm_clients (used so a failed discovery/curation
reports a real cause instead of a generic message)."""
import socket
import sys
import os
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import llm_clients


class GeminiFailureDetailTests(unittest.TestCase):
    def test_timeout_detail(self):
        with patch("dj.llm_clients.urllib.request.urlopen", side_effect=socket.timeout("timed out")):
            raw, kind, detail = llm_clients._gemini_attempt("gemini-x", {}, "key", 30, False)
        self.assertIsNone(raw)
        self.assertEqual(kind, "retryable")
        self.assertIn("timed out after 30s", detail)

    def test_rate_limit_detail(self):
        err = HTTPError("url", 429, "Too Many Requests", {}, None)
        with patch("dj.llm_clients.urllib.request.urlopen", side_effect=err), \
                patch("dj.llm_clients.record_llm_rate_limit_hit"):
            raw, kind, detail = llm_clients._gemini_attempt("gemini-x", {}, "key", 30, False)
        self.assertEqual(kind, "fatal")
        self.assertIn("rate-limited", detail)

    def test_server_error_is_retryable_with_detail(self):
        err = HTTPError("url", 503, "Unavailable", {}, None)
        with patch("dj.llm_clients.urllib.request.urlopen", side_effect=err):
            raw, kind, detail = llm_clients._gemini_attempt("gemini-x", {}, "key", 30, False)
        self.assertEqual(kind, "retryable")
        self.assertIn("HTTP 503", detail)

    def test_call_gemini_generate_collects_last_error(self):
        with patch("dj.llm_clients._gemini_attempt", return_value=(None, "fatal", "gemini-x: HTTP 402")):
            out = []
            raw, model = llm_clients.call_gemini_generate(["gemini-x", "gemini-y"], {}, "key", error_out=out)
        self.assertIsNone(raw)
        self.assertIsNone(model)
        self.assertEqual(out, ["gemini-x: HTTP 402"])

    def test_call_gemini_generate_success_reports_no_error(self):
        with patch("dj.llm_clients._gemini_attempt", return_value=({"ok": True}, "", "")):
            out = []
            raw, model = llm_clients.call_gemini_generate(["gemini-x"], {}, "key", error_out=out)
        self.assertEqual(raw, {"ok": True})
        self.assertEqual(model, "gemini-x")
        self.assertEqual(out, [])

    def test_billing_failure_and_provider_order_failover(self):
        import tempfile
        import shutil
        from dj import ledger, providers

        tmpdir = tempfile.mkdtemp()
        try:
            t_ledger = os.path.join(tmpdir, "ledger.json")
            self.assertFalse(ledger.is_provider_billing_locked("gemini", ledger_file=t_ledger))

            # Record a 402 billing issue
            ledger.record_llm_billing_failure("gemini", "gemini-3.5-flash", "Payment Required", ledger_file=t_ledger)
            self.assertTrue(ledger.is_provider_billing_locked("gemini", ledger_file=t_ledger))

            # is_gemini_free_tier_available should now return False
            ok, reason = ledger.is_gemini_free_tier_available(gemini_key="test_key", ledger_file=t_ledger)
            self.assertFalse(ok)
            self.assertIn("billing required", reason.lower())

            # provider_order should deprioritize locked gemini in favor of healthy openai / anthropic
            with patch("dj.providers.is_provider_billing_locked", side_effect=lambda p: p == "gemini"):
                keys = {"gemini": "g_key", "openai": "o_key", "anthropic": "a_key"}
                order = providers.provider_order("gemini", keys)
                self.assertEqual(order, ["openai", "anthropic", "gemini"])

            # Clear billing failure (e.g. after successful test)
            ledger.clear_llm_billing_failure("gemini", ledger_file=t_ledger)
            self.assertFalse(ledger.is_provider_billing_locked("gemini", ledger_file=t_ledger))
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
