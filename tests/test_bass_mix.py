"""Unit tests for the zero-LLM [Continuum] - Bass & Beats Personal Mix."""
from datetime import datetime
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from core import playlist_classes
import library_db
import library_db_streams
from mixes import builders, helpers as mix_helpers, publish as mixes_publish


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestBassBeatsPersonalMix(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp.name, "test.db")
        self.state_path = os.path.join(self.tmp.name, "pm_state.json")
        library_db.init_db(self.db_path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_bass_beats_zero_llm_four_pillars_lra_and_clap(self):
        now = datetime(2026, 11, 26, 9, 0)
        tracks = []
        pillar_genres = [
            ("Sub Artist", '["Trip-Hop", "Dub"]', 10.5, -12.0),
            ("Punch Artist", '["UK Garage", "Drum\'n\'Bass"]', 9.5, -11.0),
            ("Texture Artist", '["Deep Funk", "Post-Punk"]', 11.0, -13.0),
            ("Groove Artist", '["Neo-Soul", "Jazz-Rap"]', 9.0, -11.5),
        ]
        rk = 8000
        for _p_idx, (art_base, genres, lra, lufs) in enumerate(pillar_genres):
            for n in range(4):
                rk += 1
                tracks.append({
                    "rating_key": rk,
                    "title": f"{art_base} Bass {n}",
                    "artist": f"{art_base} {n // 2}",
                    "album": f"{art_base} Album {n}",
                    "duration_ms": 220_000,
                    "genres": genres,
                    "user_rating": 8.0,
                    "view_count": 6,
                    "lra_lu": lra,
                    "loudness_lufs": lufs,
                })
        # Unrelated high-rated non-bass track without LRA/tags must be excluded
        tracks.append({
            "rating_key": 8998,
            "title": "Unrelated Acoustic Ballad",
            "artist": "Folk Singer",
            "album": "Quiet Album",
            "duration_ms": 200_000,
            "genres": '["Folk"]',
            "user_rating": 10.0,
            "view_count": 25,
            "is_favorite": 1,
        })
        # Brickwalled track with no bass tags and low LRA/hot LUFS must be excluded
        tracks.append({
            "rating_key": 8999,
            "title": "Brickwalled Pop",
            "artist": "Loud Pop",
            "album": "Loud Album",
            "duration_ms": 190_000,
            "genres": '["Pop"]',
            "user_rating": 8.0,
            "view_count": 8,
            "lra_lu": 1.8,
            "loudness_lufs": -5.0,
        })
        # Pure CLAP track (no bass tags, no LRA) included only when polish_network=True and AUDIOMUSE_ENABLED=True
        tracks.append({
            "rating_key": 8950,
            "title": "Hidden Sub Jam",
            "artist": "CLAP Producer",
            "album": "Secret Tape",
            "duration_ms": 210_000,
            "genres": '["Indie"]',
            "user_rating": 8.0,
            "view_count": 3,
        })
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        mix = builders.build_bass_beats(db_path=self.db_path, track_count=25, now=now)
        self.assertTrue(mix["ready"])
        self.assertEqual(mix["id"], "bass_beats")
        self.assertEqual(mix["title"], "[Continuum] - Bass & Beats")
        picked_keys = {t["rating_key"] for t in mix["tracks"]}
        self.assertNotIn(8998, picked_keys)
        self.assertNotIn(8999, picked_keys)
        self.assertNotIn(8950, picked_keys)
        self.assertEqual(sum(1 for c in mix["meta"]["pillars"].values() if c > 0), 4)
        self.assertIn("4 low-end pillars", mix["badges"])
        self.assertIn("LRA headroom", mix["badges"])

        with patch("mixes.bass_mix.config.AUDIOMUSE_ENABLED", True), \
             patch("mixes.bass_mix.audiomuse_client.search_clap_semantic", return_value=[{"item_id": "8950"}]) as clap_mock, \
             patch("mixes.helpers.flow_order.reorder_for_flow", side_effect=lambda trks: trks):
            mix_pub = builders.build_bass_beats(db_path=self.db_path, track_count=25, now=now, polish_network=True)
        clap_mock.assert_called_once()
        self.assertIn(8950, {t["rating_key"] for t in mix_pub["tracks"]})
        self.assertEqual(mix_pub["meta"]["clap_hits"], 1)

        all_res = builders.build_all_mixes(db_path=self.db_path, track_count=25, now=now)
        self.assertEqual([m["id"] for m in all_res["mixes"]], ["rediscover", "daily_mix", "on_repeat", "fresh_arrivals", "bass_beats"])
        self.assertIn("auto_bass_beats", all_res["settings"])

        self.assertTrue(playlist_classes.is_personal_mix("[Continuum] - Bass & Beats"))
        self.assertIsNone(playlist_classes.classify("[Continuum] - Bass & Beats"))

    def test_bass_beats_publish_and_auto_publish(self):
        now = datetime(2026, 11, 26, 9, 0)
        tracks = [
            {
                "rating_key": 9100 + i,
                "title": f"Sub Track {i}",
                "artist": f"Bass Artist {i}",
                "album": f"Bass Alb {i}",
                "duration_ms": 200_000,
                "genres": '["Trip-Hop"]' if i % 2 == 0 else '["UK Garage"]',
                "user_rating": 8.0,
                "view_count": 5,
            }
            for i in range(12)
        ]
        library_db_streams.upsert_tracks_batch(tracks, db_path=self.db_path)

        with patch.object(mixes_publish, "active_servers", return_value=["plex"]), \
             patch("mixes.helpers.flow_order.reorder_for_flow", side_effect=lambda trks: trks), \
             patch.object(mixes_publish, "push_to_server", return_value={"success": True}) as push_mock:
            out = mixes_publish.publish_mix("bass_beats", db_path=self.db_path, now=now)
        self.assertTrue(out["success"])
        self.assertEqual(out["title"], "[Continuum] - Bass & Beats")
        push_mock.assert_called_once()

        def cfg(k, d="false"):
            return "true" if k == "PERSONAL_MIX_AUTO_BASS_BEATS" else d

        with patch.object(mixes_publish.config, "get_config", side_effect=cfg), \
             patch.object(mixes_publish, "active_servers", return_value=["plex"]), \
             patch.object(mixes_publish, "publish_mix", return_value={"success": True}) as pub_mock:
            auto_res = mixes_publish.check_and_run_auto_publish(now=now, state_path=self.state_path)
        self.assertEqual(auto_res["published"], ["bass_beats"])
        pub_mock.assert_called_once_with("bass_beats", server="plex", now=now)

    def test_read_tracks_missing_lra_columns_returns_none_not_zero(self):
        minimal_db = os.path.join(self.tmp.name, "minimal.db")
        conn = sqlite3.connect(minimal_db)
        conn.execute(
            "CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT, duration_ms INTEGER, genres TEXT)"
        )
        conn.execute("INSERT INTO tracks VALUES (1, 'Bassline', 'Sub Artist', 'Dub', 200000, '[\"Dub\"]')")
        conn.commit()
        conn.close()

        rows, _ = mix_helpers._read_tracks_and_events(minimal_db, since_30d=0)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["lra_lu"])
        self.assertIsNone(rows[0]["loudness_lufs"])
        self.assertIsNone(rows[0]["release_format"])


if __name__ == "__main__":
    unittest.main()
