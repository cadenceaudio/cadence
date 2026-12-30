import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from dj import engine_pool  # noqa: E402
from state import staging_queue as q  # noqa: E402
from state.repository import StateRepository  # noqa: E402


class LocalSmartFallbackPersistenceTests(unittest.TestCase):
    def test_build_local_smart_envelope_never_persists_staged_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            pending_path = os.path.join(tmp, "pending_playlist.json")
            fake_res = {
                "success": True,
                "playlist_title": "[Cadence AI] - Test Mix",
                "duration_minutes": 30.0,
                "track_count": 1,
                "dj_rationale": "Local selection",
                "tracks": [{"rating_key": 42, "title": "Song", "artist": "Artist", "duration_ms": 180000}],
            }
            with mock.patch("dj.engine_pool.smart_dj.generate_local_smart_playlist", return_value=fake_res) as m_gen:
                env = engine_pool.build_local_smart_envelope(
                    clean_prompt="Daily Soundtrack",
                    duration_minutes=30,
                    curation_mode="balanced",
                    include_warmup=True,
                    hard_exclude_keys=set(),
                    hard_exclude_sigs=set(),
                    hard_exclude_artists=set(),
                    routine_title=None,
                    origin="daily_pulse",
                    daily_context_summary=None,
                    start_t=time.time(),
                    fallback_reason="AI offline",
                    use_sonic=True,
                )
            self.assertEqual(m_gen.call_args.kwargs.get("persist_staged"), False)
            self.assertEqual(env.origin, "daily_pulse")
            self.assertFalse(os.path.exists(pending_path))


class StagedQueueResurrectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = StateRepository(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def _stage(self, origin, title):
        with open(self.repo.pending_playlist_path, "w", encoding="utf-8") as f:
            json.dump({"origin": origin, "title": title, "tracks": [{"rating_key": 1, "title": title}]}, f)

    def _live_title(self):
        if not self.repo.pending_playlist_path.exists():
            return None
        with open(self.repo.pending_playlist_path, "r", encoding="utf-8") as f:
            return json.load(f).get("title")

    def _write_auto_item(self, ts_ms, pid, seq, title):
        qdir = q._dir(self.repo)
        p = qdir / f"{ts_ms}_{pid}_{seq}a.json"
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"origin": "manual_dj", "title": title, "tracks": [{"rating_key": 1, "title": title}]}, f)
        return p

    def test_isolated_staging_demotes_parked_item_and_never_resurrects_after_clear(self):
        self._stage("manual_dj", "Review me")

        def auto_run():
            self._stage("daily_pulse", "Pulse")

        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            q.isolated_staging(auto_run)()

        self.assertEqual(self._live_title(), "Pulse")
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Review me"])
        self.assertEqual(list(q._dir(self.repo).glob("*a.json")), [])
        self.assertEqual(len(list(q._dir(self.repo).glob("*p.json"))), 1)

        self.repo.clear_staged_playlist()
        self.assertIsNone(self._live_title())

        with mock.patch.object(q, "StateRepository", return_value=self.repo):
            q.isolated_staging(lambda: None)()

        self.assertIsNone(self._live_title())
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Review me"])

    def test_restore_orphaned_demotes_stale_auto_files(self):
        stale_ts_ms = int((time.time() - q.AUTO_ORPHAN_MAX_AGE_SECONDS - 120) * 1000)
        self._write_auto_item(stale_ts_ms, 999999, 0, "Stale Nov 28 Mix")

        self.assertIsNone(q.restore_orphaned(self.repo))
        self.assertIsNone(self._live_title())
        self.assertEqual(list(q._dir(self.repo).glob("*a.json")), [])
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Stale Nov 28 Mix"])

    def test_restore_orphaned_restores_newest_fresh_and_demotes_older_copies(self):
        now_ms = int(time.time() * 1000)
        self._write_auto_item(now_ms - 10_000, 999998, 0, "Older Copy")
        self._write_auto_item(now_ms - 2_000, 999999, 0, "Newest Copy")

        restored = q.restore_orphaned(self.repo)
        self.assertIsNotNone(restored)
        self.assertEqual(self._live_title(), "Newest Copy")
        self.assertEqual(list(q._dir(self.repo).glob("*a.json")), [])
        self.assertEqual([i["title"] for i in q.list_queue(self.repo)], ["Older Copy"])

        self.repo.clear_staged_playlist()
        self.assertIsNone(q.restore_orphaned(self.repo))
        self.assertIsNone(self._live_title())

    def test_restore_orphaned_demotes_dead_pid_when_live_occupied_and_skips_alive_pid(self):
        now_ms = int(time.time() * 1000)
        self._stage("manual_dj", "Current Live")
        dead_file = self._write_auto_item(now_ms - 5_000, 888881, 0, "Dead PID Item")
        alive_file = self._write_auto_item(now_ms - 1_000, 888882, 0, "Alive PID Item")

        def fake_alive(pid):
            return pid == 888882

        with mock.patch.object(q, "_is_other_process_alive", side_effect=fake_alive):
            self.assertIsNone(q.restore_orphaned(self.repo))

        self.assertEqual(self._live_title(), "Current Live")
        self.assertFalse(dead_file.exists())
        self.assertTrue(alive_file.exists())
        self.assertEqual([p.name for p in q._dir(self.repo).glob("*a.json")], [alive_file.name])
        self.assertEqual(len(list(q._dir(self.repo).glob("*p.json"))), 1)


if __name__ == "__main__":
    unittest.main()
