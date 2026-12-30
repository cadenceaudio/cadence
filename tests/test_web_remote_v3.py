import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from web import actions, jobs, server, settings  # noqa: E402


class ProgressTests(unittest.TestCase):
    def test_parse_line_phases_and_noise(self):
        from web import progress
        ph, msg = progress.parse_line("[2026-11-04 12:00:00.123] [INFO] [AI] Asking Gemini for candidates", "")
        self.assertEqual(ph, "Asking the AI")
        self.assertNotIn("[INFO]", msg)
        self.assertEqual(progress.parse_line("[2026-11-04 12:00:00.123] [INFO] [PLEX] Pushing playlist to Plex", "")[0], "Publishing")
        self.assertIsNone(progress.parse_line("ok", ""))
        self.assertEqual(progress.parse_line("[t] [INFO] [X] something unremarkable here", "Finding tracks")[0], "Finding tracks")
        self.assertLessEqual(len(progress.parse_line("x" * 400, "")[1]), progress.MAX_MESSAGE)

    def test_streaming_runner_reports_lines_and_drains_both_pipes(self):
        import tempfile
        fake = os.path.join(tempfile.mkdtemp(), "cli.py")
        with open(fake, "w") as f:
            f.write(
                "import sys\nfor i in range(3000): sys.stderr.write('[t] [INFO] [AI] line %d padding padding padding\\n' % i)\n"
                "print('{\"success\": true}')\n"
            )
        seen = []
        with mock.patch.object(jobs, "CLI", fake):
            res = jobs.run_cli_streaming([], 30, seen.append)  # >64 KB of stderr must not deadlock
        self.assertTrue(res["success"])
        self.assertEqual(len(seen), 3000)

    def test_job_progress_exposed_and_listed(self):
        def fake_stream(argv, timeout, on_line):
            on_line("[t] [INFO] [AI] Asking Gemini for candidates")
            return {"success": True}
        with mock.patch.object(jobs, "run_cli_streaming", side_effect=fake_stream):
            job, _ = jobs.start_job("generate", ["--x"], 5)
            import time
            for _ in range(50):
                j = jobs.get_job(job["id"])
                if j["status"] != "running":
                    break
                time.sleep(0.05)
        self.assertEqual(j["progress"]["phase"], "Asking the AI")
        row = [r for r in jobs.recent_jobs() if r["id"] == job["id"]][0]
        self.assertTrue(row["ok"])
        self.assertNotIn("result", row)


