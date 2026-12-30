"""
tests/test_m3u_export.py
Hermetic unit tests for Extended M3U8 generation, offline archive handling,
CLI actions, and Web Remote Access download endpoints.
"""
import io
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import config
from dj.m3u_export import (
    archive_m3u_playlist,
    export_m3u8_file,
    generate_m3u8_content,
    sanitize_filename,
)


class TestM3UExport(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.orig_app_support = config.APP_SUPPORT_STATE_DIR
        config.APP_SUPPORT_STATE_DIR = self.tmp_dir

    def tearDown(self):
        config.APP_SUPPORT_STATE_DIR = self.orig_app_support
        import shutil
        if os.path.exists(self.tmp_dir):
            try:
                shutil.rmtree(self.tmp_dir)
            except Exception:
                pass

    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("Valid Name"), "Valid Name")
        self.assertEqual(sanitize_filename('Bad/Name:With*Chars?"<>|'), "BadNameWithChars")
        self.assertEqual(sanitize_filename("...dots..."), "dots")
        self.assertEqual(sanitize_filename(""), "Playlist")

    def test_generate_m3u8_content(self):
        tracks = [
            {
                "rating_key": 101,
                "title": "Night Moves",
                "artist": "Roosevelt",
                "duration_ms": 245000,
            },
            {
                "rating_key": 102,
                "title": "Starálfur",
                "artist": "Sigur Rós",
                "duration_ms": 380000,
            },
            {
                "rating_key": 103,
                "title": "Missing Duration Track",
                "artist": "Ambient Artist",
            },
        ]
        content = generate_m3u8_content("[Cadence AI] - Morning Awakening", tracks)
        lines = content.strip().split("\n")

        self.assertEqual(lines[0], "#EXTM3U")
        self.assertEqual(lines[1], "#EXTENC:UTF-8")
        self.assertEqual(lines[2], "#PLAYLIST:[Cadence AI] - Morning Awakening")

        # Track 1
        self.assertEqual(lines[3], "#EXTINF:245,Night Moves - Roosevelt")
        self.assertEqual(lines[4], "/Cadence/001_Night_Moves.m4a")

        # Track 2 (UTF-8)
        self.assertEqual(lines[5], "#EXTINF:380,Starálfur - Sigur Rós")
        self.assertEqual(lines[6], "/Cadence/002_Starálfur.m4a")

        # Track 3 (fallback duration 180s)
        self.assertEqual(lines[7], "#EXTINF:180,Missing Duration Track - Ambient Artist")
        self.assertEqual(lines[8], "/Cadence/003_Missing_Duration_Track.m4a")

    def test_export_m3u8_file(self):
        tracks = [
            {"title": "Awake", "artist": "Tycho", "duration_ms": 283000}
        ]
        out_file = os.path.join(self.tmp_dir, "exports", "Awake Mix.m3u8")
        res = export_m3u8_file("Awake Mix", tracks, out_file)

        self.assertTrue(res["success"])
        self.assertTrue(os.path.exists(out_file))
        with open(out_file, "r", encoding="utf-8") as f:
            saved = f.read()
        self.assertIn("#PLAYLIST:Awake Mix", saved)
        self.assertIn("#EXTINF:283,Awake - Tycho", saved)
        self.assertIn("/Cadence/001_Awake.m4a", saved)

    def test_archive_m3u_playlist(self):
        tracks = [
            {"title": "Solaris", "artist": "Photay", "duration_ms": 210000}
        ]
        prov = {"strategy": "sonic_flow", "tempo_bpm": 118}
        aid = archive_m3u_playlist(
            title="[Cadence AI] - Solaris Flow",
            tracks=tracks,
            summary="A deep melodic sonic journey",
            model="gemini-3.8-flash",
            curation_provenance=prov,
        )

        self.assertTrue(aid.startswith("m3u_"))
        from dj.playlist_archive import get_archived_playlist, list_archived_playlists

        arch = get_archived_playlist(aid)
        self.assertIsNotNone(arch)
        self.assertEqual(arch["title"], "[Cadence AI] - Solaris Flow")
        self.assertEqual(arch["destinations"], ["m3u"])
        self.assertFalse(arch["pushed_to_server"])
        self.assertEqual(arch["model"], "gemini-3.8-flash")
        self.assertEqual(arch["curation_provenance"]["strategy"], "sonic_flow")

        # Verify listed in archive
        all_archived = list_archived_playlists()
        matching = [a for a in all_archived if a["archive_id"] == aid]
        self.assertEqual(len(matching), 1)
        self.assertEqual(matching[0]["destinations"], ["m3u"])
        self.assertFalse(matching[0]["pushed_to_server"])

    def test_cli_export_m3u_staged_and_archive_clear(self):
        from commands import cli_playlists
        from state.repository import StateRepository
        from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, StagedTrack

        repo = StateRepository(state_dir=self.tmp_dir)
        env = StagedPlaylistEnvelope(
            schema_version=2,
            candidate_a=ModelCandidatePayload(
                model_id="gemini-3.8-flash",
                provider="gemini",
                playlist_title="[Cadence AI] - Test Mix",
                rationale="Testing staged export",
                tracks=[
                    StagedTrack(rating_key=901, title="Track One", artist="Artist One", duration_ms=200000)
                ],
                track_count=1,
            )
        )
        repo.save_staged_playlist(env)

        out_path = os.path.join(self.tmp_dir, "test_staged.m3u8")
        args = MagicMock()
        args.export_m3u_staged = out_path
        args.archive_and_clear = True

        with patch("commands.cli_playlists.emit_json") as mock_emit, \
             patch("commands.cli_playlists.config.APP_SUPPORT_STATE_DIR", self.tmp_dir), \
             patch("dj.m3u_export.APP_SUPPORT_STATE_DIR", self.tmp_dir), \
             patch("dj.playlist_archive.APP_SUPPORT_STATE_DIR", self.tmp_dir):
            success = cli_playlists.run_export_m3u_staged(args)

        self.assertTrue(success)
        mock_emit.assert_called_once()
        payload = mock_emit.call_args[0][0]
        self.assertTrue(payload["success"])
        self.assertTrue(payload.get("archived"))
        self.assertTrue(payload.get("cleared_staged"))
        self.assertTrue(os.path.exists(out_path))

        # Staged queue should now be empty
        self.assertIsNone(repo.load_staged_playlist())

    def test_web_m3u_handler(self):
        from web import m3u_handler
        from state.repository import StateRepository
        from state.models import StagedPlaylistEnvelope, ModelCandidatePayload, StagedTrack
        import urllib.parse

        repo = StateRepository(state_dir=self.tmp_dir)
        env = StagedPlaylistEnvelope(
            schema_version=2,
            candidate_a=ModelCandidatePayload(
                model_id="gemini-3.8-flash",
                provider="gemini",
                playlist_title="[Cadence AI] - Web Staged",
                rationale="Web download test",
                tracks=[
                    StagedTrack(rating_key=999, title="Web Song", artist="Web Artist", duration_ms=195000)
                ],
                track_count=1,
            )
        )
        repo.save_staged_playlist(env)

        mock_handler = MagicMock()
        url = urllib.parse.urlparse("/api/m3u/staged?archive_and_clear=1")

        with patch("dj.m3u_export.APP_SUPPORT_STATE_DIR", self.tmp_dir), \
             patch("dj.playlist_archive.APP_SUPPORT_STATE_DIR", self.tmp_dir):
            m3u_handler.handle_m3u(mock_handler, url, {}, "127.0.0.1", "admin")

        mock_handler._send.assert_called_once()
        status, body = mock_handler._send.call_args[0][0], mock_handler._send.call_args[0][1]
        extra = mock_handler._send.call_args[1].get("extra", {})

        self.assertEqual(status, 200)
        self.assertIn(b"#PLAYLIST:[Cadence AI] - Web Staged", body)
        self.assertIn(b"#EXTINF:195,Web Song - Web Artist", body)
        self.assertIn("attachment", extra.get("Content-Disposition", ""))

    def test_plif_export_and_shortcut_payload(self):
        from dj.m3u_export import export_plif_file, generate_plif_content, generate_playlisty_shortcut_payload, export_to_icloud_inbox
        tracks = [
            {"title": "Track One", "artist": "Artist One", "album": "Album One", "duration_ms": 200000},
            {"title": "Track Two", "artist": "Artist Two", "album": "Album Two", "duration_ms": 180000},
        ]
        plif_str = generate_plif_content("[Cadence AI] - Test Mix", tracks, summary="AI Rationale")
        plif_json = json.loads(plif_str)

        self.assertEqual(plif_json["app_id"], "com.obdura.playlistimport")
        self.assertEqual(len(plif_json["playlists"]), 1)
        self.assertEqual(plif_json["playlists"][0]["caption"], "[Cadence AI] - Test Mix")
        self.assertEqual(plif_json["playlists"][0]["description"], "AI Rationale")
        self.assertEqual(len(plif_json["playlists"][0]["rows"]), 2)
        self.assertEqual(plif_json["playlists"][0]["rows"][0]["album"], "Album One")

        out_plif = os.path.join(self.tmp_dir, "test.plif")
        res = export_plif_file("[Cadence AI] - Test Mix", tracks, out_plif)
        self.assertTrue(res["success"])
        self.assertTrue(os.path.exists(out_plif))

        sc_payload = generate_playlisty_shortcut_payload("[Cadence] - Daily Mix", tracks, summary="Daily Pulse")
        self.assertTrue(sc_payload["is_rolling_daily"])
        self.assertIn('"Track One","Artist One","Album One"', sc_payload["csv_text"])

        # Seed legacy timestamped/slugged inbox files to verify cleanup on re-export
        legacy_inbox = os.path.join(self.tmp_dir, "inbox")
        os.makedirs(legacy_inbox, exist_ok=True)
        for ext in (".playlisty.json", ".plif", ".m3u8"):
            with open(os.path.join(legacy_inbox, f"20261112_120000_cadence_ai_inbox_mix{ext}"), "w", encoding="utf-8") as f:
                f.write("{}")

        inbox_res = export_to_icloud_inbox("[Cadence AI] - Inbox Mix", tracks, summary="Inbox", inbox_dir=self.tmp_dir)
        self.assertTrue(inbox_res["success"])
        self.assertTrue(os.path.exists(inbox_res["json_path"]))
        self.assertTrue(os.path.exists(inbox_res["plif_path"]))
        self.assertTrue(os.path.exists(inbox_res["m3u8_path"]))
        self.assertTrue(os.path.exists(inbox_res["latest_plif_path"]))
        self.assertTrue(os.path.exists(inbox_res["latest_m3u8_path"]))
        self.assertEqual(os.path.basename(inbox_res["json_path"]), "[Cadence AI] - Inbox Mix.playlisty.json")
        self.assertEqual(os.path.basename(inbox_res["plif_path"]), "[Cadence AI] - Inbox Mix.plif")
        self.assertEqual(os.path.basename(inbox_res["m3u8_path"]), "[Cadence AI] - Inbox Mix.m3u8")

        # Verify deduplication in inbox/ when re-exporting the same playlist title
        inbox_res2 = export_to_icloud_inbox("[Cadence AI] - Inbox Mix", tracks, summary="Updated Inbox", inbox_dir=self.tmp_dir)
        self.assertTrue(inbox_res2["success"])
        inbox_files = os.listdir(inbox_res2["inbox_dir"])
        json_files = [f for f in inbox_files if f.endswith(".playlisty.json")]
        plif_files = [f for f in inbox_files if f.endswith(".plif")]
        m3u8_files = [f for f in inbox_files if f.endswith(".m3u8")]
        self.assertEqual(json_files, ["[Cadence AI] - Inbox Mix.playlisty.json"])
        self.assertEqual(plif_files, ["[Cadence AI] - Inbox Mix.plif"])
        self.assertEqual(m3u8_files, ["[Cadence AI] - Inbox Mix.m3u8"])

    def test_auto_export_pushed_playlist_if_enabled(self):
        from dj.m3u_export import auto_export_pushed_playlist_if_enabled
        tracks = [{"title": "Cont Track", "artist": "Cont Artist", "album": "Cont Album", "duration_ms": 210000}]

        # Disabled by default -> returns None
        with patch("dj.m3u_export.config.get_config", return_value="false"):
            self.assertIsNone(auto_export_pushed_playlist_if_enabled("[Cadence] - Continuous", tracks, inbox_dir=self.tmp_dir))

        # Enabled -> exports to inbox/ and latest/
        def fake_cfg(key, default=""):
            if key in ("ENABLE_PLAYLISTY", "AUTO_EXPORT_ICLOUD_PLAYLISTS"):
                return "true"
            return default

        with patch("dj.m3u_export.config.get_config", side_effect=fake_cfg):
            res = auto_export_pushed_playlist_if_enabled("[Cadence] - Continuous", tracks, summary="Continuous Shift", inbox_dir=self.tmp_dir)
        self.assertIsNotNone(res)
        self.assertTrue(res["success"])
        self.assertTrue(os.path.exists(res["latest_plif_path"]))
        self.assertTrue(res["latest_plif_path"].endswith("[Cadence] - Continuous.plif"))


if __name__ == "__main__":
    unittest.main()
