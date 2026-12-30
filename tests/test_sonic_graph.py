"""Sonic graph: consensus across Plex / AudioMuse / Last.fm, caching, distances, tiers (all providers faked, no network)."""
import os
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import config
from dj import sonic_graph as sg


class GraphBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for p in (patch.object(config, "APP_SUPPORT_CACHE_DIR", self.tmp.name),
                  patch.object(sg, "available_providers", return_value=["plex", "audiomuse", "lastfm", "artists"])):
            p.start()
            self.addCleanup(p.stop)
        sg.reset_memory()
        self.addCleanup(sg.reset_memory)
        self.calls = []

    def fake(self, **by_provider):
        def make(name):
            def f(rk, limit):
                self.calls.append((name, rk))
                return list(by_provider.get(name, {}).get(rk, []))
            return f
        p = patch.dict(sg._FETCHERS, {n: make(n) for n in sg.PROVIDERS})
        p.start()
        self.addCleanup(p.stop)


class TestConsensus(GraphBase):
    def test_agreement_ranks_first_and_single_source_is_marked_unconfirmed(self):
        self.fake(plex={1: [(10, 0.10), (11, 0.12), (12, 0.30)]}, audiomuse={1: [(10, 0.20), (13, 0.25)]})
        out = dict(sg.neighbors(1))
        self.assertLess(out[10], out[11])                 # both agree on 10
        self.assertAlmostEqual(out[11], 0.12 + 0.12, places=2)   # plex-only neighbour penalised while audiomuse is active
        self.assertGreater(out[13], 0.25)
        self.assertEqual([k for k, _ in sg.neighbors(1)][0], 10)

    def test_single_sonic_provider_has_no_penalty_and_crowd_only_is_the_last_resort(self):
        self.fake(plex={1: [(10, 0.10)]}, lastfm={1: [(20, 0.30)]})
        out = dict(sg.neighbors(1))
        self.assertAlmostEqual(out[10], 0.10, places=2)
        self.assertNotIn(20, out)  # crowd neighbours are ignored while a sonic provider has answers
        sg.reset_memory()
        self.fake(lastfm={2: [(20, 0.30)]})
        with patch.object(sg, "available_providers", return_value=["lastfm", "artists"]):   # no sonic source: Last.fm is fetched
            self.assertEqual(dict(sg.neighbors(2)), {20: 0.3})

    def test_crowd_agreement_nudges_a_sonic_neighbour_closer(self):
        self.fake(plex={1: [(10, 0.20)]}, lastfm={1: [(10, 0.40)]})
        self.assertAlmostEqual(dict(sg.neighbors(1))[10], 0.20, places=2)       # Last.fm is not fetched next to a sonic source...
        sg.provider_neighbors("lastfm", 1)                                       # ...but a cached crowd answer still counts
        sg._merged.clear()
        self.assertAlmostEqual(dict(sg.neighbors(1))[10], 0.17, places=2)


class TestCacheAndDistance(GraphBase):
    def test_second_lookup_is_served_from_cache_and_survives_a_memory_reset(self):
        self.fake(plex={1: [(10, 0.1)]})
        sg.neighbors(1, providers=["plex"])
        sg.neighbors(1, providers=["plex"])
        self.assertEqual(self.calls, [("plex", 1)])
        sg._mem.clear()
        sg.neighbors(1, providers=["plex"])
        self.assertEqual(self.calls, [("plex", 1)])     # read back from the SQLite file

    def test_expired_entries_are_fetched_again(self):
        self.fake(plex={1: [(10, 0.1)]})
        sg.neighbors(1, providers=["plex"])
        sg._mem.clear()
        conn = sqlite3.connect(os.path.join(self.tmp.name, "sonic_neighbors.sqlite"))
        conn.execute("UPDATE neighbors SET fetched_at = fetched_at - ?", (sg.CACHE_TTL_S + 10,))
        conn.commit()
        conn.close()
        sg.neighbors(1, providers=["plex"])
        self.assertEqual(len(self.calls), 2)

    def test_distance_uses_cached_lists_only_and_is_symmetric(self):
        self.fake(plex={1: [(10, 0.2)], 2: []})
        sg.neighbors(1)
        before = len(self.calls)
        self.assertEqual(sg.distance(1, 10), 0.2)
        self.assertEqual(sg.distance(10, 1), 0.2)          # found through the other direction
        self.assertEqual(sg.distance(1, 99), 1.0)          # known list, not a neighbour: far
        self.assertIsNone(sg.distance(7, 8))               # nothing cached for either track
        self.assertEqual(sg.distance(5, 5), 0.0)
        self.assertEqual(len(self.calls), before)          # never fetched

    def test_adjacency_counts_top_k_neighbours_and_needs_enough_data(self):
        self.fake(plex={1: [(2, 0.1)], 2: [(3, 0.1)], 3: [(9, 0.1)], 4: [(1, 0.3)]})
        for k in (1, 2, 3, 4):
            sg.neighbors(k)
        self.assertAlmostEqual(sg.adjacency([1, 2, 3, 9]), 1.0)
        self.assertAlmostEqual(sg.adjacency([1, 2, 3, 4]), 2 / 3, places=2)
        self.assertIsNone(sg.adjacency([1, 2]))             # too few pairs with data

    def test_prefetch_warms_only_missing_entries(self):
        self.fake(plex={1: [(10, 0.1)], 2: [(11, 0.1)]})
        self.assertEqual(sg.prefetch([1, 2], providers=["plex"]), 2)
        self.assertEqual(sg.prefetch([1, 2], providers=["plex"]), 0)


