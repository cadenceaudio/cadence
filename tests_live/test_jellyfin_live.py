#!/usr/bin/env python3
"""Jellyfin against your own server. Read-only, plus one temporary playlist that is always deleted."""
import secrets
import unittest

import _live

_READY = _live.AVAILABLE and _live.configured("JELLYFIN_URL", "JELLYFIN_API_KEY")


@unittest.skipUnless(_READY, _live.REASON or "JELLYFIN_URL/API_KEY missing from live.env")
class JellyfinLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jellyfin_client
        import jellyfin_playlists
        cls.jc = jellyfin_client
        cls.jp = jellyfin_playlists

    def test_connection(self):
        res = self.jc.test_connection()
        self.assertTrue(res.get("success"), res.get("error"))
        self.assertGreater(res["track_count"], 0)

    def test_playlists_can_be_listed(self):
        res = self.jp.get_jellyfin_playlists()
        self.assertTrue(res["success"], res.get("error"))
        self.assertIsInstance(res["playlists"], list)

    def test_one_page_of_tracks_maps_to_rows(self):
        user_id, err = self.jc.resolve_user_id()
        self.assertTrue(user_id, err)
        items, total = next(self.jc.iter_audio_items(user_id, batch_size=5))
        self.assertGreater(total, 0)
        rows = [r for r in (self.jc.item_to_track_row(i) for i in items) if r]
        self.assertTrue(rows)
        self.assertTrue(all(r["title"] for r in rows))

    def test_temporary_playlist_is_created_and_deleted(self):
        user_id, err = self.jc.resolve_user_id()
        self.assertTrue(user_id, err)
        items, _total = next(self.jc.iter_audio_items(user_id, batch_size=3))
        tracks = [{"artist": (i.get("Artists") or [i.get("AlbumArtist") or ""])[0], "title": i["Name"]} for i in items]
        title = f"[Test] - Cadence {secrets.token_hex(4)}"
        try:
            res = self.jp.push_playlist_to_jellyfin(title, tracks, comment="Cadence live test; safe to delete")
            self.assertTrue(res.get("success"), res.get("error"))
        finally:  # always remove anything carrying this run's marker
            for pl in self.jp.get_jellyfin_playlists().get("playlists", []):
                if pl.get("Name") == title:
                    self.jp.delete_jellyfin_playlist(pl["Id"])
        remaining = [p for p in self.jp.get_jellyfin_playlists().get("playlists", []) if p.get("Name") == title]
        self.assertEqual(remaining, [], "temporary playlist was not removed")


if __name__ == "__main__":
    unittest.main()
