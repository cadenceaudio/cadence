"""
tests/test_archive_isolation.py
Verifies that test playlists, mock payloads, and dummy tracklists are strictly isolated
and never leak into the user's live ~/Library/Application Support/Cadence archive state.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dj import playlist_archive


class TestArchiveIsolation(unittest.TestCase):
    def test_is_test_artifact_detection(self):
        # Known test IDs
        self.assertTrue(playlist_archive._is_test_artifact({"playlist_id": "pl123", "tracks": []}))
        self.assertTrue(playlist_archive._is_test_artifact({"playlist_id": "999", "tracks": []}))
        self.assertTrue(playlist_archive._is_test_artifact({"playlist_id": "mock_playlist_456", "tracks": []}))

        # Known dummy track names
        self.assertTrue(playlist_archive._is_test_artifact({
            "playlist_id": "real_looking_id",
            "tracks": [{"title": "Song A", "artist": "Band A"}]
        }))
        self.assertTrue(playlist_archive._is_test_artifact({
            "playlist_id": "real_looking_id_2",
            "tracks": [{"title": "Track 1", "artist": "Artist 1"}]
        }))

        # Zero-duration dummy daily pulse tracks
        self.assertTrue(playlist_archive._is_test_artifact({
            "playlist_id": "some_id",
            "title": "[Pulse Daily] Friday",
            "tracks": [{"title": "Any Song", "artist": "Any Artist", "duration_ms": 0}]
        }))

        # Legitimate production playlist should NOT be flagged
        real_payload = {
            "playlist_id": "64238",
            "title": "[Pulse AI] Hypnotic Modular Flow",
            "tracks": [
                {
                    "rating_key": 54201,
                    "title": "Strobe",
                    "artist": "deadmau5",
                    "album": "For Lack of a Better Name",
                    "duration_ms": 637000,
                }
            ],
        }
        self.assertFalse(playlist_archive._is_test_artifact(real_payload))

    def test_archive_pushed_playlist_refuses_test_artifact(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("dj.playlist_archive.get_archive_dir", return_value=Path(tmpdir)):
                # Attempt to write test artifact
                playlist_archive.archive_pushed_playlist(
                    playlist_id="pl123",
                    title="[Pulse Daily] Friday",
                    tracks=[{"title": "Song A", "artist": "Band A"}],
                )
                files = list(Path(tmpdir).glob("*.json"))
                self.assertEqual(len(files), 0, "Test artifact should not be written to disk")

    def test_list_archived_playlists_self_heals_and_removes_test_files(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with patch("dj.playlist_archive.get_archive_dir", return_value=tmp_path):
                # Manually plant a test artifact on disk
                test_file = tmp_path / "999.json"
                test_file.write_text('{"playlist_id": "999", "title": "[Pulse Daily] Friday", "tracks": [{"title": "Song A", "artist": "Band A"}]}')
                slug_file = tmp_path / "_title_pulse_daily_friday.json"
                slug_file.write_text('{"playlist_id": "999", "title": "[Pulse Daily] Friday", "tracks": []}')

                # Call list_archived_playlists
                results = playlist_archive.list_archived_playlists()
                self.assertEqual(len(results), 0, "Self-healing should exclude and delete test artifacts")
                self.assertFalse(test_file.exists(), "Test file should be unlinked")
                self.assertFalse(slug_file.exists(), "Slug file should be unlinked")

    def test_non_ai_picks_and_personal_mixes_are_not_archived_and_auto_pruned(self):
        import push_dispatch
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir)
            with patch("dj.playlist_archive.get_archive_dir", return_value=tmp_path):
                # Attempting to archive a zero-LLM Pick or Personal Mix should be ignored
                playlist_archive.archive_pushed_playlist(
                    playlist_id="nav-pick-1",
                    title="[Cadence] - Picks · Singer‑Songwriter",
                    tracks=[{"title": "Real Track", "artist": "Real Artist", "rating_key": 42, "duration_ms": 210000}],
                    model="",
                )
                playlist_archive.archive_pushed_playlist(
                    playlist_id="nav-mix-1",
                    title="[Cadence] - Bass & Beats",
                    tracks=[{"title": "Real Track", "artist": "Real Artist", "rating_key": 42, "duration_ms": 210000}],
                    model="",
                )
                self.assertEqual(list(tmp_path.glob("*.json")), [])

                # Pre-existing non-AI Picks/Mixes archives and orphan _title_ slugs are pruned on list,
                # while real AI playlists stay intact.
                (tmp_path / "old_pick.json").write_text(
                    '{"playlist_id":"old_pick","title":"[Cadence] - Picks · Jazz","model":"","tracks":[{"title":"T","artist":"A","rating_key":10,"duration_ms":180000}]}'
                )
                (tmp_path / "old_mix.json").write_text(
                    '{"playlist_id":"old_mix","title":"[Cadence] - Rediscover","model":"","tracks":[{"title":"T","artist":"A","rating_key":10,"duration_ms":180000}]}'
                )
                (tmp_path / "_title_cadence_picks_downtempo.json").write_text(
                    '{"playlist_id":"orphan","title":"[Cadence] - Picks · Downtempo","model":"","tracks":[{"title":"T","artist":"A","rating_key":10,"duration_ms":180000}]}'
                )
                (tmp_path / "ai_keep.json").write_text(
                    '{"playlist_id":"ai_keep","title":"[Cadence] - Continuous · Morning","model":"gemini-3.5-flash","tracks":[{"title":"T","artist":"A","rating_key":10,"duration_ms":180000}]}'
                )
                results = playlist_archive.list_archived_playlists()
                self.assertEqual([r["playlist_id"] for r in results], ["ai_keep"])
                self.assertFalse((tmp_path / "old_pick.json").exists())
                self.assertFalse((tmp_path / "old_mix.json").exists())
                self.assertFalse((tmp_path / "_title_cadence_picks_downtempo.json").exists())
                self.assertTrue((tmp_path / "ai_keep.json").exists())

        # push_dispatch passes archive=False (and record_history=False for Jellyfin) on deterministic sources
        sample = {"title": "[Cadence] - Rediscover", "tracks": [{"title": "T", "artist": "A"}], "rationale": "r"}
        with patch.object(push_dispatch.navidrome_client, "push_playlist_to_navidrome", return_value={"success": True}) as nav_m, \
             patch.object(push_dispatch.jellyfin_playlists, "push_playlist_to_jellyfin", return_value={"success": True}) as jf_m:
            push_dispatch.push_to_server("navidrome", sample, source="personal_mixes")
            push_dispatch.push_to_server("jellyfin", sample, source="cadence_picks")
            self.assertFalse(nav_m.call_args.kwargs["archive"])
            self.assertFalse(jf_m.call_args.kwargs["archive"])
            self.assertFalse(jf_m.call_args.kwargs["record_history"])
            push_dispatch.push_to_server("navidrome", sample, source="staged_push")
            self.assertTrue(nav_m.call_args.kwargs["archive"])


if __name__ == "__main__":
    unittest.main()
