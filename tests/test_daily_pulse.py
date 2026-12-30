#!/usr/bin/env python3
import sys
import os
import json
import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import daily_pulse
import pulse.scheduler
import config
import tempfile
import shutil

class TestDailyPulse(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.pending_path = os.path.join(self.test_dir, "pending_playlist.json")
        self.patch_sched = patch("pulse.scheduler.PENDING_PLAYLIST_JSON", self.pending_path)
        self.patch_pulse = patch("daily_pulse.PENDING_PLAYLIST_JSON", self.pending_path)
        self.patch_cfg = patch("config.PENDING_PLAYLIST_JSON", self.pending_path)
        self.patch_sched.start()
        self.patch_pulse.start()
        self.patch_cfg.start()

    def tearDown(self):
        self.patch_sched.stop()
        self.patch_pulse.stop()
        self.patch_cfg.stop()
        if hasattr(self, "test_dir") and os.path.exists(self.test_dir):
            shutil.rmtree(self.test_dir, ignore_errors=True)

    def test_get_day_of_week_label(self):
        dt = datetime(2026, 10, 25) # Sunday
        self.assertEqual(daily_pulse.get_day_of_week_label(dt), "Sunday")

    @patch("daily_pulse.readiness.get_living_readiness")
    def test_compose_daily_pulse_prompt(self, mock_bio):
        # Normal readiness and 7.5h sleep on Sunday morning -> Quiet Sanctuary
        mock_bio.return_value = {"available": True, "readiness": "normal", "sleep_hours": 7.5}
        dt_morning = datetime(2026, 10, 25, 9, 0)
        ctx = daily_pulse.compose_daily_pulse_prompt(dt_morning)
        self.assertEqual(ctx["title"], "[Continuum] - Flow")
        self.assertEqual(ctx["day_name"], "Sunday")
        self.assertIn(ctx["archetype"], ("Quiet Sanctuary", "Ambient Horizon", "Morning Momentum"))  # Sunday rotation
        self.assertIn("Sunday", ctx["prompt"])
        self.assertIn("Oct 25, 2026", ctx["prompt"])
        self.assertIn("weather", ctx)

        # Nocturnal Sunday (1:00 AM) -> Late Night Chill
        dt_night = datetime(2026, 10, 25, 1, 0)
        ctx_night = daily_pulse.compose_daily_pulse_prompt(dt_night)
        self.assertEqual(ctx_night["title"], "[Continuum] - Flow")

        # Rolling daily mode -> [Continuum] - Daily • Sunday
        with patch("daily_pulse.get_config", side_effect=lambda k, d="": "rolling" if k == "CADENCE_LIFECYCLE_MODEL" else d):
            ctx_rolling = daily_pulse.compose_daily_pulse_prompt(dt_morning)
            self.assertEqual(ctx_rolling["title"], "[Continuum] - Daily • Sunday")

    @patch("daily_pulse.plex_client")
    def test_clean_all_daily_playlists(self, mock_plex):
        mock_playlists = [
            {"rating_key": "101", "title": "[Continuum] - Flow"},
            {"rating_key": "102", "title": "[Continuum] - Daily • Monday"},
            {"rating_key": "103", "title": "[Pulse Daily] Tuesday"},
            {"rating_key": "200", "title": "[Continuum AI] - Synthwave"},
            {"rating_key": "201", "title": "[Continuum Fit] - Push Day"},
        ]
        mock_plex.get_ai_playlists.return_value = {"success": True, "playlists": mock_playlists}
        mock_plex.delete_playlist.return_value = {"success": True}

        with patch("daily_pulse.get_config", side_effect=lambda k, d="": {"ENABLE_PLEX": "true", "CADENCE_LIFECYCLE_MODEL": "evergreen"}.get(k, d)):
            # keep_current=True preserves [Continuum] - Flow, deletes the 2 daily ones, ignores AI/Fit
            res_keep = daily_pulse.clean_all_daily_playlists(keep_current=True)
            self.assertEqual(res_keep["deleted_count"], 2)
            deleted_titles = [item["title"] for item in res_keep["deleted_playlists"]]
            self.assertIn("[Continuum] - Daily • Monday", deleted_titles)
            self.assertIn("[Pulse Daily] Tuesday", deleted_titles)
            self.assertNotIn("[Continuum] - Flow", deleted_titles)
            self.assertNotIn("[Continuum AI] - Synthwave", deleted_titles)

            # keep_current=False deletes all 3 daily/continuous playlists, ignores AI/Fit
            res_all = daily_pulse.clean_all_daily_playlists(keep_current=False)
            self.assertEqual(res_all["deleted_count"], 3)

    @patch("daily_pulse.plex_client")
    def test_prune_rolling_daily_playlists(self, mock_plex):
        # Setup 7 daily playlists
        mock_playlists = [
            {"rating_key": "101", "title": "[Pulse Daily] Monday"},
            {"rating_key": "102", "title": "[Pulse Daily] Tuesday"},
            {"rating_key": "103", "title": "[Pulse Daily] Wednesday"},
            {"rating_key": "104", "title": "[Pulse Daily] Thursday"},
            {"rating_key": "105", "title": "[Pulse Daily] Friday"},
            {"rating_key": "106", "title": "[Pulse Daily] Saturday"},
            {"rating_key": "107", "title": "[Pulse Daily] Sunday"},
            {"rating_key": "200", "title": "[AI] Custom Workout"}, # should not be touched
        ]
        mock_plex.get_ai_playlists.return_value = {"success": True, "playlists": mock_playlists}
        mock_plex.delete_playlist.return_value = {"success": True}

        deleted = daily_pulse.prune_rolling_daily_playlists(keep_count=5)
        # Should delete the 2 oldest [Pulse Daily] playlists (101 and 102)
        self.assertEqual(len(deleted), 2)
        self.assertIn("[Pulse Daily] Monday", deleted)
        self.assertIn("[Pulse Daily] Tuesday", deleted)
        self.assertEqual(mock_plex.delete_playlist.call_count, 2)

    def test_parse_schedule_time(self):
        self.assertEqual(daily_pulse.parse_schedule_time("07:30"), (7, 30))
        self.assertEqual(daily_pulse.parse_schedule_time("18:05"), (18, 5))
        self.assertEqual(daily_pulse.parse_schedule_time("invalid"), (7, 0))

    @patch("daily_pulse.get_config")
    @patch("daily_pulse.load_daily_pulse_state")
    @patch("daily_pulse.save_daily_pulse_state")
    @patch("daily_pulse.generate_daily_pulse")
    def test_asleep_catchup_and_schedule_gating(self, mock_gen, mock_save, mock_load, mock_cfg):
        def cfg_side_effect(key, default=""):
            mapping = {
                "ENABLE_DAILY_PULSE": "true",
                "DAILY_PULSE_TIME": "07:00",
                "DAILY_PULSE_DURATION": "45",
                "DAILY_PULSE_WINDOW": "5",
            }
            return mapping.get(key, default)

        mock_cfg.side_effect = cfg_side_effect
        mock_load.return_value = {
            "last_completed_date": "2026-10-24",
            "pending_push_date": "",
            "last_attempt_epoch": 0,
        }

        # 1. Before 07:00 AM -> should wait
        early_dt = datetime(2026, 10, 25, 6, 15)
        res_early = daily_pulse.check_and_run_auto_daily_pulse(force_retry=True, now=early_dt)
        self.assertEqual(res_early["action"], "waiting_for_schedule")
        mock_gen.assert_not_called()

        # 2. Computer was asleep at 07:00 AM and wakes up at 10:30 AM -> should catch up immediately!
        wake_dt = datetime(2026, 10, 25, 10, 30)
        mock_gen.return_value = {"success": True, "title": "[Pulse Daily] Sunday", "queued_for_online_push": False}
        res_wake = daily_pulse.check_and_run_auto_daily_pulse(force_retry=True, now=wake_dt)
        self.assertEqual(res_wake["action"], "generated_and_pushed")
        mock_gen.assert_called_once_with(
            duration_minutes=45,
            curation_mode="balanced",
            base_url=None,
            token=None,
            push_immediately=True,
            run_token=unittest.mock.ANY,
        )

    @patch("daily_pulse.get_config")
    @patch("daily_pulse.load_daily_pulse_state")
    @patch("daily_pulse.save_daily_pulse_state")
    @patch("daily_pulse._execute_daily_pulse_push")
    def test_offline_queued_push_when_back_online(self, mock_exec_push, mock_save, mock_load, mock_cfg):
        mock_cfg.side_effect = lambda k, d="": "true" if k == "ENABLE_DAILY_PULSE" else d
        mock_load.return_value = {
            "last_completed_date": "2026-10-24",
            "pending_push_date": "2026-10-25",
            "pending_push_playlist": {"title": "[Pulse Daily] Sunday", "tracks": [{"rating_key": 123}]},
            "last_attempt_epoch": 0,
        }
        mock_exec_push.return_value = ({"success": True, "rating_key": "999"}, [])

        online_dt = datetime(2026, 10, 25, 11, 0)
        res = daily_pulse.check_and_run_auto_daily_pulse(force_retry=True, now=online_dt)
        self.assertTrue(res["success"])
        self.assertEqual(res["action"], "pushed_pending")
        mock_exec_push.assert_called_once()
    @patch("daily_pulse.readiness.get_living_readiness")
    @unittest.skipIf(os.environ.get("CADENCE_PUBLIC_EDITION", "").strip().lower() in ("1", "true", "yes"), "Biometric LLM prompt text disabled in public edition")
    def test_daily_pulse_post_workout_and_sleep_nuance(self, mock_bio):
        mock_bio.return_value = {
            "available": True,
            "hrv_ms": 17.5,
            "rhr_bpm": 69.0,
            "baseline_hrv_ms": 27.3,
            "baseline_rhr_bpm": 64.0,
            "sleep_hours": 5.5,
            "trained_today": True,
            "readiness": "recovery",
            "summary": "HRV 17.5ms (RECOVERY readiness) | RHR 69.0bpm",
        }
        dt = datetime(2026, 10, 25)
        ctx = daily_pulse.compose_daily_pulse_prompt(dt)
        self.assertIn("Trained Today", ctx["readiness_summary"])
        self.assertIn("let the energy target set the intensity", ctx["prompt"])
        # Privacy rule: no raw biometric value may reach the LLM prompt, only the fixed-rule energy target.
        self.assertIn("Energy target: restorative", ctx["prompt"])
        for leaked in ("5.5", "17.5", "69", "HRV", "RHR", "Short sleep", "Autonomic"):
            self.assertNotIn(leaked, ctx["prompt"])

    @patch("pulse.orchestrator.generate_dj_candidates")
    @patch("pulse.orchestrator.StateRepository")
    def test_single_atomic_commit_preserves_both_candidates(self, mock_repo_cls, mock_gen_candidates):
        """
        Regression Gate 3:
        Verify generate_daily_pulse in dual_compare mode executes generate_dj_candidates
        in-memory and commits to StateRepository EXACTLY ONCE, preserving candidate_a,
        candidate_b, and judge_evaluation intact.
        """
        from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, JudgeEvaluation, StagedTrack

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo

        cand_a = ModelCandidatePayload(
            model_id="gemini-3.5-flash",
            provider="gemini",
            playlist_title="Draft A Title",
            rationale="Gemini narrative on acoustic progression.",
            tracks=[StagedTrack(rating_key=101, title="Song A", artist="Band A")],
            track_count=1,
            duration_minutes=3.5,
        )
        cand_b = ModelCandidatePayload(
            model_id="gpt-4o-mini",
            provider="openai",
            playlist_title="[Pulse AI] ChatGPT Alternative",
            rationale="ChatGPT narrative on rhythm.",
            tracks=[StagedTrack(rating_key=202, title="Song B", artist="Band B")],
            track_count=1,
            duration_minutes=4.0,
        )
        judge = JudgeEvaluation(
            judge_model="gemini",
            judge_rationale="• **Option A (Gemini)**: Acoustic.\n\n• **Option B (ChatGPT)**: Rhythm.\n\n• **The Trade-off**: Balance.",
        )
        prov_fixture = {
            "sonic_engine": "audiomuse",
            "sonic_label": "AudioMuse-AI Sound Match",
            "sonic_status": "active",
            "modules": [
                {"module_id": "oura_biometrics", "display_name": "Oura Readiness", "status": "active"},
                {"module_id": "weather_alignment", "display_name": "Atmospheric Vibe", "status": "active"},
            ],
        }
        mock_gen_candidates.return_value = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            candidate_b=cand_b,
            judge_evaluation=judge,
            origin="daily_pulse",
            prompt_used="Test daily prompt",
            curation_provenance=prov_fixture,
        )

        res = daily_pulse.generate_daily_pulse(
            duration_minutes=45,
            dual_compare=True,
            push_immediately=False,
        )

        self.assertTrue(res["success"])
        # Invariant: EXACTLY ONE save to StateRepository
        mock_repo.save_staged_playlist.assert_called_once()
        saved_env: StagedPlaylistEnvelope = mock_repo.save_staged_playlist.call_args[0][0]
        self.assertIsInstance(saved_env, StagedPlaylistEnvelope)

        # Candidate A was enriched with [Cadence] title and narrative badges
        self.assertTrue(saved_env.candidate_a.playlist_title.startswith("[Continuum]"))
        self.assertIn("Gemini narrative on acoustic progression.", saved_env.candidate_a.rationale)
        self.assertIn("Weather:", saved_env.candidate_a.rationale)

        # Candidate B and Judge survived completely intact with [Cadence] enrichment!
        self.assertIsNotNone(saved_env.candidate_b)
        self.assertTrue(saved_env.candidate_b.playlist_title.startswith("[Continuum]"))
        self.assertIn("ChatGPT narrative on rhythm.", saved_env.candidate_b.rationale)
        self.assertIn("Weather:", saved_env.candidate_b.rationale)
        self.assertEqual(saved_env.candidate_b.model_id, "gpt-4o-mini")
        self.assertEqual(saved_env.candidate_b.tracks[0].rating_key, 202)
        self.assertIsNotNone(saved_env.judge_evaluation)
        self.assertIn("The Trade-off", saved_env.judge_evaluation.judge_rationale)

        # Curation Provenance survived intact through orchestrator atomic persistence
        self.assertIsNotNone(saved_env.curation_provenance)
        self.assertIn("modules", saved_env.curation_provenance)
        self.assertEqual(len(saved_env.curation_provenance["modules"]), 3)  # original 2 + "Why This Mix"
        self.assertEqual(saved_env.curation_provenance["sonic_engine"], "audiomuse")

    @patch("plex_client.create_audio_playlist")
    @patch("pulse.retention.prune_rolling_daily_playlists")
    @patch("state.repository.StateRepository.clear_staged_playlist")
    @patch("state.repository.StateRepository.load_staged_playlist")
    def test_push_both_playlists_cli_action(self, mock_load, mock_clear, mock_prune, mock_create):
        """Verify push-both disambiguates titles and pushes both Candidate A and Candidate B."""
        import subprocess
        from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, StagedTrack
        import cli_actions

        cand_a = ModelCandidatePayload(
            model_id="gemini-3.5-flash",
            provider="gemini",
            playlist_title="[Pulse Daily] Tuesday",
            rationale="Gemini rationale",
            tracks=[StagedTrack(rating_key=101, title="Song A", artist="Band A")],
            track_count=1,
            duration_minutes=3.5,
        )
        cand_b = ModelCandidatePayload(
            model_id="gpt-4o-mini",
            provider="openai",
            playlist_title="[Pulse Daily] Tuesday",
            rationale="ChatGPT rationale",
            tracks=[StagedTrack(rating_key=202, title="Song B", artist="Band B")],
            track_count=1,
            duration_minutes=4.0,
        )
        env = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            candidate_b=cand_b,
            origin="daily_pulse",
            prompt_used="Daily vibe",
        )
        mock_load.return_value = env
        mock_create.return_value = {"success": True, "rating_key": "999"}
        mock_prune.return_value = []

        import io
        from unittest.mock import patch
        import sys
        import tempfile
        from pathlib import Path

        # Test calling main with --push-both
        with tempfile.TemporaryDirectory() as tmp_hist_dir:
            tmp_hist_file = Path(tmp_hist_dir) / "test_shootout_history.json"
            with patch("dj.shootout_history.SHOOTOUT_HISTORY_FILE", tmp_hist_file), \
                 patch("dj.playlist_archive.archive_pushed_playlist"), \
                 patch.object(sys, "argv", ["cli_actions.py", "--push-both"]), \
                 patch("sys.stdout", new=io.StringIO()) as fake_out:
                cli_actions.main()
                import json
                out = json.loads(fake_out.getvalue().strip())
                self.assertTrue(out["success"])
                self.assertEqual(out["pushed_count"], 2)
                self.assertEqual(out["title_a"], "[Pulse Daily] Tuesday (Gemini)")
                self.assertEqual(out["title_b"], "[Pulse Daily] Tuesday (ChatGPT)")
                self.assertEqual(mock_create.call_count, 2)
                mock_clear.assert_called_once()
                mock_prune.assert_called_once()

    @patch("pulse.orchestrator.generate_dj_candidates")
    @patch("pulse.orchestrator.StateRepository")
    def test_single_model_auto_create_enriches_rationale(self, mock_repo_cls, mock_gen_candidates):
        """Verify single model auto-create enriches Candidate A with narrative badges."""
        from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, StagedTrack

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo

        cand_a = ModelCandidatePayload(
            model_id="gemini-3.5-flash",
            provider="gemini",
            playlist_title="Raw Title",
            rationale="Melodic morning build.",
            tracks=[StagedTrack(rating_key=301, title="Song C", artist="Band C")],
            track_count=1,
            duration_minutes=3.8,
        )
        mock_gen_candidates.return_value = StagedPlaylistEnvelope(
            candidate_a=cand_a,
            origin="daily_pulse",
            prompt_used="Test daily prompt",
        )

        res = daily_pulse.generate_daily_pulse(
            duration_minutes=60,
            dual_compare=False,
            push_immediately=False,
        )

        self.assertTrue(res["success"])
        mock_repo.save_staged_playlist.assert_called_once()
        saved_env: StagedPlaylistEnvelope = mock_repo.save_staged_playlist.call_args[0][0]
        self.assertIsNone(saved_env.candidate_b)
        self.assertIn("Melodic morning build.", saved_env.candidate_a.rationale)
        self.assertIn("Cadence Daily Soundtrack", saved_env.candidate_a.rationale)
        self.assertIn("Weather:", saved_env.candidate_a.rationale)

    @patch("daily_pulse.get_config")
    @patch("daily_pulse.load_daily_pulse_state")
    @patch("daily_pulse.save_daily_pulse_state")
    @patch("daily_pulse._execute_daily_pulse_push")
    @patch("daily_pulse.generate_daily_pulse")
    @patch("daily_pulse.plex_client.get_ai_playlists")
    def test_auto_daily_pulse_pushes_existing_staged_playlist_on_wake_or_schedule(
        self, mock_get_playlists, mock_gen, mock_exec_push, mock_save, mock_load, mock_cfg
    ):
        """If today's daily pulse was already staged (e.g. earlier generation or review), push it immediately without regenerating."""
        mock_get_playlists.return_value = {"success": True, "playlists": []}
        mock_cfg.side_effect = lambda k, d="": "true" if k == "ENABLE_DAILY_PULSE" else ("08:00" if k == "DAILY_PULSE_TIME" else d)
        mock_load.return_value = {
            "last_completed_date": "2026-10-28",
            "pending_push_date": "",
            "last_attempt_epoch": 0,
            "last_status": "staged",
        }
        staged_data = {
            "title": "[Pulse Daily] Kinetic Ignition • Thursday",
            "tracks": [{"rating_key": 501, "title": "Track 1"}],
            "rationale": "Daily Soundtrack for Thursday (Oct 29, 2026)",
        }
        with open(self.pending_path, "w", encoding="utf-8") as f:
            json.dump(staged_data, f)

        mock_exec_push.return_value = ({"success": True, "rating_key": "888"}, [])

        wake_dt = datetime(2026, 10, 29, 8, 30)
        res = daily_pulse.check_and_run_auto_daily_pulse(force_retry=True, now=wake_dt)

        self.assertTrue(res["success"])
        self.assertEqual(res["action"], "pushed_pending")
        self.assertEqual(res["title"], "[Pulse Daily] Kinetic Ignition • Thursday")
        mock_exec_push.assert_called_once_with(
            title="[Pulse Daily] Kinetic Ignition • Thursday",
            base_url=None,
            token=None,
        )
        mock_gen.assert_not_called()

    @patch("daily_pulse.get_config")
    @patch("daily_pulse.load_daily_pulse_state")
    @patch("daily_pulse.save_daily_pulse_state")
    @patch("daily_pulse.generate_daily_pulse")
    @patch("daily_pulse.plex_client.get_ai_playlists")
    def test_auto_daily_pulse_detects_already_pushed_today_on_plex(
        self, mock_get_playlists, mock_gen, mock_save, mock_load, mock_cfg
    ):
        """If a playlist for today was already pushed to Plex earlier, recognize it as already_completed."""
        mock_cfg.side_effect = lambda k, d="": "true" if k == "ENABLE_DAILY_PULSE" else ("08:00" if k == "DAILY_PULSE_TIME" else d)
        mock_load.return_value = {
            "last_completed_date": "2026-10-28",
            "pending_push_date": "",
            "last_attempt_epoch": 0,
        }
        dt_thursday = datetime(2026, 10, 29, 8, 35)
        # Epoch corresponding to 2026-10-29 07:45
        today_epoch = int(datetime(2026, 10, 29, 7, 45).timestamp())
        mock_get_playlists.return_value = {
            "success": True,
            "playlists": [
                {
                    "title": "[Pulse Daily] Kinetic Ignition • Thursday",
                    "rating_key": "777",
                    "added_at": today_epoch,
                    "updated_at": today_epoch,
                }
            ],
        }

        res = daily_pulse.check_and_run_auto_daily_pulse(force_retry=True, now=dt_thursday)
        self.assertTrue(res["success"])
        self.assertEqual(res["action"], "already_completed")
        mock_gen.assert_not_called()

    def test_daily_pulse_history_test_isolation_guard(self):
        """Verifies record_daily_pulse_push blocks test pollution during unit tests."""
        from pulse.history import record_daily_pulse_push, clear_daily_pulse_history, get_daily_pulse_history
        import pulse.history
        from unittest.mock import patch
        from pathlib import Path
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_history_file = Path(tmp_dir) / "daily_pulse_history.json"
            with patch.object(pulse.history, "DAILY_PULSE_HISTORY_FILE", tmp_history_file):
                entry = record_daily_pulse_push(
                    title="[Pulse Daily] Test Title",
                    archetype="Test",
                    track_count=0,
                    duration_ms=0,
                    destinations=["Navidrome"],
                )
                self.assertEqual(entry["id"], "pulse_test_mock")
                # Ensure it was not saved to disk
                history = get_daily_pulse_history()
                self.assertEqual(len(history), 0)

                # Verify clear action
                self.assertTrue(clear_daily_pulse_history())


def setUpModule():
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _hermetic
    _hermetic.offline_weather()


if __name__ == "__main__":
    unittest.main()
