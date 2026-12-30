#!/usr/bin/env python3
"""
Unit Tests for Cadence Rolling Hevy Routine Playlist Synchronizer.
Zero external dependencies (Python standard library unittest).
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from config import (
    clamp_hevy_routine_playlists_limit,
    get_hevy_routine_playlists_limit,
    set_hevy_routine_playlists_limit,
)
from hevy_playlist_sync import (
    load_playlist_sync_state,
    resolve_target_routines,
    sync_recent_hevy_playlists,
)


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestCadenceHevyPlaylistSync(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.state_path = os.path.join(self.temp_dir.name, "hevy_routine_playlists.json")
        self.now_ts = 1741608000.0  # 2025-03-10T12:00:00Z

        self.routines = [
            {
                "id": "r-new-1",
                "title": "Upper Push (Freshly Updated 2h Ago)",
                "updated_at": "2025-03-10T10:00:00Z",
            },
            {
                "id": "r-new-2",
                "title": "Lower Hypertrophy (Updated 24h Ago)",
                "updated_at": "2025-03-09T12:00:00Z",
            },
            {
                "id": "r-perf-1",
                "title": "Pull & Arms (Updated 20d Ago, Performed Yesterday)",
                "updated_at": "2025-02-18T12:00:00Z",
            },
            {
                "id": "r-perf-2",
                "title": "Full Body Conditioning (Updated 30d Ago, Performed 3d Ago)",
                "updated_at": "2025-02-08T12:00:00Z",
            },
            {
                "id": "r-old-1",
                "title": "Mobility & Core (Updated 10d Ago, Never Performed)",
                "updated_at": "2025-02-28T12:00:00Z",
            },
            {
                "id": "r-old-2",
                "title": "Legacy Archive Routine (Updated 60d Ago)",
                "updated_at": "2025-01-08T12:00:00Z",
            },
        ]

        self.workouts = [
            {
                "id": "w-1",
                "routine_id": "r-perf-1",
                "title": "Pull & Arms (Updated 20d Ago, Performed Yesterday)",
                "start_time": "2025-03-09T18:00:00Z",
            },
            {
                "id": "w-2",
                "routine_id": "r-perf-2",
                "title": "Full Body Conditioning (Updated 30d Ago, Performed 3d Ago)",
                "start_time": "2025-03-07T18:00:00Z",
            },
        ]

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_limit_clamping(self):
        self.assertEqual(clamp_hevy_routine_playlists_limit(0), 1)
        self.assertEqual(clamp_hevy_routine_playlists_limit(-5), 1)
        self.assertEqual(clamp_hevy_routine_playlists_limit(99), 20)
        self.assertEqual(clamp_hevy_routine_playlists_limit("invalid"), 5)
        self.assertEqual(clamp_hevy_routine_playlists_limit("7"), 7)

    def test_resolve_target_routines_blends_72h_and_recently_performed(self):
        resolved = resolve_target_routines(
            limit=4,
            routines=self.routines,
            workouts=self.workouts,
            now_ts=self.now_ts,
        )
        resolved_ids = [r["id"] for r in resolved]
        # Tier 1: r-new-1, r-new-2 (updated within 72h)
        # Tier 2: r-perf-1, r-perf-2 (most recently performed)
        self.assertEqual(resolved_ids, ["r-new-1", "r-new-2", "r-perf-1", "r-perf-2"])

    def test_dynamic_sync_shrink_prunes_and_expand_adds(self):
        deleted_rating_keys = []

        def mock_delete(rating_key: str) -> bool:
            deleted_rating_keys.append(rating_key)
            return True

        def mock_upsert(routine, existing=None):
            rid = str(routine["id"])
            return {
                "routine_id": rid,
                "routine_title": routine.get("title", ""),
                "playlist_title": f"[Pulse Hevy] - {routine.get('title', '')}",
                "plex_rating_key": f"pl-{rid}",
                "routine_updated_at": routine.get("updated_at", ""),
                "sync_reason": routine.get("_sync_reason", ""),
            }

        # 1. Initial sync with limit=5
        res_5 = sync_recent_hevy_playlists(
            limit=5,
            routines=self.routines,
            workouts=self.workouts,
            state_path=self.state_path,
            plex_upsert_fn=mock_upsert,
            plex_delete_fn=mock_delete,
            now_ts=self.now_ts,
        )
        self.assertEqual(res_5["active_count"], 5)
        self.assertEqual(len(res_5["created"]), 5)
        self.assertEqual(len(res_5["pruned"]), 0)

        # 2. Shrink limit from 5 -> 3: oldest 2 playlists must be pruned
        res_3 = sync_recent_hevy_playlists(
            limit=3,
            routines=self.routines,
            workouts=self.workouts,
            state_path=self.state_path,
            plex_upsert_fn=mock_upsert,
            plex_delete_fn=mock_delete,
            now_ts=self.now_ts,
        )
        self.assertEqual(res_3["active_count"], 3)
        self.assertEqual(set(res_3["pruned"]), {"r-perf-2", "r-old-1"})
        self.assertEqual(len(deleted_rating_keys), 2)

        # 3. State persisted correctly
        persisted = load_playlist_sync_state(self.state_path)
        self.assertEqual(persisted["limit"], 3)
        self.assertEqual(len(persisted["playlists"]), 3)

    def test_hevy_routine_snapshot_delta(self):
        import hevy_bridge

        snap_file = os.path.join(self.temp_dir.name, "hevy_routine_snapshots.json")
        v1_routine = {
            "id": "r-deload-1",
            "title": "[Dumbbell] Post-Op Extremity Bridge (Week 1)",
            "duration_minutes": 28,
            "exercises": ["Dumbbell Row", "Lateral Raise", "Hammer Curl"],
            "muscle_summary": "Back, Shoulders, Arms",
            "updated_at": "2026-10-20T12:00:00Z",
        }

        saved = hevy_bridge.save_routine_snapshot(
            routine_title=v1_routine["title"],
            playlist_id="plex-8899",
            playlist_title="[Pulse Hevy] - Dumbbell - Post-Op Extremity Bridge",
            routine_data=v1_routine,
            snapshot_path=snap_file,
        )
        self.assertIsNotNone(saved)
        self.assertEqual(saved["duration_minutes"], 28)

        snapshots = hevy_bridge.load_routine_snapshots(snap_file)
        prev_snap = snapshots.get("id:r-deload-1")
        self.assertIsNotNone(prev_snap)

        v2_routine = {
            "id": "r-deload-1",
            "title": "[Dumbbell] Post-Op Extremity Bridge (Week 2 Deload)",
            "duration_minutes": 33,
            "exercises": ["Dumbbell Row", "Lateral Raise", "Standing Calf Raise", "Front Raise"],
            "muscle_summary": "Back, Shoulders, Arms, Legs",
            "updated_at": "2026-10-28T09:00:00Z",
        }

        delta = hevy_bridge.compute_routine_delta(v2_routine, previous_snapshot=prev_snap)
        self.assertTrue(delta["has_previous"])
        self.assertEqual(delta["previous_duration_minutes"], 28)
        self.assertEqual(delta["current_duration_minutes"], 33)
        self.assertEqual(delta["duration_delta_minutes"], 5)
        self.assertEqual(delta["added_exercises"], ["Standing Calf Raise", "Front Raise"])
        self.assertEqual(delta["removed_exercises"], ["Hammer Curl"])
        self.assertIn("28m → 33m", delta["summary_line"])
        self.assertIn("Standing Calf Raise", delta["summary_line"])

    def test_padding_duration_math_20_percent_and_floor(self):
        import hevy_bridge

        # 33m at 20% -> 33 * 1.20 = 39.6 -> 40m (with min floor 33 + 6 = 39m -> 40m)
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(33, padding_pct=20), 40)
        # 36m at 20% -> 36 * 1.20 = 43.2 -> 43m
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(36, padding_pct=20), 43)
        # 38m at 20% -> 38 * 1.20 = 45.6 -> 46m
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(38, padding_pct=20), 46)
        # 60m at 20% -> 60 * 1.20 = 72m
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(60, padding_pct=20), 72)
        # 15m at 20% -> 15 * 1.20 = 18m, but min floor 15 + 6 = 21m
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(15, padding_pct=20), 21)
        # 0% padding -> exact 1:1 set time
        self.assertEqual(hevy_bridge.calculate_padded_workout_duration(45, padding_pct=0), 45)

    def test_padding_choices_snap_to_supported_presets(self):
        import config
        for raw, want in [
            (0, 0),
            (5, 0),
            (10, 15),
            (15, 15),
            (20, 15),
            (25, 30),
            (30, 30),
            (37, 30),
            (45, 50),
            (50, 50),
            (60, 50),
            (70, 75),
            (75, 75),
            (100, 75),
            ("junk", 30),
            (-5, 0),
        ]:
            self.assertEqual(config.snap_hevy_padding_pct(raw), want, raw)
        self.assertEqual(config.DEFAULT_HEVY_DURATION_PADDING_PCT, 30)

    def test_content_hash_deterministic_and_sensitive(self):
        import hevy_bridge

        routine_a = {
            "id": "r-1",
            "title": "Push Day",
            "exercises": [{"exercise_template_id": "bench", "sets": [{}, {}, {}], "rest_seconds": 90}],
            "notes": "Deload week",
        }
        hash_1 = hevy_bridge.compute_routine_content_hash(routine_a)
        hash_2 = hevy_bridge.compute_routine_content_hash(routine_a)
        self.assertEqual(hash_1, hash_2)

        # Mutate sets count
        routine_b = {
            "id": "r-1",
            "title": "Push Day",
            "exercises": [{"exercise_template_id": "bench", "sets": [{}, {}, {}, {}], "rest_seconds": 90}],
            "notes": "Deload week",
        }
        self.assertNotEqual(hash_1, hevy_bridge.compute_routine_content_hash(routine_b))

    def test_build_exercise_details_preserves_sets_rest_superset_and_notes(self):
        import hevy_bridge

        details = hevy_bridge._build_exercise_details([
            {
                "index": 0,
                "title": "Bench Press (Dumbbell)",
                "notes": "Control eccentric",
                "superset_id": 0,
                "rest_seconds": 90,
                "sets": [
                    {"index": 0, "type": "warmup", "weight_kg": 10.0, "reps": 12},
                    {"index": 1, "type": "normal", "weight_kg": 20.0, "reps": 10},
                ],
            }
        ])
        self.assertEqual(len(details), 1)
        self.assertEqual(details[0]["title"], "Bench Press (Dumbbell)")
        self.assertEqual(details[0]["superset_id"], 0)
        self.assertEqual(details[0]["rest_seconds"], 90)
        self.assertEqual(details[0]["notes"], "Control eccentric")
        self.assertEqual(details[0]["sets"][1]["weight_lbs"], 44.1)
        self.assertEqual(details[0]["sets"][1]["reps"], 10)

    def test_delta_gatekeeper_zero_unsolicited_backfill_and_delta_detection(self):
        import hevy_bridge

        state_path = os.path.join(self.temp_dir.name, "gatekeeper_state.json")

        initial_routines = [
            {"id": "r-existing-1", "title": "Routine 1", "exercises": ["Squat"]},
            {"id": "r-existing-2", "title": "Routine 2", "exercises": ["Deadlift"]},
            {"id": "r-existing-3", "title": "Routine 3", "exercises": ["Bench Press"]},
        ]

        # 1. First run / cold baseline: must record snapshot silently and create ZERO events (no bulk backfill)
        events_1 = hevy_bridge.detect_routine_lifecycle_events(routines=initial_routines, state_path=state_path)
        self.assertTrue(events_1["baseline_initialized"])
        self.assertEqual(len(events_1["created_events"]), 0)
        self.assertEqual(len(events_1["updated_events"]), 0)
        self.assertEqual(events_1["skipped_count"], 3)

        # 2. Second run with unchanged routines: must skip all
        events_2 = hevy_bridge.detect_routine_lifecycle_events(routines=initial_routines, state_path=state_path)
        self.assertEqual(len(events_2["created_events"]), 0)
        self.assertEqual(len(events_2["updated_events"]), 0)
        self.assertEqual(events_2["skipped_count"], 3)

        # 3. Third run: Equilibrium pushes a new routine + modifies Routine 1
        modified_routines = [
            {"id": "r-existing-1", "title": "Routine 1 (Progression)", "exercises": ["Squat", "Leg Press"]},
            {"id": "r-existing-2", "title": "Routine 2", "exercises": ["Deadlift"]},
            {"id": "r-existing-3", "title": "Routine 3", "exercises": ["Bench Press"]},
            {"id": "r-brand-new", "title": "Equilibrium Generated Split", "exercises": ["Incline DB Press"]},
        ]
        events_3 = hevy_bridge.detect_routine_lifecycle_events(routines=modified_routines, state_path=state_path)
        self.assertEqual(len(events_3["created_events"]), 1)
        self.assertEqual(events_3["created_events"][0]["id"], "r-brand-new")
        self.assertEqual(len(events_3["updated_events"]), 1)
        self.assertEqual(events_3["updated_events"][0]["id"], "r-existing-1")
        self.assertEqual(events_3["skipped_count"], 2)

    def test_curate_and_push_hevy_routine_trigger_provenance_and_summary(self):
        import hevy_bridge
        from unittest.mock import patch

        routine = {
            "id": "r-test-trigger",
            "title": "Lower Body Blast",
            "exercises": [{"title": "Squat", "sets": [{}, {}, {}], "rest_seconds": 60}],
            "duration_minutes": 45,
        }

        mock_tracks = [{"rating_key": 101, "title": "Track 1", "artist": "Artist 1"}]

        with patch("hevy_playlists.get_config", return_value=""), \
             patch("smart_dj.generate_workout_playlist", return_value={"tracks": mock_tracks}), \
             patch("plex_client.create_audio_playlist", return_value={"success": True, "ratingKey": "pk-101"}), \
             patch("dj.playlist_archive.archive_pushed_playlist") as mock_archive:

            # 1. Routine update trigger
            res_update = hevy_bridge.curate_and_push_hevy_routine(
                routine,
                trigger="routine_update",
            )
            self.assertTrue(res_update["success"])
            self.assertEqual(res_update["trigger"], "routine_update")
            self.assertEqual(res_update["trigger_label"], "Routine Updated")
            self.assertTrue(res_update["summary"].startswith("[Trigger: Routine Updated]"))
            self.assertEqual(res_update["curation_provenance"]["trigger"], "routine_update")
            self.assertEqual(res_update["curation_provenance"]["trigger_label"], "Routine Updated")
            self.assertTrue(any(m["module_id"] == "curation_trigger" for m in res_update["curation_provenance"]["modules"]))

            # Verify archive call captured provenance and summary
            call_kwargs = mock_archive.call_args[1]
            self.assertTrue(call_kwargs["summary"].startswith("[Trigger: Routine Updated]"))
            self.assertEqual(call_kwargs["curation_provenance"]["trigger"], "routine_update")

            # 2. Reroll trigger
            res_reroll = hevy_bridge.curate_and_push_hevy_routine(
                routine,
                force_reroll=True,
                trigger="reroll",
            )
            self.assertEqual(res_reroll["trigger"], "reroll")
            self.assertEqual(res_reroll["trigger_label"], "Manual Re-roll")
            self.assertTrue(res_reroll["summary"].startswith("[Trigger: Manual Re-roll]"))

            # 3. New routine trigger
            res_new = hevy_bridge.curate_and_push_hevy_routine(
                routine,
                trigger="new_routine",
            )
            self.assertEqual(res_new["trigger"], "new_routine")
            self.assertEqual(res_new["trigger_label"], "New Routine")
            self.assertTrue(res_new["summary"].startswith("[Trigger: New Routine]"))


if __name__ == "__main__":
    unittest.main()
