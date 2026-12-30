"""A hand-staged daypart mix holds the auto shift; top-up tracks follow a spaced nearest-neighbour chain."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from dj import candidates as cand_mod
from dj import flow_order
from pulse import staged_guard


def write_env(tmp, **over):
    env = {"origin": "daily_pulse", "title": "[Cadence] - Continuous",
           "created_at_iso": datetime.now(timezone.utc).isoformat(),
           "daily_context_summary": {"pulse_context": {"daypart": "afternoon"}}}
    env.update(over)
    path = os.path.join(tmp, "pending_playlist.json")
    with open(path, "w") as f:
        json.dump(env, f)
    return path


class TestStagedGuard(unittest.TestCase):
    def test_staged_mix_for_the_due_phase_holds_the_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            held = staged_guard.staged_for_phase("afternoon", path=write_env(tmp))
            self.assertEqual(held["title"], "[Cadence] - Continuous")

    def test_other_phase_other_origin_old_or_missing_do_not_hold(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(staged_guard.staged_for_phase("evening", path=write_env(tmp)))
            self.assertIsNone(staged_guard.staged_for_phase("afternoon", path=write_env(tmp, origin="manual_dj")))
            old = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()
            self.assertIsNone(staged_guard.staged_for_phase("afternoon", path=write_env(tmp, created_at_iso=old)))
            self.assertIsNone(staged_guard.staged_for_phase("afternoon", path=os.path.join(tmp, "nope.json")))
            with open(os.path.join(tmp, "bad.json"), "w") as f:
                f.write("{")
            self.assertIsNone(staged_guard.staged_for_phase("afternoon", path=os.path.join(tmp, "bad.json")))

    def test_yesterdays_staged_mix_never_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            y = (datetime.now(timezone.utc) - timedelta(hours=30)).isoformat()
            self.assertIsNone(staged_guard.staged_for_phase("afternoon", path=write_env(tmp, created_at_iso=y)))

    def test_scheduler_returns_staged_awaiting_review_instead_of_generating(self):
        from pulse import scheduler
        with open(scheduler.__file__) as f:
            src = f.read()
        self.assertIn("staged_guard.staged_for_phase(target_phase, dt)", src)
        self.assertLess(src.index("staged_guard.staged_for_phase"), src.index("shift_res = execute_living_daypart_shift("))


class TestPastDayWakeCatchUpSkip(unittest.TestCase):
    def _run_scheduler(self, tmp, state, now_dt, staged_payload=None, enable_living="true", gen_return=None):
        import daily_pulse
        from pulse import scheduler

        pending_path = os.path.join(tmp, "pending_playlist.json")
        state_path = os.path.join(tmp, "daily_pulse_state.json")
        if staged_payload is not None:
            with open(pending_path, "w", encoding="utf-8") as f:
                json.dump(staged_payload, f)
        with open(state_path, "w", encoding="utf-8") as f:
            json.dump(state, f)

        store = {"state": dict(state)}

        def _cfg(key, default=None):
            return {
                "ENABLE_DAILY_PULSE": "true",
                "ENABLE_LIVING_PULSE": enable_living,
                "DAILY_PULSE_TIME": "07:00",
                "PULSE_AFTERNOON_TIME": "12:00",
                "PULSE_EVENING_TIME": "17:00",
                "ENABLE_PLEX": "false",
                "ENABLE_NAVIDROME": "false",
                "ENABLE_JELLYFIN": "false",
            }.get(key, default)

        gen_res = gen_return or {"success": True, "title": "[Cadence] - Continuous · Morning"}
        with patch("pulse.scheduler.PENDING_PLAYLIST_JSON", pending_path), \
             patch("pulse.scheduler.DAILY_PULSE_STATE_JSON", state_path), \
             patch("config.PENDING_PLAYLIST_JSON", pending_path), \
             patch("daily_pulse.get_config", side_effect=_cfg), \
             patch("pulse.living.get_config", side_effect=_cfg), \
             patch("daily_pulse.load_daily_pulse_state", side_effect=lambda: dict(store["state"])), \
             patch("daily_pulse.save_daily_pulse_state", side_effect=lambda s: store.__setitem__("state", dict(s))), \
             patch("daily_pulse._execute_daily_pulse_push", return_value=({"success": True}, [])) as mock_push, \
             patch("daily_pulse.generate_daily_pulse", return_value=dict(gen_res)) as mock_gen, \
             patch("pulse.retention.reconcile_duplicate_daily_pulses"), \
             patch("pulse.outcomes.run_due_outcomes"):
            res = scheduler.check_and_run_auto_daily_pulse(force_retry=True, now=now_dt)
            status = scheduler.get_daily_pulse_status(now=now_dt)
        return res, status, store["state"], pending_path, mock_push, mock_gen

    def test_yesterday_continuous_afternoon_staged_is_pruned_and_skipped_on_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            yesterday_afternoon = {
                "origin": "daily_pulse",
                "title": "[Cadence] - Continuous · Afternoon",
                "created_at_iso": datetime(2026, 11, 26, 13, 30).astimezone().isoformat(),
                "tracks": [{"rating_key": 1}],
                "rationale": "Yesterday afternoon",
            }
            state = {"last_completed_date": "2026-11-26", "pending_push_date": "", "last_attempt_epoch": 0}
            wake_dt = datetime(2026, 11, 27, 10, 31)
            res, _, _, pending_path, mock_push, mock_gen = self._run_scheduler(
                tmp, state, wake_dt, staged_payload=yesterday_afternoon
            )
            self.assertEqual(res["action"], "generated_and_pushed")
            mock_push.assert_not_called()
            mock_gen.assert_called_once()
            self.assertFalse(os.path.exists(pending_path))

    def test_seven_day_old_same_weekday_mix_is_skipped_and_pruned(self):
        with tempfile.TemporaryDirectory() as tmp:
            old_friday = {
                "origin": "daily_pulse",
                "title": "[Cadence] - Daily • Friday",
                "created_at_iso": datetime(2026, 11, 20, 8, 0).astimezone().isoformat(),
                "tracks": [{"rating_key": 2}],
                "rationale": "Cadence Daily Soundtrack for Friday (Nov 20, 2026)",
            }
            state = {
                "last_completed_date": "2026-11-20",
                "pending_push_date": "2026-11-20",
                "pending_push_playlist": old_friday,
                "last_status": "queued_offline_push",
            }
            wake_dt = datetime(2026, 11, 27, 9, 0)
            res, status, saved_st, pending_path, mock_push, mock_gen = self._run_scheduler(
                tmp, state, wake_dt, staged_payload=old_friday, enable_living="false"
            )
            self.assertEqual(res["action"], "generated_and_pushed")
            self.assertFalse(status["pending_offline_push"])
            self.assertEqual(saved_st["pending_push_date"], "")
            self.assertIsNone(saved_st["pending_push_playlist"])
            mock_push.assert_not_called()
            mock_gen.assert_called_once()
            self.assertFalse(os.path.exists(pending_path))

    def test_poisoned_pending_push_date_today_with_yesterday_payload_is_purged(self):
        with tempfile.TemporaryDirectory() as tmp:
            yesterday_pl = {
                "origin": "daily_pulse",
                "title": "[Cadence] - Continuous · Afternoon",
                "created_at_iso": datetime(2026, 11, 26, 13, 30).astimezone().isoformat(),
                "tracks": [{"rating_key": 3}],
            }
            poisoned = {
                "last_completed_date": "2026-11-26",
                "pending_push_date": "2026-11-27",
                "pending_push_playlist": yesterday_pl,
                "last_status": "queued_offline_push",
            }
            wake_dt = datetime(2026, 11, 27, 10, 31)
            res, status, saved_st, _, mock_push, mock_gen = self._run_scheduler(tmp, poisoned, wake_dt)
            self.assertEqual(res["action"], "generated_and_pushed")
            self.assertFalse(status["pending_offline_push"])
            self.assertEqual(saved_st["pending_push_date"], "")
            self.assertIsNone(saved_st["pending_push_playlist"])
            mock_push.assert_not_called()
            mock_gen.assert_called_once()

    def test_same_day_phase_rollover_drops_stale_morning_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            morning_pl = {
                "origin": "daily_pulse",
                "title": "[Cadence] - Continuous · Morning",
                "created_at_iso": datetime(2026, 11, 27, 7, 5).astimezone().isoformat(),
                "tracks": [{"rating_key": 4}],
                "daily_context_summary": {"pulse_context": {"daypart": "morning"}},
            }
            state = {
                "last_completed_date": "2026-11-26",
                "pending_push_date": "2026-11-27",
                "pending_push_playlist": morning_pl,
                "last_status": "queued_offline_push",
            }
            afternoon_dt = datetime(2026, 11, 27, 13, 15)
            res, _, saved_st, _, mock_push, mock_gen = self._run_scheduler(tmp, state, afternoon_dt)
            self.assertEqual(res["action"], "generated_and_pushed")
            self.assertEqual(saved_st["pending_push_date"], "")
            mock_push.assert_not_called()
            mock_gen.assert_called_once()

    def test_same_day_current_phase_staged_pushes_and_manual_file_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            same_day_morning = {
                "origin": "daily_pulse",
                "title": "[Cadence] - Continuous · Morning",
                "created_at_iso": datetime(2026, 11, 27, 7, 15).astimezone().isoformat(),
                "tracks": [{"rating_key": 5}],
                "daily_context_summary": {"pulse_context": {"daypart": "morning"}},
            }
            state = {"last_completed_date": "2026-11-26", "pending_push_date": ""}
            # Hold window expired (> 6h) or mock staged_for_phase=None via 6.5h later while still morning
            with patch("pulse.staged_guard.staged_for_phase", return_value=None):
                res, _, _, _, mock_push, mock_gen = self._run_scheduler(
                    tmp, state, datetime(2026, 11, 27, 10, 0), staged_payload=same_day_morning
                )
            self.assertEqual(res["action"], "pushed_pending")
            mock_push.assert_called_once()
            mock_gen.assert_not_called()

            # Manual non-daily_pulse pending_playlist.json from days ago must never be deleted
            manual_path = os.path.join(tmp, "manual_pending.json")
            with open(manual_path, "w", encoding="utf-8") as f:
                json.dump({"origin": "manual_dj", "created_at_iso": "2026-11-01T10:00:00"}, f)
            self.assertFalse(staged_guard.prune_stale_staged_file(datetime(2026, 11, 27, 10, 0), path=manual_path))
            self.assertTrue(os.path.exists(manual_path))

    def test_scheduler_preserves_aborted_duplicate_action(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = {"last_completed_date": "2026-11-28", "pending_push_date": ""}
            res, _, _, _, _, _ = self._run_scheduler(
                tmp,
                state,
                datetime(2026, 11, 29, 10, 50),
                gen_return={"success": True, "action": "aborted_duplicate", "reason": "dup"},
            )
            self.assertEqual(res["action"], "aborted_duplicate")


def row(i, fam, artist=None):
    return {"rating_key": i, "title": f"t{i}", "artist": artist or f"a{i}", "genres": f'["F{fam}","G{fam}"]',
            "moods": f'["m{fam}"]', "year": 2000 + fam * 9, "duration_ms": 200000}


class TestBackfillChain(unittest.TestCase):
    def setUp(self):
        old = flow_order._row
        flow_order._row = lambda rk: {}  # use the rows passed in, never the library
        self.addCleanup(lambda: setattr(flow_order, "_row", old))

    def test_chain_starts_near_the_last_track_and_keeps_artists_apart(self):
        staged = [row(1, 0), row(2, 0)]
        cands = [row(100 + n, n % 3, artist=f"x{n % 8}") for n in range(60)]
        order = flow_order.backfill_order(staged, cands, {1, 2})
        self.assertEqual(len(order), 60)
        self.assertEqual((order[0]["rating_key"] - 100) % 3, 0)  # closest family to the last staged track
        names = [c["artist"] for c in order[:20]]
        self.assertEqual(flow_order._violations(names, flow_order.artist_gap()), 0, names)

    def test_seen_tracks_are_excluded_from_the_chain_and_errors_fall_back(self):
        staged = [row(1, 0)]
        cands = [row(100 + n, 0) for n in range(10)]
        order = flow_order.backfill_order(staged, cands, {100, 101})
        self.assertNotIn(100, [c["rating_key"] for c in order[:8]])
        self.assertEqual(flow_order.backfill_order(staged, [], set()), [])
        with patch.object(flow_order, "pair_distance", side_effect=RuntimeError("boom")):
            self.assertEqual(flow_order.backfill_order(staged, cands, set()), cands)

    def test_backfill_duration_gap_uses_the_chain_only_with_a_flow_plan(self):
        staged = [row(1, 0)]
        cands = [row(100 + n, n % 2, artist=f"x{n}") for n in range(12)]
        calls = []
        real = flow_order.backfill_order

        def spy(*a, **k):
            calls.append(1)
            return real(*a, **k)

        with patch.object(flow_order, "backfill_order", spy), patch.object(cand_mod.library_db, "canonical_track_signature", side_effect=lambda a, t: f"{a}|{t}"):
            cand_mod.backfill_duration_gap(list(staged), 200000, 2_000_000, 120, cands, {1}, set(), {}, "balanced")
            self.assertEqual(calls, [])
            cand_mod.backfill_duration_gap(list(staged), 200000, 2_000_000, 120, cands, {1}, set(), {}, "balanced", flow=object())
            self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
