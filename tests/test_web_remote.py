import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from web import access_log, actions, auth, jobs, server, settings  # noqa: E402


class AuthTests(unittest.TestCase):
    def test_subnets(self):
        subs = settings.DEFAULT_SUBNETS
        self.assertTrue(auth.ip_allowed("192.168.1.50", subs))
        self.assertTrue(auth.ip_allowed("100.101.102.103", subs))
        self.assertTrue(auth.ip_allowed("::ffff:192.168.1.5", subs))
        self.assertFalse(auth.ip_allowed("8.8.8.8", subs))
        self.assertFalse(auth.ip_allowed("not-an-ip", subs))
        self.assertFalse(auth.ip_allowed("192.168.1.5", []))

    def test_key_compare(self):
        self.assertTrue(auth.key_ok("abc", "abc"))
        self.assertFalse(auth.key_ok("abd", "abc"))
        self.assertFalse(auth.key_ok("", ""))

    def test_throttle(self):
        t = auth.Throttle(limit=3, window=60, lockout=100)
        for _ in range(3):
            t.fail("1.2.3.4", now=1000)
        self.assertTrue(t.blocked("1.2.3.4", now=1050))
        self.assertFalse(t.blocked("1.2.3.4", now=1200))


class ActionTests(unittest.TestCase):
    def test_valid_and_invalid(self):
        kind, argv, _ = actions.build("generate", {"prompt": "focus", "duration": 30, "mode": "discovery"})
        self.assertEqual(kind, "job")
        self.assertIn("--generate-playlist", argv)
        for bad in ({"prompt": "x", "mode": "evil"}, {"prompt": "x", "duration": 99999}, {"prompt": "x" * 700}):
            with self.assertRaises(actions.ActionError):
                actions.build("generate", bad)
        with self.assertRaises(actions.ActionError):
            actions.build("remove_track", {"rating_key": "1; rm -rf /"})
        with self.assertRaises(actions.ActionError):
            actions.build("nope", {})
        with self.assertRaises(actions.ActionError):
            actions.build("delete_playlist", {"id": "../../etc"})
        kind, argv, _ = actions.build("set_location", {"lat": 30.267, "lon": -97.743, "timezone": "America/Chicago"})
        self.assertEqual(kind, "write")
        self.assertTrue(argv[0].startswith("--set-location="))
        self.assertEqual(actions.build("clear_location", {})[1], ["--clear-location"])
        for bad_loc in ({"lat": 91, "lon": 0}, {"lat": 0, "lon": 181}, {"lat": "x", "lon": 0}, {}):
            with self.assertRaises(actions.ActionError):
                actions.build("set_location", bad_loc)

    def test_no_secret_actions_exposed(self):
        for name in actions.ACTIONS:
            self.assertNotIn("vault", name)
            self.assertNotIn("token", name)


