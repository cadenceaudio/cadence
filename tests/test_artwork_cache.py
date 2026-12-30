"""Unit tests for Cadence album artwork caching and LRU pruning engine."""
import os
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

import artwork_cache


class ArtworkCacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp(prefix="cadence_test_art_")
        self.art_dir = os.path.join(self.tmp_dir, "album_art")
        os.makedirs(self.art_dir, exist_ok=True)
        self.patcher = patch("artwork_cache.get_cache_dir", return_value=self.art_dir)
        self.patcher.start()

    def tearDown(self):
        self.patcher.stop()
        if os.path.exists(self.tmp_dir):
            shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_compute_art_key_deterministic_and_deduplicated(self):
        k1 = artwork_cache.compute_art_key(artist="The Cure", album="Disintegration")
        k2 = artwork_cache.compute_art_key(artist="  the cure ", album=" DISINTEGRATION  ")
        k3 = artwork_cache.compute_art_key(artist="The Cure", album="Disintegration", rating_key=9999)
        self.assertEqual(len(k1), 20)
        self.assertEqual(k1, k2)
        self.assertEqual(k1, k3)  # Album takes precedence over rating key for deduplication

    def test_compute_art_key_fallback_to_rating_key(self):
        k = artwork_cache.compute_art_key(artist=None, album=None, rating_key=4242)
        self.assertEqual(k, "rk_4242")

    def test_compute_art_key_unknown(self):
        k = artwork_cache.compute_art_key(artist="", album="", rating_key="")
        self.assertEqual(k, "unknown")

    def test_cache_stats_and_purge(self):
        # Empty stats
        stats = artwork_cache.get_cache_stats()
        self.assertTrue(stats["success"])
        self.assertEqual(stats["count"], 0)
        self.assertEqual(stats["bytes"], 0)

        # Write dummy files
        f1 = os.path.join(self.art_dir, "art1.jpg")
        f2 = os.path.join(self.art_dir, "art2.jpg")
        with open(f1, "wb") as f:
            f.write(b"x" * 1024)
        with open(f2, "wb") as f:
            f.write(b"y" * 2048)

        stats = artwork_cache.get_cache_stats()
        self.assertEqual(stats["count"], 2)
        self.assertEqual(stats["bytes"], 3072)

        # Purge
        res = artwork_cache.purge_cache()
        self.assertTrue(res["success"])
        self.assertEqual(res["deleted_count"], 2)
        self.assertEqual(res["freed_bytes"], 3072)

        # Post-purge stats
        stats = artwork_cache.get_cache_stats()
        self.assertEqual(stats["count"], 0)
        self.assertEqual(stats["bytes"], 0)

    def test_prune_lru_removes_oldest_accessed_first(self):
        now = time.time()
        # Create 3 files: f_old (atime = now - 100), f_mid (atime = now - 50), f_new (atime = now)
        f_old = os.path.join(self.art_dir, "old.jpg")
        f_mid = os.path.join(self.art_dir, "mid.jpg")
        f_new = os.path.join(self.art_dir, "new.jpg")

        for p in (f_old, f_mid, f_new):
            with open(p, "wb") as f:
                f.write(b"a" * 1000)

        os.utime(f_old, (now - 100, now - 100))
        os.utime(f_mid, (now - 50, now - 50))
        os.utime(f_new, (now, now))

        # Total size is 3000 bytes. If max_bytes is 2500, target is 80% of 2500 = 2000 bytes.
        # Pruning should remove f_old first, bringing size down to 2000 bytes.
        pruned = artwork_cache.prune_lru_if_needed(max_bytes=2500)
        self.assertEqual(pruned, 1)
        self.assertFalse(os.path.exists(f_old))
        self.assertTrue(os.path.exists(f_mid))
        self.assertTrue(os.path.exists(f_new))

    def test_fetch_from_plex_falls_back_to_grandparent_thumb(self):
        import json
        from unittest.mock import MagicMock, patch

        meta_payload = json.dumps({
            "MediaContainer": {
                "Metadata": [{
                    "thumb": None,
                    "parentThumb": None,
                    "grandparentThumb": "/library/metadata/25155/thumb/1796637022",
                    "art": "/library/metadata/25155/art/1796637022",
                }]
            }
        }).encode("utf-8")
        fake_jpeg = b"\xff\xd8\xff" + (b"0" * 300)
        requested_urls = []

        def fake_urlopen(req, timeout=5, allow_self_signed=True):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            requested_urls.append(url)
            resp = MagicMock()
            resp.status = 200
            resp.read.return_value = meta_payload if "/library/metadata/25157" in url else fake_jpeg
            resp.__enter__.return_value = resp
            resp.__exit__.return_value = False
            return resp

        with patch.object(artwork_cache.config, "PLEX_URL", "http://127.0.0.1:32400", create=True), \
             patch.object(artwork_cache.config, "PLEX_TOKEN", "tok", create=True), \
             patch("core.tls_policy.urlopen", side_effect=fake_urlopen):
            data = artwork_cache._fetch_from_plex(25157, size=80)

        self.assertEqual(data, fake_jpeg)
        self.assertTrue(any("%2Flibrary%2Fmetadata%2F25155%2Fthumb%2F1796637022" in u for u in requested_urls))

    def test_default_thumb_size_is_retina_and_upgrades_legacy_80px_jpeg(self):
        self.assertGreaterEqual(artwork_cache.DEFAULT_THUMB_SIZE, 176)

        def make_sof_jpeg(w: int, h: int) -> bytes:
            # Minimal valid JPEG SOI + SOF0 segment declaring (w, h)
            sof0 = b"\xff\xc0" + (11).to_bytes(2, "big") + bytes([8]) + h.to_bytes(2, "big") + w.to_bytes(2, "big") + bytes([1, 1, 0x11, 0])
            return b"\xff\xd8" + sof0 + b"\xff\xd9" + (b"\x00" * 220)

        key = artwork_cache.compute_art_key(artist="DJ Cam", album="Mad Blunted Jazz")
        cached_path = os.path.join(self.art_dir, f"{key}.jpg")
        with open(cached_path, "wb") as f:
            f.write(make_sof_jpeg(80, 80))

        self.assertEqual(artwork_cache._jpeg_dimensions(cached_path), (80, 80))

        hi_res = make_sof_jpeg(200, 200)
        with patch("artwork_cache._fetch_from_plex", return_value=hi_res) as mock_plex:
            out = artwork_cache.resolve_artwork(rating_key=101, artist="DJ Cam", album="Mad Blunted Jazz")
            self.assertEqual(out, cached_path)
            mock_plex.assert_called_once()
        self.assertEqual(artwork_cache._jpeg_dimensions(cached_path), (200, 200))

        # Subsequent call sees 200x200 and serves directly from disk without network
        with patch("artwork_cache._fetch_from_plex") as mock_plex_again:
            out2 = artwork_cache.resolve_artwork(rating_key=101, artist="DJ Cam", album="Mad Blunted Jazz")
            self.assertEqual(out2, cached_path)
            mock_plex_again.assert_not_called()


if __name__ == "__main__":
    unittest.main()
