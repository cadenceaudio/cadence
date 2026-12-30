"""Regressions for the v1.8.0 defects found in the 12:14 PM Low-Tide Recovery run."""
import unittest
from datetime import datetime

from dj import pool_plan, pool_rank
from dj.bridge_gap import shares_genre, specific_tags, transition_gap
from pulse import daily_context, variety


class TestArchetypeKeyShape(unittest.TestCase):
    def test_key_is_read_from_the_real_summary_shape(self):
        ctx = {"prompt": "Daily Soundtrack for Sunday.", "daypart": "morning", "readiness_tier": "RECOVERY",
               "archetype": "Low-Tide Recovery", "archetype_key": "low_tide_recovery", "archetype_reason": "x",
               "weather": {}, "readiness": {}, "readiness_summary": ""}
        summary = daily_context.prepare(ctx, "balanced", datetime(2026, 11, 8, 12, 0))
        self.assertIsNone(summary.get("archetype_key"))  # the key really is nested, as in production
        prof = pool_rank.target_profile(summary, {})
        self.assertEqual(prof["key"], "low_tide_recovery")
        self.assertIn("gentle", prof["moods"])

    def test_calm_archetype_ranks_gentle_over_brooding_and_exuberant(self):
        prof = pool_rank.target_profile({"pulse_context": {"archetype_key": "low_tide_recovery"}},
                                        {"moods": ["brooding", "autumnal"]})
        gentle = {"moods": '["Gentle","Soothing"]', "genres": "[]"}
        brooding = {"moods": '["Brooding","Austere"]', "genres": "[]"}
        loud = {"moods": '["Exuberant","Boisterous"]', "genres": "[]"}
        self.assertGreater(pool_rank.score_track(gentle, prof), pool_rank.score_track(brooding, prof))
        self.assertGreater(pool_rank.score_track(brooding, prof), pool_rank.score_track(loud, prof))


class TestMomentumCompatibility(unittest.TestCase):
    def test_restorative_tier_drops_dance_styles_and_keeps_calm_ones(self):
        kept, dropped = pool_plan.compatible_terms(["club/dance", "downtempo", "emo", "chillwave"], (None, 0.55))
        self.assertEqual(kept, ["downtempo", "chillwave"])
        self.assertEqual(dropped, ["club/dance", "emo"])

    def test_high_tier_drops_sleepy_styles_and_balanced_keeps_everything(self):
        self.assertEqual(pool_plan.compatible_terms(["ambient", "house"], (0.55, None))[0], ["house"])
        terms = ["club/dance", "ambient"]
        self.assertEqual(pool_plan.compatible_terms(terms, (0.35, 0.75)), (terms, []))

    def test_shape_taxonomy_notes_the_skipped_terms(self):
        prompt = "Daily Soundtrack for Sunday. Energy target: restorative — warm."
        tax, notes = pool_plan.shape_taxonomy(prompt, {}, [], ["club/dance", "downtempo"])
        self.assertEqual(tax["boost_terms"], ["downtempo"])
        self.assertTrue(any("clash" in n and "club/dance" in n for n in notes))


class TestGenericTags(unittest.TestCase):
    def test_pop_rock_alone_is_not_a_shared_genre_but_a_subgenre_is(self):
        a = {"genres": '["Pop/Rock","Industrial"]'}
        b = {"genres": '["Pop/Rock","Children\'s"]'}
        c = {"genres": '["Pop/Rock","Industrial","Noise"]'}
        self.assertFalse(shares_genre(a, b))
        self.assertTrue(shares_genre(a, c))
        self.assertEqual(specific_tags('["Pop/Rock"]'), {"pop/rock"})  # generic-only tracks fall back to what they have

    def test_transition_gap_between_unrelated_subgenres_is_larger_than_between_related(self):
        related = transition_gap({"genres": '["Pop/Rock","Dream Pop"]'}, {"genres": '["Pop/Rock","Dream Pop"]'})
        unrelated = transition_gap({"genres": '["Pop/Rock","Industrial"]'}, {"genres": '["Pop/Rock","Dream Pop"]'})
        self.assertGreater(unrelated, related + 2.0)

    def test_variety_ignores_library_wide_tags_but_flags_real_repeats(self):
        def entry(g):
            return {"archetype": "A", "mix_profile": {"genres": g, "moods": {}}}
        pop_only = [entry({"pop/rock": 0.6, "electronic": 0.1}) for _ in range(7)]
        self.assertEqual(variety.resolve_variety("A", entries=pop_only)["downweight_genres"], [])
        folky = [entry({"pop/rock": 0.3, "indie folk": 0.5}) for _ in range(7)]
        out = variety.resolve_variety("A", entries=folky)
        self.assertEqual(out["downweight_genres"], ["indie folk"])
        self.assertNotIn("favor other genres", out["prompt_line"])


if __name__ == "__main__":
    unittest.main()
