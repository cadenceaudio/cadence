"""Hermetic tests for the 9 platform refinements (wearables, ratings resolve, LB ledger, weighted rotate, wishlist, flow boundary, web permissions)."""
import json
import os
import tempfile
import unittest
from datetime import datetime
from unittest.mock import MagicMock, patch

import hevy_bridge
import hevy_methods
import library_db
import picks_publish
import play_ledger
import ratings_merge
import ratings_sync_plan
import ratings_sync_resolve
import wearable_sync
from dj import flow_order, wishlist
from pulse import methods as pulse_methods, orchestrator as pulse_orchestrator, outcomes, signals
from web import actions, permissions


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestWearableAutoSyncAndWhoopFallback(unittest.TestCase):
    def setUp(self):
        wearable_sync.reset_sync_throttle()
        self.addCleanup(wearable_sync.reset_sync_throttle)

    def test_syncs_when_stale_or_missing_and_throttles_repeat(self):
        oura_inst = MagicMock()
        oura_inst.is_configured.return_value = True
        whoop_inst = MagicMock()
        whoop_inst.is_configured.return_value = True

        with patch.object(wearable_sync.oura_client, "OuraClient", return_value=oura_inst), \
             patch.object(wearable_sync.whoop_client, "WhoopClient", return_value=whoop_inst), \
             patch.object(wearable_sync.oura_telemetry, "load_oura_telemetry", return_value={"source_age_hours": 1.0, "is_stale": False}), \
             patch.object(wearable_sync.whoop_telemetry, "load_whoop_telemetry", return_value={"source_age_hours": 6.5, "is_stale": True}):
            res1 = wearable_sync.ensure_fresh_wearables(max_age_hours=4.0, min_retry_s=60.0)
            res2 = wearable_sync.ensure_fresh_wearables(max_age_hours=4.0, min_retry_s=60.0)

        self.assertEqual(res1["oura"], "fresh")
        self.assertEqual(res1["whoop"], "synced")
        self.assertEqual(res2["whoop"], "throttled")
        oura_inst.sync_to_disk.assert_not_called()
        whoop_inst.sync_to_disk.assert_called_once_with(days=14)

    def test_whoop_recovery_fallback_tiers(self):
        now_dt = datetime(2026, 11, 13, 9, 0)
        for score, expected_tier, stale, expected_status in [
            (82.0, "HIGH", False, "fallback"),
            (55.0, "BALANCED", False, "fallback"),
            (28.0, "RECOVERY", True, "stale"),
        ]:
            whoop_payload = {
                "recovery_score": score,
                "hrv_rmssd_ms": 62.0,
                "resting_heart_rate": 52,
                "day_strain": 11.4,
                "total_sleep_hours": 7.5,
                "source_age_hours": 2.0,
                "is_stale": stale,
            }
            with patch("readiness.resolve", return_value=None), \
                 patch("oura_telemetry.load_oura_telemetry", return_value=None), \
                 patch("whoop_telemetry.load_whoop_telemetry", return_value=whoop_payload):
                sig = signals._readiness_chain(now_dt)
            self.assertEqual(sig["source"], "whoop")
            self.assertEqual(sig["status"], expected_status)
            self.assertEqual(sig["value"]["readiness"], expected_tier)
            self.assertEqual(sig["value"]["readiness_score"], int(round(score)))

    def test_force_refresh_wearables_and_hevy_bypasses_cache_and_throttle(self):
        oura_inst = MagicMock()
        oura_inst.is_configured.return_value = True
        whoop_inst = MagicMock()
        whoop_inst.is_configured.return_value = True

        with patch.object(wearable_sync.oura_client, "OuraClient", return_value=oura_inst), \
             patch.object(wearable_sync.whoop_client, "WhoopClient", return_value=whoop_inst), \
             patch.object(wearable_sync.oura_telemetry, "load_oura_telemetry", return_value={"source_age_hours": 0.5, "is_stale": False}), \
             patch.object(wearable_sync.whoop_telemetry, "load_whoop_telemetry", return_value={"source_age_hours": 0.5, "is_stale": False}), \
             patch.object(wearable_sync.hevy_bridge, "get_hevy_api_key", return_value="hevy_test_key"), \
             patch.object(wearable_sync.hevy_bridge, "load_cached_workouts", return_value=[{"id": "w1"}]), \
             patch.object(wearable_sync.hevy_bridge, "get_recent_hevy_workouts", return_value=[{"id": "w2"}]) as mock_hevy_fetch:
            res_cached = wearable_sync.ensure_fresh_wearables(max_age_hours=4.0, force=False, include_hevy=True)
            res_forced = wearable_sync.ensure_fresh_wearables(max_age_hours=4.0, force=True, include_hevy=True)

        self.assertEqual(res_cached, {"oura": "fresh", "whoop": "fresh", "hevy": "fresh"})
        self.assertEqual(res_forced, {"oura": "synced", "whoop": "synced", "hevy": "synced"})
        oura_inst.sync_to_disk.assert_called_once_with(days=14)
        whoop_inst.sync_to_disk.assert_called_once_with(days=14)
        mock_hevy_fetch.assert_called_once_with(force_refresh=True)

    def test_auto_curation_modes_force_refresh_before_executing(self):
        with patch("picks_publish.config.get_config", return_value="true"), \
             patch("picks_publish.genre_picks.load_state", return_value={}), \
             patch("picks_publish.genre_picks.save_state"), \
             patch("picks_publish.publish_today", return_value={"success": True, "genre": "Jazz", "sent_to": ["plex"]}), \
             patch("picks_publish.wearable_sync.ensure_fresh_wearables") as mock_refresh:
            out = picks_publish.check_and_run_auto_publish(now=datetime(2026, 11, 16, 7, 5))
        self.assertEqual(out["action"], "published")
        mock_refresh.assert_called_once_with(force=True, include_hevy=True)

        with patch("hevy_methods.wearable_sync.ensure_fresh_wearables") as mock_fit_refresh, \
             patch("hevy_methods.resolve_fit_method", return_value=("auto_routine", "plateau", "ok")):
            hevy_methods.resolve_fit_snapshot({"title": "Upper"}, "prompt", force_refresh=True)
            hevy_methods.resolve_fit_snapshot({"title": "Upper"}, "prompt", force_refresh=False)
        mock_fit_refresh.assert_called_once_with(force=True, include_hevy=True)

        with patch("hevy_sync.hb.detect_routine_lifecycle_events", return_value={"created_events": [{"id": "r1", "title": "Upper"}], "updated_events": [], "skipped_count": 0}), \
             patch("hevy_playlist_sync.load_playlist_sync_state", return_value={"playlists": {}, "routine_snapshots": {}}), \
             patch("hevy_playlist_sync.save_playlist_sync_state"), \
             patch("hevy_sync.wearable_sync.ensure_fresh_wearables") as mock_hevy_sync_refresh, \
             patch("hevy_sync.hb.curate_and_push_hevy_routine", return_value={"success": True, "content_hash": "h1"}) as mock_curate, \
             patch("config.get_hevy_auto_curate_enabled", return_value=True):
            res_hevy = hevy_bridge.auto_sync_hevy_events()
        self.assertEqual(res_hevy["created_count"], 1)
        mock_hevy_sync_refresh.assert_called_once_with(force=True, include_hevy=True)
        self.assertFalse(mock_curate.call_args.kwargs.get("refresh_providers"))

        with patch.object(pulse_orchestrator.wearable_sync, "ensure_fresh_wearables") as mock_pulse_refresh, \
             patch.object(pulse_orchestrator, "reload_config"), \
             patch.object(pulse_orchestrator, "compose_daily_pulse_prompt", side_effect=RuntimeError("stop_after_refresh")), \
             patch.object(pulse_orchestrator, "load_daily_pulse_state", return_value={}), \
             patch.object(pulse_orchestrator, "save_daily_pulse_state"):
            try:
                pulse_orchestrator.generate_daily_pulse(push_immediately=False)
            except RuntimeError:
                pass
        mock_pulse_refresh.assert_called_once_with(force=True, include_hevy=True)


