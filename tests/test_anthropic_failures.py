"""
tests/test_anthropic_failures.py
Claude curation failure handling: max_tokens truncation, 529/5xx errors, 429 ledger hit.
No network: urlopen is mocked.
"""
import io
import json
import os
import sys
import unittest
import urllib.error
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj import anthropic_client


def _resp(body):
    r = MagicMock()
    r.read.return_value = json.dumps(body).encode("utf-8")
    r.headers = {}
    r.__enter__.return_value = r
    r.__exit__.return_value = False
    return r


def _http_error(code):
    return urllib.error.HTTPError("https://api.anthropic.com/v1/messages", code, "err", {}, io.BytesIO(b"{}"))


def _call(model="claude-haiku-5-5"):
    return anthropic_client.call_anthropic_messages("sys", "user", key="k", model=model)


class TestAnthropicFailures(unittest.TestCase):
    def test_describe_http_error(self):
        self.assertEqual(anthropic_client._describe_http_error(529), "overloaded (529)")
        self.assertEqual(anthropic_client._describe_http_error(503), "server error (503)")
        self.assertEqual(anthropic_client._describe_http_error(400), "HTTP 400")

    def test_max_tokens_logs_and_never_parses_truncated_json(self):
        truncated = {"stop_reason": "max_tokens", "content": [{"type": "text", "text": '{"playlist_title": "x'}],
                     "usage": {"input_tokens": 10, "output_tokens": 16000}}
        with patch("urllib.request.urlopen", return_value=_resp(truncated)), \
             patch.object(anthropic_client, "record_llm_usage"), \
             patch.object(anthropic_client.logger, "warning") as warn:
            self.assertEqual(_call(), (None, None))
        self.assertTrue(any("max_tokens" in str(c.args[0]) for c in warn.call_args_list))

    def test_overloaded_logs_and_falls_back_to_default_model(self):
        ok = {"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"a": 1}'}],
              "usage": {"input_tokens": 1, "output_tokens": 1}}
        with patch("urllib.request.urlopen", side_effect=[_http_error(529), _resp(ok)]), \
             patch.object(anthropic_client, "record_llm_usage"), \
             patch.object(anthropic_client.logger, "warning") as warn:
            data, model = _call()
        self.assertEqual((data, model), ({"a": 1}, anthropic_client.DEFAULT_ANTHROPIC_MODEL))
        self.assertTrue(any("overloaded" in str(c.args[2]) for c in warn.call_args_list))

    def test_rate_limit_is_recorded_and_logged(self):
        with patch("urllib.request.urlopen", side_effect=_http_error(429)), \
             patch.object(anthropic_client, "record_llm_rate_limit_hit") as hit, \
             patch.object(anthropic_client.logger, "warning"):
            self.assertEqual(_call(model=anthropic_client.DEFAULT_ANTHROPIC_MODEL), (None, None))
        hit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
