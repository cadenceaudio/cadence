#!/usr/bin/env python3
"""Daypart energy curves: bands, readiness shift, prompt rule, and the post-AI reorder check."""
import os
import sys
import unittest
from dataclasses import dataclass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj.prompts import build_energy_arc_rule
from pulse import daypart_arc as arc


@dataclass
class T:
    rating_key: int
    title: str = ""
    is_sonic_bridge: bool = False


class TestDaypartArc(unittest.TestCase):
    def test_shapes(self):
        m = arc.bands_for("morning")
        self.assertLess(m[0][1], m[2][1])                     # morning ramps up
        e = arc.bands_for("evening")
        self.assertGreater(e[0][1], e[2][1])                  # evening winds down
        a = arc.bands_for("afternoon")
        self.assertEqual(a[0], a[2])                          # afternoon steady
        n = arc.bands_for("night")
        self.assertTrue(all(hi <= 0.40 for _, hi in n))       # night flat and low

    def test_readiness_shifts_bands(self):
        base = arc.bands_for("afternoon", "normal")[0]
        self.assertLess(arc.bands_for("afternoon", "recovery")[0][0], base[0])
        self.assertGreater(arc.bands_for("afternoon", "high")[0][1], base[1])

    def test_prompt_gets_daypart_rule_only_for_pulse_prompts(self):
        pulse = "Daily Soundtrack. Time of day: Evening session — x. Energy target: restorative — y."
        rule = build_energy_arc_rule(False, False, pulse)
        self.assertIn("DAYPART ENERGY CURVE (EVENING)", rule)
        self.assertIn("wind the energy down", rule)
        self.assertNotIn("DAYPART", build_energy_arc_rule(False, False, "chill mix for coding"))
        self.assertNotIn("DAYPART", build_energy_arc_rule(True, True, pulse))
        night = build_energy_arc_rule(False, False, "Time of day: Late-night session — x.")
        self.assertIn("(NIGHT)", night)

    def test_enforce_swaps_off_band_tracks_and_spares_bridges(self):
        # Evening band: high first third, low last third. Slot 0 is far too quiet, last slot far too loud.
        tracks = [T(1, "quiet"), T(2), T(3), T(4), T(5), T(6, "loud")]
        energies = {1: 0.10, 2: 0.65, 3: 0.55, 4: 0.50, 5: 0.35, 6: 0.95}
        out, notes = arc.enforce_arc(tracks, energies, "evening")
        self.assertEqual({t.rating_key for t in out}, {1, 2, 3, 4, 5, 6})
        self.assertEqual(out[0].rating_key, 6)                # loud track opens, quiet one closes
        self.assertEqual(out[-1].rating_key, 1)
        self.assertTrue(notes)
        bridged = [T(1, "quiet", is_sonic_bridge=True)] + tracks[1:]
        out2, _ = arc.enforce_arc(bridged, energies, "evening")
        self.assertTrue(out2[0].is_sonic_bridge and out2[0].rating_key == 1)

    def test_in_band_and_unknown_energy_untouched(self):
        tracks = [T(i) for i in range(1, 7)]
        energies = {1: 0.30, 2: 0.40, 3: 0.50, 4: 0.55, 5: 0.65, 6: 0.70}
        out, notes = arc.enforce_arc(tracks, energies, "morning")
        self.assertEqual([t.rating_key for t in out], [1, 2, 3, 4, 5, 6])
        self.assertEqual(notes, [])
        out, notes = arc.enforce_arc(tracks, {}, "morning")
        self.assertEqual(notes, [])

    def test_planned_vs_actual(self):
        tracks = [T(i) for i in range(1, 7)]
        rep = arc.planned_vs_actual(tracks, {i: 0.5 for i in range(1, 7)}, "afternoon", "normal")
        self.assertEqual(rep["actual"], [0.5, 0.5, 0.5])
        self.assertEqual(rep["planned"], [0.6, 0.6, 0.6])


if __name__ == "__main__":
    unittest.main()