class TestListenBrainzPlayLedger(unittest.TestCase):
    def test_ingest_and_plex_echo_dedupe(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            library_db.init_db(db)
            conn = library_db.get_connection(db)
            play_ledger.init_ledger_tables(conn)
            with conn:
                conn.execute(
                    "INSERT INTO tracks (rating_key, title, artist, album) VALUES (101, 'Track A', 'Artist X', 'Album 1');"
                )
                conn.execute(
                    "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (101, 'Artist X', 10000, 'plex', 'organic');"
                )
            conn.close()

            fake_client = MagicMock()
            fake_client.get_user_listens.return_value = [
                {"title": "Track A", "artist": "Artist X", "uts": 10120},   # within +-300s of Plex -> skipped
                {"title": "Track A", "artist": "Artist X", "uts": 15000},   # real LB listen -> inserted
                {"title": "Unowned Song", "artist": "External Band", "uts": 16000},  # unowned artist -> inserted with NULL track_id
            ]
            inserted = play_ledger.sync_listenbrainz_history(db_path=db, client_mod=fake_client)
            self.assertEqual(inserted, 2)

            conn = library_db.get_connection(db)
            rows = conn.execute("SELECT track_id, artist, played_at, source FROM play_events WHERE source='listenbrainz' ORDER BY played_at;").fetchall()
            wm = conn.execute("SELECT last_sync_epoch FROM sync_state WHERE section_id='ledger_listenbrainz';").fetchone()
            conn.close()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["track_id"], 101)
            self.assertEqual(rows[0]["played_at"], 15000)
            self.assertIsNone(rows[1]["track_id"])
            self.assertEqual(rows[1]["artist"], "External Band")
            self.assertEqual(int(wm["last_sync_epoch"]), 16000)


