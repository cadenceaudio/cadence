import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
import urllib.error
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import config
import library_db
import navidrome_stats
from commands import cli_args_extra, cli_plex_ai, cli_pulse_oura_hevy
from dj import audiomuse_client, audiomuse_poll_backoff, bridge_fallback, bridge_gap, engine_prompt, model_registry, sonic_bridge
from dj import anthropic_client, ledger, llm_clients, model_catalog, pricing, providers
from state import sqlite_store
from state.models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack
from state.repository import LARGE_PAYLOAD_THRESHOLD_BYTES, StateRepository


class RoadmapOpsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_sync_plex_works_when_main_server_is_navidrome(self):
        args = SimpleNamespace(
            skip_next_shift=False, bridge_compare=False, test_jellyfin=False,
            sync_jellyfin=False, sync_navidrome=False, sync_plex=True,
            toggle_push_jellyfin=False, push_jellyfin=False, force_full_sync=False,
        )
        progress_file = os.path.join(self.tmp, "sync_progress.json")
        emitted = []
        sample_batch = [{"rating_key": 101, "title": "Song", "artist": "Art"}]

        with mock.patch.object(cli_plex_ai.servers, "main_server", return_value="navidrome"), \
             mock.patch.object(cli_plex_ai.config, "PLEX_MUSIC_SECTION_ID", "7"), \
             mock.patch.object(cli_plex_ai.config, "SYNC_PROGRESS_FILE", progress_file), \
             mock.patch.object(cli_plex_ai.library_db, "get_library_stats", return_value={"total_tracks": 1, "mood_tracks": 1}), \
             mock.patch.object(cli_plex_ai.library_db, "get_sync_watermark", return_value={"last_sync_epoch": 100}), \
             mock.patch.object(cli_plex_ai.library_db, "upsert_tracks_batch") as upsert_m, \
             mock.patch.object(cli_plex_ai.library_db, "update_sync_watermark"), \
             mock.patch.object(cli_plex_ai.plex_client, "fetch_all_tracks", return_value=iter([(sample_batch, 1)])), \
             mock.patch.object(cli_plex_ai.library_loudness, "hydrate_for", return_value={"updated": 0}), \
             mock.patch.object(cli_plex_ai.play_ledger, "sync_all_ledgers"), \
             mock.patch.object(cli_plex_ai.ratings_sync_auto, "maybe_auto_sync") as rsync_m, \
             mock.patch.object(cli_plex_ai, "emit_json", side_effect=emitted.append):
            handled = cli_args_extra.dispatch(args)

        self.assertTrue(handled)
        upsert_m.assert_called_once_with(sample_batch)
        rsync_m.assert_called_once()
        self.assertEqual(len(emitted), 1)
        self.assertTrue(emitted[0]["success"])
        self.assertTrue(emitted[0]["incremental"])
        self.assertEqual(emitted[0]["tracks_updated"], 1)

    def test_daily_pulse_check_piggybacks_scrobble_health(self):
        args = SimpleNamespace(force_retry=False)
        with mock.patch.object(cli_pulse_oura_hevy.daily_pulse, "check_and_run_auto_daily_pulse", return_value={"success": True, "ran": False}), \
             mock.patch.object(cli_pulse_oura_hevy.ratings_sync_auto, "maybe_auto_sync"), \
             mock.patch.object(cli_pulse_oura_hevy.picks_publish, "check_and_run_auto_publish"), \
             mock.patch.object(cli_pulse_oura_hevy.scrobble_health, "check_quietly") as health_m, \
             mock.patch.object(cli_pulse_oura_hevy, "emit_json"):
            self.assertTrue(cli_pulse_oura_hevy.run_daily_pulse_check(args))
            health_m.assert_called_once()

        # Must swallow scrobble health errors without disrupting the pulse check response.
        with mock.patch.object(cli_pulse_oura_hevy.daily_pulse, "check_and_run_auto_daily_pulse", return_value={"success": True}), \
             mock.patch.object(cli_pulse_oura_hevy.ratings_sync_auto, "maybe_auto_sync"), \
             mock.patch.object(cli_pulse_oura_hevy.picks_publish, "check_and_run_auto_publish"), \
             mock.patch.object(cli_pulse_oura_hevy.scrobble_health, "check_quietly", side_effect=RuntimeError("boom")), \
             mock.patch.object(cli_pulse_oura_hevy, "emit_json") as emit_m:
            self.assertTrue(cli_pulse_oura_hevy.run_daily_pulse_check(args))
            emit_m.assert_called_once()

    def test_navidrome_stats_parallel_and_ratings_fallback(self):
        import navidrome_client as nc

        with open(os.path.join(self.tmp, "ratings_sync_state.json"), "w", encoding="utf-8") as f:
            json.dump({"navidrome_rated_count": 7}, f)

        def fake_subsonic(endpoint, **_kw):
            payloads = {
                "getScanStatus": {"scanStatus": {"count": 100, "folderCount": 2, "lastScan": "2026-11-20", "scanning": False}},
                "getStarred2": {"starred2": {"song": [{"id": "1"}, {"id": "2"}]}},
                "getGenres": {"genres": {"genre": [{"value": "Rock", "songCount": 90, "albumCount": 35}, {"value": "Unknown", "songCount": 10, "albumCount": 7}]}},
            }
            return True, payloads[endpoint], None

        fake_resp = SimpleNamespace(headers={"content-range": "items 0-0/42"})
        with mock.patch.object(nc, "_get_base_url", return_value="http://nd.local"), \
             mock.patch.object(nc, "get_config", side_effect=lambda k, d="": "admin" if k == "NAVIDROME_USER" else "pw"), \
             mock.patch.object(nc, "check_navidrome_health", return_value={"success": True, "server_version": "0.52.0", "latency_ms": 11}), \
             mock.patch.object(nc, "_send_subsonic_request", side_effect=fake_subsonic), \
             mock.patch.object(nc, "get_navidrome_rated_tracks", return_value=[]), \
             mock.patch.object(nc, "get_navidrome_jwt_token", return_value="jwt-1"), \
             mock.patch.object(nc.requests, "get", return_value=fake_resp), \
             mock.patch.object(nc, "APP_SUPPORT_CACHE_DIR", self.tmp):
            stats = navidrome_stats.get_navidrome_library_stats()

        self.assertTrue(stats["connected"])
        self.assertEqual(stats["total_tracks"], 100)
        self.assertEqual(stats["total_albums"], 42)
        self.assertEqual(stats["total_artists"], 42)
        self.assertEqual(stats["starred_tracks"], 2)
        self.assertEqual(stats["rated_tracks"], 7)
        self.assertEqual(stats["genre_tracks"], 90)
        self.assertEqual(stats["track_genre_coverage_pct"], 90.0)

    def test_audiomuse_health_bearer_auth_error_and_idle_backoff(self):
        self.assertEqual([audiomuse_poll_backoff.idle_delay_seconds(i) for i in range(6)], [30, 60, 120, 240, 300, 300])

        seen_reqs = []

        class _FakeResp:
            status = 200

            def __init__(self, body):
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def read(self):
                return self._body

        def fake_open_health_and_idle(req, timeout=3.5):
            seen_reqs.append((req.full_url, dict(req.header_items())))
            if req.full_url.endswith("/api/health"):
                return _FakeResp(b'{"status":"healthy"}')
            if req.full_url.endswith("/api/active_tasks"):
                return _FakeResp(b"[]")
            return _FakeResp(b"{}")

        with mock.patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp), \
             mock.patch("urllib.request.urlopen", side_effect=fake_open_health_and_idle):
            health = audiomuse_client.check_audiomuse_health(base_url="http://am.local:8000", token="secret-tok")
            self.assertEqual(health["status"], "ok")
            st1 = audiomuse_client.get_audiomuse_status(base_url="http://am.local:8000", token="secret-tok", force=False)
            after_st1 = len(seen_reqs)
            st2 = audiomuse_client.get_audiomuse_status(base_url="http://am.local:8000", token="secret-tok", force=False)

        self.assertFalse(st1["auth_error"])
        self.assertEqual(st2["summary"], st1["summary"])
        health_headers = {k.lower(): v for k, v in seen_reqs[0][1].items()}
        self.assertEqual(health_headers.get("authorization"), "Bearer secret-tok")
        # 2 requests in check_audiomuse_health + 4 in st1 = 6; st2 hits idle backoff cache (0 extra requests)
        self.assertEqual(after_st1, 6)
        self.assertEqual(len(seen_reqs), after_st1)

        def fake_open_401(req, timeout=3.5):
            if req.full_url.endswith("/api/health") or "/api/similar_tracks" in req.full_url:
                return _FakeResp(b'{"status":"healthy"}')
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        with mock.patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp), \
             mock.patch("urllib.request.urlopen", side_effect=fake_open_401):
            st_auth = audiomuse_client.get_audiomuse_status(base_url="http://am.local:8000", token="bad-tok", force=True)
        self.assertTrue(st_auth["auth_error"])


class CurationAndPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_model_registry_exports_match_consumers(self):
        self.assertEqual(llm_clients.DEFAULT_GEMINI_MODEL, model_registry.DEFAULT_GEMINI_MODEL)
        self.assertEqual(llm_clients.DEFAULT_OPENAI_MODEL, model_registry.DEFAULT_OPENAI_MODEL)
        self.assertEqual(llm_clients.DEFAULT_MODELS_CHAIN, model_registry.DEFAULT_MODELS_CHAIN)
        self.assertEqual(ledger.DEFAULT_MODELS_CHAIN, model_registry.DEFAULT_MODELS_CHAIN)
        self.assertEqual(ledger.GEMINI_FREE_TIER_MODELS, model_registry.GEMINI_FREE_TIER_MODELS)
        self.assertEqual(anthropic_client.DEFAULT_ANTHROPIC_MODEL, model_registry.DEFAULT_ANTHROPIC_MODEL)
        self.assertEqual(anthropic_client.ANTHROPIC_MODELS, model_registry.ANTHROPIC_MODELS)
        self.assertEqual(model_catalog.OPENAI_RETIRED_MODELS, model_registry.OPENAI_RETIRED_MODELS)
        self.assertEqual(providers.DEFAULT_GEMINI_MODEL, model_registry.DEFAULT_GEMINI_MODEL)
        self.assertEqual(providers.DEFAULT_OPENAI_MODEL, model_registry.DEFAULT_OPENAI_MODEL)
        self.assertEqual(providers.DEFAULT_ANTHROPIC_MODEL, model_registry.DEFAULT_ANTHROPIC_MODEL)
        self.assertEqual(pricing.MODEL_PRICING_PER_1M, model_registry.MODEL_PRICING_PER_1M)
        self.assertEqual(ledger.estimate_cost_usd("gpt-5.4-mini", 1000, 500), model_registry.estimate_cost_usd("gpt-5.4-mini", 1000, 500))

    def test_bridge_gap_placeholder_and_next_anchor_plus_small_pool_fallback(self):
        a = {"rating_key": 1, "genres": ["Electronic", "Synthwave"], "moods": ["Driving"], "loudness_lufs": -9.0}
        b = {"rating_key": 2, "genres": ["Electronic", "Synthwave"], "moods": ["Driving"], "loudness_lufs": -9.0}
        gap_missing = bridge_gap.transition_gap(a, b)
        a_ph = dict(a, acoustic_energy_score=bridge_gap.PLACEHOLDER_ENERGY)
        b_real = dict(b, acoustic_energy_score=0.95)
        self.assertAlmostEqual(bridge_gap.transition_gap(a_ph, b_real), gap_missing)
        # Non-placeholder energy difference adds abs(delta)*5
        self.assertGreater(bridge_gap.transition_gap(dict(a, acoustic_energy_score=0.2), b_real), gap_missing)

        # next_anchor match permits an out-of-pool similar track in apply_sonic_bridges
        t1 = {"rating_key": 10, "artist": "Art1", "title": "One", "duration_ms": 200000, "genres": ["Ambient"], "moods": ["Calm"], "loudness_lufs": -12.0, "phase": "warmup"}
        t2 = {"rating_key": 20, "artist": "Art2", "title": "Two", "duration_ms": 200000, "genres": ["Synthwave"], "moods": ["Tense"], "loudness_lufs": -7.0, "phase": "peak"}
        bridge_tr = {"rating_key": 99, "artist": "Art3", "title": "Mid", "album": "Alb", "duration_ms": 180000, "genres": ["Synthwave"], "loudness_lufs": -9.5, "user_rating": 8.0, "is_live": 0, "is_holiday": 0}
        with mock.patch("dj.sonic_bridge.bridge_source.similar_with_provider", return_value=([99], "plex")), \
             mock.patch("dj.sonic_bridge.library_db.get_track_by_rating_key", side_effect=lambda rk: {10: t1, 20: t2, 99: bridge_tr}.get(rk)):
            out, _dur = sonic_bridge.apply_sonic_bridges(
                [t1, t2], total_dur_ms=400000, target_ms=900000, seen_keys={10, 20}, seen_signatures=set(),
                allowed_candidate_keys={10, 20}, allow_duration_growth=True, sonic_bridge_mode="balanced",
            )
        self.assertEqual([t["rating_key"] for t in out], [10, 99, 20])

        # Small-pool SQLite fallback when candidate pool has no bridge
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE tracks (rating_key INTEGER, title TEXT, artist TEXT, album TEXT, duration_ms INTEGER, genres TEXT, moods TEXT, styles TEXT, loudness_lufs REAL, acoustic_energy_score REAL, user_rating REAL, organic_plays INTEGER, is_live INTEGER, is_holiday INTEGER)"
        )
        conn.execute("INSERT INTO tracks VALUES (301, 'Both', 'ABoth', 'Alb', 180000, 'Ambient,Synthwave', '', '', -9.2, 0.6, 8.0, 5, 0, 0)")
        conn.execute("INSERT INTO tracks VALUES (302, 'OneOnly', 'AOne', 'Alb', 180000, 'Ambient', '', '', -9.5, 0.6, 8.0, 5, 0, 0)")
        conn.execute("INSERT INTO tracks VALUES (303, 'Clash', 'AClash', 'Alb', 180000, 'Classical', '', '', -9.5, 0.6, 8.0, 5, 0, 0)")
        conn.commit()
        with mock.patch.object(library_db, "get_connection", return_value=conn):
            picked = bridge_fallback.find_small_pool_local_bridge(t1, t2, seen_keys={10, 20}, seen_signatures=set(), mid_lufs=-9.5)
        self.assertIsNotNone(picked)
        self.assertEqual(picked["rating_key"], 301)

    def test_flow_retry_directive_and_adoption(self):
        coh = SimpleNamespace(enabled=True)
        bad_tracks = [{"rating_key": i} for i in range(9)]
        self.assertFalse(engine_prompt.should_retry_for_flow(bad_tracks[:5], coh)[0])
        self.assertFalse(engine_prompt.should_retry_for_flow(bad_tracks, SimpleNamespace(enabled=False))[0])

        rep_bad = {"transitions": 8, "jumps": 4, "mean_step": 0.72, "worst": ["A -> B (0.85)"]}
        rep_good = {"transitions": 8, "jumps": 1, "mean_step": 0.41, "worst": []}
        with mock.patch("dj.engine_prompt.flow_order.flow_report", return_value=rep_bad):
            needed, _ = engine_prompt.should_retry_for_flow(bad_tracks, coh)
        self.assertTrue(needed)
        self.assertIn("FLOW CONTINUITY RETRY", engine_prompt.build_flow_retry_directive(rep_bad))

        retry_tracks = [{"rating_key": 100 + i} for i in range(9)]
        with mock.patch("dj.engine_prompt.flow_order.flow_report", side_effect=[rep_bad, rep_good]), \
             mock.patch("dj.engine_prompt.parse_raw_into_staged_tracks", return_value=(retry_tracks, 900_000)), \
             mock.patch("dj.engine_prompt.finalize_staged_tracks", return_value=(retry_tracks, 900_000)), \
             mock.patch("dj.engine_prompt.summarize_llm_usage", return_value={"calls": 2}):
            call_m = mock.Mock(return_value=({"dj_rationale": "Smoother flow"}, "gemini-2.5-flash"))
            out_tracks, out_dur, out_mod, out_rat, out_usage = engine_prompt.maybe_retry_for_flow(
                call_m, {"gemini": "k"}, "gemini", bad_tracks, 900_000, "gemini-2.5-flash", "Draft 1", {"calls": 1}, [],
                "query", {"contents": []}, coh, {}, set(), set(), 15, False, "balanced", [], [], None, 900_000, set(), "balanced", "manual",
            )
        call_m.assert_called_once()
        self.assertEqual(out_tracks, retry_tracks)
        self.assertEqual(out_dur, 900_000)
        self.assertEqual(out_rat, "Smoother flow")
        self.assertEqual(out_mod, "gemini-2.5-flash")
        self.assertEqual(out_usage, {"calls": 2})

    def test_sqlite_spill_roundtrip_mutation_and_clear(self):
        repo = StateRepository(state_dir=self.tmp)
        small = StagedPlaylistEnvelope(
            candidate_a=ModelCandidatePayload(
                model_id="m", provider="gemini", playlist_title="Small Mix", rationale="ok",
                tracks=[StagedTrack(rating_key=1, title="T1", artist="A1", album="Al", duration_ms=180000)],
            ),
        )
        repo.save_staged_playlist(small)
        with open(repo.pending_playlist_path, "r", encoding="utf-8") as f:
            small_json = json.load(f)
        self.assertNotIn("_sqlite_backed", small_json)
        self.assertFalse((repo.state_dir / sqlite_store.DB_FILENAME).exists())

        big_reason = "x" * (LARGE_PAYLOAD_THRESHOLD_BYTES // 10)
        big_tracks = [
            StagedTrack(rating_key=i, title=f"T{i}", artist=f"A{i}", album="Al", duration_ms=180000, reason=big_reason)
            for i in range(1, 15)
        ]
        big = StagedPlaylistEnvelope(
            candidate_a=ModelCandidatePayload(
                model_id="m", provider="gemini", playlist_title="Huge Mix", rationale="big",
                tracks=big_tracks, track_count=len(big_tracks),
            ),
        )
        repo.save_staged_playlist(big)
        with open(repo.pending_playlist_path, "r", encoding="utf-8") as f:
            stub = json.load(f)
        self.assertTrue(stub.get("_sqlite_backed"))
        self.assertEqual(stub.get("slot"), "pending")
        self.assertTrue((repo.state_dir / sqlite_store.DB_FILENAME).exists())

        loaded = repo.load_staged_playlist()
        self.assertIsNotNone(loaded)
        self.assertEqual(len(loaded.candidate_a.tracks), 14)

        mutated = repo.remove_staged_track(1, slot="A")
        self.assertEqual(len(mutated.candidate_a.tracks), 13)
        self.assertEqual(len(repo.load_staged_playlist().candidate_a.tracks), 13)

        self.assertTrue(repo.clear_staged_playlist())
        self.assertFalse(repo.pending_playlist_path.exists())
        self.assertIsNone(sqlite_store.load_blob(repo.state_dir, "pending"))


if __name__ == "__main__":
    unittest.main()
