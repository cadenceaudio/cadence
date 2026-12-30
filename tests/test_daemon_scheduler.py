"""Hermetic tests for HostScheduler and companion SSE event publishing."""
import unittest

import daemon_scheduler
from web import companion_events


class DaemonSchedulerTests(unittest.TestCase):
    def setUp(self):
        companion_events.reset_for_tests()

    def test_tick_publishes_pulse_event_when_generated(self):
        calls = []

        def fake_runner(argv, timeout):
            calls.append(argv)
            if argv == ["--daily-pulse-check"]:
                return {
                    "success": True,
                    "action": "pushed",
                    "title": "[Daily Cadence] - Morning Flow",
                    "track_count": 18,
                    "destinations": ["plex"],
                }
            return {"success": True}

        sched = daemon_scheduler.HostScheduler(runner=fake_runner, hevy_interval_s=3600)
        sched.tick_once(now=1000.0)
        self.assertEqual(calls[0], ["--daily-pulse-check"])
        st = sched.status()
        self.assertEqual(st["last_pulse_action"], "pushed")
        self.assertEqual(st["last_error"], "")

        events = companion_events.recent_since(0)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["kind"], "pulse_generated")
        self.assertEqual(events[0]["payload"]["title"], "[Daily Cadence] - Morning Flow")
        self.assertTrue(events[0]["payload"]["pushed"])

    def test_tick_silent_when_no_action_needed(self):
        sched = daemon_scheduler.HostScheduler(
            runner=lambda argv, timeout: {"success": True, "action": "skipped"},
            hevy_interval_s=3600,
        )
        sched.tick_once(now=1000.0)
        self.assertEqual(companion_events.recent_since(0), [])


if __name__ == "__main__":
    unittest.main()
