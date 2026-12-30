import unittest
from unittest.mock import patch
import sys
import os

# Add src to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))
import hevy_bridge


class TestHevyRevisionArbitration(unittest.TestCase):
    def test_merge_routine_revision_newer_candidate_wins(self):
        older = {
            "id": "older-uuid-1",
            "title": "[Home DB] Upper Body Split",
            "updated_at": "2026-10-30T21:18:39.762Z",
            "created_at": "2026-10-30T19:55:12.048Z",
            "duration_minutes": 36,
            "folder_id": 3822810,
            "folder_name": "Dumbbell",
            "last_performed_at": "2026-10-30T20:32:32+00:00",
            "times_completed": 1,
            "alias_ids": ["older-uuid-1"],
        }
        newer = {
            "id": "newer-uuid-2",
            "title": "[Home DB] Upper Body Split",
            "updated_at": "2026-11-02T18:41:54.253Z",
            "created_at": "2026-11-02T18:41:54.253Z",
            "duration_minutes": 40,
            "folder_id": None,
            "folder_name": "Unassigned",
            "last_performed_at": "",
            "times_completed": 0,
            "alias_ids": ["newer-uuid-2"],
        }

        winner = hevy_bridge._merge_routine_revision(older, newer)
        self.assertEqual(winner["id"], "newer-uuid-2")
        self.assertEqual(winner["updated_at"], "2026-11-02T18:41:54.253Z")
        self.assertEqual(winner["duration_minutes"], 40)
        # Inherits folder from older because newer was None
        self.assertEqual(winner["folder_id"], 3822810)
        self.assertEqual(winner["folder_name"], "Dumbbell")
        # Inherits workout history from older
        self.assertEqual(winner["last_performed_at"], "2026-10-30T20:32:32+00:00")
        self.assertEqual(winner["times_completed"], 1)
        # Both IDs preserved
        self.assertIn("older-uuid-1", winner["alias_ids"])
        self.assertIn("newer-uuid-2", winner["alias_ids"])

    def test_merge_routine_revision_older_candidate_does_not_clobber(self):
        newer = {
            "id": "newer-uuid-2",
            "title": "[Home DB] Upper Body Split",
            "updated_at": "2026-11-02T18:41:54.253Z",
            "created_at": "2026-11-02T18:41:54.253Z",
            "duration_minutes": 40,
            "alias_ids": ["newer-uuid-2"],
        }
        older = {
            "id": "older-uuid-1",
            "title": "[Home DB] Upper Body Split",
            "updated_at": "2026-10-30T21:18:39.762Z",
            "created_at": "2026-10-30T19:55:12.048Z",
            "duration_minutes": 36,
            "alias_ids": ["older-uuid-1"],
        }

        winner = hevy_bridge._merge_routine_revision(newer, older)
        self.assertEqual(winner["id"], "newer-uuid-2")
        self.assertEqual(winner["updated_at"], "2026-11-02T18:41:54.253Z")
        self.assertIn("older-uuid-1", winner["alias_ids"])
        self.assertIn("newer-uuid-2", winner["alias_ids"])

    @patch("hevy_bridge.curate_and_push_hevy_routine")
    @patch("hevy_bridge.enrich_routines_with_sync_status")
    @patch("hevy_bridge.get_all_hevy_routines")
    @patch("hevy_playlist_sync.save_playlist_sync_state")
    @patch("hevy_playlist_sync.load_playlist_sync_state")
    def test_auto_sync_hevy_events_target_routine_reroll_persists_state(
        self, mock_load, mock_save, mock_get_all, mock_enrich, mock_curate
    ):
        routine = {
            "id": "newer-uuid-2",
            "title": "[Home DB] Upper Body Split",
            "updated_at": "2026-11-02T18:41:54.253Z",
            "alias_ids": ["older-uuid-1", "newer-uuid-2"],
        }
        mock_get_all.return_value = [routine]
        mock_enrich.return_value = [routine]
        mock_load.return_value = {
            "playlists": {
                "older-uuid-1": {"plex_rating_key": "64201", "playlist_title": "[Pulse Hevy] - Upper Body Split"}
            },
            "routine_snapshots": {},
        }
        mock_curate.return_value = {
            "success": True,
            "routine_id": "newer-uuid-2",
            "playlist_title": "[Pulse Hevy] - Upper Body Split",
            "plex_rating_key": "64201",
            "track_count": 12,
            "destinations": ["plex", "navidrome"],
            "content_hash": "hash123",
        }

        res = hevy_bridge.auto_sync_hevy_events(
            target_routine_id="older-uuid-1",
            force_reroll=True,
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["manual_curated"]["track_count"], 12)
        mock_curate.assert_called_once()
        # Verify existing_entry from alias was passed into curate_and_push_hevy_routine
        self.assertEqual(
            mock_curate.call_args.kwargs.get("existing_entry", {}).get("plex_rating_key"),
            "64201",
        )
        mock_save.assert_called_once()
        saved_state = mock_save.call_args[0][0]
        self.assertIn("newer-uuid-2", saved_state["playlists"])
        self.assertIn("newer-uuid-2", saved_state["routine_snapshots"])


if __name__ == "__main__":
    unittest.main()
