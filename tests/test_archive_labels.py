"""tests/test_archive_labels.py — cycle-stage labels for Continuous archive entries."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

import dj.archive_labels as al
import dj.playlist_archive as pa

CONT = "[Cadence] - Continuous"
TRACKS = [{"rating_key": 1, "title": "Real Song", "artist": "Real Band", "duration_ms": 200000}]


class TestArchiveLabels(unittest.TestCase):
    def test_non_continuous_titles_unchanged(self):
        for t in ("[Cadence Fit] - Home DB", "[Pulse Hevy] - X", "[Cadence AI] - Y"):
            self.assertIsNone(al.cycle_stage_for(t, "2026-11-04T12:00:00+00:00"))
            self.assertEqual(al.display_title(t, None), t)

    def test_explicit_stage_wins(self):
        self.assertEqual(al.cycle_stage_for(CONT, "", explicit="evening"), "evening")
        self.assertEqual(al.display_title(CONT, "evening"), f"{CONT} · Evening")

    def test_stage_from_schedule(self):
        sched = [
            {"phase": "morning", "time": "08:00", "enabled": True},
            {"phase": "afternoon", "time": "13:30", "enabled": True},
            {"phase": "evening", "time": "19:30", "enabled": True},
        ]
        with patch.object(al.living, "get_circadian_schedule", return_value=sched):
            self.assertEqual(al.cycle_stage_for(CONT, "2026-11-04T15:00:00"), "afternoon")
            self.assertEqual(al.cycle_stage_for(CONT, "2026-11-04T20:00:00"), "evening")
            self.assertEqual(al.cycle_stage_for(CONT, "2026-11-04T05:00:00"), "morning")  # pre_morning
            self.assertEqual(al.cycle_stage_for(CONT, "garbage"), None)

    def test_disabled_afternoon_holds_morning(self):
        sched = [
            {"phase": "morning", "time": "08:00", "enabled": True},
            {"phase": "afternoon", "time": "13:30", "enabled": False},
            {"phase": "evening", "time": "19:30", "enabled": True},
        ]
        with patch.object(al.living, "get_circadian_schedule", return_value=sched):
            self.assertEqual(al.cycle_stage_for(CONT, "2026-11-04T15:00:00"), "morning")


class TestArchiveListing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.dir = Path(self.tmp)
        self.p = patch.object(pa, "get_archive_dir", return_value=self.dir)
        self.p.start()

    def tearDown(self):
        self.p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_listing_has_display_title_and_literal_lookup_still_works(self):
        pa.archive_pushed_playlist("77", CONT, TRACKS, cycle_stage="afternoon")
        entry = [e for e in pa.list_archived_playlists() if e["playlist_id"] == "77"][0]
        self.assertEqual(entry["title"], CONT)
        self.assertEqual(entry["cycle_stage"], "afternoon")
        self.assertEqual(entry["display_title"], f"{CONT} · Afternoon")
        self.assertIsNotNone(pa.get_archived_playlist("unknown-id", title=CONT))

    def test_other_titles_have_no_stage(self):
        pa.archive_pushed_playlist("78", "[Cadence AI] - Night Drive", TRACKS)
        entry = [e for e in pa.list_archived_playlists() if e["playlist_id"] == "78"][0]
        self.assertIsNone(entry["cycle_stage"])
        self.assertEqual(entry["display_title"], "[Cadence AI] - Night Drive")


if __name__ == "__main__":
    unittest.main()
