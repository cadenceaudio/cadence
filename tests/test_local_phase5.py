#!/usr/bin/env python3
"""Unit tests for Phase 5: Weekly listening & curation health digest + Web action."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_SRC_DIR = os.path.join(_REPO_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from dj import weekly_digest  # noqa: E402
from web import actions as web_actions  # noqa: E402


class Phase5LocalLLMTests(unittest.TestCase):
    def test_collect_weekly_metrics_isolated(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = os.path.join(tmp, "lib.sqlite")
            conn = sqlite3.connect(db_path)
            conn.execute("CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, artist TEXT, user_rating REAL, last_viewed_at INTEGER, skip_count INTEGER)")
            conn.executemany(
                "INSERT INTO tracks VALUES (?,?,?,?,?)",
                [(1, "Miles Davis", 10.0, 0, 0), (2, "Skipped Band", 4.0, 0, 7)],
            )
            conn.commit()
            conn.close()

            fake_entries = [
                {"archetype_key": "golden_hour", "rating": "up", "provider": "gemini"},
                {"archetype_key": "golden_hour", "rating": "ok", "provider": "local"},
            ]
            with mock.patch("dj.weekly_digest.pulse_history.load_daily_pulse_entries", return_value=fake_entries), \
                 mock.patch("dj.weekly_digest.pulse_outcomes.load_outcomes", return_value={}):
                m = weekly_digest.collect_weekly_metrics(days=7, db_path=db_path)
            self.assertEqual(m["mix_count"], 2)
            self.assertEqual(m["ratings"], {"up": 1, "ok": 1, "down": 0})
            self.assertEqual(m["unplayed_high_rated_count"], 1)
            self.assertEqual(m["top_skipped_artists"], ["Skipped Band"])

    def test_generate_weekly_digest_offline_online_and_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = os.path.join(tmp, "weekly_digest.json")
            sample_metrics = {"days": 7, "mix_count": 4, "ratings": {"up": 3, "ok": 1, "down": 0}, "unplayed_high_rated_count": 12}

            with mock.patch("dj.weekly_digest._digest_cache_path", return_value=cache_path), \
                 mock.patch("dj.weekly_digest.collect_weekly_metrics", return_value=sample_metrics), \
                 mock.patch("dj.weekly_digest.nl_library_search.is_available", return_value=(False, "offline")):
                off_res = weekly_digest.generate_weekly_digest(days=7, force=True)
            self.assertTrue(off_res["success"])
            self.assertFalse(off_res["local_llm_used"])
            self.assertIsNone(off_res["narrative"])

            # Online with force=True uses medium reasoning and caches
            with mock.patch("dj.weekly_digest._digest_cache_path", return_value=cache_path), \
                 mock.patch("dj.weekly_digest.collect_weekly_metrics", return_value=sample_metrics), \
                 mock.patch("dj.weekly_digest.nl_library_search.is_available", return_value=(True, "ok")), \
                 mock.patch("dj.local_llm_client.call_local_llm_text", return_value="• 4 mixes generated this week.\n• 3 thumbs-up ratings.\n• 12 unplayed gems waiting.") as m_txt:
                on_res = weekly_digest.generate_weekly_digest(days=7, force=True)
                cached_res = weekly_digest.generate_weekly_digest(days=7, force=False)
            self.assertTrue(on_res["local_llm_used"])
            self.assertEqual(m_txt.call_args.kwargs["reasoning_effort"], "medium")
            self.assertTrue(cached_res["cached"])
            self.assertEqual(m_txt.call_count, 1)

    def test_weekly_digest_web_action(self):
        kind, argv, _ = web_actions.build("weekly_digest", {"days": 7, "force": True})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--weekly-digest", "--digest-days=7", "--force-digest"])


if __name__ == "__main__":
    unittest.main()
