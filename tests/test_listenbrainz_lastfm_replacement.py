"""
tests/test_listenbrainz_lastfm_replacement.py
ListenBrainz / MusicBrainz standing in for Last.fm: artist MBID + tags, similar artists for the
discovery graph, momentum genre tags, outside-listening cues, and the sonic-graph crowd source.
Fixtures were captured from the live APIs on 2026-11-18 (tests/fixtures/listenbrainz/).
"""
import json
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import config
import listenbrainz_client
import listenbrainz_labs
import musicbrainz_meta
from dj import similarity_graph
from dj import sonic_graph as sg
from pulse import listening_cues as lc
from pulse import listening_tags

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "listenbrainz")
MASSIVE_ATTACK = "10adbe5e-a2c0-4bf3-8249-2b4cbf6e6ca8"
RADIOHEAD = "a74b1b7f-71a5-4011-9441-d0b5e4122711"


def _fixture(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


def _resp(payload):
    r = MagicMock()
    r.read.return_value = json.dumps(payload).encode("utf-8")
    r.__enter__.return_value = r
    return r


class _TempCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.orig = listenbrainz_client.CACHE_DB_PATH
        listenbrainz_client.CACHE_DB_PATH = os.path.join(self.tmp.name, "lb_cache.sqlite")

    def tearDown(self):
        listenbrainz_client.CACHE_DB_PATH = self.orig
        self.tmp.cleanup()


class TestArtistProfile(_TempCache):
    def test_parses_musicbrainz_search(self):
        prof = musicbrainz_meta.parse_mb_search(_fixture("mb_artist_search_massive_attack.json"), "massive attack")
        self.assertEqual(prof["mbid"], MASSIVE_ATTACK)
        self.assertEqual(prof["tags"][:2], [("trip hop", 23), ("electronic", 18)])
        self.assertIsNone(musicbrainz_meta.parse_mb_search(_fixture("mb_artist_search_massive_attack.json"), "Portishead"))

    def test_parses_listenbrainz_recording_metadata(self):
        prof = musicbrainz_meta.parse_lb_recording_metadata(_fixture("lb_metadata_recording_karma_police.json"), "Radiohead")
        self.assertEqual(prof["mbid"], RADIOHEAD)
        self.assertIn("art rock", [t for t, _ in prof["tags"][:5]])

    def test_tags_drop_low_counts_and_profile_is_cached(self):
        with patch("musicbrainz_meta.urllib.request.urlopen", return_value=_resp(_fixture("mb_artist_search_massive_attack.json"))) as op:
            tags = musicbrainz_meta.artist_tags("Massive Attack", min_count=2, limit=10)
            musicbrainz_meta.artist_profile("Massive Attack")
        self.assertIn("trip-hop", tags)
        self.assertNotIn("rock", tags)     # count 1
        self.assertEqual(op.call_count, 1)  # second lookup served from cache

    def test_busy_musicbrainz_is_not_cached_and_falls_back_with_a_track(self):
        busy = {"error": "The MusicBrainz web server is currently busy. Please try again later."}
        with patch("musicbrainz_meta.urllib.request.urlopen", return_value=_resp(busy)) as op:
            self.assertIsNone(musicbrainz_meta.artist_profile("Radiohead"))
            self.assertIsNone(musicbrainz_meta.artist_profile("Radiohead"))
            self.assertEqual(op.call_count, 2)
            with patch("musicbrainz_meta.listenbrainz_labs.find_recording_mbid", return_value="kp"), \
                 patch("musicbrainz_meta.lbc._send_lb_request",
                       return_value={"success": True, "data": _fixture("lb_metadata_recording_karma_police.json")}):
                prof = musicbrainz_meta.artist_profile("Radiohead", sample_title="Karma Police")
        self.assertEqual(prof["mbid"], RADIOHEAD)


class TestSimilarArtists(_TempCache):
    def test_scores_normalised_and_seed_excluded(self):
        with patch("listenbrainz_labs.urllib.request.urlopen", return_value=_resp(_fixture("labs_similar_artists_massive_attack.json"))):
            sims = listenbrainz_labs.get_similar_artists_by_mbid(MASSIVE_ATTACK, count=5)
        self.assertEqual(sims[0]["name"], "Portishead")
        self.assertEqual(sims[0]["match"], 1.0)
        self.assertTrue(all(0 < s["match"] <= 1 for s in sims))
        self.assertNotIn(MASSIVE_ATTACK, [s["mbid"] for s in sims])

    def test_harvest_writes_listenbrainz_edges(self):
        sims = [{"name": "Portishead", "match": 1.0}, {"name": "Massive Attack", "match": 0.9}, {"name": "Tricky", "match": 0.5}]
        with patch.object(similarity_graph.musicbrainz_meta, "artist_profile", return_value={"mbid": MASSIVE_ATTACK, "tags": []}), \
             patch.object(similarity_graph.listenbrainz_labs, "get_similar_artists_by_mbid", return_value=sims):
            tuples = similarity_graph._harvest_listenbrainz_similar(["Massive Attack"])
        self.assertEqual(tuples, [("Massive Attack", "Portishead", 1.0, "listenbrainz"),
                                  ("Massive Attack", "Tricky", 0.5, "listenbrainz")])

    def test_harvest_skips_unresolved_artists(self):
        with patch.object(similarity_graph.musicbrainz_meta, "artist_profile", return_value=None):
            self.assertEqual(similarity_graph._harvest_listenbrainz_similar(["Nobody"]), [])


class TestMomentumTags(unittest.TestCase):
    def test_uses_musicbrainz_when_lastfm_off(self):
        with patch.object(config, "lastfm_enabled", return_value=False), \
             patch.object(listening_tags.musicbrainz_meta, "artist_tags", return_value=["seen live", "trip-hop", "electronic"]), \
             patch.object(listening_tags.lastfm_client, "_send_lastfm_request") as lfm:
            self.assertEqual(listening_tags.artist_tags("Massive Attack"), ["trip-hop", "electronic"])
        lfm.assert_not_called()

    def test_uses_lastfm_when_on(self):
        res = {"success": True, "data": {"toptags": {"tag": [{"name": "Trip-Hop", "count": 100}]}}}
        with patch.object(config, "lastfm_enabled", return_value=True), \
             patch.object(listening_tags.lastfm_client, "_send_lastfm_request", return_value=res), \
             patch.object(listening_tags.musicbrainz_meta, "artist_tags") as mb:
            self.assertEqual(listening_tags.artist_tags("Massive Attack"), ["trip-hop"])
        mb.assert_not_called()


class TestListeningCueFallback(unittest.TestCase):
    def test_listenbrainz_listens_fill_an_empty_ledger(self):
        listens = [{"title": "Teardrop", "artist": "Massive Attack", "uts": 1_800_000_000 - 3600},
                   {"title": "Angel", "artist": "Massive Attack", "uts": 1_800_000_000 - 7200}]  # cues need 2 distinct tracks
        cfg = {"ENABLE_LISTENBRAINZ": "true", "ENABLE_LASTFM": "false", "LISTENBRAINZ_USERNAME": "me"}
        with patch.object(lc, "ledger_plays", return_value=[]), patch.object(lc, "local_plays", return_value=[]), \
             patch.object(lc, "rotation_counts", return_value={}), \
             patch.object(lc.listenbrainz_client, "get_user_listens", return_value=listens) as gl:
            from datetime import datetime
            cues = lc.momentum_artists(lambda k, d=None: cfg.get(k, d), object(), now=datetime.fromtimestamp(1_800_000_000), record=False)
        self.assertEqual(cues, ["Massive Attack"])
        gl.assert_called_once()


class TestSwitches(unittest.TestCase):
    def test_lastfm_key_without_toggle_is_off(self):
        with patch.dict(os.environ, {"ENABLE_LASTFM": "false", "LASTFM_API_KEY": "dead-key"}):
            self.assertFalse(config.lastfm_enabled())
        with patch.dict(os.environ, {"ENABLE_LASTFM": "true", "LASTFM_API_KEY": "k"}):
            self.assertTrue(config.lastfm_enabled())

    def test_sonic_graph_uses_listenbrainz_as_crowd(self):
        with patch.object(config, "lastfm_enabled", return_value=False), \
             patch.object(config, "listenbrainz_enabled", return_value=True), \
             patch.object(sg, "_audiomuse_up", return_value=False):
            providers = sg.available_providers()
        self.assertIn("listenbrainz", providers)
        self.assertNotIn("lastfm", providers)
        self.assertEqual(sg.tier_name(["plex", "audiomuse", "listenbrainz", "artists"]), "Plex + AudioMuse + ListenBrainz (cross-checked)")
        self.assertEqual(sg.tier_name(["listenbrainz", "artists"]), "ListenBrainz crowd graph + tags")
        with patch.object(sg, "available_providers", return_value=["listenbrainz", "artists"]), patch.object(sg, "_truthy", return_value=True):
            self.assertTrue(sg.enabled())

    def test_fetch_listenbrainz_maps_library_and_skips_seed(self):
        sims = [{"title": "Glory Box", "artist": "Portishead", "score": 200.0}, {"title": "Teardrop", "artist": "Massive Attack", "score": 100.0}]
        lib = {("glory box", "portishead"): {"rating_key": 3}, ("teardrop", "massive attack"): {"rating_key": 7}}
        with patch.object(sg.library_db, "get_track_by_rating_key", return_value={"title": "Teardrop", "artist": "Massive Attack"}), \
             patch.object(sg.listenbrainz_labs, "get_similar_recordings", return_value=sims), \
             patch.object(sg.library_db, "find_track_by_title_artist", side_effect=lambda t, a, **k: lib.get((t.lower(), a.lower()))):
            out = sg._fetch_listenbrainz(7, 50)
        self.assertEqual(out, [(3, 0.2)])


if __name__ == "__main__":
    unittest.main()
