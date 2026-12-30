import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import urlsplit

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import config
from web import jobs, publish_audit, server


class WebPublishAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._orig_jobs = dict(jobs._jobs)
        self._orig_active = jobs._active
        jobs._jobs.clear()
        jobs._active = None

    def tearDown(self):
        jobs._jobs.clear()
        jobs._jobs.update(self._orig_jobs)
        jobs._active = self._orig_active
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_handler(self, method, body_obj=None, device="iPhone 16", ip="100.64.0.9"):
        h = server.Handler.__new__(server.Handler)
        h.command = method
        raw = json.dumps(body_obj).encode("utf-8") if body_obj is not None else b""
        h.headers = {
            "Content-Type": "application/json",
            "Content-Length": str(len(raw)),
            "User-Agent": "Mozilla/5.0",
        }
        h.rfile = io.BytesIO(raw)
        h._device = device
        h._device_id = "dev-123"
        h._ip = ip
        h._ts_user = "chris"
        h._can_edit = True
        return h

    def test_record_read_rotation_and_stage_only_skip(self):
        actor = {"device": "Studio Mac", "device_id": "d1", "ip": "127.0.0.1", "user": "u1"}
        with mock.patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp):
            # Skips non-audit actions and stage-only daily_pulse runs
            publish_audit.record(actor, "status", {}, {"success": True})
            publish_audit.record(actor, "daily_pulse", {"stage_only": True}, {"success": True, "playlist_title": "Skipped"})
            self.assertEqual(publish_audit.read(), [])

            publish_audit.record(actor, "push", {"target": "plex"}, {"success": True, "playlist_title": "First Mix"})
            publish_audit.record(
                actor,
                "picks_publish",
                {"genre": "Synthwave", "target": "both"},
                {"success": True, "destinations": ["plex", "navidrome"]},
            )
            rows = publish_audit.read(limit=10)
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["action"], "picks_publish")
            self.assertEqual(rows[0]["title"], "Synthwave")
            self.assertEqual(rows[0]["destinations"], ["plex", "navidrome"])
            self.assertEqual(rows[0]["device"], "Studio Mac")
            self.assertEqual(rows[1]["action"], "push")
            self.assertEqual(rows[1]["destinations"], ["plex"])

            # Verify rotation keeps newest entries accessible across rollover
            with mock.patch.object(publish_audit, "MAX_BYTES", 80):
                publish_audit.record(actor, "delete_playlist", {"id": "7", "title": "Old"}, {"success": True})
                publish_audit.record(actor, "push", {"target": "navidrome"}, {"success": False, "error": "Offline"})

            all_rows = publish_audit.read(limit=10)
            self.assertEqual(all_rows[0]["error"], "Offline")
            self.assertFalse(all_rows[0]["success"])
            self.assertEqual(all_rows[1]["action"], "delete_playlist")
            self.assertTrue(os.path.exists(publish_audit.log_path() + ".1"))

    def test_server_dispatch_records_sync_write_and_serves_audit_route(self):
        with mock.patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp), \
             mock.patch.object(jobs, "run_cli", return_value={
                 "success": True,
                 "playlist_title": "[Picks] Synthwave",
                 "destinations": ["plex"],
             }):
            h_post = self._make_handler("POST", {"genre": "Synthwave", "target": "plex"}, device="Chris iPhone", ip="100.88.1.2")
            status, payload, tag = h_post._dispatch("picks_publish", "picks_publish", urlsplit("/api/picks_publish"), {})
            self.assertEqual(status, 200)
            self.assertTrue(payload["success"])
            self.assertEqual(tag, "ok")

            h_get = self._make_handler("GET")
            g_status, g_payload, g_tag = h_get._dispatch("publish-audit", "publish-audit", urlsplit("/api/publish-audit?limit=10"), {})
            self.assertEqual(g_status, 200)
            self.assertEqual(g_tag, "ok")
            self.assertEqual(len(g_payload["entries"]), 1)
            entry = g_payload["entries"][0]
            self.assertEqual(entry["device"], "Chris iPhone")
            self.assertEqual(entry["ip"], "100.88.1.2")
            self.assertEqual(entry["action"], "picks_publish")
            self.assertEqual(entry["title"], "[Picks] Synthwave")
            self.assertEqual(entry["destinations"], ["plex"])

    def test_async_job_records_audit_entry_upon_completion(self):
        actor = {"device": "iPad", "device_id": "ipad-1", "ip": "100.77.2.3", "user": ""}
        with mock.patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp), \
             mock.patch.object(jobs, "run_cli_streaming", return_value={
                 "success": True,
                 "playlist_title": "[AI] Late Night Drive",
                 "destinations": ["plex", "navidrome"],
             }):
            job, active = jobs.start_job("push", ["--push-both"], 60, actor=actor, params={"target": "both"})
            self.assertIsNone(active)
            deadline = time.time() + 3.0
            while jobs.busy() and time.time() < deadline:
                time.sleep(0.02)

            entries = publish_audit.read(limit=5)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["action"], "push")
            self.assertEqual(entries[0]["title"], "[AI] Late Night Drive")
            self.assertEqual(entries[0]["destinations"], ["plex", "navidrome"])
            self.assertEqual(entries[0]["device"], "iPad")


if __name__ == "__main__":
    unittest.main()