class TestHealthAndEmpties(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = patch.object(config, "APP_SUPPORT_CACHE_DIR", self.tmp.name)
        p.start()
        self.addCleanup(p.stop)
        sg.reset_memory()
        self.addCleanup(sg.reset_memory)

    def test_offline_audiomuse_is_not_listed_and_the_check_is_remembered(self):
        calls = []
        with patch("dj.audiomuse_client.is_audiomuse_available", side_effect=lambda: calls.append(1) or False), \
             patch.object(sg, "_truthy", return_value=True), patch.object(config, "get_config", return_value="x"):
            self.assertNotIn("audiomuse", sg.available_providers())
            self.assertNotIn("audiomuse", sg.available_providers())
        self.assertEqual(len(calls), 1)
        sg.reset_memory()
        with patch("dj.audiomuse_client.is_audiomuse_available", return_value=True), \
             patch.object(sg, "_truthy", return_value=True), patch.object(config, "get_config", return_value="x"):
            self.assertIn("audiomuse", sg.available_providers())

    def test_empty_answers_expire_in_minutes_but_real_ones_last_a_month(self):
        n = {"calls": 0}

        def fetch(rk, limit):
            n["calls"] += 1
            return [] if rk == 1 else [(9, 0.1)]
        with patch.dict(sg._FETCHERS, {"plex": fetch}):
            sg.provider_neighbors("plex", 1)
            sg.provider_neighbors("plex", 2)
            sg._mem.clear()
            conn = sqlite3.connect(os.path.join(self.tmp.name, "sonic_neighbors.sqlite"))
            conn.execute("UPDATE neighbors SET fetched_at = fetched_at - 1200")   # twenty minutes later
            conn.commit()
            conn.close()
            sg.provider_neighbors("plex", 1)   # empty one is stale: fetched again
            sg.provider_neighbors("plex", 2)   # real one still fresh
        self.assertEqual(n["calls"], 3)


class TestTiersAndSwitches(unittest.TestCase):
    def test_tier_names_for_each_setup(self):
        self.assertEqual(sg.tier_name(["plex", "audiomuse", "lastfm", "artists"]), "Plex + AudioMuse + Last.fm (cross-checked)")
        self.assertEqual(sg.tier_name(["plex", "artists"]), "Plex sonic analysis")
        self.assertEqual(sg.tier_name(["audiomuse", "lastfm"]), "AudioMuse-AI + Last.fm")
        self.assertEqual(sg.tier_name(["lastfm", "artists"]), "Last.fm crowd graph + tags")
        self.assertEqual(sg.tier_name(["artists"]), "Tags only")

    def test_enabled_needs_a_real_source_and_respects_the_switch(self):
        with patch.object(sg, "available_providers", return_value=["artists"]):
            self.assertFalse(sg.enabled())
        with patch.object(sg, "available_providers", return_value=["audiomuse", "artists"]), \
             patch.object(sg, "_truthy", side_effect=lambda k, d="false": d != "x" and k != "CURATION_SONIC_MAP"):
            self.assertFalse(sg.enabled())   # switch off
        with patch.object(sg, "available_providers", return_value=["audiomuse", "artists"]), patch.object(sg, "_truthy", return_value=True):
            self.assertTrue(sg.enabled())

    def test_audiomuse_ids_map_straight_through_or_via_server_ids(self):
        with patch.object(sg.library_db, "get_tracks_by_rating_keys", return_value={1: {}, 2: {}, 3: {}}):
            self.assertEqual(sg._map_audiomuse_ids([1, 2, 3]), [1, 2, 3])
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE server_ids (rating_key INTEGER, server_type TEXT, server_id TEXT)")
        conn.executemany("INSERT INTO server_ids VALUES (?,?,?)", [(501, "navidrome", "9001"), (502, "navidrome", "9002")])

        class Keep:
            def __getattr__(self, n):
                return getattr(conn, n)

            def close(self):
                pass
        with patch.object(sg.library_db, "get_tracks_by_rating_keys", return_value={}), \
             patch.object(sg.library_db, "get_connection", return_value=Keep()):
            self.assertEqual(sg._map_audiomuse_ids([9001, 9002, 9003]), [501, 502])


if __name__ == "__main__":
    unittest.main()
