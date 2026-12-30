"""
tests/test_hevy_genre_steering.py — Unit tests for Cadence Fit Genre Steering & Hybrid Duration.
"""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

import hevy_bridge
import hevy_genre_steering as hgs
import hevy_playlists


class TestHevyGenreSteering(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_file = os.path.join(self.temp_dir.name, "cadence_fit_genre_steering.json")
        self.orig_state_path = hgs.FIT_GENRE_STATE_PATH
        hgs.FIT_GENRE_STATE_PATH = self.state_file

    def tearDown(self):
        hgs.FIT_GENRE_STATE_PATH = self.orig_state_path
        self.temp_dir.cleanup()

    def test_default_state(self):
        state = hgs.load_fit_genre_state(self.state_file)
        self.assertEqual(state["selected_global_genres"], [])
        self.assertEqual(state["excluded_global_genres"], [])
        self.assertTrue(state["cooldown_recent_genres"])
        self.assertTrue(state["sticky_routine_genres"])
        self.assertEqual(state["routine_genre_overrides"], {})

    def test_save_and_load_state(self):
        st = {
            "selected_global_genres": ["Synthwave / Outrun"],
            "excluded_global_genres": ["Heavy Rock / Metal"],
            "cooldown_recent_genres": True,
            "sticky_routine_genres": False,
            "routine_genre_overrides": {"r-1": ["Drum & Bass"]},
        }
        hgs.save_fit_genre_state(st, self.state_file)
        loaded = hgs.load_fit_genre_state(self.state_file)
        self.assertEqual(loaded["selected_global_genres"], ["Synthwave / Outrun"])
        self.assertEqual(loaded["excluded_global_genres"], ["Heavy Rock / Metal"])
        self.assertFalse(loaded["sticky_routine_genres"])
        self.assertEqual(loaded["routine_genre_overrides"]["r-1"], ["Drum & Bass"])

    def test_routine_override_get_set_clear(self):
        hgs.set_routine_genre_override("r-leg-day", ["Industrial / Dark Electro"])
        self.assertEqual(hgs.get_routine_genre_override("r-leg-day"), ["Industrial / Dark Electro"])

        hgs.clear_routine_genre_override("r-leg-day")
        self.assertEqual(hgs.get_routine_genre_override("r-leg-day"), [])

    def test_vibe_suggestions(self):
        upper_vibes = hgs.get_routine_vibe_suggestions("Upper Body Hypertrophy", "Chest, Arms, Shoulders")
        self.assertTrue(len(upper_vibes) >= 2)
        self.assertIn("Classic East Coast Grooves", upper_vibes)

        leg_vibes = hgs.get_routine_vibe_suggestions("Leg Day Heavy Squats", "Quads, Hamstrings")
        self.assertIn("Heavy Industrial Beats", leg_vibes)

        recovery_vibes = hgs.get_routine_vibe_suggestions("Shoulder Post-Op Recovery Mobility", "Deload")
        self.assertIn("Mid-Tempo Synth & Progressive", recovery_vibes)

    def test_resolve_fit_curation_genres_hierarchy(self):
        # 1. Base case: no global chips, no routine tag
        routine = {"id": "r-1", "title": "Full Body"}
        res = hgs.resolve_fit_curation_genres(routine)
        self.assertEqual(res["resolved_genres"], [])

        # 2. Global chips active
        hgs.set_fit_genre_settings(selected_genres=["90s Boom Bap", "Melodic Techno"])
        res2 = hgs.resolve_fit_curation_genres(routine)
        self.assertEqual(res2["resolved_genres"], ["90s Boom Bap", "Melodic Techno"])
        self.assertIn("Musical style & sonic steering: 90s Boom Bap, Melodic Techno.", res2["prompt_instruction"])

        # 3. Routine sticky tag overrides global chips
        hgs.set_routine_genre_override("r-1", "Synthwave / Outrun")
        res3 = hgs.resolve_fit_curation_genres(routine)
        self.assertEqual(res3["resolved_genres"], ["Synthwave / Outrun"])

        # 4. Explicit popover pick overrides everything and sets sticky tag
        res4 = hgs.resolve_fit_curation_genres(routine, explicit_genre="Drum & Bass")
        self.assertEqual(res4["resolved_genres"], ["Drum & Bass"])
        self.assertEqual(hgs.get_routine_genre_override("r-1"), ["Drum & Bass"])

    def test_build_hevy_curation_prompt_includes_genre_instruction(self):
        routine = {"id": "r-1", "title": "Dumbbell Press", "muscle_summary": "Chest, Triceps"}
        prompt = hevy_playlists.build_hevy_curation_prompt(
            routine,
            target_duration=60,
            raw_duration=40,
            padding_pct=50,
            genre_instruction="Musical style & sonic steering: Synthwave / Outrun.",
        )
        self.assertIn("Musical style & sonic steering: Synthwave / Outrun.", prompt)
        self.assertIn("40m planned lifting + 50% buffer -> 60m target mix", prompt)

    def test_rest_floor_fallback_duration_calculation(self):
        # Exercise with NO rest_seconds provided (fallback 90s per set rest + 90s per exercise transition)
        # 6 exercises x 3 sets = 18 sets
        # Active work: 18 * 55s = 990s. Rest floor: 18 * 90s = 1620s. Transitions: 6 * 90s = 540s.
        # Total = 3150s / 60 = 52.5m -> round(52.5) = 52m.
        exercises_no_rest = [{"title": f"Exercise {i}", "sets": [{}, {}, {}]} for i in range(6)]
        dur = hevy_bridge._estimate_duration("Full Body Routine", exercises_no_rest)
        self.assertEqual(dur, 52)

    def test_alphabetized_genres_with_surprise_at_end(self):
        # DEFAULT_GLOBAL_GENRES must be alphabetized with Surprise at end
        regular_defaults = [g for g in hgs.DEFAULT_GLOBAL_GENRES if not ("surprise" in g.lower() or g.startswith("🎲"))]
        self.assertEqual(regular_defaults, sorted(regular_defaults, key=lambda s: s.lower()))
        self.assertTrue("surprise" in hgs.DEFAULT_GLOBAL_GENRES[-1].lower() or hgs.DEFAULT_GLOBAL_GENRES[-1].startswith("🎲"))

        # Verify key top-level workout genres exist
        for key_genre in ("Dance / Electronic", "Hip-Hop / Rap", "House / EDM", "Indie Rock", "R&B / Soul"):
            self.assertIn(key_genre, hgs.DEFAULT_GLOBAL_GENRES)

        settings = hgs.get_fit_genre_settings()
        avail = settings["available_global_genres"]
        regular_avail = [g for g in avail if not ("surprise" in g.lower() or g.startswith("🎲"))]
        self.assertEqual(regular_avail, sorted(regular_avail, key=lambda s: s.lower()))
        self.assertTrue("surprise" in avail[-1].lower() or avail[-1].startswith("🎲"))

        # Verify umbrella genres (Pop/Rock, Pop, etc.) are excluded from underplayed discovery
        underplayed = hgs.get_underplayed_library_genres(limit=5)
        for g in underplayed:
            self.assertNotIn(g.lower(), hgs.GENERIC_UMBRELLA_GENRES)

    def test_vibe_suggestions_respects_exclusions_and_payload_exposes_global_focus(self):
        leg_filtered = hgs.get_routine_vibe_suggestions(
            "Leg Day", "Quads", limit=2, excluded_genres=["Heavy Rock / Metal"]
        )
        self.assertNotIn("High-BPM Hard Rock", leg_filtered)
        self.assertIn("Heavy Industrial Beats", leg_filtered)

        hgs.set_fit_genre_settings(
            selected_genres=["Dance / Electronic", "House / EDM"],
            excluded_genres=["Heavy Rock / Metal"],
        )
        hgs.set_routine_genre_override("r-1", "Club/Dance")
        payload = hgs.get_fit_routine_suggestions_payload("r-1", "Leg Day", "Quads")
        self.assertEqual(payload["sticky_genre"], "Club/Dance")
        self.assertEqual(payload["available_global_genres"], hgs.sorted_global_genres())
        self.assertEqual(payload["selected_global_genres"], ["Dance / Electronic", "House / EDM"])
        self.assertEqual(payload["excluded_global_genres"], ["Heavy Rock / Metal"])
        self.assertTrue(payload["sticky_routine_genres"])
        self.assertNotIn("High-BPM Hard Rock", payload["vibe_suggestions"])


if __name__ == "__main__":
    unittest.main()
