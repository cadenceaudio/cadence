"""Retention classes: Continuous exempt, dated Dailies rotate by window, everything else obeys the max limit."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from core import playlist_classes as pc  # noqa: E402
from core import playlist_registry as reg  # noqa: E402
from pulse import retention  # noqa: E402


def reset_registry():
    for p in (reg._path(), reg._path() + ".lock"):
        if os.path.exists(p):
            os.unlink(p)


class FakePlex:
    def __init__(self, titles):
        self.pls = [{"rating_key": 100 + i, "title": t} for i, t in enumerate(titles)]  # higher key = newer
        self.deleted = []

    def get_ai_playlists(self, **kw):
        return {"success": True, "playlists": list(self.pls)}

    def delete_playlist(self, rk, **kw):
        self.deleted.append(int(rk))
        self.pls = [p for p in self.pls if int(p["rating_key"]) != int(rk)]
        return {"success": True}


class ClassTests(unittest.TestCase):
    def test_real_titles(self):
        self.assertTrue(pc.is_continuous("[Cadence] - Continuous"))
        self.assertTrue(pc.is_dated_daily("[Cadence] - Daily • Monday"))
        self.assertTrue(pc.is_dated_daily("[Pulse Daily] - Quiet Sanctuary • Sunday"))
        for t in ("[Cadence] - [Sonic Depth] Flashflood (Close Sonic Match)", "[Cadence Fit] - Leg Day Power", "[Pulse AI] - Halloween Darkwave Journey",
                  "[Cadence] - Song Path: A to B", "[Pulse Hevy] - Home DB - Full Body"):
            self.assertTrue(pc.is_managed(t), t)
            self.assertFalse(pc.is_daily_pulse(t), t)
        self.assertFalse(pc.is_managed("[Cadence] - Continuous"))
        self.assertFalse(pc.is_managed("[Cadence] - Daily • Friday"))
        self.assertFalse(pc.is_managed("Road Trip"))

    def test_local_date_keeps_utc_evening_on_same_local_day(self):
        with mock.patch.dict(os.environ, {"TZ": "America/New_York"}):
            import time
            time.tzset()
            self.assertEqual(pc.local_date("2026-11-04T00:31:32+00:00"), "2026-11-03")
        import time
        time.tzset()


class RetentionTests(unittest.TestCase):
    def setUp(self):
        reset_registry()

    def run_prune(self, titles, keep_count=5):
        fake = FakePlex(titles)
        with mock.patch.object(retention, "plex_client", fake):
            retention.prune_rolling_daily_playlists(keep_count=keep_count)
        return fake

    def test_continuous_and_manual_playlists_survive_evergreen_push(self):
        # The 14:01 incident: Sonic Depth (older) + Continuous (newest) with keep_window=1.
        fake = self.run_prune(["[Cadence] - [Sonic Depth] Flashflood", "[Cadence Fit] - Leg Day Power", "[Cadence] - Continuous"])
        self.assertEqual(fake.deleted, [])

    def test_only_duplicate_copies_of_continuous_are_removed(self):
        fake = self.run_prune(["[Cadence] - Continuous", "[Cadence] - Continuous", "[Cadence] - Continuous"])
        self.assertEqual(fake.deleted, [100, 101])  # oldest two; newest kept

    def test_dated_daily_follows_its_window_and_evergreen_no_longer_forces_one(self):
        titles = [f"[Cadence] - Daily • Day{i}" for i in range(7)] + ["[Cadence] - Continuous", "[Cadence Fit] - X"]
        fake = self.run_prune(titles, keep_count=5)
        self.assertEqual(fake.deleted, [100, 101])  # 7 dailies, window 5 -> two oldest only

    def test_max_limit_pool_counts_manual_but_never_daily_or_continuous(self):
        titles = ["[Cadence] - Continuous", "[Cadence] - Daily • Mon"] + [f"[Cadence] - Manual {i}" for i in range(5)] + [f"[Cadence Fit] - F{i}" for i in range(3)]
        fake = FakePlex(titles)
        with mock.patch.object(retention, "plex_client", fake), mock.patch.object(retention, "get_config", lambda k, d=None: {"ENABLE_PLEX": "true"}.get(k, d)):
            retention.prune_non_daily_ai_playlists(limit=6, base_url="x", token="t")
        remaining = [p["title"] for p in fake.pls]
        self.assertIn("[Cadence] - Continuous", remaining)
        self.assertIn("[Cadence] - Daily • Mon", remaining)
        self.assertEqual(len([t for t in remaining if pc.is_managed(t)]), 6)
        self.assertEqual(len(fake.deleted), 2)  # 8 managed -> 6

    def test_reconcile_ignores_continuous_entries(self):
        import json
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            hist = Path(d) / "daily_pulse_history.json"
            hist.write_text(json.dumps([
                {"id": f"pulse_20261104_{i}", "title": "[Cadence] - Continuous", "playlist_id": str(200 + i), "timestamp": f"2026-11-04T1{i}:00:00+00:00", "track_count": 30 + i}
                for i in range(3)]))
            deletes = []
            res = retention.reconcile_duplicate_daily_pulses(history_file_path=str(hist), state_file_path=str(Path(d) / "s.json"),
                                                            plex_delete_fn=deletes.append, navidrome_delete_fn=lambda e: True)
            self.assertEqual((res["reconciled"], deletes), (0, []))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        reset_registry()

    def test_registered_kind_survives_a_rename(self):
        reg.record("plex", 500, "[Cadence] - Continuous")
        fake = FakePlex(["[Cadence] - Continuous"])
        fake.pls = [{"rating_key": 500, "title": "My Renamed Favorites"}, {"rating_key": 501, "title": "[Cadence] - Continuous"}]
        with mock.patch.object(retention, "plex_client", fake):
            retention.prune_rolling_daily_playlists(keep_count=5)
        self.assertEqual(fake.deleted, [500])  # two Continuous copies: the older one (renamed on the server) is the extra copy

    def test_unrecognised_playlists_are_never_adopted_or_deleted(self):
        fake = FakePlex(["Road Trip", "Workout Mix", "[Cadence] - Continuous"] + [f"[Cadence Fit] - F{i}" for i in range(4)])
        with mock.patch.object(retention, "plex_client", fake), mock.patch.object(retention, "get_config", lambda k, d=None: {"ENABLE_PLEX": "true"}.get(k, d)):
            retention.prune_non_daily_ai_playlists(limit=2, base_url="x", token="t")
        remaining = [p["title"] for p in fake.pls]
        self.assertIn("Road Trip", remaining)
        self.assertIn("Workout Mix", remaining)
        self.assertIsNone(reg.lookup("plex", 100))

    def test_record_forget_and_adoption(self):
        self.assertEqual(reg.record("plex", 1, "[Cadence Fit] - X", source="hevy"), "managed")
        self.assertEqual(reg.lookup("plex", 1)["source"], "hevy")
        self.assertEqual(reg.kind_of("plex", 2, "[Cadence] - Daily • Monday"), "daily")
        self.assertEqual(reg.lookup("plex", 2)["source"], "adopted")
        self.assertIsNone(reg.kind_of("plex", 3, "Mixtape"))
        reg.forget("plex", 1)
        self.assertIsNone(reg.lookup("plex", 1))

    def test_backfill_uses_known_ids_and_is_idempotent(self):
        servers = {"plex": [{"rating_key": 64414, "title": "Renamed by user"}, {"rating_key": 7, "title": "[Cadence Fit] - A"}, {"rating_key": 8, "title": "Mixtape"}],
                   "navidrome": [{"id": "n1", "name": "[Cadence] - Continuous"}]}
        known = {"plex:64414": ("continuous", "daily_pulse")}
        dry = reg.backfill(servers, known, dry_run=True)
        self.assertEqual((dry["added"], len(dry["unclassified"])), (3, 1))
        self.assertIsNone(reg.lookup("plex", 7))  # dry run wrote nothing
        rep = reg.backfill(servers, known)
        self.assertEqual(rep["by_kind"], {"continuous": 2, "managed": 1})
        self.assertEqual(reg.lookup("plex", 64414)["kind"], "continuous")
        again = reg.backfill(servers, known)
        self.assertEqual((again["added"], again["already"]), (0, 3))


class EmptyPlaylistGuardTests(unittest.TestCase):
    def test_plex_refuses_to_create_empty_playlist(self):
        import plex_client
        with mock.patch.object(plex_client, "_send_resilient_request") as req:
            for keys in ([], None, [0, None]):
                res = plex_client.create_audio_playlist("[Cadence Fit] - Leg Day Power", keys)
                self.assertFalse(res["success"])
            req.assert_not_called()


if __name__ == "__main__":
    unittest.main()
