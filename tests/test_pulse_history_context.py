#!/usr/bin/env python3
"""The pulse_context record: built from the composed context, stored in history, summarised for "Why This Mix"."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import library_db
from pulse import daily_context, history, outcomes

CTX = {
    "prompt": "Daily Soundtrack for Sunday. Energy target: balanced — x.",
    "archetype": "Quiet Sanctuary", "archetype_key": "quiet_sanctuary",
    "archetype_reason": "Sunday rotation (varies week to week)",
    "daypart": "morning", "readiness_tier": "RECOVERY", "readiness_summary": "RECOVERY Readiness (HRV 40ms)",
    "readiness": {"readiness": "recovery", "trained_today": False, "wake_time": "06:30"},
    "weather": {"temp_f": 44, "condition": "Clear", "season": "Autumn"},
    "workout_alignment": {"routine_title": "Leg Day"},
}
NOW = datetime(2026, 11, 8, 8, 0)


class TestDailyContext(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [
            patch.object(outcomes, "OUTCOMES_FILE", Path(self.tmp.name) / "o.json"),
            patch.object(history, "DAILY_PULSE_HISTORY_FILE", Path(self.tmp.name) / "h.json"),
            patch.dict(os.environ, {"RECORD_TEST_PULSE_HISTORY": "1"}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_prepare_keeps_readiness_fields_and_adds_context(self):
        ctx = dict(CTX)
        with patch("pulse.variety.get_daily_pulse_history", create=True, return_value=[]), \
             patch("pulse.history.get_daily_pulse_history", return_value=[]):
            summary = daily_context.prepare(ctx, "balanced", NOW)
        self.assertEqual(summary["readiness"], "recovery")            # engine still reads these top-level keys
        self.assertEqual(summary["wake_time"], "06:30")
        self.assertEqual(summary["archetype"], "Quiet Sanctuary")     # the keys cli_push_both reads
        self.assertEqual(summary["weather_summary"], "44°F Clear")
        self.assertEqual(summary["workout_summary"], "Leg Day")
        pc = summary["pulse_context"]
        for k in ("archetype", "archetype_reason", "daypart", "readiness_tier", "weather", "tier_weights", "tier_reasons", "energy_curve"):
            self.assertIn(k, pc)
        self.assertAlmostEqual(sum(pc["tier_weights"]), 1.0, places=3)
        self.assertTrue(any("Low readiness" in r for r in pc["tier_reasons"]))
        self.assertEqual(ctx["prompt"], CTX["prompt"])                # nothing to add without history

    def test_variety_line_and_handoff_are_appended_to_the_prompt(self):
        hist = [{"archetype": "A", "mix_profile": {"genres": {"folk": 0.6}}} for _ in range(5)]
        ctx = dict(CTX)
        with patch("pulse.history.get_daily_pulse_history", return_value=hist):
            summary = daily_context.prepare(ctx, "balanced", NOW, handoff_seed=[1, 2, 3])
        self.assertIn("Variety: recent mixes leaned heavily on folk", ctx["prompt"])
        self.assertIn("Handoff:", ctx["prompt"])
        self.assertEqual(summary["downweight_genres"], ["folk"])
        self.assertEqual(summary["handoff_seed"], [1, 2, 3])
        from dj import pool_plan
        self.assertNotIn("folk", pool_plan.search_text(ctx["prompt"]).lower())   # search must not parse the variety line
        self.assertEqual(pool_plan.pool_overrides(summary)["downweight_genres"], ["folk"])

    def test_finalize_collects_pool_notes_and_reasons(self):
        with patch("pulse.history.get_daily_pulse_history", return_value=[]):
            summary = daily_context.prepare(dict(CTX), "balanced", NOW)
        prov = {"modules": [{"module_id": "pool_filters", "data_returned": "Pool had 120 tracks (< 200); dropped mood filter -> 640\nEnergy limits from readiness tier: 0.35-0.75"}]}
        out = daily_context.finalize(summary, prov, {"planned": [0.4, 0.5, 0.7], "actual": [0.4, 0.5, 0.8]}, ["Moved 'X'"])
        pc = out["pulse_context"]
        self.assertEqual(len(pc["filters"]["notes"]), 2)
        self.assertEqual(pc["energy_curve"]["reorders"], ["Moved 'X'"])
        reasons = daily_context.why_reasons(pc)
        self.assertLessEqual(len(reasons), 4)
        self.assertIn("Quiet Sanctuary", reasons[0])
        self.assertTrue(any("dropped mood filter" in r for r in reasons))

    def test_with_why_adds_a_provenance_module_without_dropping_others(self):
        with patch("pulse.history.get_daily_pulse_history", return_value=[]):
            summary = daily_context.prepare(dict(CTX), "balanced", NOW)
        summary = daily_context.finalize(summary, None, {"planned": [0.4, 0.5, 0.7], "actual": [0.4, 0.5, 0.8], "genres": ["folk 18% (library 9%)"]}, [])
        prov = daily_context.with_why({"modules": [{"module_id": "pool_filters"}], "sonic_engine": "x"}, summary)
        ids = [m["module_id"] for m in prov["modules"]]
        self.assertEqual(ids, ["pool_filters", "daily_context"])
        mod = prov["modules"][-1]
        self.assertEqual(mod["display_name"], "Why This Mix")
        self.assertLessEqual(len(mod["output_summary"].splitlines()), 4)
        self.assertIn("Mix genres vs library: folk 18% (library 9%)", mod["data_returned"])
        self.assertIn("Energy planned", mod["data_returned"])
        again = daily_context.with_why(prov, summary)
        self.assertEqual([m["module_id"] for m in again["modules"]].count("daily_context"), 1)
        self.assertIsNone(daily_context.with_why(None, {}))

    def test_history_record_stores_context_tracks_baseline_and_profile(self):
        db = os.path.join(self.tmp.name, "lib.sqlite")
        library_db.upsert_tracks_batch([
            {"rating_key": k, "title": f"S{k}", "artist": f"A{k}", "album": "x", "duration_ms": 1000,
             "genres": json.dumps(["Folk"] if k % 2 else ["Rock"]), "moods": json.dumps(["Warm"]), "user_rating": 4.0, "view_count": 2}
            for k in (11, 12, 13, 14)], db_path=db)
        real = library_db.get_connection
        with patch.object(library_db, "get_connection", lambda *a, **k: real(db)):
            with patch("pulse.history.get_daily_pulse_history", return_value=[]):
                summary = daily_context.prepare(dict(CTX), "balanced", NOW)
            entry = history.record_daily_pulse_push(
                title="[Cadence] - Continuous", archetype=summary["archetype"], track_count=4, duration_ms=4000, destinations=["Plex"],
                weather_summary=summary["weather_summary"], readiness_summary=summary["readiness_summary"],
                workout_summary=summary["workout_summary"], pulse_context=summary["pulse_context"],
                tracks=[{"rating_key": k} for k in (11, 12, 13, 14)])
        self.assertEqual(entry["archetype"], "Quiet Sanctuary")
        self.assertEqual(entry["weather_summary"], "44°F Clear")   # previously always empty
        self.assertEqual(entry["pulse_context"]["daypart"], "morning")
        self.assertEqual(entry["track_keys"], [11, 12, 13, 14])
        self.assertEqual(set(entry["baseline"]), {"11", "12", "13", "14"})
        self.assertEqual(entry["baseline"]["11"], [4.0, 0, 2])
        self.assertEqual(entry["mix_profile"]["genres"], {"folk": 0.5, "rock": 0.5})
        self.assertEqual(history.load_daily_pulse_entries()[0]["track_keys"], [11, 12, 13, 14])


if __name__ == "__main__":
    unittest.main()
