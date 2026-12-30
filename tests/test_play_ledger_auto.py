"""
tests/test_play_ledger_auto.py
Hermetic tests for throttled background play_ledger sync, wake-from-sleep single catch-up,
and bounded Plex lookback (no backlog after long sleep).
"""
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch

import config
import library_db
import play_ledger
import play_ledger_auto


class TestPlayLedgerAuto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "library.sqlite")
        library_db.init_db(self.db_path)
        self.orig_state_dir = config.APP_SUPPORT_STATE_DIR
        config.APP_SUPPORT_STATE_DIR = self.tmp.name

    def tearDown(self):
        config.APP_SUPPORT_STATE_DIR = self.orig_state_dir
        self.tmp.cleanup()

    def test_due_respects_interval_and_running_grace(self):
        now = 1_800_000_000.0
        with patch.dict(os.environ, {"ENABLE_PLEX": "true", "ENABLE_AUTO_PLAY_LEDGER_SYNC": "true"}):
            self.assertTrue(play_ledger_auto.due(now=now))

            play_ledger_auto._write_marker({"completed": now - 1800, "started": now - 1800})
            self.assertFalse(play_ledger_auto.due(now=now))

            play_ledger_auto._write_marker({"completed": now - 10_000, "started": now - 60})
            self.assertFalse(play_ledger_auto.due(now=now))

            play_ledger_auto._write_marker({"completed": now - 10_000, "started": now - 10_000})
            self.assertTrue(play_ledger_auto.due(now=now))

    def test_sleep_wake_runs_single_catchup_without_backlog(self):
        now = 1_800_000_000.0
        play_ledger_auto._write_marker({"completed": now - 4 * 86400, "started": now - 4 * 86400})

        fake_summary = {"plex_plays_synced": 5, "lastfm_plays_synced": 0, "listenbrainz_plays_synced": 2, "popularity": {}}
        with patch.dict(os.environ, {"ENABLE_PLEX": "true", "ENABLE_AUTO_PLAY_LEDGER_SYNC": "true"}), \
             patch.object(play_ledger, "sync_all_ledgers", return_value=fake_summary) as sync_mock:
            first = play_ledger_auto.run_sync_now(now=now, db_path=self.db_path)
            second = play_ledger_auto.run_sync_now(now=now + 5, db_path=self.db_path)

        self.assertFalse(first["skipped"])
        self.assertEqual(first["plex_plays_synced"], 5)
        self.assertTrue(second["skipped"])
        self.assertEqual(second["reason"], "throttled")
        sync_mock.assert_called_once_with(db_path=self.db_path, max_plex_lookback_s=14 * 86400)

    def test_plex_lookback_clamped_after_long_sleep(self):
        now = time.time()
        conn = library_db.get_connection(self.db_path)
        play_ledger.init_ledger_tables(conn)
        conn.execute(
            "INSERT INTO sync_state (section_id, last_sync_epoch) VALUES ('ledger_plex', ?);",
            (int(now - 45 * 86400),),
        )
        conn.commit()
        conn.close()

        captured = []

        def _fake_fetch(since_epoch):
            captured.append(since_epoch)
            return []

        play_ledger.sync_plex_history(
            db_path=self.db_path,
            fetch_fn=_fake_fetch,
            max_lookback_s=14 * 86400,
        )
        self.assertEqual(len(captured), 1)
        self.assertGreaterEqual(captured[0], int(now - 14 * 86400) - 5)

    def test_disabled_via_config(self):
        with patch.dict(os.environ, {"ENABLE_AUTO_PLAY_LEDGER_SYNC": "false"}):
            self.assertFalse(play_ledger_auto.due(now=1_800_000_000.0))
            res = play_ledger_auto.run_sync_now(now=1_800_000_000.0, db_path=self.db_path)
            self.assertTrue(res["skipped"])
            self.assertEqual(res["reason"], "disabled")


if __name__ == "__main__":
    unittest.main()
