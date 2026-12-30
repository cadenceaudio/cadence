"""
tests/test_library_loudness.py
Time-boxed loudness hydration for Seamless Volume Matching. Plex calls are mocked.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import library_db
import library_loudness


class TestLibraryLoudness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db = os.path.join(self.tmp, "lib.sqlite")
        library_db.init_db(self.db)
        conn = library_db.get_connection(self.db)
        with conn:
            for i, (lufs, hyd) in enumerate([(-14.0, 1), (-9.5, 1), (None, 1), (None, 0), (None, 0)]):
                conn.execute(
                    "INSERT INTO tracks (rating_key, title, artist, album, loudness_lufs, stream_hydrated) VALUES (?, ?, ?, ?, ?, ?)",
                    (100 + i, f"T{i}", "A", "Alb", lufs, hyd),
                )
        conn.close()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_coverage_counts_measured_and_pending(self):
        self.assertEqual(library_loudness.coverage(self.db), {"total": 5, "measured": 2, "pending": 2})

    def test_hydrate_stops_when_nothing_is_pending(self):
        with patch.object(library_db, "hydrate_library_streams", side_effect=[3, 0]) as h:
            res = library_loudness.hydrate_for(30, db_path=self.db)
        self.assertEqual(res["hydrated_this_run"], 3)
        self.assertEqual(h.call_count, 2)

    def test_zero_budget_does_no_work(self):
        with patch.object(library_db, "hydrate_library_streams") as h:
            res = library_loudness.hydrate_for(0, db_path=self.db)
        h.assert_not_called()
        self.assertEqual(res["hydrated_this_run"], 0)

    def test_failure_is_reported_not_raised(self):
        with patch.object(library_db, "hydrate_library_streams", side_effect=OSError("plex down")):
            res = library_loudness.hydrate_for(30, db_path=self.db)
        self.assertEqual(res["hydrated_this_run"], 0)
        self.assertIn("plex down", res["error"])


if __name__ == "__main__":
    unittest.main()
