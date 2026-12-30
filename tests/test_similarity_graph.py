"""
tests/test_similarity_graph.py
Hermetic unit tests for multi-provider similarity graph syncing,
edge source merging, consensus boosting, and discovery provenance.
"""
from __future__ import annotations

from io import BytesIO
import json
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import config
import library_db
import plex_client
from dj import discovery, progress as dj_progress, similarity_graph
from web import jobs as web_jobs


class TestSimilarityGraph(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_path = os.path.join(self.tmp.name, "library_test.sqlite")
        library_db.init_db(self.db_path)

    def test_edge_source_merging_and_max_score(self):
        # 1. Insert initial Plex edge
        p_pairs = [("Radiohead", "Thom Yorke")]
        library_db.populate_artist_similarity(p_pairs, db_path=self.db_path)

        conn = library_db.get_connection(self.db_path)
        row = conn.execute("SELECT match_score, source FROM artist_similarity WHERE artist_name = 'Radiohead';").fetchone()
        self.assertEqual(row["source"], "plex")
        self.assertEqual(float(row["match_score"]), 0.0)
        conn.close()

        # 2. Add Last.fm edge for the same pair with match_score 0.90
        lfm_tuples = [("Radiohead", "Thom Yorke", 0.90, "lastfm")]
        library_db.populate_artist_similarity_with_scores(lfm_tuples, db_path=self.db_path)

        conn = library_db.get_connection(self.db_path)
        row = conn.execute("SELECT match_score, source FROM artist_similarity WHERE artist_name = 'Radiohead';").fetchone()
        self.assertEqual(row["source"], "plex,lastfm")
        self.assertAlmostEqual(float(row["match_score"]), 0.90)
        conn.close()

        # 3. Add AudioMuse edge for the same pair with lower score
        am_tuples = [("Radiohead", "Thom Yorke", 0.75, "audiomuse")]
        library_db.populate_artist_similarity_with_scores(am_tuples, db_path=self.db_path)

        conn = library_db.get_connection(self.db_path)
        row = conn.execute("SELECT match_score, source FROM artist_similarity WHERE artist_name = 'Radiohead';").fetchone()
        self.assertEqual(row["source"], "plex,lastfm,audiomuse")
        self.assertAlmostEqual(float(row["match_score"]), 0.90)  # Preserves max score

        # 4. Duplicate insertion does not duplicate source tags
        library_db.populate_artist_similarity_with_scores(lfm_tuples, db_path=self.db_path)
        row2 = conn.execute("SELECT source FROM artist_similarity WHERE artist_name = 'Radiohead';").fetchone()
        self.assertEqual(row2["source"], "plex,lastfm,audiomuse")
        conn.close()

    def test_sync_similarity_graph_multi_provider(self):
        # Populate seed tracks in database
        conn = library_db.get_connection(self.db_path)
        with conn:
            conn.execute("""
                INSERT INTO tracks (rating_key, title, artist, album, duration_ms, view_count)
                VALUES (1, 'Karma Police', 'Radiohead', 'OK Computer', 240000, 25),
                       (2, 'Idioteque', 'Radiohead', 'Kid A', 270000, 30),
                       (3, 'Blue Monday', 'New Order', 'Power', 300000, 15);
            """)
        conn.close()

        fake_plex_res = {"success": True, "similarity_edges_harvested": 5, "albums_updated": 2}
        fake_lfm_sims = [{"name": "The Smile", "match_score": 0.88}]
        fake_am_twins = [{"artist": "Portishead", "similarity": 0.82}]

        with patch("config.ENABLE_PLEX", True), \
             patch("config.AUDIOMUSE_ENABLED", True), \
             patch.object(config, "get_config", side_effect=lambda k, d="": "key-present" if "TOKEN" in k or "KEY" in k or "URL" in k else d), \
             patch.object(config, "lastfm_enabled", return_value=True), \
             patch("plex_client.sync_artist_similarity_and_albums", return_value=fake_plex_res), \
             patch("lastfm_client.get_similar_artists", return_value=fake_lfm_sims), \
             patch("dj.audiomuse_client.get_acoustic_similar_artists", return_value=fake_am_twins):
            res = similarity_graph.sync_similarity_graph(db_path=self.db_path, top_artist_limit=10)

        self.assertTrue(res["success"])
        self.assertIn("Plex", res["sources_synced"])
        self.assertIn("Last.fm", res["sources_synced"])
        self.assertIn("AudioMuse-AI", res["sources_synced"])
        self.assertGreater(res["similarity_edges_harvested"], 0)
        self.assertGreater(res["total_graph_edges"], 0)
        self.assertIn("Synced", res["message"])

    def test_discovery_provenance_labels(self):
        # Insert edge into db with multiple sources
        library_db.populate_artist_similarity_with_scores(
            [("Radiohead", "The Smile", 0.95, "plex,lastfm")],
            db_path=self.db_path,
        )

        unowned = [{"artist_name": "The Smile"}]
        dormant = [{"artist_name": "New Order"}]

        with patch.object(config, "get_config", return_value=""):
            services = similarity_graph.build_discovery_provenance(self.db_path, unowned, dormant)

        self.assertTrue(len(services) >= 1)
        # Verify real source labels from artist_similarity
        contributing = unowned[0].get("contributing_sources", [])
        self.assertIn("Last.fm Cultural Graph", contributing)
        self.assertIn("Plex Similar Graph", contributing)

    def test_graph_sync_progress_writes_and_completes(self):
        conn = library_db.get_connection(self.db_path)
        with conn:
            conn.execute(
                "INSERT INTO tracks (rating_key, title, artist, album, duration_ms, view_count) "
                "VALUES (1, 'Karma Police', 'Radiohead', 'OK Computer', 240000, 25);"
            )
        conn.close()

        prog_file = os.path.join(self.tmp.name, "graph_sync_progress.json")
        calls = []
        real_write = dj_progress.write_graph_sync_progress

        def spy_write(*args, **kwargs):
            calls.append(dict(kwargs))
            return real_write(*args, **kwargs)

        with patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp.name), \
             patch.object(config, "GRAPH_SYNC_PROGRESS_FILE", prog_file), \
             patch("config.ENABLE_PLEX", True), \
             patch("config.AUDIOMUSE_ENABLED", False), \
             patch.object(config, "get_config", side_effect=lambda k, d="": "key-present" if "TOKEN" in k else d), \
             patch.object(config, "lastfm_enabled", return_value=True), \
             patch.object(config, "listenbrainz_enabled", return_value=False), \
             patch("plex_client.sync_artist_similarity_and_albums", return_value={"success": True, "similarity_edges_harvested": 4, "albums_updated": 1}), \
             patch("lastfm_client.get_similar_artists", return_value=[{"name": "The Smile", "match_score": 0.9}]), \
             patch("dj.progress.write_graph_sync_progress", side_effect=spy_write):
            res = similarity_graph.sync_similarity_graph(db_path=self.db_path, top_artist_limit=5)
            final_on_disk = dj_progress.read_graph_sync_progress()

        self.assertTrue(res["success"])
        self.assertTrue(any(c.get("active") is True and c.get("provider") == "lastfm" for c in calls))
        self.assertFalse(calls[-1]["active"])
        self.assertEqual(calls[-1]["progress_pct"], 100.0)
        self.assertIsNotNone(final_on_disk)
        self.assertFalse(final_on_disk["active"])
        self.assertEqual(final_on_disk["phase"], "Complete")

    def test_graph_sync_progress_clears_active_on_error(self):
        prog_file = os.path.join(self.tmp.name, "graph_sync_progress.json")
        with patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp.name), \
             patch.object(config, "GRAPH_SYNC_PROGRESS_FILE", prog_file), \
             patch("config.ENABLE_PLEX", False), \
             patch.object(config, "lastfm_enabled", return_value=False), \
             patch.object(config, "listenbrainz_enabled", return_value=False), \
             patch("dj.similarity_graph._get_seed_artists", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                similarity_graph.sync_similarity_graph(db_path=self.db_path, top_artist_limit=5)
            final_on_disk = dj_progress.read_graph_sync_progress()

        self.assertIsNotNone(final_on_disk)
        self.assertFalse(final_on_disk["active"])
        self.assertEqual(final_on_disk["phase"], "Failed")

    def test_plex_sync_artist_similarity_invokes_progress_cb(self):
        def fake_urlopen(req, timeout=15, context=None):
            url = req.full_url
            if "type=8" in url:
                payload = {"MediaContainer": {"Metadata": [{"ratingKey": "10"}, {"ratingKey": "11"}]}}
            elif "10,11" in url:
                payload = {"MediaContainer": {"Metadata": [{"title": "Radiohead", "Similar": [{"tag": "Portishead"}]}]}}
            elif "type=9" in url:
                payload = {"MediaContainer": {"Metadata": [{"ratingKey": "20"}]}}
            else:
                payload = {"MediaContainer": {"Metadata": [{"title": "OK Computer", "parentTitle": "Radiohead", "rating": 9.5}]}}
            return BytesIO(json.dumps(payload).encode("utf-8"))

        events = []
        with patch("urllib.request.urlopen", side_effect=fake_urlopen), \
             patch("library_db.populate_artist_similarity", return_value=1), \
             patch("library_db.update_album_metadata_batch", return_value=1):
            res = plex_client.sync_artist_similarity_and_albums(
                base_url="http://127.0.0.1:32400",
                token="tok",
                section_id="1",
                batch_size=10,
                max_workers=1,
                progress_cb=lambda stage, done, total, edges, albums: events.append((stage, done, total, edges, albums)),
            )

        self.assertTrue(res["success"])
        self.assertIn(("plex_artists", 0, 2, 0, 0), events)
        self.assertIn(("plex_artists", 2, 2, 1, 0), events)
        self.assertIn(("plex_albums", 0, 1, 1, 0), events)
        self.assertIn(("plex_albums", 1, 1, 1, 1), events)

    def test_web_jobs_with_live_overlays_graph_sync_progress(self):
        prog_file = os.path.join(self.tmp.name, "graph_sync_progress.json")
        with patch.object(config, "APP_SUPPORT_STATE_DIR", self.tmp.name), \
             patch.object(config, "GRAPH_SYNC_PROGRESS_FILE", prog_file):
            dj_progress.write_graph_sync_progress(
                active=True,
                phase="ListenBrainz",
                provider="listenbrainz",
                provider_label="ListenBrainz",
                current_item="Radiohead",
                processed=18,
                total=40,
                progress_pct=62.5,
                edges_harvested=420,
                albums_updated=150,
            )
            live = web_jobs._with_live({
                "id": "j1",
                "action": "artist_graph_sync",
                "status": "running",
                "progress": {"phase": "Starting", "message": "", "pct": None, "history": []},
            })

        self.assertEqual(live["progress"]["phase"], "ListenBrainz 18/40")
        self.assertEqual(live["progress"]["pct"], 62.5)
        self.assertIn("420 edges", live["progress"]["message"])
        self.assertIn("Radiohead", live["progress"]["message"])


if __name__ == "__main__":
    unittest.main()
