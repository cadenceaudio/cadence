import os
import sys
import unittest
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from pulse.adoption import heal_ghost_phases, skip_next_shift, stamp_completed_push  # noqa: E402

SCHEDULE = [
    {"phase": "morning", "time": "08:00", "enabled": True},
    {"phase": "afternoon", "time": "14:00", "enabled": True},
    {"phase": "evening", "time": "19:30", "enabled": True},
]


class ManualPushLedgerTests(unittest.TestCase):
    def test_does_not_inherit_previous_day_ledger(self):
        st = {"last_completed_date": "2026-11-04", "phases_completed": ["morning", "afternoon", "evening"]}
        stamp_completed_push(st, "[Cadence] - Continuous", datetime(2026, 11, 5, 9, 28))
        self.assertEqual(st["last_completed_date"], "2026-11-05")
        self.assertEqual(st["phases_completed"], [])

    def test_manual_push_does_not_consume_a_shift(self):
        st = {"last_completed_date": "2026-11-05", "phases_completed": ["morning"]}
        stamp_completed_push(st, "t", datetime(2026, 11, 5, 13, 0))
        self.assertEqual(st["phases_completed"], ["morning"])

    @patch("pulse.living.get_circadian_schedule", return_value=SCHEDULE)
    def test_skip_next_shift_marks_only_the_next_phase(self, _):
        st = {"last_completed_date": "2026-11-05", "phases_completed": ["morning"]}
        nxt = skip_next_shift(st, datetime(2026, 11, 5, 13, 0))
        self.assertEqual(nxt["phase"], "afternoon")
        self.assertEqual(st["phases_completed"], ["morning", "afternoon"])

    @patch("pulse.living.get_circadian_schedule", return_value=SCHEDULE)
    def test_dry_run_and_end_of_day(self, _):
        st = {"last_completed_date": "2026-11-05", "phases_completed": ["morning"]}
        self.assertEqual(skip_next_shift(st, datetime(2026, 11, 5, 13, 0), apply=False)["phase"], "afternoon")
        self.assertEqual(st["phases_completed"], ["morning"])
        self.assertIsNone(skip_next_shift(st, datetime(2026, 11, 5, 21, 0)))

    def test_staged_push_with_phase_resets_prior_day_ledger(self):
        st = {
            "last_completed_date": "2026-11-05",
            "last_phase": "evening",
            "phases_completed": ["morning", "afternoon", "evening"],
        }
        stamp_completed_push(st, "[Cadence] - Continuous", datetime(2026, 11, 6, 8, 2), phase="morning")
        self.assertEqual(st["last_completed_date"], "2026-11-06")
        self.assertEqual(st["phases_completed"], ["morning"])
        self.assertEqual(st["last_phase"], "morning")

    @patch("pulse.living.get_circadian_schedule", return_value=SCHEDULE)
    def test_heal_ghost_phases_prunes_unreached_dayparts(self, _):
        # 08:02 AM completion cannot have completed 14:00 (afternoon) or 19:30 (evening)
        st = {
            "last_completed_date": "2026-11-06",
            "last_completed_at": "2026-11-06T08:02:15",
            "last_phase": "evening",
            "phases_completed": ["morning", "afternoon", "evening"],
        }
        healed = heal_ghost_phases(st, datetime(2026, 11, 6, 14, 0))
        self.assertEqual(healed, ["morning"])

    @patch("pulse.living.get_circadian_schedule", return_value=SCHEDULE)
    def test_heal_ghost_phases_preserves_legitimate_completions(self, _):
        # 14:02 PM completion has legitimately completed morning and afternoon
        st = {
            "last_completed_date": "2026-11-06",
            "last_completed_at": "2026-11-06T14:02:00",
            "last_phase": "afternoon",
            "phases_completed": ["morning", "afternoon", "evening"],
        }
        healed = heal_ghost_phases(st, datetime(2026, 11, 6, 14, 5))
        self.assertEqual(healed, ["morning", "afternoon"])


if __name__ == "__main__":
    unittest.main()