class TestOutcomeWeightedRotate(unittest.TestCase):
    def test_prefers_higher_outcome_and_never_repeats_last(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, "outcomes.json")
            state_path = os.path.join(tmp, "pulse_hist.json")
            fit_state = os.path.join(tmp, "fit_hist.json")
            with open(out_file, "w", encoding="utf-8") as f:
                json.dump({
                    "version": 1,
                    "buckets": {
                        "method|picks_hybrid|morning": {"sum": 4.0, "weight": 8.0, "t": 1_800_000_000.0},
                        "method|sonic_drift|morning": {"sum": 14.0, "weight": 8.0, "t": 1_800_000_000.0},
                        "method|pyramid_ramp|morning": {"sum": 12.0, "weight": 8.0, "t": 1_800_000_000.0},
                    },
                }, f)

            with patch.object(outcomes, "OUTCOMES_FILE", out_file):
                picked, _scores, _ = outcomes.pick_weighted_method(
                    ["context_archetype", "picks_hybrid", "sonic_drift"],
                    recent=["context_archetype"],
                    daypart="morning",
                    now=1_800_000_000.0,
                )
                self.assertEqual(picked, "sonic_drift")

                picked_no_repeat, _, _ = outcomes.pick_weighted_method(
                    ["context_archetype", "picks_hybrid", "sonic_drift"],
                    recent=["sonic_drift"],
                    daypart="morning",
                    now=1_800_000_000.0,
                )
                self.assertEqual(picked_no_repeat, "picks_hybrid")

                pulse_methods.record_pulse_method_used("context_archetype", path=state_path)
                with patch.object(pulse_methods, "_safe_circadian", return_value={"play_count": 0}):
                    _, res_m, _, _ = pulse_methods.resolve_pulse_method(
                        explicit="rotate", now_dt=datetime(2026, 11, 13, 8, 30), state_path=state_path
                    )
                self.assertEqual(res_m, "sonic_drift")

                hevy_methods.record_fit_method_used("plateau", path=fit_state)
                with patch("dj.method_rotation.current_daypart", return_value="morning"), \
                     patch("dj.method_rotation.time.time", return_value=1_800_000_000.0):
                    _, res_fit, _ = hevy_methods.resolve_fit_method(
                        routine={"title": "Upper"}, readiness_tier="HIGH", explicit="rotate", state_path=fit_state
                    )
                self.assertEqual(res_fit, "pyramid_ramp")


