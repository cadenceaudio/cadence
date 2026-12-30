#!/usr/bin/env python3
import os
import sys
import unittest
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import jellyfin_playlists as jp
import push_dispatch
from commands import cli_playlists_jellyfin as jf_pl
from pulse import retention_jellyfin

REG = patch("jellyfin_playlists.playlist_registry")
TRACKS = [{"rating_key": 1, "artist": "A", "title": "T1"}, {"rating_key": 2, "artist": "B", "title": "T2"}]


@patch("jellyfin_playlists.reload_config")
@patch("jellyfin_playlists.jc.resolve_user_id", return_value=("u1", ""))
class TestPush(unittest.TestCase):
    def setUp(self):
        reg = REG.start()
        self.addCleanup(REG.stop)
        self.registry = reg
        arch = patch("dj.playlist_archive.archive_pushed_playlist")
        self.archive = arch.start()
        self.addCleanup(arch.stop)

    @patch("jellyfin_playlists.jc.resolve_tracks_to_jellyfin", return_value=[])
    def test_nothing_resolved_fails_without_creating(self, _res, _uid, _rc):
        with patch("jellyfin_playlists.jc.jellyfin_request") as req:
            out = jp.push_playlist_to_jellyfin("[Cadence AI] - X", TRACKS, base_url="http://h")
        self.assertFalse(out["success"])
        self.assertEqual(out["matched_tracks"], 0)
        req.assert_not_called()

    @patch("jellyfin_playlists.get_jellyfin_playlists", return_value={"success": True, "playlists": [
        {"Id": "old", "Name": "[Cadence AI] - X"}, {"Id": "keep", "Name": "[Cadence AI] - Y"}]})
    @patch("jellyfin_playlists.delete_jellyfin_playlist", return_value={"success": True})
    @patch("jellyfin_playlists.jc.resolve_tracks_to_jellyfin", return_value=["i1", "i2"])
    @patch("jellyfin_playlists.jc.jellyfin_request", return_value=(True, {"Id": "newpl"}, ""))
    def test_push_replaces_same_title_and_records(self, req, _res, delete, _list, _uid, _rc):
        out = jp.push_playlist_to_jellyfin("[Cadence AI] - X", TRACKS, comment="why", base_url="http://h",
                                           registry_meta={"source": "t"})
        self.assertTrue(out["success"])
        self.assertEqual((out["playlist_id"], out["matched_tracks"], out["total_tracks"]), ("newpl", 2, 2))
        self.assertIn("details?id=newpl", out["web_url"])
        delete.assert_called_once_with("old", "http://h", None)
        body = req.call_args.kwargs["body"]
        self.assertEqual((body["Ids"], body["UserId"], body["MediaType"]), (["i1", "i2"], "u1", "Audio"))
        self.registry.record.assert_called_once()
        self.assertEqual(self.registry.record.call_args.args[:2], ("jellyfin", "newpl"))
        self.archive.assert_called_once()

    @patch("jellyfin_playlists.get_jellyfin_playlists", return_value={"success": True, "playlists": []})
    @patch("jellyfin_playlists.jc.resolve_tracks_to_jellyfin", return_value=["i1"])
    @patch("jellyfin_playlists.jc.jellyfin_request", return_value=(False, None, "HTTP 500"))
    def test_create_failure_is_reported(self, _req, _res, _list, _uid, _rc):
        out = jp.push_playlist_to_jellyfin("[Cadence AI] - X", TRACKS, base_url="http://h")
        self.assertEqual((out["success"], out["error"], out["matched_tracks"]), (False, "HTTP 500", 1))
        self.registry.record.assert_not_called()

    def test_unknown_user_fails_early(self, uid, _rc):
        uid.return_value = ("", "Jellyfin user 'x' not found")
        out = jp.push_playlist_to_jellyfin("[Cadence AI] - X", TRACKS)
        self.assertFalse(out["success"])
        self.assertIn("not found", out["error"])


