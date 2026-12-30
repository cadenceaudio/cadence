"""Tests for Generation Archive playlist ratings and Daily Cadence sync."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from dj import archive_dedupe, archive_ratings, playlist_archive
from pulse import history as pulse_history, mix_ratings
from web import actions as web_actions, permissions as web_permissions


def _write_archive(arch_dir: Path, stem: str, payload: dict) -> Path:
    path = arch_dir / f"{stem}.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestArchiveRatings(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.arch_dir = Path(self.tmpdir) / "playlist_archive"
        self.arch_dir.mkdir(parents=True, exist_ok=True)
        self.history_file = Path(self.tmpdir) / "daily_pulse_history.json"
        self.outcomes_file = Path(self.tmpdir) / "pulse_outcomes.json"
        self.now_ts = datetime(2026, 11, 30, 18, 5, tzinfo=timezone.utc).timestamp()

        self.sample_tracks = [
            {
                "rating_key": 7711,
                "title": "Midnight Signal",
                "artist": "Chromatics",
                "album": "Night Drive",
                "duration_ms": 240000,
                "loudness_lufs": -12.4,
            }
        ]

    def test_rate_rerate_clear_non_daily_archive_persists_across_twins(self):
        pushed_at = "2026-11-30T17:00:00+00:00"
        title = "[Cadence AI] - Synthwave Late Night"
        _write_archive(self.arch_dir, "plex_901", {
            "playlist_id": "plex_901",
            "title": title,
            "model": "gemini-3.5-flash",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        _write_archive(self.arch_dir, "nav_abc", {
            "playlist_id": "nav_abc",
            "title": title,
            "model": "",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        _write_archive(self.arch_dir, "_title_cadence_ai_synthwave_late_night", {
            "playlist_id": "plex_901",
            "title": title,
            "model": "gemini-3.5-flash",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        self.history_file.write_text("[]", encoding="utf-8")

        res = archive_ratings.rate_archived_playlist(
            "plex_901",
            "up",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["user_rating"], "up")
        self.assertIsNone(res["pulse_entry_id"])
        self.assertFalse(res["synced_to_daily_pulse"])
        self.assertFalse(self.outcomes_file.exists())

        for stem in ("plex_901", "nav_abc", "_title_cadence_ai_synthwave_late_night"):
            data = json.loads((self.arch_dir / f"{stem}.json").read_text(encoding="utf-8"))
            self.assertEqual(data["user_rating"], "up")
            self.assertIn("user_rating_at", data)

        # Re-rate via the twin id to 'down', then clear
        res2 = archive_ratings.rate_archived_playlist(
            "nav_abc",
            "down",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts + 30,
        )
        self.assertTrue(res2["success"])
        self.assertEqual(res2["user_rating"], "down")
        self.assertEqual(
            json.loads((self.arch_dir / "plex_901.json").read_text(encoding="utf-8"))["user_rating"],
            "down",
        )

        res3 = archive_ratings.rate_archived_playlist(
            "plex_901",
            "clear",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts + 60,
        )
        self.assertTrue(res3["success"])
        self.assertIsNone(res3["user_rating"])
        for stem in ("plex_901", "nav_abc", "_title_cadence_ai_synthwave_late_night"):
            data = json.loads((self.arch_dir / f"{stem}.json").read_text(encoding="utf-8"))
            self.assertNotIn("user_rating", data)
            self.assertNotIn("user_rating_at", data)

    def test_rate_daily_archive_syncs_history_and_outcomes_idempotently(self):
        pushed_at = "2026-11-30T18:01:00+00:00"
        _write_archive(self.arch_dir, "64580", {
            "playlist_id": "64580",
            "title": "[Cadence] - Continuous",
            "cycle_stage": "afternoon",
            "model": "gemini-3.5-flash-lite",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        self.history_file.write_text(json.dumps([
            {
                "id": "pulse_20261130_180115",
                "title": "[Cadence] - Continuous · Afternoon",
                "archetype": "Golden Hour",
                "playlist_id": "64580",
                "timestamp": "2026-11-30T18:01:15+00:00",
                "pulse_context": {
                    "daypart": "afternoon",
                    "pulse_method": "sonic_drift",
                    "pulse_method_configured": "rotate",
                },
            }
        ]), encoding="utf-8")

        res = archive_ratings.rate_archived_playlist(
            "64580",
            "ok",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertTrue(res["synced_to_daily_pulse"])
        self.assertEqual(res["pulse_entry_id"], "pulse_20261130_180115")

        res2 = archive_ratings.rate_archived_playlist(
            "64580",
            "up",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts + 20,
        )
        self.assertTrue(res2["success"])
        outcomes = json.loads(self.outcomes_file.read_text(encoding="utf-8"))
        bucket = outcomes["buckets"]["method|sonic_drift|afternoon"]
        self.assertAlmostEqual(bucket["weight"], mix_ratings.EXPLICIT_RATING_WEIGHT, places=3)
        self.assertAlmostEqual(bucket["sum"], mix_ratings.EXPLICIT_RATING_WEIGHT, places=3)

        hist = json.loads(self.history_file.read_text(encoding="utf-8"))
        self.assertEqual(hist[0]["user_rating"], "up")

    def test_daily_pulse_rating_and_reset_reflect_in_list_archived_playlists(self):
        pushed_at = "2026-11-30T18:01:00+00:00"
        _write_archive(self.arch_dir, "64580", {
            "playlist_id": "64580",
            "title": "[Cadence] - Continuous",
            "cycle_stage": "afternoon",
            "model": "gemini-3.5-flash",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        self.history_file.write_text(json.dumps([
            {
                "id": "pulse_20261130_180115",
                "title": "[Cadence] - Continuous · Afternoon",
                "archetype": "Golden Hour",
                "playlist_id": "",
                "timestamp": "2026-11-30T18:01:25+00:00",
                "pulse_context": {
                    "daypart": "afternoon",
                    "pulse_method": "context_archetype",
                    "pulse_method_configured": "rotate",
                },
            }
        ]), encoding="utf-8")

        mix_ratings.rate_daily_pulse_entry(
            "pulse_20261130_180115",
            "up",
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            now=self.now_ts,
        )

        hist_loader = lambda: json.loads(self.history_file.read_text(encoding="utf-8"))
        with patch.object(playlist_archive, "get_archive_dir", return_value=self.arch_dir), \
             patch.object(pulse_history, "load_daily_pulse_entries", side_effect=hist_loader):
            listed = playlist_archive.list_archived_playlists()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]["pulse_entry_id"], "pulse_20261130_180115")
            self.assertEqual(listed[0]["user_rating"], "up")

            mix_ratings.reset_mix_ratings(
                history_file=self.history_file,
                outcomes_file=self.outcomes_file,
            )
            listed_after_reset = playlist_archive.list_archived_playlists()
            self.assertEqual(listed_after_reset[0]["pulse_entry_id"], "pulse_20261130_180115")
            self.assertIsNone(listed_after_reset[0]["user_rating"])

    def test_reused_playlist_id_disambiguates_by_timestamp_window(self):
        pulse_entries = [
            {
                "id": "pulse_old",
                "title": "[Cadence] - Continuous · Morning",
                "playlist_id": "64580",
                "timestamp": "2026-11-28T07:00:00+00:00",
                "user_rating": "down",
            },
            {
                "id": "pulse_cur",
                "title": "[Cadence] - Continuous · Afternoon",
                "playlist_id": "64580",
                "timestamp": "2026-11-30T13:02:00+00:00",
                "user_rating": "up",
            },
        ]
        arch_entry = {
            "archive_id": "64580",
            "playlist_id": "64580",
            "title": "[Cadence] - Continuous",
            "display_title": "[Cadence] - Continuous · Afternoon",
            "pushed_at": "2026-11-30T13:01:40+00:00",
        }
        match = archive_ratings.find_matching_pulse_entry(arch_entry, pulse_entries)
        self.assertIsNotNone(match)
        self.assertEqual(match["id"], "pulse_cur")

        # Entry outside 120s window should NOT mismatch to pulse_old
        unrelated_day = {
            "archive_id": "64580",
            "playlist_id": "64580",
            "title": "[Cadence] - Continuous",
            "pushed_at": "2026-12-01T09:00:00+00:00",
        }
        self.assertIsNone(archive_ratings.find_matching_pulse_entry(unrelated_day, pulse_entries))

    def test_collapse_twins_inherits_user_rating(self):
        out = archive_dedupe.collapse_twins([
            {
                "archive_id": "nav22",
                "model": "",
                "title": "[Cadence AI] - Test",
                "pushed_at": "2026-11-30T12:00:00+00:00",
                "track_count": 10,
                "duration_ms": 1000,
                "user_rating": "ok",
            },
            {
                "archive_id": "plex11",
                "model": "gemini-3.5-flash",
                "title": "[Cadence AI] - Test",
                "pushed_at": "2026-11-30T12:00:05+00:00",
                "track_count": 10,
                "duration_ms": 1000,
                "user_rating": None,
            },
        ])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["archive_id"], "plex11")
        self.assertEqual(out[0]["user_rating"], "ok")

    def test_web_action_validation(self):
        kind, argv, _ = web_actions.build("rate_archived_playlist", {"archive_id": "64580", "rating": "up"})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--rate-archived-playlist=64580", "--mix-rating=up"])
        self.assertNotIn("rate_archived_playlist", web_permissions.EDIT_ACTIONS)

        with self.assertRaises(web_actions.ActionError):
            web_actions.build("rate_archived_playlist", {"archive_id": "64580", "rating": "five_stars"})
        with self.assertRaises(web_actions.ActionError):
            web_actions.build("rate_archived_playlist", {"archive_id": "--vault-reset", "rating": "up"})


if __name__ == "__main__":
    unittest.main()
