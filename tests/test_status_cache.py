"""Slow --status fields keep their last good value instead of vanishing."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from commands import status_cache


class TestStatusCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(status_cache, "CACHE_FILE", os.path.join(self.tmp.name, "status_cache.json"))
        p.start()
        self.addCleanup(p.stop)

    def test_roundtrip_and_missing(self):
        self.assertEqual(status_cache.load("nav_live_stats"), (None, None))
        status_cache.store("nav_live_stats", {"connected": True, "total_tracks": 46134})
        value, saved_at = status_cache.load("nav_live_stats")
        self.assertEqual(value["total_tracks"], 46134)
        self.assertGreater(saved_at, 0)

    def test_entries_are_independent_and_leave_no_temp_files(self):
        status_cache.store("a", {"x": 1})
        status_cache.store("b", {"y": 2})
        self.assertEqual(status_cache.load("a")[0], {"x": 1})
        self.assertEqual(status_cache.load("b")[0], {"y": 2})
        self.assertEqual([f for f in os.listdir(self.tmp.name) if f.endswith(".tmp")], [])

    def test_corrupt_file_reads_as_empty_and_store_recovers(self):
        with open(status_cache.CACHE_FILE, "w") as f:
            f.write("{not json")
        self.assertEqual(status_cache.load("a"), (None, None))
        status_cache.store("a", {"ok": True})
        with open(status_cache.CACHE_FILE) as f:
            self.assertEqual(json.load(f)["a"]["value"], {"ok": True})


if __name__ == "__main__":
    unittest.main()
