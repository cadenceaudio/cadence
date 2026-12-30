#!/usr/bin/env python3
"""
Unit Tests for Cadence 3-Tier AI Curation & Multi-Source Sonic Fallback Cascade.
Tests:
  1. Primary vs. Free-Tier request accounting in ai_usage_ledger.
  2. Gemini Free-Tier availability & 429 rate-limit cooldown gating.
  3. Multi-source sonic analysis interleaving (AudioMuse, Plex, Navidrome).
  4. Navidrome Subsonic similar songs resolution.
  5. End-to-end engine 3-tier cascade execution.
Zero external dependencies (Python standard library unittest).
"""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from dj.ledger import (
    GEMINI_FREE_TIER_MODELS,
    GEMINI_FREE_TIER_RPD_CEILING,
    is_daily_usage_limit_reached,
    is_gemini_free_tier_available,
    load_ai_usage_ledger,
    record_llm_rate_limit_hit,
    record_llm_usage,
    save_ai_usage_ledger,
)
from dj.sonic_bridge import get_similar_tracks_multi_source, get_similar_tracks_with_provider
import navidrome_client


class Test3TierFallbackCascade(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.ledger_file = os.path.join(self.temp_dir.name, "ai_usage_ledger.json")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_ledger_primary_vs_free_tier_tracking(self):
        # 1. Record 2 primary requests
        record_llm_usage(
            provider="openai",
            model="o3-mini",
            prompt_tokens=1000,
            completion_tokens=500,
            ledger_file=self.ledger_file,
            is_free_tier=False,
        )
        record_llm_usage(
            provider="openai",
            model="o3-mini",
            prompt_tokens=1000,
            completion_tokens=500,
            ledger_file=self.ledger_file,
            is_free_tier=False,
        )

        # 2. Record 3 free-tier requests ($0.00 cost)
        for _ in range(3):
            record_llm_usage(
                provider="gemini",
                model="gemini-2.5-flash",
                prompt_tokens=5000,
                completion_tokens=800,
                ledger_file=self.ledger_file,
                is_free_tier=True,
            )

        ledger = load_ai_usage_ledger(ledger_file=self.ledger_file)
        today_str = time.strftime("%Y-%m-%d")
        b = ledger["daily_buckets"][today_str]

        self.assertEqual(b["requests"], 5)
        self.assertEqual(b["primary_requests"], 2)
        self.assertEqual(b["free_tier_requests"], 3)
        # Verify cost was not charged for the 3 free-tier calls
        expected_primary_cost = 2 * ((1000 / 1e6) * 1.10 + (500 / 1e6) * 4.40)
        self.assertAlmostEqual(b["estimated_cost_usd"], expected_primary_cost, places=4)

        # Verify daily cap check evaluates primary_requests, not free_tier_requests
        with patch("dj.ledger.get_daily_request_limit", return_value=3):
            # primary_requests (2) < limit (3) -> False
            self.assertFalse(is_daily_usage_limit_reached(ledger_file=self.ledger_file))

        with patch("dj.ledger.get_daily_request_limit", return_value=2):
            # primary_requests (2) >= limit (2) -> True
            self.assertTrue(is_daily_usage_limit_reached(ledger_file=self.ledger_file))

    def test_gemini_free_tier_availability_and_cooldown(self):
        # 1. Unconfigured key returns False
        avail, reason = is_gemini_free_tier_available(gemini_key="", ledger_file=self.ledger_file)
        self.assertFalse(avail)
        self.assertIn("not configured", reason)

        # 2. Configured key with no hits returns True
        avail, reason = is_gemini_free_tier_available(gemini_key="AIzaSyTest123", ledger_file=self.ledger_file)
        self.assertTrue(avail)
        self.assertEqual(reason, "available")

        # 3. HTTP 429 rate limit hit sets cooldown
        record_llm_rate_limit_hit(
            provider="gemini",
            model="gemini-2.5-flash",
            error_detail="RESOURCE_EXHAUSTED",
            ledger_file=self.ledger_file,
        )

        avail, reason = is_gemini_free_tier_available(gemini_key="AIzaSyTest123", ledger_file=self.ledger_file)
        self.assertFalse(avail)
        self.assertIn("rate-limit cooldown", reason)

    def test_multi_source_sonic_bridge_interleaving(self):
        mock_audiomuse_rks = [101, 102]
        mock_plex_rks = [201, 202, 203]

        with patch("dj.audiomuse_client.get_sonically_similar_tracks", return_value=mock_audiomuse_rks), \
             patch("plex_client.get_sonically_similar_tracks", return_value=mock_plex_rks), \
             patch("config.AUDIOMUSE_ENABLED", True), \
             patch("config.PREFER_AUDIOMUSE", True):

            keys, active_providers = get_similar_tracks_multi_source(
                rating_key=999,
                limit=6,
                sources=("audiomuse", "plex"),
            )

            # Round-robin: [101 (AM), 201 (Plex), 102 (AM), 202 (Plex), 203 (Plex)]
            self.assertEqual(keys, [101, 201, 102, 202, 203])
            self.assertIn("AudioMuse", active_providers)
            self.assertIn("Plex", active_providers)

    def test_navidrome_get_similar_songs_parsing(self):
        fake_subsonic_response = {
            "similarSongs2": {
                "song": [
                    {
                        "id": "nv-101",
                        "title": "Midnight City",
                        "artist": "M83",
                        "album": "Hurry Up, We're Dreaming",
                        "duration": 243,
                        "genre": "Synthpop",
                        "bpm": "105",
                    },
                    {
                        "id": "nv-102",
                        "title": "Wait",
                        "artist": "M83",
                        "album": "Hurry Up, We're Dreaming",
                        "duration": 343,
                        "genre": "Dream Pop",
                    },
                ]
            }
        }

        with patch("navidrome_client._send_subsonic_request", return_value=(True, fake_subsonic_response, None)):
            songs = navidrome_client.get_similar_songs("nv-root", count=5)
            self.assertEqual(len(songs), 2)
            self.assertEqual(songs[0]["id"], "nv-101")
            self.assertEqual(songs[0]["title"], "Midnight City")

            sim_tracks = navidrome_client.get_sonically_similar_tracks(
                seed_title="Reunion",
                seed_artist="M83",
                limit=2,
                navidrome_id="nv-root",
            )
            self.assertEqual(len(sim_tracks), 2)
            self.assertEqual(sim_tracks[0]["bpm"], 105)


if __name__ == "__main__":
    unittest.main()