class PerMacPointerTests(unittest.TestCase):
    def test_each_mac_writes_its_own_file_and_does_not_clobber_another(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"CADENCE_ICLOUD_DIR": d}):
            cfg = settings.load(); cfg["icloud_mirror"] = True; settings.save(cfg)
            settings.ensure_key()
            other = {"host": "Studio-Mac.local", "key": "studio-key"}
            remote_dir = os.path.join(d, "Remote")
            os.makedirs(remote_dir, exist_ok=True)
            with open(os.path.join(remote_dir, "remote.json"), "w") as f:
                json.dump(other, f)  # another Mac already owns remote.json
            with open(os.path.join(remote_dir, "remote-Studio-Mac.json"), "w") as f:
                json.dump(other, f)
            settings.write_icloud_pointer()
            with open(os.path.join(remote_dir, settings.host_file_name())) as f:
                mine = json.load(f)
            self.assertEqual(mine["key"], settings.load()["key"])
            with open(os.path.join(remote_dir, "remote.json")) as f:
                self.assertEqual(json.load(f)["key"], "studio-key")  # not clobbered
            os.unlink(os.path.join(remote_dir, "remote.json"))
            settings.write_icloud_pointer()
            with open(os.path.join(remote_dir, "remote.json")) as f:
                idx = json.load(f)
            self.assertEqual(idx["key"], settings.load()["key"])
            self.assertIn("remote-Studio-Mac.json", idx["other_macs"])

    def test_tailscale_only_narrows_allowed_networks(self):
        from web import auth
        cfg = settings.load()
        self.assertTrue(auth.ip_allowed("192.168.1.5", settings.effective_subnets(dict(cfg, tailscale_only=False, allowed_subnets=["192.168.0.0/16"]))))
        ts = settings.effective_subnets(dict(cfg, tailscale_only=True))
        self.assertFalse(auth.ip_allowed("192.168.1.5", ts))
        self.assertTrue(auth.ip_allowed("100.94.221.42", ts))
        self.assertTrue(auth.ip_allowed("127.0.0.1", ts))

    def test_static_install_files_exist(self):
        base = server.STATIC_DIR
        for name in ("manifest.webmanifest", "apple-touch-icon.png", "icon-192.png", "icon-512.png"):
            self.assertTrue(os.path.getsize(os.path.join(base, name)) > 100, name)
        with open(os.path.join(base, "icon-192.png"), "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        with open(os.path.join(base, "manifest.webmanifest")) as f:
            self.assertEqual(json.load(f)["display"], "standalone")


class RuntimePathsTests(unittest.TestCase):
    def test_bundled_detection_and_data_dir(self):
        from core import runtime_paths as rp
        bundled = "/Users/x/Cadence/mac_companion/build/Cadence.app/Contents/Resources/scripts"
        self.assertTrue(rp.is_bundled(bundled))
        self.assertFalse(rp.is_bundled("/Users/x/antigravity/cadence"))
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CADENCE_DATA_DIR", None)
            self.assertEqual(rp.data_dir("/Users/x/antigravity/cadence"), "/Users/x/antigravity/cadence/data")
            self.assertTrue(rp.data_dir(bundled).endswith("Application Support/Cadence/data"))
        with mock.patch.dict(os.environ, {"CADENCE_DATA_DIR": "/tmp/override"}):
            self.assertEqual(rp.data_dir(bundled), "/tmp/override")

    def test_bundle_never_writes_bytecode(self):
        import sys
        from core import runtime_paths as rp
        before = sys.dont_write_bytecode
        try:
            sys.dont_write_bytecode = False
            rp.data_dir("/x/Cadence.app/Contents/Resources/scripts")
            self.assertTrue(sys.dont_write_bytecode)
        finally:
            sys.dont_write_bytecode = before


class HttpCompatTests(unittest.TestCase):
    def test_get_post_status_and_headers_without_requests(self):
        import http.server
        import threading
        from core import http_compat

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                code = 404 if "missing" in self.path else 200
                body = json.dumps({"path": self.path}).encode()
                self.send_response(code); self.send_header("X-Total-Count", "42"); self.send_header("Content-Length", str(len(body))); self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                body = json.dumps({"echo": data}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            r = http_compat.get(base + "/api/song", params={"rating": 5}, timeout=3)
            self.assertEqual((r.status_code, r.json()["path"], r.headers.get("x-total-count")), (200, "/api/song?rating=5", "42"))
            self.assertEqual(http_compat.get(base + "/missing", timeout=3).status_code, 404)  # returned, not raised
            self.assertEqual(http_compat.post(base + "/auth/login", json={"u": "a"}, timeout=3).json(), {"echo": {"u": "a"}})
            self.assertTrue(http_compat.get(base + "/x", timeout=3).ok)
        finally:
            srv.shutdown(); srv.server_close()
        with self.assertRaises(OSError):
            http_compat.get("http://127.0.0.1:1/", timeout=1)

    def test_engine_has_no_third_party_imports(self):
        import ast
        std = set(sys.stdlib_module_names)
        src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
        local = {os.path.splitext(f)[0] for _, _, fs in os.walk(src) for f in fs} | {d for _, ds, _ in os.walk(src) for d in ds}
        local |= {"equilibrium_bridge", "equilibrium_bridge_lan"}  # optional personal-only modules excluded from public export
        bad = []
        for root, _, files in os.walk(src):
            for f in files:
                if f.endswith(".py"):
                    with open(os.path.join(root, f)) as fp:
                        tree = ast.parse(fp.read())
                    for n in ast.walk(tree):
                        mods = [a.name.split(".")[0] for a in n.names] if isinstance(n, ast.Import) else \
                               [n.module.split(".")[0]] if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module else []
                        bad += [(f, m) for m in mods if m not in std and m not in local and m != "src"]
        self.assertEqual(bad, [])


class QueueShowTests(unittest.TestCase):
    def test_show_returns_tracks_and_rejects_bad_ids(self):
        import tempfile
        from state import staging_queue as q
        from state.repository import StateRepository
        with tempfile.TemporaryDirectory() as d:
            repo = StateRepository(d)
            with open(repo.pending_playlist_path, "w") as f:
                json.dump({"origin": "manual_dj", "title": "Mine", "tracks": [{"rating_key": 1, "title": "T"}]}, f)
            qid = q.park(repo)
            self.assertEqual(q.show(qid, repo)["tracks"][0]["title"], "T")
            self.assertIsNone(q.show("nope", repo))
            with self.assertRaises(ValueError):
                q.show("../x", repo)


if __name__ == "__main__":
    unittest.main()
