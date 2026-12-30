"""
tests/test_shootout_history.py
Unit tests for AI shootout history recording, win-rate calculations, and telemetry feed.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj.shootout_history import (
    clear_shootout_history,
    load_shootout_entries,
    record_shootout_decision,
    get_shootout_telemetry,
)

class TestShootoutHistory(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.test_history_file = Path(self.tmpdir.name) / "test_shootout_history.json"
        self.patcher = patch("dj.shootout_history.SHOOTOUT_HISTORY_FILE", self.test_history_file)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        self.tmpdir.cleanup()

    def test_empty_telemetry(self):
        telem = get_shootout_telemetry()
        self.assertEqual(telem["total_shootouts"], 0)
        self.assertEqual(telem["gemini_wins"], 0)
        self.assertEqual(telem["chatgpt_wins"], 0)
        self.assertEqual(telem["both_pushed"], 0)
        self.assertEqual(len(telem["recent_shootouts"]), 0)

    def test_record_and_calculate_win_rates(self):
        # 1. Gemini win
        record_shootout_decision(
            decision="A",
            winner_model="gemini-3.5-flash-lite",
            candidate_a_model="gemini-3.5-flash-lite",
            candidate_b_model="gpt-4o-mini",
            prompt="High energy gym run",
            shared_picks_count=3,
            track_count=15,
        )

        # 2. ChatGPT win
        record_shootout_decision(
            decision="B",
            winner_model="gpt-4o-mini",
            candidate_a_model="gemini-3.5-flash-lite",
            candidate_b_model="gpt-4o-mini",
            prompt="Late night focus",
            shared_picks_count=2,
            track_count=12,
        )

        # 3. Another Gemini win
        record_shootout_decision(
            decision="A",
            winner_model="gemini-3.5-flash-lite",
            candidate_a_model="gemini-3.5-flash-lite",
            candidate_b_model="gpt-4o-mini",
            prompt="Morning coffee acoustic",
            shared_picks_count=4,
            track_count=14,
        )

        # 4. Push Both
        record_shootout_decision(
            decision="BOTH",
            winner_model="both",
            candidate_a_model="gemini-3.5-flash-lite",
            candidate_b_model="gpt-4o-mini",
            prompt="Hard workout supersets",
            shared_picks_count=5,
            track_count=28,
        )

        telem = get_shootout_telemetry()
        self.assertEqual(telem["total_shootouts"], 4)
        self.assertEqual(telem["gemini_wins"], 2)
        self.assertEqual(telem["chatgpt_wins"], 1)
        self.assertEqual(telem["both_pushed"], 1)

        # Win percentages:
        # Gemini: 2 / 4 = 50.0%
        # ChatGPT: 1 / 4 = 25.0%
        # Both: 1 / 4 = 25.0%
        self.assertEqual(telem["gemini_win_rate_pct"], 50.0)
        self.assertEqual(telem["chatgpt_win_rate_pct"], 25.0)
        self.assertEqual(telem["both_pushed_pct"], 25.0)

        # Shared picks: (3 + 2 + 4 + 5) / 4 = 3.5
        self.assertEqual(telem["average_shared_picks"], 3.5)

        # Total tracks: 15 + 12 + 14 + 28 = 69
        self.assertEqual(telem["total_tracks_curated"], 69)

        # Recent shootouts should be ordered newest first:
        self.assertEqual(len(telem["recent_shootouts"]), 4)
        self.assertEqual(telem["recent_shootouts"][0]["prompt"], "Hard workout supersets")
        self.assertEqual(telem["recent_shootouts"][0]["decision"], "BOTH")

    def test_record_with_destinations(self):
        # Multi-destination record
        record_shootout_decision(
            decision="A",
            winner_model="gemini-3.5-flash-lite",
            candidate_a_model="gemini-3.5-flash-lite",
            candidate_b_model="gpt-4o-mini",
            prompt="Electronic roadtrip",
            shared_picks_count=3,
            track_count=18,
            destinations=["Plex", "Navidrome"]
        )

        telem = get_shootout_telemetry()
        self.assertEqual(len(telem["recent_shootouts"]), 1)
        entry = telem["recent_shootouts"][0]
        self.assertEqual(entry["destinations"], ["Plex", "Navidrome"])

    def test_legacy_entries_default_to_plex(self):
        # Directly write an entry without destinations key
        import json
        legacy_data = [{
            "id": "shootout_test_123",
            "timestamp": "2026-10-29T10:00:00",
            "decision": "A",
            "winner_model": "gemini",
            "candidate_a_model": "gemini",
            "candidate_b_model": "chatgpt",
            "prompt": "Old playlist",
            "shared_picks_count": 2,
            "track_count": 10
        }]
        with open(self.test_history_file, "w") as f:
            json.dump(legacy_data, f)

        telem = get_shootout_telemetry()
        self.assertEqual(len(telem["recent_shootouts"]), 1)
        entry = telem["recent_shootouts"][0]
        self.assertEqual(entry["destinations"], ["Plex"])

    def test_clear_shootout_history_and_mock_guardrail(self):
        # 1. Test mock guardrail ignores degenerate 2-track "Daily vibe" entry
        res = record_shootout_decision(
            decision="BOTH",
            winner_model="both",
            candidate_a_model="gemini",
            candidate_b_model="gpt-4o-mini",
            prompt="Daily vibe",
            track_count=2,
        )
        self.assertEqual(res, {})
        self.assertEqual(len(load_shootout_entries()), 0)

        # 2. Add real record
        record_shootout_decision(
            decision="A",
            winner_model="gemini",
            candidate_a_model="gemini",
            candidate_b_model="gpt-4o-mini",
            prompt="Actual User Session",
            track_count=15,
        )
        self.assertEqual(len(load_shootout_entries()), 1)

        # 3. Clear history
        cleared = clear_shootout_history()
        self.assertTrue(cleared)
        self.assertEqual(len(load_shootout_entries()), 0)

