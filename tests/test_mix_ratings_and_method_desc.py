"""Tests for Daily Cadence playlist method descriptions and explicit mix ratings."""
import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import config
from dj import curation_methods, method_rotation
from pulse import mix_ratings, orchestrator
from state.models import ModelCandidatePayload
from web import actions as web_actions, permissions as web_permissions


class TestDailyMethodDescription(unittest.TestCase):
    def test_format_daily_method_line_pinned_and_rotate(self):
        pinned = curation_methods.format_daily_method_line("circadian_mirror", "circadian_mirror")
        self.assertEqual(
            pinned,
            "• Method: Circadian Mirror — Mirrors the artists and moods you naturally play around this hour.",
        )
        rotated = curation_methods.format_daily_method_line("picks_hybrid", "rotate")
        self.assertEqual(
            rotated,
            "• Method: Picks Hybrid (via Daily Rotate) — Starts with your top Cadence Pick genre for today and adjusts energy to how recovered you feel.",
        )

    def test_enrich_candidate_narrative_places_method_between_curator_and_generated(self):
        cand = ModelCandidatePayload(
            model_id="gemini-3.5-flash",
            provider="gemini",
            playlist_title="[Cadence] - Continuous",
            rationale="Smooth afternoon blend.",
            tracks=[],
            track_count=12,
            duration_minutes=45.0,
        )
        ctx = {
            "day_name": "Monday",
            "date_str": "2026-11-23",
            "prompt": "Afternoon lift",
        }
        now_dt = datetime(2026, 11, 23, 13, 0)
        method_badge = curation_methods.format_daily_method_line("sonic_drift", "rotate")
        enriched = orchestrator._enrich_candidate_narrative(
            cand,
            "[Cadence] - Continuous",
            ctx,
            "• Weather: 68°F Clear sky • Autumn in New York",
            "• Health: HIGH Readiness (HRV 24ms)",
            now_dt,
            method_badge=method_badge,
        )
        lines = enriched.rationale.splitlines()
        curator_idx = next(i for i, l in enumerate(lines) if l.startswith("• Curator:"))
        method_idx = next(i for i, l in enumerate(lines) if l.startswith("• Method:"))
        gen_idx = next(i for i, l in enumerate(lines) if l.startswith("• Generated:"))
        self.assertEqual(method_idx, curator_idx + 1)
        self.assertEqual(gen_idx, method_idx + 1)
        self.assertIn("Sonic Drift (via Daily Rotate)", lines[method_idx])


