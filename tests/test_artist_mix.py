import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from dj import artist_mix as am


def _db(path, rows):
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT, year INTEGER,
        duration_ms INTEGER, user_rating REAL, view_count INTEGER, skip_count INTEGER, is_live INTEGER, loudness_lufs REAL)""")
    conn.executemany("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()


class ArtistMixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "lib.db")
        rows = [(1, "Intro", "DJ Krush", "Kakusei", 1998, 60000, 0, 0, 0, 0, None)]  # short intro: dropped
        rows += [(10 + i, f"K{i}", "DJ Krush", "Kakusei", 1998, 240000, 0, 0, 0, 0, None) for i in range(5)]
        rows += [(30 + i, f"M{i}", "DJ Krush", "Meiso", 1995, 240000, 10 if i == 2 else 0, 9 if i == 2 else 0, 0, 0, None)
                 for i in range(5)]
        rows += [(90, "Other", "DJ Shadow", "Endtroducing", 1996, 240000, 0, 0, 0, 0, None)]
        _db(self.db, rows)

    def tearDown(self):
        self.tmp.cleanup()

    def test_album_first_then_best_loved_within_length(self):
        out = am.build_artist_mix("dj krush", "Kakusei", minutes=28, db_path=self.db, stage=False)
        titles = [t["title"] for t in out["candidate_a"]["tracks"]]
        self.assertTrue(out["success"] and out["album_found"])
        self.assertEqual(titles[:5], ["K0", "K1", "K2", "K3", "K4"])  # album order, intro dropped
        self.assertEqual(titles[5], "M2")  # most-loved of the rest comes next
        self.assertEqual(len(titles), 7)   # 28 min of 4-min tracks
        self.assertNotIn("Other", titles)

    def test_unknown_artist_or_album(self):
        self.assertFalse(am.build_artist_mix("Nobody", db_path=self.db, stage=False)["success"])
        out = am.build_artist_mix("DJ Krush", "Not An Album", minutes=60, db_path=self.db, stage=False)
        self.assertTrue(out["success"])
        self.assertFalse(out["album_found"])

    def test_stages_playlist(self):
        with mock.patch("dj.artist_mix.StateRepository") as repo:
            out = am.build_artist_mix("DJ Krush", "Kakusei", db_path=self.db)
        repo.return_value.save_staged_playlist.assert_called_once()
        self.assertEqual(out["candidate_a"]["playlist_title"], "[Continuum] - Dust Off • DJ Krush")


if __name__ == "__main__":
    unittest.main()
