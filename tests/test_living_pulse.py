import unittest
from datetime import datetime, time as dtime
from unittest.mock import patch

from pulse.living import (
    get_active_circadian_phase,
    evaluate_living_pulse_decision,
    execute_living_daypart_shift,
    get_next_circadian_phase,
    is_active_playback_playing,
)


class TestLivingPulse(unittest.TestCase):
    def setUp(self):
        self.state_yesterday = {
            "last_completed_date": "2026-11-01",
            "last_completed_title": "[Pulse Daily] - Sunday",
            "phases_completed": ["morning", "afternoon", "evening"],
        }
        self.state_today_morning = {
            "last_completed_date": "2026-11-02",
            "last_completed_title": "[Pulse Daily] - Monday",
            "phases_completed": ["morning"],
        }

    def test_circadian_phase_boundaries(self):
        # Morning: 08:00
        dt_morning = datetime(2026, 11, 2, 8, 0)
        self.assertEqual(get_active_circadian_phase(dt_morning), "morning")

        # Afternoon: 14:30
        dt_afternoon = datetime(2026, 11, 2, 14, 30)
        self.assertEqual(get_active_circadian_phase(dt_afternoon), "afternoon")

        # Evening: 20:00
        dt_evening = datetime(2026, 11, 2, 20, 0)
        self.assertEqual(get_active_circadian_phase(dt_evening), "evening")

        # Pre-morning: 05:30 (before 07:30)
        dt_pre = datetime(2026, 11, 2, 5, 30)
        self.assertEqual(get_active_circadian_phase(dt_pre), "pre_morning")

    @staticmethod
    def _cfg(**overrides):
        base = {"DAILY_PULSE_TIME": "08:00", "PULSE_AFTERNOON_TIME": "13:30", "PULSE_EVENING_TIME": "19:30"}
        base.update(overrides)
        return lambda key, default=None: base.get(key, default)

    def test_disabled_afternoon_holds_morning_until_evening(self):
        with patch("pulse.living.get_config", self._cfg(ENABLE_PULSE_AFTERNOON="false")):
            self.assertEqual(get_active_circadian_phase(datetime(2026, 11, 3, 14, 0)), "morning")
            self.assertEqual(get_active_circadian_phase(datetime(2026, 11, 3, 20, 0)), "evening")
            self.assertEqual(get_next_circadian_phase(datetime(2026, 11, 3, 9, 0)),
                             {"phase": "evening", "time": "19:30"})
            decision = evaluate_living_pulse_decision(self.state_today_morning, now=datetime(2026, 11, 2, 20, 0))
            self.assertTrue(decision["should_run"])
            self.assertEqual(decision["action_type"], "shift_to_evening")

    def test_disabled_evening_holds_afternoon_and_no_next(self):
        with patch("pulse.living.get_config", self._cfg(ENABLE_PULSE_EVENING="false")):
            self.assertEqual(get_active_circadian_phase(datetime(2026, 11, 3, 21, 0)), "afternoon")
            self.assertIsNone(get_next_circadian_phase(datetime(2026, 11, 3, 14, 0)))

    def test_same_day_only_missed_push_no_backlog(self):
        # Machine was off for days, wakes up today at 14:15 (Afternoon)
        dt_wake = datetime(2026, 11, 2, 14, 15)
        decision = evaluate_living_pulse_decision(self.state_yesterday, now=dt_wake)

        self.assertTrue(decision["should_run"])
        self.assertEqual(decision["target_date"], "2026-11-02")
        self.assertEqual(decision["phase"], "afternoon")
        self.assertTrue(decision["is_initial"])
        # Crucial: Yesterday's completed phases are purged, zero retro-generation
        self.assertEqual(decision["phases_completed"], [])

    def test_midday_shift_from_morning_to_afternoon(self):
        # Already ran morning today, now it's 15:00
        dt_afternoon = datetime(2026, 11, 2, 15, 0)
        decision = evaluate_living_pulse_decision(self.state_today_morning, now=dt_afternoon)

        self.assertTrue(decision["should_run"])
        self.assertEqual(decision["action_type"], "shift_to_afternoon")
        self.assertEqual(decision["phase"], "afternoon")
        self.assertFalse(decision["is_initial"])

    def test_evening_already_completed_holds(self):
        state_evening = {
            "last_completed_date": "2026-11-02",
            "last_completed_title": "[Pulse Daily] - Monday (Evening)",
            "phases_completed": ["morning", "afternoon", "evening"],
        }
        dt_late = datetime(2026, 11, 2, 21, 30)
        decision = evaluate_living_pulse_decision(state_evening, now=dt_late)
        self.assertFalse(decision["should_run"])
        self.assertEqual(decision["reason"], "phase_evening_already_completed")

    @patch("plex_client.test_connection")
    @patch("plex_client._send_resilient_request")
    def test_active_playback_guard(self, mock_req, mock_conn):
        mock_conn.return_value = {"success": True, "base_url": "http://127.0.0.1:32400"}
        mock_req.return_value = (
            b'{"MediaContainer": {"Metadata": [{"ratingKey": "12345", "parentRatingKey": "999"}]}}',
            "http://127.0.0.1:32400",
        )
        self.assertTrue(is_active_playback_playing(rating_key="999"))
        self.assertFalse(is_active_playback_playing(rating_key="888"))

    def _run_shift(self, gen_result):
        """Runs execute_living_daypart_shift with an in-memory state and a stubbed generator."""
        store = {"state": {"last_completed_date": "2026-11-03", "phases_completed": ["morning"]}}

        class _Lease:
            def __enter__(self_inner):
                return {"in_flight_run_token": "tok"}

            def __exit__(self_inner, *exc):
                return False

        with patch("pulse.scheduler.load_daily_pulse_state", side_effect=lambda: dict(store["state"])), \
             patch("pulse.scheduler.save_daily_pulse_state", side_effect=lambda st: store.__setitem__("state", st)), \
             patch("pulse.scheduler.acquire_pulse_execution_lease", return_value=_Lease()), \
             patch("pulse.living.is_active_playback_playing", return_value=False), \
             patch("pulse.orchestrator.generate_daily_pulse", return_value=gen_result) as gen:
            execute_living_daypart_shift(phase="afternoon", target_date="2026-11-03")
        return store["state"], gen

    def test_shift_passes_phase_and_config_duration(self):
        _, gen = self._run_shift({"success": True, "push_result": {"success": True}})
        kwargs = gen.call_args.kwargs
        self.assertEqual(kwargs["phase_shift"], "afternoon")
        # Shift mode: sized to gap until next enabled shift, clamped to 45m-DAILY_PULSE_DURATION
        self.assertGreaterEqual(kwargs["duration_minutes"], 45)

    def test_shift_marks_phase_complete_only_after_push(self):
        state, _ = self._run_shift({"success": True, "push_result": {"success": True}})
        self.assertIn("afternoon", state["phases_completed"])

        state, _ = self._run_shift({"success": True, "action": "aborted_duplicate"})
        self.assertNotIn("afternoon", state["phases_completed"])
        self.assertEqual(state["last_shift_attempt"]["phase"], "afternoon")




