import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ["CADENCE_ENV"] = "test"
if not os.environ.get("CADENCE_APP_SUPPORT_DIR"):
    os.environ["CADENCE_APP_SUPPORT_DIR"] = tempfile.mkdtemp(prefix="cadence_test_pulse_trace_")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from pulse import scheduler_trace
from pulse.adoption import heal_ghost_phases
from pulse.living import evaluate_living_pulse_decision, shift_attempt_crashed


SCHEDULE = [
    {"phase": "morning", "time": "07:00", "enabled": True},
    {"phase": "afternoon", "time": "12:00", "enabled": True},
    {"phase": "evening", "time": "17:00", "enabled": True},
]


class TestCatchUpDecision(unittest.TestCase):
    def setUp(self):
        patcher = patch("pulse.living.get_circadian_schedule", return_value=SCHEDULE)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_evening_runs_when_only_morning_done_and_playlist_is_old(self):
        st = {"last_completed_date": "2026-11-08", "last_completed_at": "2026-11-08T08:01:47",
              "phases_completed": ["morning"]}
        d = evaluate_living_pulse_decision(st, now=datetime(2026, 11, 8, 17, 1))
        self.assertTrue(d["should_run"])
        self.assertEqual(d["phase"], "evening")

    def test_ghost_afternoon_is_healed_so_evening_still_runs(self):
        st = {"last_completed_date": "2026-11-08", "last_completed_at": "2026-11-08T08:01:47",
              "phases_completed": ["morning", "afternoon", "evening"]}
        healed = heal_ghost_phases(st, datetime(2026, 11, 8, 17, 1))
        self.assertEqual(healed, ["morning"])

    def test_wake_late_skips_to_active_phase(self):
        st = {"last_completed_date": "2026-11-08", "last_completed_at": "2026-11-08T08:01:47",
              "phases_completed": ["morning"]}
        d = evaluate_living_pulse_decision(st, now=datetime(2026, 11, 8, 20, 30), force_retry=True)
        self.assertEqual((d["should_run"], d["phase"]), (True, "evening"))

    def test_yesterdays_ledger_never_blocks_today(self):
        st = {"last_completed_date": "2026-11-07", "phases_completed": ["morning", "afternoon", "evening"]}
        d = evaluate_living_pulse_decision(st, now=datetime(2026, 11, 8, 17, 1))
        self.assertTrue(d["should_run"])

    def test_killed_worker_is_not_treated_as_a_failed_attempt(self):
        dead = lambda pid: False  # noqa: E731
        alive = lambda pid: True  # noqa: E731
        st = {"status": "generating", "in_flight_pid": 4242}
        self.assertTrue(shift_attempt_crashed(st, dead))
        self.assertFalse(shift_attempt_crashed(st, alive))
        self.assertTrue(shift_attempt_crashed({"status": "failed", "last_error": "Recovered from stale/crashed worker lease"}, alive))
        self.assertFalse(shift_attempt_crashed({"status": "pushed", "in_flight_pid": 4242}, dead))
        self.assertFalse(shift_attempt_crashed({"status": "failed", "last_error": "LLM timeout"}, dead))


class TestSchedulerTrace(unittest.TestCase):
    def setUp(self):
        scheduler_trace._last_signature = None
        scheduler_trace._last_logged_at = 0.0

    def _summary(self, action="hold", phase="evening"):
        return {"action": action, "phase": phase, "reason": "", "phases_completed": ["morning"],
                "completed_today": True, "next_phase": ""}

    def test_logs_changes_and_dedupes_repeats_until_heartbeat(self):
        with patch.object(scheduler_trace.pulse_logger, "info") as info:
            self.assertTrue(scheduler_trace.record_check(self._summary(), False, now_ts=1000.0))
            self.assertFalse(scheduler_trace.record_check(self._summary(), False, now_ts=1060.0))
            self.assertTrue(scheduler_trace.record_check(self._summary(action="shift_to_evening"), False, now_ts=1120.0))
            self.assertTrue(scheduler_trace.record_check(self._summary(action="shift_to_evening"), False,
                                                         now_ts=1120.0 + scheduler_trace.HEARTBEAT_SECONDS + 1))
            self.assertEqual(info.call_count, 3)

    def test_traced_passes_result_through_and_logs_exceptions(self):
        @scheduler_trace.traced
        def ok(force_retry=False):
            return {"success": True, "action": "disabled"}

        @scheduler_trace.traced
        def boom(force_retry=False):
            raise RuntimeError("x")

        self.assertEqual(ok()["action"], "disabled")
        with patch.object(scheduler_trace.pulse_logger, "error") as err:
            with self.assertRaises(RuntimeError):
                boom()
            err.assert_called_once()


if __name__ == "__main__":
    unittest.main()
