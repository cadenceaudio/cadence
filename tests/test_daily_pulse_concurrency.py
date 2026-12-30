"""
tests/test_daily_pulse_concurrency.py
Unit tests verifying strict exactly-once Daily Pulse concurrency controls,
atomic leasing, pre-push CAS idempotency, and duplicate reconciliation.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from pulse.orchestrator import (
    DuplicatePulseAbortError,
    _verify_pre_push_idempotency_and_mark_pushing,
)
from pulse.retention import reconcile_duplicate_daily_pulses
from pulse.scheduler import acquire_pulse_execution_lease, atomic_write_json


class TestDailyPulseConcurrency(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.state_file = os.path.join(self.test_dir, "daily_pulse_state.json")
        self.history_file = os.path.join(self.test_dir, "daily_pulse_history.json")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_concurrent_ticks_allow_strictly_one_execution(self):
        """Simulates two overlapping 60s timer ticks entering the scheduler simultaneously."""
        today_str = "2026-11-02"
        results = []
        barrier = threading.Barrier(2)

        def worker():
            barrier.wait()
            with acquire_pulse_execution_lease(
                state_file_path=self.state_file,
                today_str=today_str,
                force_retry=False,
                manual_override=False,
            ) as lease:
                if lease is not None:
                    results.append(lease.get("in_flight_run_token"))
                    # Hold lease briefly to simulate active LLM generation
                    time.sleep(0.2)
                else:
                    results.append(None)

        t1 = threading.Thread(target=worker)
        t2 = threading.Thread(target=worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        # Exactly one thread must acquire the lease; the other must receive None
        valid_tokens = [r for r in results if r is not None]
        self.assertEqual(len(valid_tokens), 1)
        self.assertEqual(results.count(None), 1)

    def test_crashed_process_stale_lease_recovery(self):
        """Verifies that a dead worker PID with an expired lease is cleanly recovered."""
        today_str = "2026-11-02"

        # Write state representing a dead PID (999999) stuck in 'generating'
        atomic_write_json(
            self.state_file,
            {
                "status": "generating",
                "in_flight_pid": 999999,
                "in_flight_run_token": "dead-token-123",
                "lease_acquired_epoch": time.time() - 400,
                "lease_expires_epoch": time.time() - 100,
                "last_attempt_epoch": time.time() - 400,
            },
        )

        with acquire_pulse_execution_lease(
            state_file_path=self.state_file,
            today_str=today_str,
            force_retry=False,
        ) as lease:
            self.assertIsNotNone(lease)
            self.assertEqual(lease["status"], "generating")
            self.assertEqual(lease["in_flight_pid"], os.getpid())
            self.assertNotEqual(lease["in_flight_run_token"], "dead-token-123")

    def test_pre_push_idempotency_gate_blocks_second_push(self):
        """Verifies that _verify_pre_push_idempotency_and_mark_pushing aborts if today's pulse already pushed."""
        today_str = "2026-11-02"

        atomic_write_json(
            self.state_file,
            {
                "status": "generating",
                "in_flight_run_token": "token-2",
            },
        )
        atomic_write_json(
            self.history_file,
            [
                {
                    "id": "pulse_20261102_130209",
                    "title": "[Pulse Daily] - Morning Momentum • Monday",
                    "date": today_str,
                    "curator": "gemini-3.5-flash",
                    "track_count": 43,
                    "playlist_id": 64232,
                    "pushed_at": "2026-11-02T13:02:07Z",
                }
            ],
        )

        with self.assertRaises(DuplicatePulseAbortError):
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=today_str,
                run_token="token-2",
                manual_override=False,
                state_file_path=self.state_file,
                history_file_path=self.history_file,
            )

    def test_gate_uses_local_day_for_utc_stamped_history(self):
        """An evening push (next UTC day) must not block the next local morning's pulse."""
        from datetime import datetime, timedelta, timezone
        local_noon = datetime(2026, 11, 8, 19, 29, 5).astimezone()  # 19:29 local, any zone
        stamp = local_noon.astimezone(timezone.utc)
        atomic_write_json(self.state_file, {"status": "generating", "in_flight_run_token": "t"})
        atomic_write_json(self.history_file, [{
            "id": "pulse_" + stamp.strftime("%Y%m%d_%H%M%S"),
            "title": "[Cadence] - Continuous",
            "timestamp": stamp.isoformat(),
            "playlist_id": 1,
        }])
        next_day = (local_noon + timedelta(days=1)).strftime("%Y-%m-%d")
        _verify_pre_push_idempotency_and_mark_pushing(
            today_str=next_day, run_token="t", state_file_path=self.state_file,
            history_file_path=self.history_file)
        with self.assertRaises(DuplicatePulseAbortError):
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=local_noon.strftime("%Y-%m-%d"), run_token="t",
                state_file_path=self.state_file, history_file_path=self.history_file)

    def test_reconcile_incident_duplicates_keeps_flash_and_prunes_flash_lite(self):
        """
        Reproduces the exact user incident:
          - Entry 1: pulse_20261102_130209 (gemini-3.5-flash, 43 tracks, playlist_id 64232)
          - Entry 2: pulse_20261102_130248 (gemini-3.5-flash-lite, 40 tracks, playlist_id 64233)
        Asserts Entry 1 is kept and Entry 2 (64233) is deleted from Plex, Navidrome, and history.
        """
        incident_history = [
            {
                "id": "pulse_20261102_130209",
                "title": "[Pulse Daily] - Morning Momentum • Monday",
                "track_count": 43,
                "curator": "gemini-3.5-flash",
                "timestamp": "2026-11-02T13:02:09.016827+00:00",
                "playlist_id": "64232",
            },
            {
                "id": "pulse_20261102_130248",
                "title": "[Pulse Daily] - Morning Momentum • Monday",
                "track_count": 40,
                "curator": "gemini-3.5-flash-lite",
                "timestamp": "2026-11-02T13:02:48.676183+00:00",
                "playlist_id": "64233",
            },
        ]
        atomic_write_json(self.history_file, incident_history)
        atomic_write_json(
            self.state_file,
            {
                "status": "pushed",
                "last_completed_date": "2026-11-02",
                "last_completed_title": "[Pulse Daily] - Morning Momentum • Monday",
                "last_completed_at": "2026-11-02T08:01:40",
            },
        )

        mock_plex_delete = MagicMock(return_value={"success": True})
        mock_navidrome_delete = MagicMock(return_value={"success": True})

        result = reconcile_duplicate_daily_pulses(
            history_file_path=self.history_file,
            state_file_path=self.state_file,
            plex_delete_fn=mock_plex_delete,
            navidrome_delete_fn=mock_navidrome_delete,
        )

        self.assertEqual(result["reconciled"], 1)
        self.assertEqual(result["pruned_ids"], ["pulse_20261102_130248"])
        self.assertEqual(result["pruned_playlist_ids"], ["64233"])

        # Verify Plex & Navidrome deletion called ONLY for 64233 (flash-lite)
        mock_plex_delete.assert_called_once_with("64233")
        mock_navidrome_delete.assert_called_once()
        self.assertEqual(mock_navidrome_delete.call_args[0][0]["id"], "pulse_20261102_130248")

        # Verify remaining history contains only the 43-track gemini-3.5-flash entry
        with open(self.history_file, "r", encoding="utf-8") as f:
            remaining = json.load(f)
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining[0]["id"], "pulse_20261102_130209")
        self.assertEqual(remaining[0]["playlist_id"], "64232")
        self.assertEqual(remaining[0]["curator"], "gemini-3.5-flash")

        # Verify audit file was written
        audit_file = Path(self.history_file).parent / "daily_pulse_pruned_audit.json"
        self.assertTrue(audit_file.exists())
        with open(audit_file, "r", encoding="utf-8") as f:
            audit = json.load(f)
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0]["id"], "pulse_20261102_130248")

    def _write_morning_pushed_state(self, today_str: str, phases: list) -> None:
        atomic_write_json(Path(self.state_file), {
            "last_completed_date": today_str,
            "phases_completed": phases,
            "in_flight_run_token": "tok-shift",
        })
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump([{"title": "[Cadence] - Continuous", "timestamp": f"{today_str}T08:11:18", "playlist_id": "pl1"}], f)

    def test_phase_shift_push_allowed_after_morning_push(self):
        """Regression: the afternoon in-place shift was aborted as a same-day duplicate."""
        today_str = "2026-11-03"
        self._write_morning_pushed_state(today_str, ["morning"])

        # Plain auto-pulse is still blocked once today is pushed
        with self.assertRaises(DuplicatePulseAbortError):
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=today_str, run_token="tok-shift",
                state_file_path=self.state_file, history_file_path=self.history_file,
            )

        # The afternoon phase shift passes the gate and marks the state as pushing
        _verify_pre_push_idempotency_and_mark_pushing(
            today_str=today_str, run_token="tok-shift",
            state_file_path=self.state_file, history_file_path=self.history_file,
            phase_shift="afternoon",
        )
        with open(self.state_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["status"], "pushing")

    def test_phase_shift_repeat_of_same_phase_blocked(self):
        today_str = "2026-11-03"
        self._write_morning_pushed_state(today_str, ["morning", "afternoon"])
        with self.assertRaises(DuplicatePulseAbortError):
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=today_str, run_token="tok-shift",
                state_file_path=self.state_file, history_file_path=self.history_file,
                phase_shift="afternoon",
            )

    def test_pre_morning_evening_history_entry_does_not_block_morning_push(self):
        """A 00:53 AM push of yesterday's Evening mix must not trap today's Morning mix in aborted_duplicate."""
        from datetime import datetime
        today_str = "2026-11-29"
        late_evening_local = datetime(2026, 11, 29, 0, 53, 1).astimezone()
        atomic_write_json(self.state_file, {"status": "generating", "in_flight_run_token": "tok-am"})
        atomic_write_json(self.history_file, [{
            "id": "pulse_20261129_055301",
            "title": "[Cadence] - Continuous · Evening",
            "timestamp": late_evening_local.isoformat(),
            "playlist_id": "65397",
            "pulse_context": {"daypart": "evening"},
        }])

        _verify_pre_push_idempotency_and_mark_pushing(
            today_str=today_str,
            run_token="tok-am",
            state_file_path=self.state_file,
            history_file_path=self.history_file,
            target_phase="morning",
        )
        with open(self.state_file, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f)["status"], "pushing")

    def test_same_day_post_schedule_morning_entry_still_blocks_duplicate_morning_push(self):
        """A Morning mix already pushed after DAILY_PULSE_TIME must still raise DuplicatePulseAbortError."""
        from datetime import datetime
        today_str = "2026-11-29"
        morning_local = datetime(2026, 11, 29, 7, 15, 0).astimezone()
        atomic_write_json(self.state_file, {"status": "generating", "in_flight_run_token": "tok-am2"})
        atomic_write_json(self.history_file, [{
            "id": "pulse_20261129_121500",
            "title": "[Cadence] - Continuous · Morning",
            "timestamp": morning_local.isoformat(),
            "playlist_id": "65400",
            "pulse_context": {"daypart": "morning"},
        }])

        with self.assertRaises(DuplicatePulseAbortError):
            _verify_pre_push_idempotency_and_mark_pushing(
                today_str=today_str,
                run_token="tok-am2",
                state_file_path=self.state_file,
                history_file_path=self.history_file,
                target_phase="morning",
            )


if __name__ == "__main__":
    unittest.main()