class TestRatingsConflictResolution(unittest.TestCase):
    def test_resolve_plex_and_navidrome_winners(self):
        with tempfile.TemporaryDirectory() as tmp:
            state_file = os.path.join(tmp, "ratings_sync_state.json")
            pairs_file = os.path.join(tmp, "ratings_sync_pairs.json")
            with open(state_file, "w", encoding="utf-8") as f:
                json.dump({
                    "last_conflicts": [
                        {"title": "Song 1", "artist": "Artist 1", "plex": 8.0, "navidrome_stars": 2, "rating_key": "501", "nav_id": "nav-1"},
                        {"title": "Song 2", "artist": "Artist 2", "plex": 4.0, "navidrome_stars": 5, "rating_key": "502", "nav_id": "nav-2"},
                    ],
                    "last_counts": {"conflicts": 2},
                }, f)

            with patch.object(ratings_sync_resolve.navidrome_client, "set_navidrome_track_rating", return_value={"success": True}) as mock_set_nav, \
                 patch.object(ratings_sync_resolve.plex_client, "rate_track", return_value={"success": True}) as mock_rate_plex:
                res1 = ratings_sync_resolve.resolve_conflict(
                    winner="plex", rating_key="501", state_file=state_file, pairs_file=pairs_file
                )
                self.assertTrue(res1["success"])
                self.assertEqual(res1["remaining_count"], 1)
                mock_set_nav.assert_called_once_with(song_id="nav-1", rating_10=8.0)

                res2 = ratings_sync_resolve.resolve_conflict(
                    winner="navidrome", rating_key="502", state_file=state_file, pairs_file=pairs_file
                )
                self.assertTrue(res2["success"])
                self.assertEqual(res2["remaining_count"], 0)
                mock_rate_plex.assert_called_once_with(rating_key="502", rating=10.0)

            pairs = ratings_merge.load_pairs(pairs_file)
            self.assertEqual(pairs["501"], {"nav_id": "nav-1", "r10": 8.0})
            self.assertEqual(pairs["502"], {"nav_id": "nav-2", "r10": 10.0})

    def test_build_plan_carries_ids_on_conflicts(self):
        nav_songs = [{"id": "nv-9", "title": "Track Nine", "artist": "Act Nine", "userRating": 2, "Media": []}]
        plex_rated = [{"ratingKey": "99", "title": "Track Nine", "grandparentTitle": "Act Nine", "userRating": 10.0}]
        matcher = MagicMock()
        matcher.match_plex_track.return_value = (nav_songs[0], "exact_metadata")
        plan = ratings_sync_plan.build_plan(plex_rated, matcher, nav_songs, [], [], {}, lambda t, a: None)
        self.assertEqual(len(plan["conflicts"]), 1)
        self.assertEqual(plan["conflicts"][0]["rating_key"], "99")
        self.assertEqual(plan["conflicts"][0]["nav_id"], "nv-9")


class TestWishlistInLibraryAndClearAcquired(unittest.TestCase):
    def test_enriches_and_clears_acquired_artists(self):
        with tempfile.TemporaryDirectory() as tmp:
            wf = os.path.join(tmp, "wishlist.json")
            db = os.path.join(tmp, "lib.db")
            library_db.init_db(db)
            conn = library_db.get_connection(db)
            with conn:
                conn.execute(
                    "INSERT INTO tracks (rating_key, title, artist, album) VALUES "
                    "(1, 'Dawn', 'Tycho', 'Awake'), (2, 'Dive', 'Tycho', 'Dive');"
                )
            conn.close()

            with patch.object(wishlist, "WISHLIST_FILE", wf), patch.object(wishlist, "DB_PATH", db):
                wishlist.add_to_wishlist({"artist_name": "Tycho"})
                wishlist.add_to_wishlist({"artist_name": "Unowned Artist"})
                items = wishlist.get_wishlist_items()
                by_name = {i["artist_name"]: i for i in items}
                self.assertTrue(by_name["Tycho"]["in_library"])
                self.assertEqual(by_name["Tycho"]["library_track_count"], 2)
                self.assertFalse(by_name["Unowned Artist"]["in_library"])

                cleared = wishlist.clear_acquired_from_wishlist()
                self.assertEqual(cleared["removed"], ["Tycho"])
                self.assertEqual([i["artist_name"] for i in cleared["wishlist"]], ["Unowned Artist"])


