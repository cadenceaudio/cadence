"""Tests for web performance helpers: gzip compression, SWR read_cache, archive index cache, and warm worker."""
import gzip
import io
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import config
from dj import archive_index_cache, playlist_archive
from web import http_codec, read_cache, warm_pool, warm_worker


class TestHttpCodec(unittest.TestCase):
    def test_compresses_compressible_payloads_above_threshold(self):
        payload = json.dumps({"items": ["track_" + str(i) for i in range(200)]}).encode("utf-8")
        out, hdrs = http_codec.maybe_gzip({"Accept-Encoding": "gzip, deflate, br"}, "application/json", payload)
        self.assertEqual(hdrs.get("Content-Encoding"), "gzip")
        self.assertEqual(hdrs.get("Vary"), "Accept-Encoding")
        self.assertLess(len(out), len(payload))
        self.assertEqual(gzip.decompress(out), payload)

    def test_skips_when_small_binary_or_no_accept_encoding(self):
        small = b'{"ok":true}'
        self.assertEqual(http_codec.maybe_gzip({"Accept-Encoding": "gzip"}, "application/json", small)[1], {})
        big = b"x" * 2048
        self.assertEqual(http_codec.maybe_gzip({}, "application/json", big)[1], {})
        self.assertEqual(http_codec.maybe_gzip({"Accept-Encoding": "gzip"}, "image/png", big)[1], {})