class TestMixRatingsAndRotationLearning(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.history_file = Path(self.tmpdir) / "daily_pulse_history.json"
        self.outcomes_file = Path(self.tmpdir) / "pulse_outcomes.json"
        self.now_ts = datetime(2026, 11, 23, 14, 0, tzinfo=timezone.utc).timestamp()

        self.entries = [
            {
                "id": "pulse_20261123_120000",
                "title": "[Cadence] - Continuous · Afternoon",
                "archetype": "Kinetic Ignition",
                "timestamp": "2026-11-23T12:00:00+00:00",
                "pulse_context": {
                    "daypart": "afternoon",
                    "pulse_method": "circadian_mirror",
                    "pulse_method_configured": "rotate",
                },
            },
            {
                "id": "pulse_20261122_120000",
                "title": "[Cadence] - Continuous · Afternoon",
                "archetype": "Ambient Horizon",
                "timestamp": "2026-11-22T12:00:00+00:00",
                "pulse_context": {
                    "daypart": "afternoon",
                    "pulse_method": "sonic_drift",
                    "pulse_method_configured": "rotate",
                },
            },
        ]
        self.history_file.write_text(json.dumps(self.entries), encoding="utf-8")

    def test_rate_re_rate_and_clear_are_idempotent(self):
        res = mix_ratings.rate_daily_pulse_entry(
            "pulse_20261123_120000", "ok",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["user_rating"], "ok")

        # Re-rating to `up` replaces `ok` without double-counting weight
        res2 = mix_ratings.rate_daily_pulse_entry(
            "pulse_20261123_120000", "up",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts + 60,
        )
        self.assertTrue(res2["success"])
        self.assertEqual(res2["user_rating"], "up")

        outcomes = json.loads(self.outcomes_file.read_text(encoding="utf-8"))
        b = outcomes["buckets"]["method|circadian_mirror|afternoon"]
        self.assertAlmostEqual(b["weight"], mix_ratings.EXPLICIT_RATING_WEIGHT, places=3)
        self.assertAlmostEqual(b["sum"], mix_ratings.EXPLICIT_RATING_WEIGHT * 1.0, places=3)

        # Clearing removes both the history rating and the applied bucket contribution
        res_clr = mix_ratings.rate_daily_pulse_entry(
            "pulse_20261123_120000", "clear",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts + 120,
        )
        self.assertTrue(res_clr["success"])
        self.assertIsNone(res_clr["user_rating"])
        outcomes_after = json.loads(self.outcomes_file.read_text(encoding="utf-8"))
        self.assertNotIn("method|circadian_mirror|afternoon", outcomes_after["buckets"])

        saved_hist = json.loads(self.history_file.read_text(encoding="utf-8"))
        target = next(e for e in saved_hist if e["id"] == "pulse_20261123_120000")
        self.assertNotIn("user_rating", target)

    def test_explicit_ratings_steer_pick_weighted_method(self):
        mix_ratings.rate_daily_pulse_entry(
            "pulse_20261123_120000", "up",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts,
        )
        mix_ratings.rate_daily_pulse_entry(
            "pulse_20261122_120000", "down",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts,
        )
        picked, scores, _ = method_rotation.pick_weighted_method(
            ["sonic_drift", "circadian_mirror"],
            recent=["context_archetype"],
            daypart="afternoon",
            now=self.now_ts + 10,
            outcomes_file=self.outcomes_file,
        )
        self.assertEqual(picked, "circadian_mirror")
        self.assertGreater(scores["circadian_mirror"], scores["sonic_drift"])

    def test_web_action_validation(self):
        kind, argv, _ = web_actions.build("rate_pulse_mix", {"entry_id": "pulse_20261123_120000", "rating": "up"})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--rate-pulse-mix=pulse_20261123_120000", "--mix-rating=up"])
        with self.assertRaises(web_actions.ActionError):
            web_actions.build("rate_pulse_mix", {"entry_id": "pulse_1", "rating": "amazing"})
        with self.assertRaises(web_actions.ActionError):
            web_actions.build("rate_pulse_mix", {"entry_id": "--vault-reset", "rating": "up"})

        rk, rargv, _ = web_actions.build("reset_mix_ratings", {})
        self.assertEqual(rk, "write")
        self.assertEqual(rargv, ["--clear-mix-ratings"])
        self.assertIn("reset_mix_ratings", web_permissions.EDIT_ACTIONS)

    def test_summary_tallies_and_reset_preserves_history(self):
        mix_ratings.rate_daily_pulse_entry(
            "pulse_20261123_120000", "up",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts,
        )
        mix_ratings.rate_daily_pulse_entry(
            "pulse_20261122_120000", "down",
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts,
        )
        summary = mix_ratings.get_mix_ratings_summary(
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts + 10,
        )
        self.assertEqual(summary["half_life_days"], 30)
        self.assertEqual(summary["total_rated"], 2)
        self.assertEqual(summary["total_up"], 1)
        self.assertEqual(summary["total_ok"], 0)
        self.assertEqual(summary["total_down"], 1)
        self.assertTrue(summary["has_learned_data"])
        by_id = {m["id"]: m for m in summary["methods"]}
        self.assertEqual(by_id["circadian_mirror"]["up"], 1)
        self.assertGreater(by_id["circadian_mirror"]["scores"]["afternoon"], 0.9)
        self.assertEqual(by_id["circadian_mirror"]["scores"]["morning"], 0.0)
        self.assertEqual(by_id["sonic_drift"]["down"], 1)
        self.assertLess(by_id["sonic_drift"]["scores"]["afternoon"], -0.9)

        reset_res = mix_ratings.reset_mix_ratings(
            history_file=self.history_file, outcomes_file=self.outcomes_file,
        )
        self.assertTrue(reset_res["success"])
        self.assertEqual(reset_res["cleared_ratings"], 2)

        after_summary = mix_ratings.get_mix_ratings_summary(
            history_file=self.history_file, outcomes_file=self.outcomes_file, now=self.now_ts + 20,
        )
        self.assertEqual(after_summary["total_rated"], 0)
        self.assertFalse(after_summary["has_learned_data"])
        saved_hist = json.loads(self.history_file.read_text(encoding="utf-8"))
        self.assertEqual(len(saved_hist), 2)
        for row in saved_hist:
            self.assertNotIn("user_rating", row)
            self.assertNotIn("user_rating_applied", row)