class TestFlowOrderBoundaryAnchoring(unittest.TestCase):
    def test_anchors_movement_opener_to_previous_closing_track(self):
        # Movement 0 ends with an Electronic track (100); Movement 1 contains Distant Metal (200..202) and close Electronic (101)
        rows = {
            1: {"rating_key": 1, "artist": "a1", "genres": '["Electronic","Ambient"]', "moods": '["Calm"]', "year": 2018, "acoustic_energy_score": 0.3},
            2: {"rating_key": 2, "artist": "a2", "genres": '["Electronic","Ambient"]', "moods": '["Calm"]', "year": 2018, "acoustic_energy_score": 0.3},
            3: {"rating_key": 3, "artist": "a3", "genres": '["Electronic","Ambient"]', "moods": '["Calm"]', "year": 2019, "acoustic_energy_score": 0.4},
            100: {"rating_key": 100, "artist": "a100", "genres": '["Electronic","House"]', "moods": '["Warm"]', "year": 2020, "acoustic_energy_score": 0.5},
            101: {"rating_key": 101, "artist": "a101", "genres": '["Electronic","House"]', "moods": '["Warm"]', "year": 2020, "acoustic_energy_score": 0.52},
            200: {"rating_key": 200, "artist": "a200", "genres": '["Rock","Heavy Metal"]', "moods": '["Aggressive"]', "year": 1992, "acoustic_energy_score": 0.95},
            201: {"rating_key": 201, "artist": "a201", "genres": '["Rock","Heavy Metal"]', "moods": '["Aggressive"]', "year": 1993, "acoustic_energy_score": 0.96},
            202: {"rating_key": 202, "artist": "a202", "genres": '["Rock","Heavy Metal"]', "moods": '["Aggressive"]', "year": 1994, "acoustic_energy_score": 0.97},
        }
        old_row = flow_order._row
        flow_order._row = lambda rk: rows.get(int(rk), {})
        self.addCleanup(lambda: setattr(flow_order, "_row", old_row))

        m1 = [{"rating_key": k, "title": f"t{k}", "artist": f"a{k}", "phase": "intro"} for k in (1, 2, 3, 100)]
        # Make Movement 2 start far away (200, 201, 202) and end with close match (101)
        m2 = [{"rating_key": k, "title": f"t{k}", "artist": f"a{k}", "phase": "flow"} for k in (200, 201, 202, 101)]
        out = flow_order.reorder_for_flow(m1 + m2, movements=2)
        # Movement 1 closing track is still in Movement 1 (closest to 100 across boundary -> Movement 2 opens with 101!)
        self.assertEqual(out[4]["rating_key"], 101)


class TestWebActionsAndPermissions(unittest.TestCase):
    def test_edit_gating_for_new_actions(self):
        for act in ("ratings_resolve_conflict", "wishlist_clear_acquired"):
            self.assertIsNotNone(permissions.denied(act, False))
            self.assertIsNone(permissions.denied(act, True))

        kind, argv, _ = actions.build("wishlist_clear_acquired", {})
        self.assertEqual(kind, "write")
        self.assertEqual(argv, ["--wishlist-clear-acquired"])

        kind2, argv2, _ = actions.build("ratings_resolve_conflict", {
            "winner": "plex", "title": "Song", "artist": "Band", "rating_key": "12", "nav_id": "nv1", "plex": 8.0, "navidrome_stars": 3
        })
        self.assertEqual(kind2, "write")
        self.assertTrue(argv2[0].startswith("--resolve-ratings-conflict="))

        with self.assertRaises(actions.ActionError):
            actions.build("ratings_resolve_conflict", {"winner": "other", "title": "Song"})


if __name__ == "__main__":
    unittest.main()
