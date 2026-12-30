"""Unit tests for Personal Mixes, multi-server metadata parity, burst dedup, and Picks auto-refresh."""
from datetime import datetime, timedelta
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import config
from core import playlist_classes
import genre_picks
from genre_picks_tracks import genre_capped_capacity
import jellyfin_client
import library_db
import library_db_streams
from mixes import builders, helpers as mix_helpers, publish as mixes_publish
import picks_publish
import play_ledger


def _seed_db(db_path: str) -> None:
    library_db.init_db(db_path)


class TestPersonalMixesAndParity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.state_path = os.path.join(self.tmp.name, "pm_state.json")
        self.picks_state_path = os.path.join(self.tmp.name, "picks_state.json")
        _seed_db(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_jellyfin_and_navidrome_metadata_parity(self):
        epoch = library_db_streams.iso_to_epoch("2025-10-01T12:00:00Z")
        self.assertGreater(epoch, 0)
        row = jellyfin_client.item_to_track_row({
            "Id": "abc123",
            "Name": "Teardrop",
            "Artists": ["Massive Attack"],
            "Album": "Mezzanine",
            "ProductionYear": 1998,
            "RunTimeTicks": 3_000_000_000,
            "Genres": ["Trip-Hop"],
            "DateCreated": "2025-09-01T00:00:00Z",
            "UserData": {"PlayCount": 7, "IsFavorite": True, "LastPlayedDate": "2025-10-01T12:00:00Z"},
        })
        self.assertIsNotNone(row)
        self.assertEqual(row["user_rating"], 0.0)
        self.assertEqual(row["is_favorite"], 1)
        self.assertEqual(row["last_viewed_at"], epoch)
        self.assertGreater(row["added_at"], 0)

        library_db_streams.upsert_tracks_batch([row], db_path=self.db_path)
        # Subsequent partial upsert with 0 timestamps must preserve prior non-zero values
        partial = dict(row, last_viewed_at=0, added_at=0)
        library_db_streams.upsert_tracks_batch([partial], db_path=self.db_path)
        saved = library_db.get_track_by_rating_key(row["rating_key"], db_path=self.db_path)
        self.assertEqual(int(saved["last_viewed_at"]), epoch)
        self.assertEqual(int(saved["added_at"]), row["added_at"])
        self.assertEqual(int(saved["is_favorite"]), 1)

    def test_play_ledger_burst_dedup_respects_duration_window(self):
        library_db_streams.upsert_tracks_batch([{
            "rating_key": 101,
            "title": "Long Track",
            "artist": "Artist A",
            "album": "Album A",
            "duration_ms": 240_000,
        }], db_path=self.db_path)
        base_ts = 1_760_000_000
        # Two plays inside 240s track duration collapse to 1; a play 300s later counts.
        fake_history = [
            {"rating_key": 101, "viewed_at": base_ts},
            {"rating_key": 101, "viewed_at": base_ts + 2},
            {"rating_key": 101, "viewed_at": base_ts + 120},
            {"rating_key": 101, "viewed_at": base_ts + 300},
        ]
        inserted = play_ledger.sync_plex_history(
            since_epoch=base_ts - 60,
            db_path=self.db_path,
            fetch_fn=lambda _since: fake_history,
        )
        self.assertEqual(inserted, 2)

    def test_rediscover_relaxes_window_and_respects_grace(self):
        now = datetime(2026, 11, 25, 12, 0)
        now_ts = int(now.timestamp())
        tracks = []
        # 12 tracks last played 75 days ago (requires relaxing 180d -> 90d -> 45d)
        for i in range(12):
            tracks.append({
                "rating_key": 1000 + i,
                "title": f"Gem {i}",
                "artist": f"Artist {i}",
                "album": f"Album {i}",
                "genres": '["Indie Rock"]',
                "duration_ms": 200_000,
                "is_favorite": 1,
                "view_count": 4,
                "last_viewed_at": now_ts - 75 * 86400 - i * 3600,
            })
        # Plus 1 track played 5 days ago (within 14-day grace, must be excluded)
        tracks.append({
            "rating_key": 1999,
            "title": "Just Played",
            "artist": "Recent Artist",
            "album": "Recent Album",
            "genres": '["Indie Rock"]',
            "duration_ms": 200_000,
            "is_favorite": 1,
            "view_count": 10,
            "last_viewed_at": now_ts - 5 * 86400,
        })
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        mix = builders.build_rediscover(db_path=self.db_path, track_count=25, now=now)
        self.assertTrue(mix["ready"])
        self.assertEqual(mix["track_count"], 12)
        self.assertTrue(mix["meta"]["relaxed"])
        self.assertEqual(mix["meta"]["effective_window_days"], 45)
        self.assertNotIn(1999, [t["rating_key"] for t in mix["tracks"]])

    def test_daily_mix_genre_fallback_and_weekly_rotation(self):
        now = datetime(2026, 11, 25, 12, 0)
        tracks = []
        rk = 2000
        for art_idx, (art, genres, plays) in enumerate([
            ("Anchor Band", '["Trip-Hop", "Electronic"]', 20),
            ("Close Neighbor", '["Trip-Hop", "Downtempo"]', 12),
            ("Second Neighbor", '["Electronic", "Downtempo"]', 10),
            ("Support Act", '["Trip-Hop"]', 6),
            ("Metal Outlier", '["Death Metal"]', 5),
        ]):
            for n in range(6):
                rk += 1
                tracks.append({
                    "rating_key": rk,
                    "title": f"{art} Song {n}",
                    "artist": art,
                    "album": f"{art} Album {n % 2}",
                    "duration_ms": 200_000,
                    "genres": genres,
                    "view_count": plays,
                    "is_favorite": 1 if art_idx == 0 and n == 0 else 0,
                })
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        mix_w0 = builders.build_daily_mix(db_path=self.db_path, track_count=25, now=now, offset=0)
        mix_w1 = builders.build_daily_mix(db_path=self.db_path, track_count=25, now=now, offset=1)
        self.assertTrue(mix_w0["ready"])
        self.assertEqual(mix_w0["meta"]["neighbor_source"], "genre_overlap")
        self.assertEqual(len(mix_w0["meta"]["featured_artists"]), 3)
        self.assertNotEqual(mix_w0["meta"]["featured_artists"][0], mix_w1["meta"]["featured_artists"][0])

    def test_on_repeat_velocity_and_library_fallback(self):
        now = datetime(2026, 11, 25, 12, 0)
        now_ts = int(now.timestamp())
        tracks = [
            {
                "rating_key": 3000 + i,
                "title": f"Repeat {i}",
                "artist": f"Artist {i}",
                "album": f"Alb {i}",
                "duration_ms": 200_000,
                "last_viewed_at": now_ts - (i + 1) * 86400,
                "view_count": 5 + (12 - i),
            }
            for i in range(11)
        ]
        # Stale heavy hit from 2 years ago should NOT beat 30d window tracks
        tracks.append({
            "rating_key": 3999,
            "title": "Old Hit",
            "artist": "Old Artist",
            "album": "Old Alb",
            "duration_ms": 200_000,
            "last_viewed_at": now_ts - 400 * 86400,
            "view_count": 99,
        })
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        mix_fallback = builders.build_on_repeat(db_path=self.db_path, track_count=25, now=now)
        self.assertTrue(mix_fallback["ready"])
        self.assertEqual(mix_fallback["meta"]["source_mode"], "library_recency")
        self.assertNotIn(3999, [t["rating_key"] for t in mix_fallback["tracks"]])

        # Now add play_events for 10 tracks in the 30-day window -> uses play_events mode
        conn = library_db.get_connection(self.db_path)
        play_ledger.init_ledger_tables(conn)
        with conn:
            for i in range(10):
                for p in range(3):
                    conn.execute(
                        "INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, 'plex', 'organic');",
                        (3000 + i, f"Artist {i}", now_ts - (p + 1) * 3600),
                    )
        conn.close()
        mix_pe = builders.build_on_repeat(db_path=self.db_path, track_count=25, now=now)
        self.assertTrue(mix_pe["ready"])
        self.assertEqual(mix_pe["meta"]["source_mode"], "play_events")

    def test_fresh_arrivals_unplayed_first_added_vs_released(self):
        now = datetime(2026, 11, 25, 12, 0)
        now_ts = int(now.timestamp())
        tracks = []
        for i in range(10):
            tracks.append({
                "rating_key": 4000 + i,
                "title": f"Unheard {i}",
                "artist": f"New Artist {i}",
                "album": f"New Alb {i}",
                "duration_ms": 200_000,
                "year": 2020 + (i % 6),
                "original_year": 2020 + (i % 6),
                "added_at": now_ts - i * 86400,
                "view_count": 0,
            })
        # Added today but already played -> must sort AFTER unheard tracks
        tracks.append({
            "rating_key": 4999,
            "title": "Already Heard Today",
            "artist": "Heard Artist",
            "album": "Heard Alb",
            "duration_ms": 200_000,
            "year": 2026,
            "original_year": 2026,
            "added_at": now_ts,
            "view_count": 3,
        })
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        mix_added = builders.build_fresh_arrivals(db_path=self.db_path, track_count=25, order="added", now=now)
        self.assertTrue(mix_added["ready"])
        keys_added = [t["rating_key"] for t in mix_added["tracks"]]
        self.assertEqual(keys_added[-1], 4999)

        mix_rel = builders.build_fresh_arrivals(db_path=self.db_path, track_count=25, order="released", now=now)
        self.assertTrue(mix_rel["ready"])
        self.assertEqual(mix_rel["meta"]["order"], "released")
        self.assertEqual(mix_rel["tracks"][-1]["rating_key"], 4999)

    def test_playlist_classes_exempts_personal_mixes_from_managed_pruning(self):
        for title in playlist_classes.PERSONAL_MIX_TITLES:
            self.assertTrue(playlist_classes.is_personal_mix(title))
            self.assertFalse(playlist_classes.is_managed(title))
            self.assertIsNone(playlist_classes.classify(title))

    def test_genre_picks_capped_capacity_and_auto_refresh_pushed(self):
        # 30 tracks across only 2 artists with cap=4 -> capacity=8 < 25
        skewed = [
            {"rating_key": i, "title": f"T{i}", "artist": "Art1" if i < 20 else "Art2", "album": f"A{i}"}
            for i in range(30)
        ]
        self.assertEqual(genre_capped_capacity(skewed, 4), 8)

        now = datetime(2026, 11, 25, 12, 0)
        pushed_calls = []

        def fake_publish(genre, sv, db_path=None, now=None, prune=True):
            pushed_calls.append((genre, sv, prune))
            return {"success": True}

        orig_load = genre_picks.load_state
        orig_save = genre_picks.save_state
        with patch.object(picks_publish.config, "get_config", side_effect=lambda k, d="": "weekly" if k == "PICKS_REFRESH_PUSHED" else d), \
             patch.object(picks_publish, "active_servers", return_value=["plex", "navidrome"]), \
             patch.object(picks_publish, "existing_picks", side_effect=lambda sv: [{"id": "1", "title": "[Continuum] - Picks • Jazz", "genre": "Jazz"}]), \
             patch.object(picks_publish, "publish_pick", side_effect=fake_publish), \
             patch.object(picks_publish.genre_picks, "load_state", side_effect=lambda: orig_load(self.picks_state_path)), \
             patch.object(picks_publish.genre_picks, "save_state", side_effect=lambda st: orig_save(st, self.picks_state_path)):
            r1 = picks_publish.check_and_run_auto_refresh_pushed(now=now)
            r2 = picks_publish.check_and_run_auto_refresh_pushed(now=now + timedelta(days=1))
            self.assertEqual(r1["action"], "refreshed")
            self.assertEqual(r2["action"], "already_refreshed")
            self.assertEqual(pushed_calls, [("Jazz", "plex", False), ("Jazz", "navidrome", False)])

    def test_personal_mixes_auto_publish_gating_and_dedupe(self):
        now = datetime(2026, 11, 25, 12, 0)
        # Off by default
        with patch.object(mixes_publish.config, "get_config", return_value="false"):
            res_off = mixes_publish.check_and_run_auto_publish(now=now, state_path=self.state_path)
            self.assertEqual(res_off["action"], "disabled")

        # Enable only rediscover & daily_mix; default cadence (off/weekly) is weekly for all mixes
        def cfg_weekly(k, d="false"):
            if k in ("PERSONAL_MIX_AUTO_REDISCOVER", "PERSONAL_MIX_AUTO_DAILY_MIX"):
                return "true"
            if k == "PERSONAL_MIX_REFRESH_PUSHED":
                return "weekly"
            if k == "DAILY_PULSE_TIME":
                return "07:00"
            return d

        sent = []
        with patch.object(mixes_publish.config, "get_config", side_effect=cfg_weekly), \
             patch.object(mixes_publish, "active_servers", return_value=["plex", "jellyfin"]), \
             patch.object(mixes_publish, "publish_mix", side_effect=lambda mid, server=None, now=None: sent.append((mid, server)) or {"success": True}):
            # Midnight check before DAILY_PULSE_TIME is deferred
            r_early = mixes_publish.check_and_run_auto_publish(now=datetime(2026, 11, 25, 0, 5), state_path=self.state_path)
            self.assertEqual(r_early["action"], "before_schedule_time")
            self.assertEqual(sent, [])

            r1 = mixes_publish.check_and_run_auto_publish(now=now, state_path=self.state_path)
            self.assertEqual(r1["action"], "published")
            self.assertEqual(r1["cadence"], "weekly")
            self.assertEqual(set(r1["published"]), {"rediscover", "daily_mix"})
            # Same day: both skipped
            r2 = mixes_publish.check_and_run_auto_publish(now=now, state_path=self.state_path)
            self.assertEqual(r2["action"], "up_to_date")
            # Next day (same ISO week): both stay skipped under weekly cadence
            r3 = mixes_publish.check_and_run_auto_publish(now=now + timedelta(days=1), state_path=self.state_path)
            self.assertEqual(r3["action"], "up_to_date")
            self.assertEqual(set(r3["skipped"]), {"rediscover", "daily_mix"})

        # When PERSONAL_MIX_REFRESH_PUSHED is daily, rediscover refreshes daily while daily_mix stays weekly
        def cfg_daily(k, d="false"):
            if k == "PERSONAL_MIX_REFRESH_PUSHED":
                return "daily"
            return cfg_weekly(k, d)

        with patch.object(mixes_publish.config, "get_config", side_effect=cfg_daily), \
             patch.object(mixes_publish, "active_servers", return_value=["plex"]), \
             patch.object(mixes_publish, "publish_mix", return_value={"success": True}):
            r4 = mixes_publish.check_and_run_auto_publish(now=now + timedelta(days=1), state_path=self.state_path)
            self.assertEqual(r4["published"], ["rediscover"])
            self.assertIn("daily_mix", r4["skipped"])

    def test_personal_mixes_auto_refresh_pushed(self):
        now = datetime(2026, 11, 25, 12, 0)
        refreshed = []
        with patch.object(mixes_publish.config, "get_config", side_effect=lambda k, d="": "weekly" if k == "PERSONAL_MIX_REFRESH_PUSHED" else ("07:00" if k == "DAILY_PULSE_TIME" else d)), \
             patch.object(mixes_publish, "active_servers", return_value=["plex", "navidrome"]), \
             patch.object(mixes_publish, "existing_mixes", side_effect=lambda sv: [
                 {"id": "1", "mix_id": "rediscover", "title": "[Continuum] - Rediscover"},
                 {"id": "2", "mix_id": "on_repeat", "title": "[Continuum] - On Repeat"},
             ]), \
             patch.object(mixes_publish, "publish_mix", side_effect=lambda mid, server=None, now=None: refreshed.append((mid, server)) or {"success": True}):
            # Already-published mix passed via skip_mix_ids is not refreshed twice
            r1 = mixes_publish.check_and_run_auto_refresh_pushed(now=now, state_path=self.state_path, skip_mix_ids={"on_repeat"})
            r2 = mixes_publish.check_and_run_auto_refresh_pushed(now=now + timedelta(days=1), state_path=self.state_path)
            self.assertEqual(r1["action"], "refreshed")
            self.assertEqual(r1["refreshed"], 2)
            self.assertEqual(r2["action"], "already_refreshed")
            self.assertEqual(refreshed, [("rediscover", "plex"), ("rediscover", "navidrome")])

    def test_multi_server_play_history_aggregation(self):
        nav_db = os.path.join(self.tmp.name, "navidrome.db")
        _seed_db(nav_db)
        now = datetime(2026, 11, 25, 12, 0)
        now_ts = int(now.timestamp())

        # Main DB: older play, not favorited, 2 plays
        library_db_streams.upsert_tracks_batch([{
            "rating_key": 7001,
            "title": "Cross Server Song",
            "artist": "Shared Artist",
            "album": "Shared Album",
            "duration_ms": 210_000,
            "view_count": 2,
            "last_viewed_at": now_ts - 200 * 86400,
            "is_favorite": 0,
        }], db_path=self.db_path)

        # Secondary DB (Navidrome): played 2 days ago + starred + 3 plays
        library_db_streams.upsert_tracks_batch([{
            "rating_key": 2_000_007_001,
            "title": "Cross Server Song",
            "artist": "Shared Artist",
            "album": "Shared Album",
            "duration_ms": 210_000,
            "view_count": 3,
            "last_viewed_at": now_ts - 2 * 86400,
            "is_favorite": 1,
        }], db_path=nav_db)

        rows, _, _, sources = mix_helpers.load_db_context(
            db_path=self.db_path,
            extra_dbs=[("Navidrome", nav_db)],
            now_ts=now_ts,
        )
        self.assertEqual(len(rows), 1)
        merged = rows[0]
        self.assertEqual(int(merged["view_count"]), 5)
        self.assertEqual(int(merged["is_favorite"]), 1)
        self.assertEqual(int(merged["last_viewed_at"]), now_ts - 2 * 86400)
        self.assertIn("Navidrome", sources)
        # Because Navidrome played it 2 days ago, Rediscover's 14-day grace excludes it
        rediscover = builders.build_rediscover(db_path=self.db_path, track_count=25, now=now, rows=rows)
        self.assertEqual(rediscover["track_count"], 0)

    def test_picks_publish_uses_sonic_flow_ordering(self):
        rows = [
            {
                "rating_key": 5000 + i,
                "title": f"Jazz Track {i}",
                "artist": f"Jazz Artist {i}",
                "album": f"Jazz Album {i}",
                "duration_ms": 200_000,
                "genres": '["Jazz"]',
                "styles": "[]",
                "user_rating": 8.0,
                "view_count": 5,
                "last_viewed_at": 0,
                "skip_count": 0,
                "is_live": 0,
                "is_holiday": 0,
            }
            for i in range(60)
        ]
        with patch.object(picks_publish.genre_picks, "load_rows", return_value=rows), \
             patch.object(picks_publish.flow_order, "reorder_for_flow", side_effect=lambda trks: list(reversed(trks))) as flow_mock, \
             patch.object(picks_publish, "push_to_server", return_value={"success": True, "rating_key": "999"}) as push_mock, \
             patch.object(picks_publish, "prune_picks", return_value=0):
            res = picks_publish.publish_pick("Jazz", "plex", now=datetime(2026, 11, 25, 12, 0))
        self.assertTrue(res["success"])
        flow_mock.assert_called_once()
        push_mock.assert_called_once()

    def test_existing_mixes_includes_pushed_at_from_listing_and_registry(self):
        listing = (
            [("10", "[Continuum] - Daily Mix", 1_765_010_000), ("11", "[Continuum] - Rediscover", 0)],
            lambda _pid: {"success": True},
        )
        reg_map = {"11": {"created_at": 1_764_800_000}}
        with patch.object(mixes_publish, "_listing", return_value=listing), \
             patch.object(mixes_publish.playlist_registry, "lookup", side_effect=lambda sv, pid: reg_map.get(str(pid))):
            got = mixes_publish.existing_mixes("navidrome")
        self.assertEqual(got, [
            {"id": "10", "mix_id": "daily_mix", "title": "[Continuum] - Daily Mix", "pushed_at": 1_765_010_000},
            {"id": "11", "mix_id": "rediscover", "title": "[Continuum] - Rediscover", "pushed_at": 1_764_800_000},
        ])

    def test_remove_mix_navidrome_only_canonical_match_and_fault_propagation(self):
        # Navidrome-only removal works without touching Plex, including normalized title variants
        nav_list = {"success": True, "playlists": [{"id": "nav-dm-1", "name": "[Continuum] \u2011 Daily Mix"}]}
        with patch.object(mixes_publish.plex_client, "list_ai_playlists", side_effect=AssertionError("Plex must not be queried")), \
             patch.object(mixes_publish.navidrome_client, "get_navidrome_playlists", return_value=nav_list), \
             patch.object(mixes_publish.navidrome_client, "delete_navidrome_playlist", return_value={"success": True}) as del_nav, \
             patch.object(mixes_publish.playlist_registry, "forget") as forget_mock:
            res = mixes_publish.remove_mix("daily_mix", "navidrome")
        self.assertTrue(res["success"])
        self.assertEqual(res["removed"], 1)
        del_nav.assert_called_once_with("nav-dm-1")
        forget_mock.assert_called_once_with("navidrome", "nav-dm-1")

        # Subsonic deletePlaylist failure must surface as success=False (never masked)
        with patch.object(mixes_publish.navidrome_client, "get_navidrome_playlists", return_value=nav_list), \
             patch.object(mixes_publish.navidrome_client, "delete_navidrome_playlist", return_value={"success": False, "error": "Subsonic error code 50"}):
            fail_res = mixes_publish.remove_mix("daily_mix", "navidrome")
        self.assertFalse(fail_res["success"])
        self.assertIn("Subsonic error code 50", fail_res["error"])
        self.assertEqual(fail_res["removed"], 0)

        # Listing failure must also surface as success=False
        with patch.object(mixes_publish.navidrome_client, "get_navidrome_playlists", return_value={"success": False, "error": "Connection refused", "playlists": []}):
            list_err = mixes_publish.remove_mix("daily_mix", "navidrome")
        self.assertFalse(list_err["success"])
        self.assertIn("Connection refused", list_err["error"])


if __name__ == "__main__":
    unittest.main()
