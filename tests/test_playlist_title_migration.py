"""Hermetic tests for in-place Navibeat-safe playlist title migration."""
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from core import playlist_title_migration as mig


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class PlaylistTitleMigrationTests(unittest.TestCase):
    def test_dry_run_plans_renames_without_mutating(self):
        plex_list = {
            "success": True,
            "playlists": [
                {"rating_key": "1", "title": "[Cadence AI] - Nocturnal Trip-Hop"},
                {"rating_key": "2", "title": "[Cadence] - Continuous · Morning"},
                {"rating_key": "3", "title": "User Custom - Mix"},
            ],
        }
        with patch("core.playlist_title_migration.plex_client.list_ai_playlists", return_value=plex_list), \
             patch("core.playlist_title_migration.plex_client.rename_plex_playlist") as rename_plex:
            res = mig.normalize_server_playlists(dry_run=True, servers_filter=["plex"])

        self.assertTrue(res["success"])
        self.assertTrue(res["dry_run"])
        self.assertEqual(res["planned_count"], 1)
        self.assertEqual(res["renamed_count"], 0)
        self.assertEqual(len(res["changes"]), 1)
        self.assertEqual(res["changes"][0]["new_title"], "[Cadence AI] - Nocturnal Trip\u2011Hop")
        rename_plex.assert_not_called()

    def test_renames_across_servers_skips_collisions_and_updates_snapshots(self):
        old_fit = "[Cadence Fit] - Gym Machine - 100% Pin-Selected - Lower Body & Core"
        new_fit = "[Cadence Fit] - Gym Machine - 100% Pin\u2011Selected \u00b7 Lower Body & Core"
        old_picks = "[Cadence] - Picks \u2022 Art Pop"
        new_picks = "[Cadence] - Picks \u00b7 Art Pop"
        old_ai = "[Cadence AI] - Trip-Hop"
        new_ai = "[Cadence AI] - Trip\u2011Hop"

        plex_list = {
            "success": True,
            "playlists": [
                {"rating_key": "p1", "title": old_fit},
                {"rating_key": "p2", "title": old_ai},
                {"rating_key": "p3", "title": new_ai},  # collision target already exists!
            ],
        }
        nav_list = {
            "success": True,
            "playlists": [
                {"rating_key": "n1", "title": old_picks},
            ],
        }
        jf_list = {
            "success": True,
            "playlists": [
                {"rating_key": "j1", "title": old_fit},
            ],
        }

        with tempfile.TemporaryDirectory() as tmp:
            snap_file = os.path.join(tmp, "hevy_routine_snapshots.json")
            with open(snap_file, "w", encoding="utf-8") as f:
                json.dump({"id:r1": {"routine_id": "r1", "playlist_title": old_fit}}, f)

            with patch("core.playlist_title_migration.plex_client.list_ai_playlists", return_value=plex_list), \
                 patch("core.playlist_title_migration.navidrome_client.list_navidrome_pulse_playlists", return_value=nav_list), \
                 patch("core.playlist_title_migration.jellyfin_playlists.list_jellyfin_pulse_playlists", return_value=jf_list), \
                 patch("core.playlist_title_migration.plex_client.rename_plex_playlist", return_value={"success": True}) as rn_p, \
                 patch("core.playlist_title_migration.navidrome_client.rename_navidrome_playlist", return_value={"success": True}) as rn_n, \
                 patch("core.playlist_title_migration.jellyfin_playlists.rename_jellyfin_playlist", return_value={"success": True}) as rn_j:
                res = mig.normalize_server_playlists(
                    dry_run=False,
                    servers_filter=["plex", "navidrome", "jellyfin"],
                    snapshot_path=snap_file,
                )

            with open(snap_file, "r", encoding="utf-8") as f:
                updated_snaps = json.load(f)

        self.assertTrue(res["success"])
        self.assertEqual(res["renamed_count"], 3)
        self.assertEqual(res["snapshots_updated"], 1)
        self.assertEqual(len(res["skipped_collisions"]), 1)
        self.assertEqual(res["skipped_collisions"][0]["old_title"], old_ai)
        rn_p.assert_called_once_with("p1", new_fit)
        rn_n.assert_called_once_with("n1", new_picks)
        rn_j.assert_called_once_with("j1", new_fit)
        self.assertEqual(updated_snaps["id:r1"]["playlist_title"], new_fit)


if __name__ == "__main__":
    unittest.main()