class TestSlotsAndLists(unittest.TestCase):
    def test_same_slot_rules(self):
        self.assertTrue(jp._is_same_slot("[Cadence AI] - X", "[cadence ai] - x"))
        self.assertTrue(jp._is_same_slot("[Cadence]", "[Cadence] - Continuous"))
        self.assertTrue(jp._is_same_slot("[Cadence] - Daily • Monday", "[Pulse Daily] Old • Monday"))
        self.assertFalse(jp._is_same_slot("[Cadence] - Daily • Monday", "[Cadence] - Daily • Tuesday"))
        self.assertFalse(jp._is_same_slot("[Cadence AI] - X", "[Cadence AI] - Y"))

    @patch("jellyfin_playlists.get_jellyfin_playlists", return_value={"success": True, "playlists": [
        {"Id": "p1", "Name": "[Cadence AI] - Run", "ChildCount": 12, "RunTimeTicks": 6_000_000_000,
         "DateCreated": "2026-11-05T10:00:00.1234567Z"},
        {"Id": "p2", "Name": "Road Trip", "Overview": "made by Cadence"},
        {"Id": "p3", "Name": "Dinner Mix", "Overview": "mine"}]})
    def test_list_filters_to_cadence_playlists(self, _l):
        out = jp.list_jellyfin_pulse_playlists(base_url="http://h")
        self.assertEqual([p["rating_key"] for p in out["playlists"]], ["p1", "p2"])
        first = out["playlists"][0]
        self.assertEqual((first["track_count"], first["duration_ms"], first["source"]), (12, 600_000, "jellyfin"))
        self.assertGreater(first["added_at"], 0)

    def test_epoch_parsing(self):
        self.assertEqual(jp._to_epoch("1970-01-02T00:00:00.0000000Z"), 86400.0)
        self.assertEqual(jp._to_epoch(None), 0.0)
        self.assertEqual(jp._to_epoch("garbage"), 0.0)

    @REG
    @patch("jellyfin_playlists.jc.jellyfin_request")
    def test_delete_forgets_registry_only_on_success(self, req, registry):
        req.return_value = (True, {}, "")
        self.assertTrue(jp.delete_jellyfin_playlist("p1")["success"])
        registry.forget.assert_called_once_with("jellyfin", "p1")
        registry.reset_mock()
        req.return_value = (False, None, "HTTP 404")
        self.assertFalse(jp.delete_jellyfin_playlist("p1")["success"])
        registry.forget.assert_not_called()

    @patch("jellyfin_playlists.delete_jellyfin_playlist", return_value={"success": True})
    @patch("jellyfin_playlists.get_jellyfin_playlists", return_value={"success": True, "playlists": [{"Id": "x"}]})
    @patch("jellyfin_playlists.playlist_classes.rotation_victims", return_value=[{"Id": "x", "Name": "[Cadence] - Daily • Mon"}])
    @REG
    def test_prune_deletes_victims(self, _reg, _victims, _list, delete):
        self.assertEqual(jp.prune_jellyfin_daily_playlists(keep_count=3), ["[Cadence] - Daily • Mon"])
        delete.assert_called_once_with("x", None, None)


class TestHelpers(unittest.TestCase):
    def test_merge_into_unified_list(self):
        unified = {"cadenceairun": {"title": "[Cadence AI] - Run", "destinations": ["plex"], "updated_at": 5}}
        norm = lambda t: "".join(c for c in t.lower() if c.isalnum())
        jf_pl.merge_into(unified, [
            {"title": "[Cadence AI] - Run", "rating_key": "j1", "web_url": "u", "updated_at": 9},
            {"title": "[Pulse] New", "rating_key": "j2", "web_url": "u2"}], norm)
        self.assertEqual(unified["cadenceairun"]["destinations"], ["plex", "jellyfin"])
        self.assertEqual((unified["cadenceairun"]["jellyfin_id"], unified["cadenceairun"]["updated_at"]), ("j1", 9))
        self.assertEqual(unified["pulsenew"]["destinations"], ["jellyfin"])

    @patch("commands.cli_playlists_jellyfin.jellyfin_playlists.delete_jellyfin_playlist", return_value={"success": True})
    def test_delete_one_by_id_or_title(self, delete):
        guid = "a" * 32
        self.assertTrue(jf_pl.delete_one(guid, ""))
        delete.assert_called_once_with(guid)
        delete.reset_mock()
        self.assertFalse(jf_pl.delete_one("12345", ""))  # a Plex id is never sent to Jellyfin
        delete.assert_not_called()
        self.assertTrue(jf_pl.delete_one("12345", "Road Trip", [{"title": "road trip", "rating_key": "p9"}]))
        delete.assert_called_once_with("p9")

    @patch("pulse.retention_jellyfin.jp.push_playlist_to_jellyfin", return_value={"success": True})
    @patch("pulse.retention_jellyfin.jp.prune_jellyfin_daily_playlists", return_value=["old"])
    def test_daily_push_prunes_only_on_success(self, prune, push):
        res, pruned = retention_jellyfin.push_daily("t", {"title": "T", "tracks": TRACKS}, 5)
        self.assertEqual((res["success"], pruned), (True, ["old"]))
        prune.assert_called_once_with(keep_count=5)
        push.return_value = {"success": False}
        prune.reset_mock()
        self.assertEqual(retention_jellyfin.push_daily("t", {"title": "T", "tracks": TRACKS}, 5)[1], [])
        prune.assert_not_called()