class TestSameDayPhaseLedger(unittest.TestCase):
    def test_yesterdays_phases_not_carried_into_today(self):
        from pulse.orchestrator import same_day_phases_completed
        st = {"last_completed_date": "2026-11-03", "phases_completed": ["morning", "afternoon", "evening"]}
        self.assertEqual(same_day_phases_completed(st, "2026-11-04"), [])

    def test_same_day_phases_preserved(self):
        from pulse.orchestrator import same_day_phases_completed
        st = {"last_completed_date": "2026-11-04", "phases_completed": ["morning"]}
        self.assertEqual(same_day_phases_completed(st, "2026-11-04"), ["morning"])


class TestPreMorningNotPushedToday(unittest.TestCase):
    def _status(self, state, now):
        import pulse.scheduler as sch
        with patch.object(sch, "load_daily_pulse_state", return_value=state), \
             patch.object(sch, "reload_config", lambda: None):
            return sch.get_daily_pulse_status(now=now)

    def test_pre_morning_touch_is_not_completed_today(self):
        from datetime import datetime
        st = {"last_completed_date": "2026-11-04", "phases_completed": [], "last_completed_at": "2026-11-04T07:04:51"}
        res = self._status(st, datetime(2026, 11, 4, 7, 10))
        self.assertFalse(res["completed_today"])

    def test_real_shift_counts_as_completed(self):
        from datetime import datetime
        st = {"last_completed_date": "2026-11-04", "phases_completed": ["morning"]}
        res = self._status(st, datetime(2026, 11, 4, 9, 0))
        self.assertTrue(res["completed_today"])

class TestNavidromeAdoptionGuard(unittest.TestCase):
    def test_pre_shift_change_not_adopted_after_shift_time(self):
        from datetime import datetime
        from pulse.adoption import navidrome_adoptable
        sched, now = datetime(2026, 11, 4, 8, 0), datetime(2026, 11, 4, 8, 15)
        early = {"name": "[Cadence] - Continuous", "changed": datetime(2026, 11, 4, 7, 4).astimezone().astimezone(__import__("datetime").timezone.utc).isoformat()}
        late = {"name": "[Cadence] - Continuous", "changed": datetime(2026, 11, 4, 8, 11).astimezone().astimezone(__import__("datetime").timezone.utc).isoformat()}
        self.assertFalse(navidrome_adoptable(early, "2026-11-04", now, sched))
        self.assertTrue(navidrome_adoptable(late, "2026-11-04", now, sched))

    def test_unparseable_timestamp_not_adopted(self):
        from datetime import datetime
        from pulse.adoption import navidrome_adoptable
        pl = {"name": "[Cadence] - Continuous", "changed": ""}
        self.assertFalse(navidrome_adoptable(pl, "2026-11-04", datetime(2026, 11, 4, 9), datetime(2026, 11, 4, 8)))


if __name__ == "__main__":
    unittest.main()
