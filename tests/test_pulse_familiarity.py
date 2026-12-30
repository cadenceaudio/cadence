#!/usr/bin/env python3
"""Familiar-vs-new tier weights shift with readiness, daypart and learned feedback."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import library_db
from pulse.familiarity import resolve_tier_weights

CURATION_TIER_WEIGHTS = library_db.CURATION_TIER_WEIGHTS


class TestFamiliarity(unittest.TestCase):
    def test_normal_readiness_keeps_base_weights(self):
        w, reasons = resolve_tier_weights("balanced", "normal", "afternoon")
        self.assertEqual(w, CURATION_TIER_WEIGHTS["balanced"])
        self.assertEqual(reasons, [])

    def test_low_readiness_more_favorites(self):
        w, reasons = resolve_tier_weights("balanced", "recovery", "morning")
        self.assertGreater(w[0], CURATION_TIER_WEIGHTS["balanced"][0])
        self.assertLess(w[3], CURATION_TIER_WEIGHTS["balanced"][3])
        self.assertAlmostEqual(sum(w), 1.0, places=3)
        self.assertTrue(reasons and "Low readiness" in reasons[0])

    def test_high_readiness_more_unplayed(self):
        w, reasons = resolve_tier_weights("balanced", "high", "morning")
        self.assertGreater(w[3], CURATION_TIER_WEIGHTS["balanced"][3])
        self.assertIn("High readiness", reasons[0])

    def test_late_night_leans_familiar(self):
        w, reasons = resolve_tier_weights("balanced", "normal", "night")
        self.assertGreater(w[0], CURATION_TIER_WEIGHTS["balanced"][0])
        self.assertIn("Late night", reasons[0])

    def test_feedback_is_capped_at_ten_points(self):
        base = CURATION_TIER_WEIGHTS["balanced"]
        w, reasons = resolve_tier_weights("balanced", "normal", "afternoon", {"unplayed_bias": 5.0})
        self.assertAlmostEqual(w[3] - base[3], 0.10, places=3)
        self.assertIn("Learned", reasons[0])
        w2, _ = resolve_tier_weights("balanced", "normal", "afternoon", {"unplayed_bias": -5.0})
        self.assertAlmostEqual(base[3] - w2[3], 0.10, places=3)

    def test_zero_share_tier_never_goes_negative(self):
        w, _ = resolve_tier_weights("favorites", "high", "night", {"unplayed_bias": -0.1})
        self.assertTrue(all(x >= 0 for x in w))
        self.assertAlmostEqual(sum(w), 1.0, places=3)


if __name__ == "__main__":
    unittest.main()
