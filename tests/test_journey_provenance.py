"""tests/test_journey_provenance.py - Sonic Depth / Song Path provenance fills the sound and volume cards."""
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from dj.journey_provenance import build_journey_provenance
from dj.provenance import ProvenanceLedger
from state.models import StagedTrack


def _t(rk, delta=None):
    return StagedTrack(rating_key=rk, title=f"T{rk}", artist="A", duration_ms=180000, loudness_delta_db=delta)


class TestJourneyProvenance(unittest.TestCase):
    def test_audiomuse_depth_mix_is_sound_matched_with_volume(self):
        p = build_journey_provenance([_t(1), _t(2, 0.5), _t(3, -2.5)], ProvenanceLedger(), "AudioMuse-AI", True, "depth")
        self.assertEqual(p["sonic_status"], "active")
        self.assertEqual(p["sonic_label"], "AudioMuse-AI Sound Match")
        self.assertEqual(p["bridges_count"], 0)
        self.assertTrue(p["volume_matched"])
        self.assertEqual(p["max_loudness_delta_db"], 2.5)
        self.assertIn("All 2 sound-alike tracks", p["sonic_summary"])

    def test_unmeasured_loudness_and_path_wording(self):
        p = build_journey_provenance([_t(1), _t(2), _t(3)], ProvenanceLedger(), "Plex Sonic + Cultural Crowd Graph", False, "path")
        self.assertFalse(p["volume_matched"])
        self.assertEqual(p["volume_label"], "Volume Matching (Not Measured)")
        self.assertEqual(p["sonic_label"], "Plex Sonic + Cultural Crowd Graph")
        self.assertIn("waypoints", p["sonic_summary"])


if __name__ == "__main__":
    unittest.main()
