"""Tests for iCloud Drive playlist auto-export scoping and pruning."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config  # noqa: F401
from commands import cli_args_extra
from dj.icloud_playlist_retention import (
    get_icloud_playlists_stats,
    is_placeholder_playlist_title,
    prune_icloud_playlists,
    should_auto_export_title,
)
from dj.m3u_export import auto_export_pushed_playlist_if_enabled, export_to_icloud_inbox


def _touch_playlist(folder: Path, stem: str, exts: tuple[str, ...], mtime: float) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for ext in exts:
        p = folder / f"{stem}{ext}"
        p.write_text("{}", encoding="utf-8")
        os.utime(p, (mtime, mtime))


class TestICloudPlaylistRetention(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.base = Path(self.tmp_dir)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_placeholder_and_scope_filtering(self):
        self.assertTrue(is_placeholder_playlist_title(""))
        self.assertTrue(is_placeholder_playlist_title("Playlist 67035"))
        self.assertTrue(is_placeholder_playlist_title("[Cadence Fit] - Available Slot - Ready for Next Workout"))
        self.assertFalse(is_placeholder_playlist_title("[Cadence] - Continuous · Morning"))

        self.assertFalse(should_auto_export_title("Playlist 67035", scope="all"))
        self.assertTrue(should_auto_export_title("[Cadence Fit] - Gym", scope="all"))

        # daily_and_ai: keeps Daily Cadence & AI DJ, drops Fit & Picks
        self.assertTrue(should_auto_export_title("[Cadence] - Continuous · Morning", scope="daily_and_ai"))
        self.assertTrue(should_auto_export_title("[Cadence] - Daily Mix", scope="daily_and_ai"))
        self.assertTrue(should_auto_export_title("[Cadence AI] - Late Night Chill", scope="daily_and_ai"))
        self.assertTrue(should_auto_export_title("[Pulse AI] - Halloween Darkwave", scope="daily_and_ai"))
        self.assertFalse(should_auto_export_title("[Cadence] - Picks · Post-Punk", scope="daily_and_ai"))
        self.assertFalse(should_auto_export_title("[Cadence Fit] - Gym", scope="daily_and_ai"))

        # continuous_only: keeps only Continuous & Daily
        self.assertTrue(should_auto_export_title("[Cadence] - Continuous", scope="continuous_only"))
        self.assertTrue(should_auto_export_title("[Cadence] - Continuous · Evening", scope="continuous_only"))
        self.assertTrue(should_auto_export_title("[Cadence] - Daily Mix", scope="continuous_only"))
        self.assertFalse(should_auto_export_title("[Cadence AI] - Late Night Chill", scope="continuous_only"))
        self.assertFalse(should_auto_export_title("[Cadence] - On Repeat", scope="continuous_only"))

    def test_prune_by_age_and_max_count_preserves_shortcuts_and_dotfiles(self):
        now = 1_800_000_000.0
        day = 86400.0

        # Shortcuts and dotfiles must never be touched
        shortcuts = self.base / "Shortcuts"
        shortcuts.mkdir(parents=True, exist_ok=True)
        sc_file = shortcuts / "Cadence to Apple Music.shortcut"
        sc_file.write_text("shortcut", encoding="utf-8")
        os.utime(sc_file, (now - 100 * day, now - 100 * day))

        latest = self.base / "latest"
        latest.mkdir(parents=True, exist_ok=True)
        ds_store = latest / ".DS_Store"
        ds_store.write_text("ds", encoding="utf-8")
        os.utime(ds_store, (now - 100 * day, now - 100 * day))

        # 4 playlists in latest: 1 expired (20d), 3 recent (1d, 2d, 5d)
        _touch_playlist(latest, "Old Mix", (".plif", ".m3u8"), now - 20 * day)
        _touch_playlist(latest, "Mix C", (".plif", ".m3u8"), now - 5 * day)
        _touch_playlist(latest, "Mix B", (".plif", ".m3u8"), now - 2 * day)
        _touch_playlist(latest, "Mix A", (".plif", ".m3u8"), now - 1 * day)

        # 2 playlists in inbox, 1 in processed
        inbox = self.base / "inbox"
        _touch_playlist(inbox, "Mix A", (".playlisty.json", ".plif", ".m3u8"), now - 1 * day)
        _touch_playlist(inbox, "Old Inbox", (".playlisty.json", ".plif", ".m3u8"), now - 30 * day)
        processed = self.base / "processed"
        _touch_playlist(processed, "Done Old", (".plif",), now - 25 * day)

        # Dry run first
        dry = prune_icloud_playlists(base_dir=self.base, max_count=2, max_age_days=14, dry_run=True, now_ts=now)
        self.assertTrue(dry["dry_run"])
        self.assertGreater(dry["removed_files"], 0)
        self.assertTrue((latest / "Old Mix.plif").exists())

        # Live prune: max_age=14 drops Old Mix, Old Inbox, Done Old; max_count=2 drops Mix C
        res = prune_icloud_playlists(base_dir=self.base, max_count=2, max_age_days=14, dry_run=False, now_ts=now)
        self.assertTrue(res["success"])
        self.assertEqual(res["remaining_playlists"], 2)
        self.assertTrue((latest / "Mix A.plif").exists())
        self.assertTrue((latest / "Mix B.m3u8").exists())
        self.assertFalse((latest / "Mix C.plif").exists())
        self.assertFalse((latest / "Old Mix.plif").exists())
        self.assertFalse((inbox / "Old Inbox.playlisty.json").exists())
        self.assertFalse((processed / "Done Old.plif").exists())
        self.assertTrue(sc_file.exists())
        self.assertTrue(ds_store.exists())

        stats = get_icloud_playlists_stats(base_dir=self.base)
        self.assertEqual(stats["playlist_count"], 2)
        self.assertEqual(stats["latest_count"], 2)
        self.assertEqual(stats["inbox_count"], 1)

    def test_auto_export_writes_latest_only_and_respects_scope(self):
        tracks = [{"title": "Track 1", "artist": "Artist 1", "album": "Album 1", "duration_ms": 200000}]

        def fake_cfg(key, default=""):
            mapping = {
                "ENABLE_PLAYLISTY": "true",
                "AUTO_EXPORT_ICLOUD_PLAYLISTS": "true",
                "ICLOUD_PLAYLISTS_SCOPE": "continuous_only",
                "ICLOUD_PLAYLISTS_MAX_COUNT": "0",
                "ICLOUD_PLAYLISTS_MAX_AGE_DAYS": "0",
            }
            return mapping.get(key, default)

        with patch("dj.m3u_export.config.get_config", side_effect=fake_cfg), \
             patch("dj.icloud_playlist_retention.config.get_config", side_effect=fake_cfg):
            # Fit mix is skipped under continuous_only
            self.assertIsNone(
                auto_export_pushed_playlist_if_enabled("[Cadence Fit] - Gym", tracks, inbox_dir=self.tmp_dir)
            )
            # Continuous mix writes only to latest/, not inbox/
            res = auto_export_pushed_playlist_if_enabled(
                "[Cadence] - Continuous · Morning", tracks, summary="Shift", inbox_dir=self.tmp_dir
            )
            self.assertIsNotNone(res)
            self.assertTrue(os.path.exists(res["latest_plif_path"]))
            self.assertTrue(os.path.exists(res["latest_m3u8_path"]))
            self.assertEqual(res["json_path"], "")
            self.assertFalse((self.base / "inbox").exists())

        # Manual export_to_icloud_inbox still writes both inbox/ and latest/
        with patch("dj.icloud_playlist_retention.config.get_config", side_effect=fake_cfg):
            manual = export_to_icloud_inbox("[Cadence AI] - Manual", tracks, summary="Manual", inbox_dir=self.tmp_dir)
        self.assertTrue(os.path.exists(manual["json_path"]))
        self.assertTrue(os.path.exists(manual["latest_plif_path"]))

    def test_cli_retention_and_prune_dispatch(self):
        import argparse
        parser = argparse.ArgumentParser()
        parser.add_argument("--dry-run", action="store_true")
        cli_args_extra.add_extra_args(parser)

        args = parser.parse_args([
            "--set-icloud-playlist-retention",
            "--icloud-scope", "daily_and_ai",
            "--icloud-max-count", "10",
            "--icloud-max-age-days", "7",
        ])

        with patch("commands.cli_args_extra.config.set_env_variable") as mock_set, \
             patch("commands.cli_args_extra.emit_json") as mock_emit, \
             patch("commands.cli_args_extra.get_icloud_playlists_scope", return_value="daily_and_ai"), \
             patch("commands.cli_args_extra.get_icloud_playlists_max_count", return_value=10), \
             patch("commands.cli_args_extra.get_icloud_playlists_max_age_days", return_value=7):
            handled = cli_args_extra.dispatch(args)
        self.assertTrue(handled)
        self.assertEqual(mock_set.call_count, 3)
        payload = mock_emit.call_args[0][0]
        self.assertEqual(payload["icloud_playlists_scope"], "daily_and_ai")

        prune_args = parser.parse_args(["--prune-icloud-playlists", "--dry-run"])
        with patch("commands.cli_args_extra.prune_icloud_playlists", return_value={"success": True, "dry_run": True}) as mock_prune, \
             patch("commands.cli_args_extra.emit_json") as mock_emit:
            handled = cli_args_extra.dispatch(prune_args)
        self.assertTrue(handled)
        mock_prune.assert_called_once_with(dry_run=True)
        self.assertTrue(mock_emit.call_args[0][0]["dry_run"])


if __name__ == "__main__":
    unittest.main()