class AccessLogTests(unittest.TestCase):
    def setUp(self):
        access_log.clear()

    def test_record_collapse_and_no_secrets(self):
        for _ in range(3):
            access_log.record("1.1.1.1", "iPad Safari", "status", "bad_key", 401)
        access_log.record("2.2.2.2", "Mac Chrome", "status", "ok", 200)
        rows = access_log.read()
        self.assertEqual(rows[0]["result"], "ok")
        self.assertEqual(rows[1]["count"], 3)
        with open(access_log.log_path()) as f:
            raw = f.read()
        self.assertNotIn("Bearer", raw)
        self.assertEqual({d["ip"] for d in access_log.devices()}, {"1.1.1.1", "2.2.2.2"})

    def test_concurrent_and_rotation(self):
        def spam():
            for _ in range(200):
                access_log.record("3.3.3.3", "curl", "x", "ok", 200)
        ts = [threading.Thread(target=spam) for _ in range(4)]
        [t.start() for t in ts]; [t.join() for t in ts]
        with open(access_log.log_path()) as f:
            for line in f:
                json.loads(line)
        with mock.patch.object(access_log, "MAX_BYTES", 100):
            access_log.record("4.4.4.4", "curl", "y", "ok", 200)
            access_log.record("4.4.4.4", "curl", "y", "ok", 200)
        self.assertTrue(os.path.exists(access_log.log_path() + ".1"))

    def test_device_label(self):
        self.assertEqual(access_log.device_label("Mozilla/5.0 (iPad; CPU OS 17) AppleWebKit Safari/604"), "iPad Safari")


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = settings.load()
        cfg.update(key="testkey-123", allowed_subnets=["127.0.0.0/8"], icloud_mirror=False)
        settings.save(cfg)
        cls.httpd = server._Server(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()

    def setUp(self):
        access_log.clear()
        server._throttle = auth.Throttle()
        jobs._active = None
        jobs._jobs.clear()

    def tearDown(self):
        jobs._active = None
        jobs._jobs.clear()

    def call(self, path, body=None, key="testkey-123", ctype="application/json"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None)
        if key:
            req.add_header("Authorization", "Bearer " + key)
        if body is not None:
            req.add_header("Content-Type", ctype)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_static_and_auth(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as r:
            self.assertEqual(r.status, 200)
            self.assertIn("default-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(self.call("/api/ping", key=None)[0], 401)
        self.assertEqual(self.call("/api/ping", key="wrong")[0], 401)
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}):
            self.assertEqual(self.call("/api/ping")[0], 200)
        results = [r["result"] for r in access_log.read()]
        self.assertEqual(results.count("bad_key"), 1)  # two identical failures collapse

    def test_lockout(self):
        for _ in range(8):
            self.call("/api/ping", key="bad")
        self.assertEqual(self.call("/api/ping", key="bad")[0], 429)
        self.assertEqual(self.call("/api/ping")[0], 429)  # even the right key is locked for that IP

    def test_blocked_subnet(self):
        cfg = settings.load(); cfg["allowed_subnets"] = ["10.9.9.0/24"]; settings.save(cfg)
        try:
            self.assertEqual(self.call("/api/ping")[0], 403)
            self.assertEqual(access_log.read()[0]["result"], "blocked_subnet")
        finally:
            cfg["allowed_subnets"] = ["127.0.0.0/8"]; settings.save(cfg)

    def test_post_rules(self):
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}) as rc:
            self.assertEqual(self.call("/api/clear_pending", {})[0], 200)
            self.assertEqual(self.call("/api/clear_pending", {}, ctype="text/plain")[0], 415)
            self.assertEqual(self.call("/api/clear_pending")[0], 405)  # GET on a write action
            self.assertEqual(self.call("/api/remove_track", {"rating_key": "x"})[0], 400)
            self.assertEqual(self.call("/api/vault_unlock", {})[0], 404)

    def test_job_lifecycle(self):
        with mock.patch.object(jobs, "run_cli_streaming", return_value={"success": True}):
            code, body = self.call("/api/generate", {"prompt": "hi"})
            self.assertEqual(code, 202)
            import time
            for _ in range(50):
                _, j = self.call("/api/jobs/" + body["job_id"])
                if j["job"]["status"] != "running":
                    break
                time.sleep(0.05)
            self.assertEqual(j["job"]["status"], "done")

    def test_static_etag_and_caching(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/index.html")
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("Cache-Control"), "no-cache")
            etag = r.headers.get("ETag")
            self.assertIsNotNone(etag)

        # Revalidation with If-None-Match returns 304
        req304 = urllib.request.Request(f"http://127.0.0.1:{self.port}/index.html", headers={"If-None-Match": etag})
        try:
            r = urllib.request.urlopen(req304)
            self.assertEqual(r.status, 304)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 304)

        # API stays no-store
        auth_key = getattr(self, "token", "testkey-123")
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}):
            req_api = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/ping", headers={"Authorization": "Bearer " + auth_key})
            with urllib.request.urlopen(req_api) as r:
                self.assertEqual(r.headers.get("Cache-Control"), "no-store")

    def test_static_subdirectories(self):
        for path, ctype in [
            ("/ui/dom.js", "javascript"),
            ("/views/create.js", "javascript"),
            ("/views/staged.js", "javascript"),
            ("/views/remote.js", "javascript"),
            ("/css/remote.css", "css"),
            ("/css/remote_wide.css", "css"),
        ]:
            req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}")
            with urllib.request.urlopen(req) as r:
                self.assertEqual(r.status, 200)
                self.assertIn(ctype, r.headers.get("Content-Type", ""))
                self.assertEqual(r.headers.get("Cache-Control"), "no-cache")
                self.assertIsNotNone(r.headers.get("ETag"))
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{self.port}/")) as r:
            html = r.read().decode("utf-8")
            self.assertIn("/css/remote.css", html)
            self.assertIn("/css/remote_wide.css", html)
            self.assertIn('id="remoteBtn"', html)

    def test_art_endpoint(self):
        # 401 without key
        req_unauth = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/art?rating_key=101")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_unauth)
        self.assertEqual(ctx.exception.code, 401)

        # 400 with invalid rating_key
        code, err = self.call("/api/art?rating_key=bad")
        self.assertEqual(code, 400)

        # 200 with fallback art and public cache
        auth_key = getattr(self, "token", "testkey-123")
        req_ok = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/art?rating_key=101",
            headers={"Authorization": "Bearer " + auth_key}
        )
        with urllib.request.urlopen(req_ok) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("Cache-Control"), "public, max-age=86400")
            self.assertIn("blob:", r.headers.get("Content-Security-Policy", ""))
            body = r.read()
            self.assertTrue(len(body) > 20)
            # Confirm no secret token leakage
            self.assertNotIn(b"token", body.lower())
            self.assertNotIn(b"secret", body.lower())

        # 200 with alphanumeric id (Navidrome / Jellyfin)
        req_id = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/art?id=pl-3mAOQwoo0DFbj7mpoAiqW4",
            headers={"Authorization": "Bearer " + auth_key}
        )
        with urllib.request.urlopen(req_id) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers.get("Cache-Control"), "public, max-age=86400")

    def test_job_streaming_route(self):
        auth_key = getattr(self, "token", "testkey-123")
        with mock.patch.object(jobs, "run_cli_streaming", return_value={"success": True}):
            job, _ = jobs.start_job("test_job", ["--test"], 30)
            jid = job["id"]

            req = urllib.request.Request(
                f"http://127.0.0.1:{self.port}/api/jobs/{jid}/stream",
                headers={"Authorization": "Bearer " + auth_key}
            )
            with urllib.request.urlopen(req, timeout=3.0) as r:
                self.assertEqual(r.status, 200)
                self.assertIn("text/event-stream", r.headers.get("Content-Type", ""))
                first_line = r.readline().decode("utf-8")
                self.assertTrue(first_line.startswith("data:"), f"Expected data chunk, got: {first_line}")


