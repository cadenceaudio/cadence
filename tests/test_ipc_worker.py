"""Unit and subprocess framing tests for the persistent NDJSON IPC worker."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import ipc_worker


class IPCWorkerTests(unittest.TestCase):
    def test_dispatch_ping_now_playing_control_rate_and_art(self):
        ping = ipc_worker.dispatch_request("ping", {})
        self.assertTrue(ping["success"])
        self.assertEqual(ping["pid"], os.getpid())

        with patch("ipc_worker.now_playing.get_now_playing", return_value={"success": True, "active": [], "recent": []}):
            res = ipc_worker.dispatch_request("now_playing", {})
            self.assertTrue(res["success"])

        with patch("ipc_worker.playback_control.control_playback", return_value={"success": True, "state": "paused"}) as m_ctl:
            res = ipc_worker.dispatch_request(
                "playback_control",
                {"command": "toggle", "backend": "plex", "target": "dev@192.168.1.5:32500"},
            )
            self.assertEqual(res["state"], "paused")
            m_ctl.assert_called_once_with(
                command="toggle",
                backend="plex",
                target="dev@192.168.1.5:32500",
                volume=None,
                offset_ms=None,
            )

        with patch("ipc_worker.cli_staging.rate_track_payload", return_value={"success": True, "rating": 8.0}) as m_rate:
            res = ipc_worker.dispatch_request("rate_track", {"rating_key": 42, "rating": 8.0, "scale": "10"})
            self.assertTrue(res["success"])
            m_rate.assert_called_once_with(rating_key=42, rating_val=8.0, scale="10")

        with patch("ipc_worker.artwork_cache.resolve_artwork", return_value="/tmp/cover.jpg"):
            res = ipc_worker.dispatch_request("resolve_art", {"rating_key": 42, "artist": "A", "album": "B"})
            self.assertTrue(res["success"])
            self.assertEqual(res["path"], "/tmp/cover.jpg")

        with self.assertRaises(ValueError):
            ipc_worker.dispatch_request("unknown_op", {})

    def test_worker_loop_handles_multiple_requests_and_errors(self):
        inp = io.StringIO(
            json.dumps({"id": 1, "op": "ping"}) + "\n"
            + json.dumps({"id": 2, "op": "bogus"}) + "\n"
            + "not-json\n"
            + json.dumps({"id": 3, "op": "shutdown"}) + "\n"
        )
        out = io.StringIO()
        rc = ipc_worker.run_worker_loop(in_stream=inp, out_stream=out, max_workers=2)
        self.assertEqual(rc, 0)

        frames = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
        by_id = {f.get("id"): f for f in frames}
        self.assertTrue(by_id[1]["ok"])
        self.assertFalse(by_id[2]["ok"])
        self.assertFalse(by_id[None]["ok"])
        self.assertTrue(by_id[3]["ok"])

    def test_worker_exits_with_stale_config_when_watched_file_changes(self):
        with tempfile.TemporaryDirectory(prefix="cadence_ipc_cfg_") as tmp:
            watched_file = os.path.join(tmp, "vault.enc")
            with open(watched_file, "wb") as f:
                f.write(b"v1")

            class MutatingStream:
                def __init__(self):
                    self._step = 0

                def __iter__(self):
                    return self

                def __next__(self):
                    self._step += 1
                    if self._step == 1:
                        return json.dumps({"id": 1, "op": "ping"}) + "\n"
                    if self._step == 2:
                        # Bump mtime visibly
                        st = os.stat(watched_file)
                        os.utime(watched_file, (st.st_atime + 10, st.st_mtime + 10))
                        return json.dumps({"id": 2, "op": "ping"}) + "\n"
                    raise StopIteration

            out = io.StringIO()
            with patch("ipc_worker._watched_config_paths", return_value=(watched_file,)):
                ipc_worker.run_worker_loop(in_stream=MutatingStream(), out_stream=out, max_workers=1)

            frames = [json.loads(line) for line in out.getvalue().splitlines() if line.strip()]
            self.assertEqual(len(frames), 2)
            self.assertTrue(frames[0]["ok"])
            self.assertFalse(frames[1]["ok"])
            self.assertTrue(frames[1].get("stale_config"))

    def test_subprocess_roundtrip_and_stdout_isolation(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        worker_script = os.path.join(repo_root, "src", "ipc_worker.py")
        env = dict(os.environ)
        env["CADENCE_ENV"] = "test"
        env["PYTHONPATH"] = os.path.join(repo_root, "src")
        proc = subprocess.Popen(
            [sys.executable, "-u", worker_script],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=repo_root,
            env=env,
        )
        payload = (
            json.dumps({"id": 10, "op": "ping"}) + "\n"
            + json.dumps({"id": 11, "op": "shutdown"}) + "\n"
        )
        stdout, stderr = proc.communicate(input=payload, timeout=15)
        self.assertEqual(proc.returncode, 0, msg=stderr)
        lines = [json.loads(l) for l in stdout.splitlines() if l.strip()]
        by_id = {f["id"]: f for f in lines}
        self.assertTrue(by_id[10]["ok"])
        self.assertEqual(by_id[10]["data"]["pid"], proc.pid)
        self.assertTrue(by_id[11]["ok"])

    def test_web_jobs_fast_playback_dispatch_avoids_subprocess(self):
        from web import jobs
        with patch("ipc_worker.dispatch_request", return_value={"success": True, "active": []}) as mock_disp:
            res = jobs._try_fast_playback_dispatch(["--now-playing"])
            self.assertEqual(res, {"success": True, "active": []})
            mock_disp.assert_called_once_with("now_playing", {})

        with patch("ipc_worker.dispatch_request", return_value={"success": True, "offset_ms": 42000}) as mock_disp:
            res = jobs._try_fast_playback_dispatch([
                "--playback-control=seek_to",
                "--control-backend=plex",
                "--control-target=dev@192.168.1.5:32500",
                "--control-offset-ms=42000",
            ])
            self.assertEqual(res["offset_ms"], 42000)
            mock_disp.assert_called_once_with(
                "playback_control",
                {"command": "seek_to", "backend": "plex", "target": "dev@192.168.1.5:32500", "offset_ms": 42000},
            )

        self.assertIsNone(jobs._try_fast_playback_dispatch(["--status"]))


if __name__ == "__main__":
    unittest.main()
