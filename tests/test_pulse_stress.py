import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from pulse.stress import STRESS_CLAUSE, stress_clause  # noqa: E402

TODAY = date(2026, 11, 5)
STRESSFUL = {"stress_summary": "stressful", "stress_day": "2026-11-04"}


class StressClauseTests(unittest.TestCase):
    def clause(self, stress, bio, tier="NORMAL"):
        return stress_clause(stress, bio, tier, today=TODAY)

    def test_applies_when_sleep_is_ok_or_poor(self):
        self.assertEqual(self.clause(STRESSFUL, {"sleep_score": 72}), STRESS_CLAUSE)
        self.assertEqual(self.clause(STRESSFUL, {"sleep_hours": 6.0}), STRESS_CLAUSE)
        self.assertEqual(self.clause(STRESSFUL, {"oura": {"sleep_score": 60}}), STRESS_CLAUSE)
        self.assertEqual(self.clause(STRESSFUL, {"low_sleep": True, "sleep_score": 90}), STRESS_CLAUSE)

    def test_unknown_sleep_still_applies(self):
        self.assertEqual(self.clause(STRESSFUL, {}), STRESS_CLAUSE)

    def test_good_sleep_cancels_carryover(self):
        self.assertEqual(self.clause(STRESSFUL, {"sleep_score": 85}), "")
        self.assertEqual(self.clause(STRESSFUL, {"sleep_hours": 8.0}), "")

    def test_requires_stressful_and_recent(self):
        self.assertEqual(self.clause({"stress_summary": "normal", "stress_day": "2026-11-04"}, {}), "")
        self.assertEqual(self.clause({"stress_summary": "stressful", "stress_day": "2026-11-01"}, {}), "")
        self.assertEqual(self.clause(None, {}), "")
        self.assertEqual(self.clause({"stress_summary": "stressful"}, {}), "")

    def test_recovery_tier_already_restorative(self):
        self.assertEqual(self.clause(STRESSFUL, {"sleep_score": 60}, tier="RECOVERY"), "")


if __name__ == "__main__":
    unittest.main()
