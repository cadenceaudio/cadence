#!/usr/bin/env python3
import os
import sys
from datetime import datetime
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from pulse.classifier import classify_vibe_archetype
from pulse.vibe_archetypes import (
    ARCHETYPES_BY_KEY,
    ARCHETYPES_BY_NAME,
    VIBE_ARCHETYPES,
    get_archetypes_by_category,
    get_vibe_archetype,
)

class TestVibeArchetypes(unittest.TestCase):
    def test_symmetrical_4x4_taxonomy_structure(self):
        """Verifies exactly 16 archetypes, 4 categories of 4, and alphabetical order."""
        self.assertEqual(len(VIBE_ARCHETYPES), 16)
        grouped = get_archetypes_by_category()
        self.assertEqual(list(grouped.keys()), ["Athletic", "Atmospheric", "Cognitive", "Restorative"])

        weekdays = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

        for cat, items in grouped.items():
            self.assertEqual(len(items), 4, f"Category {cat} must contain exactly 4 archetypes.")
            names = [a.name for a in items]
            self.assertEqual(names, sorted(names), f"Category {cat} items must be sorted alphabetically.")
            for a in items:
                for wd in weekdays:
                    self.assertNotIn(
                        wd,
                        a.name.lower(),
                        f"Archetype '{a.name}' contains weekday '{wd}'. Weekday names in archetypes are strictly forbidden."
                    )

    def test_retrieval_by_key_and_name(self):
        a1 = get_vibe_archetype("cadence_tempo")
        self.assertIsNotNone(a1)
        self.assertEqual(a1.name, "Cadence Tempo")

        a2 = get_vibe_archetype("Cadence Tempo")
        self.assertEqual(a1, a2)

        a3 = get_vibe_archetype("flow_state_focus")
        self.assertEqual(a3.category, "Cognitive")

    def test_classifier_nocturnal_hours(self):
        dt = datetime(2026, 10, 27, 23, 15)  # 11:15 PM Tuesday
        archetype = classify_vibe_archetype(dt=dt)
        self.assertEqual(archetype.name, "Late Night Chill")

    def test_classifier_recovery_tier_and_low_sleep(self):
        dt = datetime(2026, 10, 27, 8, 30)
        # Low sleep (< 5.8h)
        archetype = classify_vibe_archetype(readiness={"sleep_hours": 5.2}, dt=dt)
        self.assertEqual(archetype.name, "Low-Tide Recovery")

        # Explicit RECOVERY readiness
        archetype2 = classify_vibe_archetype(readiness={"readiness": "recovery"}, dt=dt)
        self.assertEqual(archetype2.name, "Low-Tide Recovery")

    def test_classifier_hevy_scheduled_routines(self):
        dt = datetime(2026, 10, 27, 7, 0)
        # Heavy strength split
        arch_heavy = classify_vibe_archetype(hevy_routine_title="Heavy Squat & Leg Power", dt=dt)
        self.assertEqual(arch_heavy.name, "Heavy Iron")

        # Running / Cardio split
        arch_cardio = classify_vibe_archetype(hevy_routine_title="Tempo 10k Run", dt=dt)
        self.assertEqual(arch_cardio.name, "Cadence Tempo")

        # General athletic split
        arch_general = classify_vibe_archetype(hevy_routine_title="Full Body Dumbbell Superset", dt=dt)
        self.assertEqual(arch_general.name, "Kinetic Ignition")

    def test_classifier_circadian_anchors(self):
        # Sunday morning (9:00 AM)
        dt_sun = datetime(2026, 10, 25, 9, 0)
        self.assertIn(classify_vibe_archetype(dt=dt_sun).name, ("Quiet Sanctuary", "Ambient Horizon", "Morning Momentum"))  # Sunday rotation

        # Monday morning (8:00 AM)
        dt_mon = datetime(2026, 10, 26, 8, 0)
        self.assertEqual(classify_vibe_archetype(dt=dt_mon).name, "Morning Momentum")

        # Friday afternoon (3:30 PM) vs Friday evening (7:30 PM)
        dt_fri = datetime(2026, 10, 30, 15, 30)
        self.assertEqual(classify_vibe_archetype(dt=dt_fri, daypart="afternoon").name, "Golden Hour")
        self.assertNotEqual(classify_vibe_archetype(dt=dt_fri, daypart="evening").name, "Golden Hour")

    def test_classifier_high_readiness_daypart_balance(self):
        # High readiness afternoon rotates across steady_stride / daylight_groove / golden_hour
        picks = {
            classify_vibe_archetype(
                readiness={"readiness": "high"},
                dt=datetime(2026, 11, day, 14, 0),
                daypart="afternoon",
            ).key
            for day in (10, 11, 12)  # Tue, Wed, Thu
        }
        self.assertEqual(picks, {"steady_stride", "daylight_groove", "golden_hour"})

        # High readiness evening respects evening wind-down (not locked to Golden Hour)
        eve_pick = classify_vibe_archetype(
            readiness={"readiness": "high"},
            dt=datetime(2026, 11, 10, 19, 30),
            daypart="evening",
        ).key
        self.assertNotEqual(eve_pick, "golden_hour")

    def test_classifier_weather_influences(self):
        dt = datetime(2026, 10, 28, 10, 0)  # Wednesday mid-morning
        # Rain/overcast
        arch_rain = classify_vibe_archetype(weather={"condition": "Rain", "temp_f": 58}, dt=dt)
        self.assertEqual(arch_rain.name, "Flow-State Focus")

        # Cold snap: well below the recent average (ordinary cold no longer picks it, see test_weather_trend)
        from pulse.classifier import classify_vibe_archetype_with_reason
        arch_cold, why = classify_vibe_archetype_with_reason(
            weather={"condition": "Clear", "temp_f": 42}, dt=dt, weather_trend={"baseline_f": 55.0, "blocked": set()})
        self.assertEqual(arch_cold.name, "Analog Warmth")
        self.assertTrue(why.startswith("Cold snap"))

    def test_smooth_loudness_transitions(self):
        from dj.sonic_bridge import smooth_loudness_transitions

        # Tracks with varying LUFS in same phase: -16.0, -8.0, -14.5, -9.0
        tracks = [
            {"title": "Track A", "phase": "peak", "loudness_lufs": -16.0},
            {"title": "Track B", "phase": "peak", "loudness_lufs": -8.0},
            {"title": "Track C", "phase": "peak", "loudness_lufs": -14.5},
            {"title": "Track D", "phase": "peak", "loudness_lufs": -9.0},
        ]
        smoothed = smooth_loudness_transitions(tracks)
        # Starting with A (-16.0), closest is C (-14.5), then D (-9.0), then B (-8.0)
        titles = [t["title"] for t in smoothed]
        self.assertEqual(titles, ["Track A", "Track C", "Track D", "Track B"])

