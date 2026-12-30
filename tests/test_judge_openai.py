import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dj import judge, providers


class JudgeOpenAITests(unittest.TestCase):
    def test_judge_text_openai_omits_temperature_for_gpt5_and_returns_summary(self):
        captured = {}

        class _Resp:
            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def read(self):
                return b'{"choices":[{"message":{"content":"{\\"summary\\":\\"  Balanced energy curve  \\"}"}}],"usage":{"prompt_tokens":10,"completion_tokens":5}}'

        def fake_urlopen(req, timeout=30):
            import json
            captured["url"] = req.full_url
            captured["payload"] = json.loads(req.data.decode("utf-8"))
            return _Resp()

        with mock.patch("dj.llm_clients.get_config", side_effect=lambda k, d="": "gpt-5.4-mini" if k == "OPENAI_MODEL" else d), \
             mock.patch("dj.llm_clients.urllib.request.urlopen", side_effect=fake_urlopen), \
             mock.patch("dj.llm_clients.record_llm_usage"):
            out = judge._judge_text("openai", "sk-test", "Compare A vs B", 300)

        self.assertEqual(out, "Balanced energy curve")
        self.assertEqual(captured["payload"]["model"], "gpt-5.4-mini")
        self.assertNotIn("temperature", captured["payload"])

    def test_judge_text_openai_returns_none_for_whitespace_or_malformed(self):
        with mock.patch("dj.judge.call_openai_chat", return_value=({"summary": "   "}, "gpt-4o-mini")):
            self.assertIsNone(judge._judge_text("openai", "sk-test", "Prompt", 200))

        with mock.patch("dj.judge.call_openai_chat", return_value=(None, None)):
            self.assertIsNone(judge._judge_text("openai", "sk-test", "Prompt", 200))

        with mock.patch("dj.judge.call_openai_chat", return_value=({"summary": 123}, "gpt-4o-mini")):
            self.assertIsNone(judge._judge_text("openai", "sk-test", "Prompt", 200))

    def test_generate_ab_summary_dispatches_to_openai_judge(self):
        draft = [{"title": "Track 1", "artist": "Artist 1", "genre": "Rock", "phase": "peak"}]
        with mock.patch("dj.judge.call_openai_chat", return_value=(
            {"summary": "- **Option A**: bright riffs.\n\n- **Option B**: deeper bass.\n\n- **The Trade-off**: contrast."},
            "gpt-4o-mini",
        )) as call_mock:
            res = judge._generate_ab_comparison_summary(
                draft_a_tracks=draft,
                draft_a_model="gemini-2.5-flash",
                draft_b_tracks=draft,
                draft_b_model="claude-sonnet-4-6",
                prompt="Rock lift",
                gemini_key="ignored",
                judge=("openai", "sk-judge"),
            )

        call_mock.assert_called_once()
        self.assertIn("Option A (Gemini)", res)
        self.assertIn("Option B (Claude)", res)

    def test_pick_judge_prefers_neutral_third_provider_then_falls_back(self):
        keys = {"gemini": "g-key", "openai": "o-key", "anthropic": "a-key"}
        self.assertEqual(providers.pick_judge(("gemini", "anthropic"), keys), ("openai", "o-key"))
        self.assertEqual(providers.pick_judge(("gemini", "openai"), keys), ("anthropic", "a-key"))

        two_keys = {"gemini": "g-key", "openai": "o-key"}
        self.assertEqual(providers.pick_judge(("gemini", "openai"), two_keys, active="openai"), ("openai", "o-key"))
        self.assertEqual(providers.pick_judge(("gemini", "openai"), two_keys, active="anthropic"), ("gemini", "g-key"))


if __name__ == "__main__":
    unittest.main()