class TestPushDispatch(unittest.TestCase):
    @patch("push_dispatch.plex_client.search_track", return_value={"ratingKey": "777"})
    def test_plex_keys_keep_real_and_resolve_foreign(self, search):
        tracks = [{"rating_key": 42, "title": "a"}, {"rating_key": 10_000_000_000_123, "title": "b", "artist": "x"},
                  {"rating_key": 2_000_000_007, "title": "c"}]
        keys = push_dispatch.plex_rating_keys(tracks)
        self.assertEqual(keys, [42, "777"])  # the second foreign hit is the same ratingKey, so it is de-duplicated
        self.assertEqual(search.call_count, 2)

    @patch("push_dispatch.jellyfin_playlists.push_playlist_to_jellyfin", side_effect=RuntimeError("boom"))
    def test_errors_become_failed_results(self, _push):
        res = push_dispatch.push_to_server("jellyfin", {"title": "T", "tracks": []})
        self.assertEqual((res["success"], res["error"]), (False, "boom"))
        self.assertFalse(push_dispatch.push_to_server("nope", {})["success"])

    @patch("push_dispatch.jellyfin_playlists.push_playlist_to_jellyfin", return_value={"success": True})
    def test_source_tag_is_passed_through(self, push):
        push_dispatch.push_to_server("jellyfin", {"title": "T", "tracks": TRACKS, "rationale": "r"}, source="archive_repush")
        self.assertEqual(push.call_args.kwargs["registry_meta"], {"source": "archive_repush"})


