#!/usr/bin/env python3
"""Unit tests for Phase 3: Pre-curation prompt hygiene and zero-cost grounded liner notes."""
from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

_TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_TESTS_DIR)
_SRC_DIR = os.path.join(_REPO_ROOT, "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from dj import local_liner_notes, prompt_hygiene  # noqa: E402


class Phase3LocalLLMTests(unittest.TestCase):
    def test_prompt_hygiene_skips_short_or_offline_and_strips_leaks(self):
        self.assertIsNone(prompt_hygiene.extract_prompt_hygiene("chill jazz"))
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(False, "offline")):
            self.assertIsNone(prompt_hygiene.extract_prompt_hygiene("upbeat 90s hip-hop, no rock"))

        raw = {
            "hard_exclusions": ["Rock", "country"],
            "named_artists": ["Nas", "nas", "Mobb Deep"],
            "era_start": 1990,
            "era_end": 1999,
            "soft_vibe": "upbeat 90s hip-hop with no rock energy",
        }
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(True, "ok")), \
             mock.patch("dj.local_llm_client.call_local_llm_chat", return_value=(raw, "gemma-4")):
            res = prompt_hygiene.extract_prompt_hygiene("upbeat 90s hip-hop for lifting, no rock or country, include Nas")
        self.assertEqual(res["hard_exclusions"], ["rock", "country"])
        self.assertEqual(res["named_artists"], ["Nas", "Mobb Deep"])
        self.assertEqual(res["era_range"], (1990, 1999))
        self.assertNotIn("rock", res["soft_vibe"].lower())

    def test_apply_hygiene_exclusions_filters_when_pool_stays_viable(self):
        cands = [{"rating_key": i, "artist": f"A{i}", "genres": "Hip-Hop", "styles": ""} for i in range(12)]
        cands.append({"rating_key": 99, "artist": "RockBand", "genres": "Rock", "styles": ""})
        excl = []
        notes = []
        kept = prompt_hygiene.apply_hygiene_exclusions(cands, {"hard_exclusions": ["rock"]}, excl, notes)
        self.assertEqual(len(kept), 12)
        self.assertIn("rock", excl)
        self.assertTrue(any("excluded 1" in n for n in notes))

        # Preserves pool when filtering would drop below 10 tracks
        small = [{"rating_key": i, "artist": f"R{i}", "genres": "Rock", "styles": ""} for i in range(8)]
        kept_small = prompt_hygiene.apply_hygiene_exclusions(small, {"hard_exclusions": ["rock"]}, [], [])
        self.assertEqual(len(kept_small), 8)

    def test_local_liner_notes_grounding_and_offline_fallback(self):
        tracks = [
            {"artist": "Miles Davis", "title": "So What"},
            {"artist": "Bill Evans", "title": "Peace Piece"},
        ]
        default = "Cadence Picks: Jazz. 2 tracks chosen."
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=False):
            self.assertEqual(local_liner_notes.enrich_rationale(default, tracks), default)

        # Ungrounded hallucination is rejected in favor of default
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(True, "ok")), \
             mock.patch("dj.local_llm_client.call_local_llm_text", return_value="Taylor Swift and Metallica collide in this high-voltage stadium set."):
            self.assertEqual(local_liner_notes.enrich_rationale(default, tracks), default)

        # Grounded response is accepted
        grounded = "Miles Davis sets a cool late-night tone before Bill Evans drifts into reflective piano warmth."
        with mock.patch("dj.local_llm_client.is_local_llm_configured", return_value=True), \
             mock.patch("dj.local_llm_client.check_local_llm_health", return_value=(True, "ok")), \
             mock.patch("dj.local_llm_client.call_local_llm_text", return_value=grounded):
            self.assertEqual(local_liner_notes.enrich_rationale(default, tracks), grounded)


if __name__ == "__main__":
    unittest.main()