class SettingsTests(unittest.TestCase):
    def test_icloud_pointer(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": d}):
            settings.ensure_key()
            path = settings.write_icloud_pointer()
            with open(path) as f:
                data = json.load(f)
            self.assertEqual(data["key"], settings.load()["key"])
            self.assertIn("#key=", data["pair_url"])
            self.assertEqual(oct(os.stat(settings.settings_path()).st_mode & 0o777), "0o600")


class DeviceTests(unittest.TestCase):
    def setUp(self):
        from web import devices
        self.d = devices
        self.d.revoke_all()

    def test_code_is_single_use_and_expires(self):
        c = self.d.create_code(now=1000)
        self.assertRegex(c["code"], r"^[A-Z2-9]{4}-[A-Z2-9]{4}$")
        self.assertIsNone(self.d.redeem("AAAA-AAAA", "x", now=1001))
        res = self.d.redeem(c["code"].lower(), "iPad", now=1001)
        self.assertTrue(res["token"])
        self.assertIsNone(self.d.redeem(c["code"], "again", now=1002))  # single use
        c2 = self.d.create_code(now=2000)
        self.assertIsNone(self.d.redeem(c2["code"], "late", now=2000 + self.d.CODE_TTL + 1))

    def test_token_verify_and_revoke_one(self):
        a = self.d.redeem(self.d.create_code()["code"], "iPad")
        b = self.d.redeem(self.d.create_code()["code"], "Phone")
        self.assertEqual(self.d.verify(a["token"])["name"], "iPad")
        self.assertTrue(self.d.revoke(a["id"]))
        self.assertIsNone(self.d.verify(a["token"]))
        self.assertIsNotNone(self.d.verify(b["token"]))
        with open(self.d._path()) as f:
            raw = f.read()
        self.assertNotIn(a["token"], raw)  # only hashes are stored
        self.assertEqual(oct(os.stat(self.d._path()).st_mode & 0o777), "0o600")


class PairingServerTests(ServerTests):
    def test_pair_flow_and_revoke(self):
        from web import devices
        devices.revoke_all()
        self.assertEqual(self.call("/api/pair", {"code": "NOPE-NOPE"}, key=None)[0], 401)
        code = devices.create_code()["code"]
        status, body = self.call("/api/pair", {"code": code, "name": "My iPad"}, key=None)
        self.assertEqual(status, 200)
        token = body["token"]
        with mock.patch.object(jobs, "run_cli", return_value={"success": True}):
            self.assertEqual(self.call("/api/ping", key=token)[0], 200)
            self.assertEqual(self.call("/api/pair", {"code": code}, key=None)[0], 401)  # code already used
            self.assertEqual(self.call("/api/devices", key=token)[1]["devices"][0]["name"], "My iPad")
            devices.revoke(body["device_id"])
            self.assertEqual(self.call("/api/ping", key=token)[0], 401)
        names = [r["device"] for r in access_log.read()]
        self.assertIn("My iPad", names)
        with open(access_log.log_path()) as f:
            self.assertNotIn(token, f.read())


if __name__ == "__main__":
    unittest.main()
