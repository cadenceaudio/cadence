#!/usr/bin/env python3
"""Navidrome against your own server. Read-only, plus one temporary playlist that is always deleted."""
import secrets
import unittest

import _live

_READY = _live.AVAILABLE and _live.configured("NAVIDROME_URL", "NAVIDROME_USER", "NAVIDROME_PASSWORD")


@unittest.skipUnless(_READY, _live.REASON or "NAVIDROME_URL/USER/PASSWORD missing from live.env")
class NavidromeLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import navidrome_client
        cls.nav = navidrome_client

    def test_health(self):
        res = self.nav.check_navidrome_health(timeout=5.0)
        self.assertEqual(res.get("status"), "ok")

    def test_library_stats_are_populated(self):
        stats = self.nav.get_navidrome_library_stats()
        self.assertTrue(stats["connected"])
        for key in ("total_tracks", "total_albums", "total_artists"):
            self.assertGreater(stats[key], 0, key)

    def test_playlists_can_be_listed(self):
        res = self.nav.get_navidrome_playlists()
        self.assertTrue(res["success"])
        self.assertIsInstance(res["playlists"], list)

    def test_temporary_playlist_is_created_and_deleted(self):
        title = f"[Test] - Cadence {secrets.token_hex(4)}"
        created_ids = []
        try:
            res = self.nav.push_playlist_to_navidrome(title, [], comment="Cadence live test; safe to delete")
            self.assertTrue(res.get("success"), "playlist create failed")
        finally:  # always remove anything carrying this run's marker
            for pl in self.nav.get_navidrome_playlists().get("playlists", []):
                if pl.get("name") == title:
                    created_ids.append(pl["id"])
                    self.nav.delete_navidrome_playlist(pl["id"])
        remaining = [p for p in self.nav.get_navidrome_playlists().get("playlists", []) if p.get("name") == title]
        self.assertEqual(remaining, [], "temporary playlist was not removed")


if __name__ == "__main__":
    unittest.main()