class TestWorkoutDoesNotForceCalm(unittest.TestCase):
    def test_trained_today_with_high_readiness_stays_upbeat(self):
        # Saturday 8 AM, mild, High readiness: kinetic ignition, not a forced calm mood.
        dt = datetime(2026, 11, 7, 8, 0)
        a = classify_vibe_archetype(readiness={"readiness": "high", "trained_today": True}, dt=dt)
        b = classify_vibe_archetype(readiness={"readiness": "high", "trained_today": False}, dt=dt)
        self.assertEqual(a.key, b.key)

    def test_trained_today_does_not_change_archetype(self):
        dt = datetime(2026, 11, 7, 16, 0)
        w = {"temp_f": 49, "condition": "clear"}
        a = classify_vibe_archetype(weather=w, readiness={"trained_today": True}, dt=dt)
        b = classify_vibe_archetype(weather=w, readiness={"trained_today": False}, dt=dt)
        self.assertEqual(a.key, b.key)

    def test_recovery_still_wins_after_workout(self):
        dt = datetime(2026, 11, 7, 16, 0)
        a = classify_vibe_archetype(readiness={"readiness": "recovery", "trained_today": True}, dt=dt)
        self.assertEqual(a.key, "low_tide_recovery")


if __name__ == "__main__":
    unittest.main()