class TestReadCache(unittest.TestCase):
    def setUp(self):
        read_cache.clear()
        self._prev = os.environ.get("CADENCE_ENABLE_READ_CACHE")
        os.environ["CADENCE_ENABLE_READ_CACHE"] = "1"

    def tearDown(self):
        read_cache.clear()
        if self._prev is None:
            os.environ.pop("CADENCE_ENABLE_READ_CACHE", None)
        else:
            os.environ["CADENCE_ENABLE_READ_CACHE"] = self._prev

    def test_single_flight_and_targeted_invalidation(self):
        calls = {"status": 0, "archived": 0}
        gate = threading.Event()

        def fetch_status():
            calls["status"] += 1
            gate.wait(timeout=1.0)
            return {"success": True, "v": calls["status"]}

        def fetch_archived():
            calls["archived"] += 1
            return {"success": True, "archived_playlists": []}

        results = []
        threads = [
            threading.Thread(target=lambda: results.append(read_cache.get_or_fetch("status", {}, fetch_status)))
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        time.sleep(0.05)
        gate.set()
        for t in threads:
            t.join(timeout=2.0)

        self.assertEqual(len(results), 4)
        self.assertEqual(calls["status"], 1)

        # Populate archived, then invalidate pending-only action: status & archived must remain cached
        read_cache.get_or_fetch("archived", {}, fetch_archived)
        read_cache.invalidate("move_track")
        read_cache.get_or_fetch("status", {}, fetch_status)
        read_cache.get_or_fetch("archived", {}, fetch_archived)
        self.assertEqual(calls["status"], 1)
        self.assertEqual(calls["archived"], 1)

        # Invalidate delete_archived: clears archived, reloads on next call
        read_cache.invalidate("delete_archived")
        read_cache.get_or_fetch("archived", {}, fetch_archived)
        self.assertEqual(calls["archived"], 2)

    def test_swr_serves_stale_and_refreshes_in_background(self):
        orig_policy = read_cache.TTL_POLICY["pending"]
        read_cache.TTL_POLICY["pending"] = (0.01, 5.0)
        try:
            n = {"count": 0}

            def fetcher():
                n["count"] += 1
                return {"success": True, "count": n["count"]}

            first = read_cache.get_or_fetch("pending", {}, fetcher)
            self.assertEqual(first["count"], 1)
            time.sleep(0.03)
            stale = read_cache.get_or_fetch("pending", {}, fetcher)
            self.assertEqual(stale["count"], 1)
            deadline = time.time() + 1.5
            fresh = stale
            while time.time() < deadline:
                fresh = read_cache.get_or_fetch("pending", {}, fetcher)
                if fresh["count"] >= 2:
                    break
                time.sleep(0.02)
            self.assertEqual(fresh["count"], 2)
        finally:
            read_cache.TTL_POLICY["pending"] = orig_policy


class TestArchiveIndexCache(unittest.TestCase):
    def tearDown(self):
        archive_index_cache.clear_archive_index_cache()

    def test_reuses_unchanged_archive_files_and_reloads_modified(self):
        with tempfile.TemporaryDirectory() as tmp:
            arch_dir = Path(tmp) / "playlist_archive"
            arch_dir.mkdir(parents=True)
            f = arch_dir / "pl_abc.json"
            payload = {
                "playlist_id": "abc",
                "title": "[Cadence] - Morning Test",
                "pushed_at": "2026-12-11T10:00:00Z",
                "tracks": [{"title": "Real Song", "artist": "Real Artist", "rating_key": "987654", "duration_ms": 180000}],
                "curation_provenance": {"model": "gemini-3.5-flash", "candidate_pool_size": 50},
            }
            f.write_text(json.dumps(payload), encoding="utf-8")
            with mock.patch.object(playlist_archive, "get_archive_dir", return_value=arch_dir), \
                 mock.patch.object(playlist_archive, "hydrate_archive_ratings", side_effect=lambda x: x):
                first = playlist_archive.list_archived_playlists()
                self.assertEqual(len(first), 1)
                with mock.patch("dj.playlist_archive.json.load", side_effect=AssertionError("should hit stat cache")):
                    second = playlist_archive.list_archived_playlists()
                    self.assertEqual(len(second), 1)
                # Mutate file on disk -> stat changes -> must reload fresh title
                payload["title"] = "[Cadence] - Updated Title"
                f.write_text(json.dumps(payload), encoding="utf-8")
                third = playlist_archive.list_archived_playlists()
                self.assertEqual(third[0]["title"], "[Cadence] - Updated Title")


class TestWarmWorkerAndPool(unittest.TestCase):
    def test_execute_argv_and_stale_config_detection(self):
        res = warm_worker.execute_argv(["--app-settings-get"])
        self.assertTrue(res.get("success"), msg=f"Unexpected worker result: {res}")
        self.assertIn("settings", res)

        # Config mtime change triggers stale_config response and loop exit
        with tempfile.TemporaryDirectory() as tmp:
            watched_file = Path(tmp) / "cadence_settings.json"
            watched_file.write_text("{}", encoding="utf-8")
            req_in = io.StringIO(
                json.dumps({"id": 1, "op": "ping"}) + "\n"
                + json.dumps({"id": 2, "argv": ["--app-settings-get"]}) + "\n"
            )
            out_buf = io.StringIO()
            mtimes = [{str(watched_file): 100.0}, {str(watched_file): 101.0}]
            with mock.patch.object(warm_worker, "watched_config_paths", return_value=(str(watched_file),)), \
                 mock.patch.object(warm_worker, "_snapshot_mtimes", side_effect=mtimes):
                rc = warm_worker.run_worker_loop(in_stream=req_in, out_stream=out_buf)
            self.assertEqual(rc, 0)
            frames = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
            self.assertEqual(len(frames), 2)
            self.assertTrue(frames[0]["ok"])
            self.assertTrue(frames[1]["stale_config"])

    def test_live_warm_pool_execution(self):
        prev = os.environ.get("CADENCE_ENABLE_WARM_WORKERS")
        os.environ["CADENCE_ENABLE_WARM_WORKERS"] = "1"
        try:
            res = warm_pool.run_warm(["--app-settings-get"], timeout=15)
            self.assertIsInstance(res, dict)
            self.assertTrue(res.get("success"), msg=f"Warm pool returned: {res}")
            self.assertIn("settings", res)
        finally:
            warm_pool.shutdown_pool()
            if prev is None:
                os.environ.pop("CADENCE_ENABLE_WARM_WORKERS", None)
            else:
                os.environ["CADENCE_ENABLE_WARM_WORKERS"] = prev
