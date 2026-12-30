import json
import os
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import ratings_sync
import ratings_sync_auto as auto


class AutoSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state.json")
        self.marker = os.path.join(self.tmp.name, "marker.json")
        for p in (patch.object(ratings_sync, "RATINGS_SYNC_STATE_FILE", self.state),
                  patch.object(auto, "_marker_path", return_value=self.marker),
                  patch.object(ratings_sync, "is_ratings_sync_enabled", return_value=True)):
            p.start()
            self.addCleanup(p.stop)

    def _last_sync(self, hours_ago):
        ts = time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(time.time() - hours_ago * 3600))
        with open(self.state, "w") as f:
            json.dump({"last_sync_timestamp": ts}, f)

    def test_due_when_never_synced_or_older_than_12h(self):
        self.assertTrue(auto.due())
        self._last_sync(13)
        self.assertTrue(auto.due())

    def test_not_due_when_recent_disabled_or_already_started(self):
        self._last_sync(2)
        self.assertFalse(auto.due())
        os.remove(self.state)
        with open(self.marker, "w") as f:
            json.dump({"started": time.time()}, f)
        self.assertFalse(auto.due())
        os.remove(self.marker)
        with patch.object(ratings_sync, "is_ratings_sync_enabled", return_value=False):
            self.assertFalse(auto.due())

    def test_maybe_auto_sync_spawns_detached_with_devnull_pipes(self):
        with patch.dict(os.environ, {"CADENCE_ENV": "prod"}), patch.object(auto.subprocess, "Popen") as popen, \
             patch.object(auto.config, "APP_SUPPORT_CACHE_DIR", self.tmp.name):
            self.assertTrue(auto.maybe_auto_sync())
            self.assertFalse(auto.maybe_auto_sync())  # marker now blocks a second start
        kw = popen.call_args.kwargs
        self.assertTrue(kw["start_new_session"])
        self.assertEqual((kw["stdout"], kw["stderr"], kw["stdin"]), (auto.subprocess.DEVNULL,) * 3)
        self.assertIn("--sync-ratings", popen.call_args.args[0])

    def test_never_runs_in_tests(self):
        with patch.object(auto.subprocess, "Popen") as popen:
            self.assertFalse(auto.maybe_auto_sync())
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
