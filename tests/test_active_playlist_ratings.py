"""Tests for Active on Server playlist ratings, hydration, and cross-store sync."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import active_playlist_ratings, archive_ratings, playlist_rating_store  # noqa: E402
from pulse import mix_ratings
from web import actions as web_actions


def _write_archive(arch_dir: Path, stem: str, payload: dict) -> Path:
    path = arch_dir / f"{stem}.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


class TestActivePlaylistRatings(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmpdir, ignore_errors=True)
        self.arch_dir = Path(self.tmpdir) / "playlist_archive"
        self.arch_dir.mkdir(parents=True, exist_ok=True)
        self.history_file = Path(self.tmpdir) / "daily_pulse_history.json"
        self.outcomes_file = Path(self.tmpdir) / "pulse_outcomes.json"
        self.ratings_file = Path(self.tmpdir) / "active_playlist_ratings.json"
        self.now_ts = datetime(2026, 12, 3, 13, 30, tzinfo=timezone.utc).timestamp()
        self.sample_tracks = [
            {
                "rating_key": 7711,
                "title": "Midnight Signal",
                "artist": "Chromatics",
                "album": "Night Drive",
                "duration_ms": 240000,
            }
        ]

    def test_hydrate_resolves_archive_twins_pulse_and_sidecar_precedence(self):
        archives = [
            {
                "archive_id": "65450",
                "playlist_id": "65450",
                "twin_ids": ["nav_morning"],
                "title": "[Cadence] - Continuous · Morning",
                "pushed_at": "2026-12-03T12:00:00+00:00",
                "user_rating": "up",  # superseded by pulse_history below
                "pulse_entry_id": "pulse_am",
            },
            {
                "archive_id": "65449",
                "playlist_id": "65449",
                "twin_ids": ["nav_fresh"],
                "title": "[Cadence] - Fresh Arrivals",
                "pushed_at": "2026-12-03T05:00:00+00:00",
                "user_rating": "ok",
                "pulse_entry_id": None,
            },
        ]
        pulses = [
            {
                "id": "pulse_am",
                "playlist_id": "65450",
                "title": "[Cadence] - Continuous · Morning",
                "timestamp": "2026-12-03T12:00:00+00:00",
                "user_rating": "down",
            }
        ]
        playlist_rating_store.set_sidecar_rating(
            "65404",
            "up",
            all_ids=["65404", "nav_downtempo"],
            title="[Cadence] - Picks · Downtempo",
            ratings_file=self.ratings_file,
            now_ts=self.now_ts,
        )

        active = [
            {"rating_key": "65450", "plex_rating_key": "65450", "navidrome_id": "nav_morning", "title": "[Cadence] - Continuous · Morning"},
            {"rating_key": "65449", "plex_rating_key": "65449", "navidrome_id": "nav_fresh", "title": "[Cadence] - Fresh Arrivals"},
            {"rating_key": "nav_downtempo", "navidrome_id": "nav_downtempo", "title": "[Cadence] - Picks · Downtempo"},
            {"rating_key": "65411", "title": "[Cadence] - Daily Mix"},
        ]

        active_playlist_ratings.hydrate_active_playlist_ratings(
            active,
            archive_entries=archives,
            history_entries=pulses,
            ratings_file=self.ratings_file,
        )

        self.assertEqual(active[0]["user_rating"], "down")
        self.assertEqual(active[0]["archive_id"], "65450")
        self.assertEqual(active[0]["pulse_entry_id"], "pulse_am")

        self.assertEqual(active[1]["user_rating"], "ok")
        self.assertEqual(active[1]["archive_id"], "65449")
        self.assertIsNone(active[1]["pulse_entry_id"])

        self.assertEqual(active[2]["user_rating"], "up")
        self.assertIsNone(active[2]["archive_id"])

        self.assertIsNone(active[3]["user_rating"])

    def test_rate_and_clear_archived_active_playlist_syncs_twins_and_pulse(self):
        pushed_at = "2026-12-03T12:03:00+00:00"
        title = "[Cadence] - Continuous · Morning"
        _write_archive(self.arch_dir, "65450", {
            "playlist_id": "65450",
            "title": title,
            "model": "gemini-3.5-flash-lite",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        _write_archive(self.arch_dir, "nav_46j", {
            "playlist_id": "nav_46j",
            "title": title,
            "model": "",
            "pushed_at": pushed_at,
            "tracks": self.sample_tracks,
        })
        self.history_file.write_text(json.dumps([
            {
                "id": "pulse_20261203_120346",
                "playlist_id": "65450",
                "title": title,
                "timestamp": pushed_at,
                "pulse_context": {"pulse_method": "context_archetype", "daypart": "morning"},
            }
        ]), encoding="utf-8")

        res = active_playlist_ratings.rate_active_playlist(
            "65450",
            "up",
            alt_ids=["nav_46j"],
            title=title,
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["archive_id"], "65450")
        self.assertEqual(res["user_rating"], "up")
        self.assertEqual(res["pulse_entry_id"], "pulse_20261203_120346")
        self.assertTrue(res["synced_to_daily_pulse"])

        self.assertEqual(json.loads((self.arch_dir / "65450.json").read_text())["user_rating"], "up")
        self.assertEqual(json.loads((self.arch_dir / "nav_46j.json").read_text())["user_rating"], "up")
        self.assertEqual(json.loads(self.history_file.read_text())[0]["user_rating"], "up")
        self.assertTrue(self.outcomes_file.exists())

        # Clear via archive_ratings and verify sidecar + pulse clear together
        clr = archive_ratings.rate_archived_playlist(
            "65450",
            "clear",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts + 60,
        )
        self.assertTrue(clr["success"])
        self.assertIsNone(clr["user_rating"])
        self.assertNotIn("user_rating", json.loads((self.arch_dir / "65450.json").read_text()))
        self.assertNotIn("user_rating", json.loads(self.history_file.read_text())[0])
        self.assertEqual(playlist_rating_store.load_ratings_map(self.ratings_file), {})

    def test_rate_and_clear_unarchived_active_playlist_persists_across_ids(self):
        self.history_file.write_text("[]", encoding="utf-8")
        res = active_playlist_ratings.rate_active_playlist(
            "65404",
            "ok",
            alt_ids=["4zyytCKlNjsGQJMDFoCO86"],
            title="[Cadence] - Picks · Downtempo",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertIsNone(res["archive_id"])
        self.assertEqual(res["user_rating"], "ok")
        self.assertFalse(res["synced_to_daily_pulse"])

        hydrated = [{"rating_key": "4zyytCKlNjsGQJMDFoCO86", "navidrome_id": "4zyytCKlNjsGQJMDFoCO86"}]
        active_playlist_ratings.hydrate_active_playlist_ratings(
            hydrated,
            archive_entries=[],
            history_entries=[],
            ratings_file=self.ratings_file,
        )
        self.assertEqual(hydrated[0]["user_rating"], "ok")

        clr = active_playlist_ratings.rate_active_playlist(
            "65404",
            "clear",
            alt_ids=["4zyytCKlNjsGQJMDFoCO86"],
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts + 30,
        )
        self.assertTrue(clr["success"])
        self.assertIsNone(clr["user_rating"])
        self.assertEqual(playlist_rating_store.load_ratings_map(self.ratings_file), {})

    def test_unarchived_daily_pulse_playlist_syncs_and_resets_cleanly(self):
        self.history_file.write_text(json.dumps([
            {
                "id": "pulse_pruned",
                "playlist_id": "65399",
                "title": "[Cadence] - Continuous · Evening",
                "timestamp": "2026-11-29T23:00:00+00:00",
                "pulse_context": {"pulse_method": "sonic_drift", "daypart": "evening"},
            }
        ]), encoding="utf-8")

        res = active_playlist_ratings.rate_active_playlist(
            "65399",
            "down",
            title="[Cadence] - Continuous · Evening",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts,
        )
        self.assertTrue(res["success"])
        self.assertTrue(res["synced_to_daily_pulse"])
        self.assertEqual(res["pulse_entry_id"], "pulse_pruned")

        # Also rate an unrelated standalone active playlist
        active_playlist_ratings.rate_active_playlist(
            "65027",
            "up",
            title="[Cadence AI] - Krush Hour",
            archive_dir=self.arch_dir,
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
            now=self.now_ts,
        )

        reset_res = mix_ratings.reset_mix_ratings(
            history_file=self.history_file,
            outcomes_file=self.outcomes_file,
            ratings_file=self.ratings_file,
        )
        self.assertTrue(reset_res["success"])
        self.assertNotIn("user_rating", json.loads(self.history_file.read_text())[0])

        sidecar = playlist_rating_store.load_ratings_map(self.ratings_file)
        self.assertNotIn("65399", sidecar)
        self.assertEqual(sidecar["65027"]["rating"], "up")

    def test_web_action_rate_active_playlist_validation(self):
        spec = web_actions.ACTIONS["rate_active_playlist"]
        self.assertEqual(spec[0], "write")
        argv = spec[1]({
            "playlist_id": "65451",
            "rating": "up",
            "alt_ids": ["7qTcx3l4tRFbnS2W7fRNSv"],
            "title": "[Cadence] - Continuous · Afternoon",
        })
        self.assertEqual(
            argv,
            [
                "--rate-active-playlist=65451",
                "--mix-rating=up",
                "--alt-ids=7qTcx3l4tRFbnS2W7fRNSv",
                "--playlist-title=[Cadence] - Continuous · Afternoon",
            ],
        )
        with self.assertRaises(web_actions.ActionError):
            spec[1]({"playlist_id": "65451", "rating": "bad"})
        with self.assertRaises(web_actions.ActionError):
            spec[1]({"playlist_id": "../bad", "rating": "up"})
        with self.assertRaises(web_actions.ActionError):
            spec[1]({"playlist_id": "65451", "rating": "up", "alt_ids": ["../bad"]})


if __name__ == "__main__":
    unittest.main()