class TestAdoptionAndReconcile(unittest.TestCase):
    NOW = __import__("datetime").datetime(2026, 11, 5, 15, 0, 0)
    SCHED = __import__("datetime").datetime(2026, 11, 5, 7, 0, 0)

    def _local_iso(self, dt):
        return dt.astimezone().astimezone(__import__("datetime").timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.1234567Z")

    def test_changed_at_handles_seven_digit_fractions_and_fallback(self):
        from pulse.adoption import jellyfin_changed_at
        self.assertEqual(jellyfin_changed_at({"DateLastSaved": self._local_iso(self.NOW)}).replace(microsecond=0), self.NOW)
        self.assertIsNotNone(jellyfin_changed_at({"DateCreated": "2026-11-05T10:00:00.1234567Z"}))
        self.assertIsNone(jellyfin_changed_at({}))

    def test_adoptable_rules(self):
        from pulse.adoption import jellyfin_adoptable
        today = "2026-11-05"
        fresh = {"Name": "[Cadence] - Daily \u2022 Thursday", "DateLastSaved": self._local_iso(self.NOW)}
        self.assertTrue(jellyfin_adoptable(fresh, today, self.NOW, self.SCHED))
        stale = {"Name": "[Cadence] - Daily \u2022 Thursday", "DateLastSaved": "2026-11-04T10:00:00.0000000Z"}
        self.assertFalse(jellyfin_adoptable(stale, today, self.NOW, self.SCHED))
        early_evergreen = {"Name": "[Cadence] - Continuous", "DateLastSaved": self._local_iso(self.SCHED.replace(hour=5))}
        self.assertFalse(jellyfin_adoptable(early_evergreen, today, self.NOW, self.SCHED))

    @patch("pulse.retention_jellyfin.jp.get_jellyfin_playlists")
    def test_adopt_if_done_records_state(self, listing):
        listing.return_value = {"success": True, "playlists": [
            {"Name": "[Cadence] - Daily \u2022 Thursday", "DateLastSaved": self._local_iso(self.NOW)}]}
        st, saved = {}, []
        cfg = lambda k, d="": {"ENABLE_JELLYFIN": "true"}.get(k, d)
        out = retention_jellyfin.adopt_if_done(st, self.NOW, self.SCHED, "2026-11-05", cfg, saved.append, lambda now: {"ok": 1})
        self.assertEqual(out["action"], "already_completed")
        self.assertEqual((st["last_completed_date"], st["last_status"]), ("2026-11-05", "pushed"))
        self.assertEqual(len(saved), 1)

    @patch("pulse.retention_jellyfin.jp.get_jellyfin_playlists")
    def test_adopt_if_done_skips_when_disabled_or_nothing_matches(self, listing):
        cfg_off = lambda k, d="": d
        self.assertIsNone(retention_jellyfin.adopt_if_done({}, self.NOW, self.SCHED, "2026-11-05", cfg_off, print, print))
        listing.assert_not_called()
        listing.return_value = {"success": True, "playlists": [{"Name": "Road Trip"}]}
        cfg_on = lambda k, d="": {"ENABLE_JELLYFIN": "true"}.get(k, d)
        self.assertIsNone(retention_jellyfin.adopt_if_done({}, self.NOW, self.SCHED, "2026-11-05", cfg_on, print, print))

    @patch("pulse.retention_jellyfin.jp.delete_jellyfin_playlist", return_value={"success": True})
    @patch("pulse.retention_jellyfin.jp.get_jellyfin_playlists", return_value={"success": True, "playlists": [
        {"Id": "a", "Name": "[Cadence] - Daily \u2022 Mon", "ChildCount": 20}]})
    def test_delete_duplicate_uses_track_count_guard(self, _list, delete):
        self.assertFalse(retention_jellyfin.delete_duplicate_daily("[Cadence] - Daily \u2022 Mon", 33, False))
        delete.assert_not_called()
        self.assertTrue(retention_jellyfin.delete_duplicate_daily("[cadence] - daily \u2022 mon", 20, False))
        delete.assert_called_once_with("a")
        delete.reset_mock()
        self.assertTrue(retention_jellyfin.delete_duplicate_daily("[Cadence] - Daily \u2022 Mon", 33, True))


class TestHealthAndSyncCommand(unittest.TestCase):
    @patch("jellyfin_client.jellyfin_request")
    def test_health_states(self, req):
        import jellyfin_client as jc
        with patch.dict(jc._USER_ID_CACHE, {}, clear=True):
            self.assertFalse(jc.check_jellyfin_health("", "")["configured"])
            req.side_effect = [(True, {"Version": "12.4.0", "ServerName": "s"}, ""), (True, [{"Name": "me", "Id": "u1"}], "")]
            ok = jc.check_jellyfin_health("http://h", "k", "me")
            self.assertTrue(ok["success"])
            self.assertEqual(ok["version"], "12.4.0")
            req.side_effect = [(False, None, "Cannot reach Jellyfin")]
            self.assertEqual(jc.check_jellyfin_health("http://h", "k")["message"], "Cannot reach Jellyfin")

    @patch("jellyfin_client.check_jellyfin_health")
    def test_diagnostics_service_mapping(self, health):
        import logger
        health.return_value = {"success": True, "latency_ms": 12, "version": "12.4.0", "server_name": "synology"}
        out = logger._check_jellyfin(None)
        self.assertEqual((out["status"], out["latency_ms"]), ("ok", 12))
        health.return_value = {"success": False, "configured": False, "message": "not configured"}
        self.assertEqual(logger._check_jellyfin(None)["status"], "unconfigured")
        health.return_value = {"success": False, "configured": True, "message": "401"}
        self.assertEqual(logger._check_jellyfin(None)["status"], "error")

    @patch("commands.cli_jellyfin.jellyfin_client.sync_jellyfin_library", return_value={"success": True, "tracks_updated": 3, "stats": {"total_tracks": 3}})
    def test_sync_command_emits_result(self, sync):
        from commands import cli_jellyfin
        out = []
        with patch("commands.cli_jellyfin.emit_json", side_effect=out.append):
            self.assertTrue(cli_jellyfin.run_sync_jellyfin(type("A", (), {"force_full_sync": True})()))
        sync.assert_called_once_with(force_full=True)
        self.assertEqual(out[0]["tracks_updated"], 3)

    def test_sync_flag_is_registered(self):
        import argparse
        from commands import cli_args_extra
        p = argparse.ArgumentParser()
        p.add_argument("--force-full-sync", action="store_true")
        cli_args_extra.add_extra_args(p)
        self.assertTrue(p.parse_args(["--sync-jellyfin"]).sync_jellyfin)


if __name__ == "__main__":
    unittest.main()
