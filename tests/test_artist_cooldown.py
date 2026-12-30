import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

os.environ["CADENCE_ENV"] = "test"
if not os.environ.get("CADENCE_APP_SUPPORT_DIR"):
    _TEST_SUPPORT_DIR = tempfile.mkdtemp(prefix="cadence_test_artist_cooldown_")
    os.environ["CADENCE_APP_SUPPORT_DIR"] = _TEST_SUPPORT_DIR

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import config
from commands.cli_cooldown import get_cooldown_artists_payload, set_cooldown_bypass_list
from dj.cooldown import active_cooldown_artists, build_skip_cooldown_provenance, get_cooldown_days
from dj.history import load_and_migrate_history_data, load_dj_history, record_used_tracks


class TestArtistCooldown(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="cadence_cooldown_case_")
        self.history_file = os.path.join(self.tmpdir, "ai_dj_history.json")
        os.environ["ARTIST_COOLDOWN_DAYS"] = "21"
        os.environ["COOLDOWN_BYPASS_ARTISTS"] = ""
        os.environ["ENABLE_COOLDOWN_HISTORY"] = "true"
        config._FILE_ENV["ARTIST_COOLDOWN_DAYS"] = "21"
        config._FILE_ENV["COOLDOWN_BYPASS_ARTISTS"] = ""
        config._FILE_ENV["ENABLE_COOLDOWN_HISTORY"] = "true"

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_migration_assigns_now_timestamp_and_persists(self):
        now = 1_700_000_000.0
        legacy_payload = {
            "recent_keys": [101, 102],
            "recent_signatures": ["daftpunk::onemoretime"],
            "recent_artists": ["daftpunk", "washedout"],
        }
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump(legacy_payload, f)

        migrated = load_and_migrate_history_data(history_file=self.history_file, days=21, now=now)
        self.assertIn("artist_last_used", migrated)
        self.assertEqual(set(migrated["artist_last_used"].keys()), {"daftpunk", "washedout"})
        self.assertEqual(migrated["artist_last_used"]["daftpunk"]["ts"], now)
        self.assertEqual(migrated["artist_last_used"]["washedout"]["ts"], now)

        # Verify atomic persistence to disk
        with open(self.history_file, "r", encoding="utf-8") as f:
            on_disk = json.load(f)
        self.assertIn("artist_last_used", on_disk)
        self.assertEqual(on_disk["artist_last_used"]["daftpunk"]["ts"], now)

        # Cooling down for full window: still active 20 days later, expired at 22 days
        active_20d = active_cooldown_artists(days=21, bypass=[], history_file=self.history_file, now=now + 20 * 86400)
        self.assertEqual(active_20d, {"daftpunk", "washedout"})

        active_22d = active_cooldown_artists(days=21, bypass=[], history_file=self.history_file, now=now + 22 * 86400)
        self.assertEqual(active_22d, set())

    def test_window_expiry_prunes_old_artists(self):
        now = 1_700_000_000.0
        record_used_tracks(
            [{"rating_key": 1, "artist": "Old Artist", "title": "Song A"}],
            history_file=self.history_file,
            now=now - (25 * 86400),
        )
        record_used_tracks(
            [{"rating_key": 2, "artist": "Recent Artist", "title": "Song B"}],
            history_file=self.history_file,
            now=now - (5 * 86400),
        )

        active = active_cooldown_artists(days=21, bypass=[], history_file=self.history_file, now=now)
        self.assertEqual(active, {"recentartist"})

        with open(self.history_file, "r", encoding="utf-8") as f:
            on_disk = json.load(f)
        # Out-of-window artists stay on disk (so the window can be raised again) until the 90-day ceiling.
        self.assertIn("oldartist", on_disk["artist_last_used"])
        self.assertIn("recentartist", on_disk["artist_last_used"])
        load_and_migrate_history_data(history_file=self.history_file, now=now + 70 * 86400)
        with open(self.history_file, "r", encoding="utf-8") as f:
            pruned = json.load(f)
        self.assertNotIn("oldartist", pruned["artist_last_used"])
        self.assertNotIn("oldartist", pruned["recent_artists"])
        self.assertEqual(on_disk["artist_last_used"]["recentartist"]["display"], "Recent Artist")

    def test_bypass_skips_cooldown_but_still_records_dates(self):
        now = 1_700_000_000.0
        set_cooldown_bypass_list(["Daft Punk"])
        record_used_tracks(
            [
                {"rating_key": 10, "artist": "Daft Punk", "title": "Digital Love"},
                {"rating_key": 11, "artist": "Air", "title": "La Femme d'Argent"},
            ],
            history_file=self.history_file,
            now=now - (2 * 86400),
        )

        # Daft Punk is bypassed so active_cooldown_artists and load_dj_history skip it
        active = active_cooldown_artists(history_file=self.history_file, now=now)
        self.assertEqual(active, {"air"})

        hist = load_dj_history(history_file=self.history_file, now=now)
        self.assertNotIn("daftpunk", hist["recent_artists"])
        self.assertIn("air", hist["recent_artists"])
        # Date is still recorded in artist_last_used
        self.assertIn("daftpunk", hist["artist_last_used"])

        rows = get_cooldown_artists_payload(history_file=self.history_file, now=now)
        by_artist = {r["artist"]: r for r in rows}
        self.assertTrue(by_artist["Daft Punk"]["bypassed"])
        self.assertFalse(by_artist["Air"]["bypassed"])
        self.assertEqual(by_artist["Daft Punk"]["days_remaining"], 19)
        self.assertEqual(by_artist["Air"]["days_remaining"], 19)

    def test_cli_get_cooldown_artists_and_set_bypass_json(self):
        repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
        cli_path = os.path.join(repo_root, "cli_actions.py")
        env = dict(os.environ)
        env["CADENCE_ENV"] = "test"
        env["CADENCE_APP_SUPPORT_DIR"] = self.tmpdir
        env["PYTHONPATH"] = os.path.join(repo_root, "src")

        state_dir = os.path.join(self.tmpdir, "state")
        os.makedirs(state_dir, exist_ok=True)
        hist_path = os.path.join(state_dir, "ai_dj_history.json")
        record_used_tracks(
            [{"rating_key": 55, "artist": "Boards of Canada", "title": "Roygbiv"}],
            history_file=hist_path,
        )

        res_set = subprocess.run(
            [sys.executable, cli_path, "--set-cooldown-bypass", json.dumps(["Boards of Canada"])],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        set_data = json.loads(res_set.stdout)
        self.assertTrue(set_data["success"])
        self.assertEqual(set_data["cooldown_bypass_artists"], ["boards of canada"])

        res_get = subprocess.run(
            [sys.executable, cli_path, "--get-cooldown-artists"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        artists_list = json.loads(res_get.stdout)
        self.assertIsInstance(artists_list, list)
        self.assertEqual(len(artists_list), 1)
        item = artists_list[0]
        self.assertEqual(item["artist"], "Boards of Canada")
        self.assertTrue(item["bypassed"])
        self.assertGreaterEqual(item["days_remaining"], 1)
        self.assertRegex(item["last_used"], r"^\d{4}-\d{2}-\d{2}$")

    def test_custom_cooldown_days_and_provenance(self):
        os.environ["ARTIST_COOLDOWN_DAYS"] = "14"
        os.environ["COOLDOWN_BYPASS_ARTISTS"] = "daft punk, air"
        self.assertEqual(get_cooldown_days(), 14)
        prov = build_skip_cooldown_provenance(0)
        self.assertIn("14-day", prov["skip_summary"])
        self.assertIn("daft punk", prov["skip_summary"])

    def test_candidate_pool_bypass_hook(self):
        import sqlite3
        import library_db

        db_path = os.path.join(self.tmpdir, "test_lib.sqlite")
        library_db.init_db(db_path)
        conn = sqlite3.connect(db_path)
        conn.execute(
            """INSERT INTO tracks (rating_key, title, artist, album, year, duration_ms, genres, moods, styles, user_rating, view_count, has_sonic)
               VALUES (1001, 'Around the World', 'Daft Punk', 'Homework', 1997, 240000, '["Electronic"]', '["Energetic"]', '["House"]', 8.0, 10, 0),
                      (1002, 'Kelly Watch the Stars', 'Air', 'Moon Safari', 1998, 220000, '["Electronic"]', '["Chill"]', '["Downtempo"]', 8.0, 10, 0)"""
        )
        conn.commit()
        conn.close()

        os.environ["COOLDOWN_BYPASS_ARTISTS"] = "daft punk"
        pool = library_db.query_candidate_pool(
            keywords=["electronic"],
            pool_limit=1,
            exclude_artists={"daftpunk", "air"},
            db_path=db_path,
        )
        artists_in_pool = {t["artist"] for t in pool}
        self.assertEqual(artists_in_pool, {"Daft Punk"})

    def test_shrinking_then_growing_window_keeps_history(self):
        now = 1_700_000_000.0
        record_used_tracks([{"artist": "Air", "title": "Alone", "rating_key": 1}],
                           history_file=self.history_file, now=now - 15 * 86400)
        # Shrink window to 7 days: Air is outside it but must not be deleted.
        self.assertEqual(active_cooldown_artists(days=7, bypass=[], history_file=self.history_file, now=now), set())
        load_and_migrate_history_data(history_file=self.history_file, days=7, now=now)
        # Grow window back to 30 days: Air is active again.
        self.assertEqual(active_cooldown_artists(days=30, bypass=[], history_file=self.history_file, now=now), {"air"})

    def test_invalid_cooldown_days_value_does_not_raise(self):
        self.assertEqual(config._parse_cooldown_days("abc"), 21)
        self.assertEqual(config._parse_cooldown_days(""), 21)
        self.assertEqual(config._parse_cooldown_days("500"), 90)
        self.assertEqual(config._parse_cooldown_days("0"), 1)


if __name__ == "__main__":
    unittest.main()
