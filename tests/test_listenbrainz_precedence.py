"""
tests/test_listenbrainz_precedence.py
ListenBrainz seed-based similarity, cross-service scrobble dedupe, and the single enable toggle.
"""
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import config
import library_db
import listenbrainz_client
import listenbrainz_labs
import play_ledger
from dj import sonic_bridge

SEARCH = {
    "Karma Police": [
        {"recording_name": "Karma Police (Radiohead cover)", "artist_credit_name": "Tiny Ocean", "recording_mbid": "cover"},
        {"recording_name": "Karma Police", "artist_credit_name": "Radiohead", "recording_mbid": "kp"},
    ],
    "Teardrop": [{"recording_name": "Teardrop", "artist_credit_name": "Massive Attack", "recording_mbid": "td"}],
}
SIMILAR = {
    "kp": [
        {"recording_name": "Song 2", "artist_credit_name": "Blur", "recording_mbid": "s2", "score": 200},
        {"recording_name": "Come as You Are", "artist_credit_name": "Nirvana", "recording_mbid": "cay", "score": 222},
        {"recording_name": "Karma Police", "artist_credit_name": "Radiohead", "recording_mbid": "kp", "score": 999},
    ],
    "td": [{"recording_name": "Glory Box", "artist_credit_name": "Portishead", "recording_mbid": "gb", "score": 150}],
}
LIBRARY = {("song 2", "blur"): 1, ("come as you are", "nirvana"): 2, ("glory box", "portishead"): 3,
           ("karma police", "radiohead"): 9}


def _fake_urlopen(req, timeout=None):
    url = req.full_url
    if "recording-search" in url:
        rows = next((v for k, v in SEARCH.items() if k.replace(" ", "+") in url), [])
    else:
        rows = next((v for k, v in SIMILAR.items() if f"recording_mbids={k}&" in url), [])
    resp = MagicMock()
    resp.read.return_value = json.dumps(rows).encode("utf-8")
    resp.__enter__.return_value = resp
    return resp


def _fake_find(title, artist, db_path=None):
    rk = LIBRARY.get((title.lower(), artist.lower()))
    return {"rating_key": rk} if rk else None


class TestSeedBasedSimilarity(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig_cache = listenbrainz_client.CACHE_DB_PATH
        listenbrainz_client.CACHE_DB_PATH = os.path.join(self.tmp.name, "lb_cache.sqlite")

    def tearDown(self):
        listenbrainz_client.CACHE_DB_PATH = self.orig_cache
        self.tmp.cleanup()

    def test_resolves_exact_artist_not_cover(self):
        with patch("listenbrainz_labs.urllib.request.urlopen", side_effect=_fake_urlopen):
            self.assertEqual(listenbrainz_labs.find_recording_mbid("Karma Police", "Radiohead"), "kp")
            self.assertIsNone(listenbrainz_labs.find_recording_mbid("Karma Police", "Nobody"))

    def test_results_depend_on_seed_and_skip_seed(self):
        with patch("listenbrainz_labs.urllib.request.urlopen", side_effect=_fake_urlopen), \
             patch("dj.sonic_bridge.library_db.find_track_by_title_artist", side_effect=_fake_find):
            kp = sonic_bridge.get_listenbrainz_collaborative_similar_tracks("Karma Police", "Radiohead", limit=5)
            td = sonic_bridge.get_listenbrainz_collaborative_similar_tracks("Teardrop", "Massive Attack", limit=5)
            unknown = sonic_bridge.get_listenbrainz_collaborative_similar_tracks("Nope", "Nobody", limit=5)
        self.assertEqual(kp, [2, 1])  # best score first, seed (9) excluded
        self.assertEqual(td, [3])
        self.assertEqual(unknown, [])

    def test_second_lookup_uses_cache(self):
        with patch("listenbrainz_labs.urllib.request.urlopen", side_effect=_fake_urlopen) as op:
            listenbrainz_labs.get_similar_recordings("Teardrop", "Massive Attack")
            listenbrainz_labs.get_similar_recordings("Teardrop", "Massive Attack")
        self.assertEqual(op.call_count, 2)


class TestCrossServiceDedupe(unittest.TestCase):
    def test_listenbrainz_skips_plays_lastfm_already_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "test.db")
            library_db.init_db(db)
            conn = library_db.get_connection(db)
            play_ledger.init_ledger_tables(conn)
            with conn:
                conn.execute("INSERT INTO tracks (rating_key, title, artist, album) VALUES (101, 'Track A', 'Artist X', 'A');")
                conn.execute("INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (101, 'Artist X', 10000, 'lastfm', 'organic');")
                conn.execute("INSERT INTO play_events (track_id, artist, played_at, source, origin) VALUES (NULL, 'Far Band', 20000, 'lastfm', 'organic');")
            conn.close()

            client = MagicMock()
            client.get_user_listens.return_value = [
                {"title": "Track A", "artist": "Artist X", "uts": 10030},   # same play via Last.fm -> skip
                {"title": "Track A", "artist": "Artist X", "uts": 15000},   # new play -> keep
                {"title": "Unowned", "artist": "far band", "uts": 20010},   # unmatched echo -> skip
                {"title": "Unowned", "artist": "Far Band", "uts": 30000},   # new unmatched -> keep
            ]
            self.assertEqual(play_ledger.sync_listenbrainz_history(db_path=db, client_mod=client), 2)

    def test_sync_all_skips_listenbrainz_when_toggle_off(self):
        with patch.object(config, "listenbrainz_enabled", return_value=False), \
             patch.object(play_ledger, "sync_plex_history", return_value=0), \
             patch.object(play_ledger, "sync_lastfm_history", return_value=0), \
             patch.object(play_ledger, "sync_listenbrainz_history") as lb_sync, \
             patch.object(play_ledger.popularity, "materialize_popularity", return_value={}), \
             patch.object(play_ledger.scrobble_health, "check_quietly"):
            play_ledger.sync_all_ledgers()
        lb_sync.assert_not_called()


class TestSingleToggle(unittest.TestCase):
    def test_username_alone_does_not_enable(self):
        env = {"ENABLE_LISTENBRAINZ": "false", "LISTENBRAINZ_USERNAME": "someone"}
        with patch.dict(os.environ, env):
            self.assertFalse(config.listenbrainz_enabled())
        with patch.dict(os.environ, {"ENABLE_LISTENBRAINZ": "true"}):
            self.assertTrue(config.listenbrainz_enabled())

    def test_bridge_cascade_skips_listenbrainz_when_off(self):
        with patch.object(config, "listenbrainz_enabled", return_value=False), \
             patch.object(sonic_bridge, "get_listenbrainz_collaborative_similar_tracks") as lb, \
             patch("plex_client.get_sonically_similar_tracks", return_value=[]):
            _, provider = sonic_bridge.get_similar_tracks_with_provider(1, limit=3)
        lb.assert_not_called()
        self.assertNotEqual(provider, "listenbrainz")


if __name__ == "__main__":
    unittest.main()
