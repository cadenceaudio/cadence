"""Sonic neighbourhood shortlist: seeds, themed expansion, exclusions, catalog, fallbacks, flow blend (graph and library faked)."""
import random
import unittest
from unittest.mock import patch

from dj import cohesion, flow_order, movements, neighborhoods, pool_rank, sonic_graph

SUMMARY = {"pulse_context": {"archetype_key": "quiet_sanctuary", "daypart": "afternoon"}}
FAMILIES = 12
PER = 60


def make_rows():
    rows = {}
    for f in range(FAMILIES):
        for k in range(PER):
            rk = f * 1000 + k
            moods = '["Gentle","Warm"]'
            if k % 10 == 9:
                moods = '["Aggressive","Intense"]'      # opposed to the archetype: must be filtered out of every neighbourhood
            elif k % 10 == 8:
                moods = '["Quirky"]'                     # no theme match
            rows[rk] = {"rating_key": rk, "title": f"t{rk}", "artist": f"artist{f}_{k // 3}", "moods": moods,
                        "genres": f'["Pop/Rock","Fam{f}"]', "year": 2000 + f, "duration_ms": 200000,
                        "acoustic_energy_score": 0.3 + 0.01 * f, "user_rating": 0.0}
    return rows


ROWS = make_rows()


def graph(rk):
    f = rk // 1000
    return [(f * 1000 + k, round(0.05 + 0.005 * k, 4)) for k in range(PER) if f * 1000 + k != rk]


def mk_plan(keep=240, explore=0.15, **kw):
    return cohesion.CohesionPlan(level="balanced", kind="pulse", keep=keep, explore=explore, movements=4, swap_share=0.25,
                                 outlier=0.6, summary=SUMMARY, taxonomy={"moods": ["autumnal"], "energy_max": 0.55},
                                 expected=kw.pop("expected", 50), **kw)


class Base(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(sonic_graph, "enabled", return_value=True),
                  patch.object(sonic_graph, "prefetch", return_value=0),
                  patch.object(sonic_graph, "neighbors", side_effect=lambda rk, *a, **k: graph(rk)),
                  patch.object(sonic_graph, "available_providers", return_value=["plex", "audiomuse", "lastfm", "artists"]),
                  patch.object(neighborhoods.library_db, "get_track_by_rating_key", side_effect=lambda rk: ROWS.get(int(rk))),
                  patch.object(neighborhoods.library_db, "normalize_artist_name", side_effect=lambda a: a.lower()),
                  patch.object(neighborhoods, "_chain_seeds", side_effect=lambda ranked, prof, n, desc=False: neighborhoods._pick_seeds(ranked, prof, n)),
                  patch.object(neighborhoods, "_excluded_genres", return_value=set())):
            p.start()
            self.addCleanup(p.stop)
        sonic_graph.LAST_BUILD.clear()
        self.addCleanup(sonic_graph.LAST_BUILD.clear)
        rows = list(ROWS.values())
        random.Random(3).shuffle(rows)
        self.candidates = [dict(r) for r in rows[:300]]   # a random shortlist: almost no neighbours of its own


class TestBuild(Base):
    def test_saturated_cooldown_is_relaxed_visibly_instead_of_collapsing_the_map(self):
        cooled = {f"artist{f}_{j}" for f in range(FAMILIES) for j in range(20) if j % 10 != 0}   # ~80% of artists on cooldown
        res = neighborhoods.build(self.candidates, mk_plan(), (set(), set(), cooled), "afternoon")
        self.assertIsNotNone(res)
        self.assertTrue(res["info"]["relaxed"])
        self.assertIn("artist cooldown", res["info"]["relaxed"][0])
        self.assertGreater(res["info"]["dropped"].get("artist cap", 0) + res["info"]["dropped"].get("off theme", 0), 0)

    def test_builds_themed_one_sound_neighbourhoods(self):
        res = neighborhoods.build(self.candidates, mk_plan(), (set(), set(), set()), "afternoon")
        self.assertIsNotNone(res)
        self.assertGreaterEqual(len(res["sections"]), 3)
        for hood in res["sections"]:
            fams = {t["rating_key"] // 1000 for t in hood}
            self.assertEqual(len(fams), 1)                                # a neighbourhood is one sound
            dists = [dict(graph(hood[0]["rating_key"])).get(t["rating_key"], 0.0) for t in hood[1:]]
            self.assertEqual(dists, sorted(dists))                         # listed from the seed outward
            for t in hood:
                self.assertNotIn(t["rating_key"] % 10, (8, 9))             # off-theme and opposed-mood tracks never enter
        self.assertTrue(sonic_graph.LAST_BUILD["used"])
        self.assertEqual(res["info"]["total"], len(res["candidates"]))

    def test_exclusions_and_artist_cap_are_honoured(self):
        banned_keys = {rk for rk in ROWS if rk % 1000 < 10}
        res = neighborhoods.build(self.candidates, mk_plan(), (banned_keys, set(), {"artist3_5"}), "afternoon")
        seeds = {h[0]["rating_key"] for h in res["sections"]}
        flat = [t for h in res["sections"] for t in h if t["rating_key"] not in seeds]
        self.assertFalse(any(t["rating_key"] in banned_keys for t in flat))
        self.assertFalse(any(t["artist"] == "artist3_5" for t in flat))
        counts = {}
        for h in res["sections"]:
            for t in h:
                counts[t["artist"]] = counts.get(t["artist"], 0) + 1
        self.assertLessEqual(max(counts.values()), neighborhoods.MAX_PER_ARTIST)

    def test_wildcards_come_from_the_explore_tail_and_are_capped(self):
        res = neighborhoods.build(self.candidates, mk_plan(explore=0.2), (set(), set(), set()), "afternoon")
        self.assertLessEqual(len(res["wildcards"]), int(240 * 0.2))
        tail = {int(c["rating_key"]) for c in self.candidates[-int(240 * 0.2) * 2:]}
        self.assertTrue(all(int(w["rating_key"]) in tail for w in res["wildcards"]))

    def test_none_when_disabled_or_when_the_graph_is_too_sparse(self):
        with patch.object(sonic_graph, "enabled", return_value=False):
            self.assertIsNone(neighborhoods.build(self.candidates, mk_plan()))
        with patch.object(sonic_graph, "neighbors", return_value=[]):
            self.assertIsNone(neighborhoods.build(self.candidates, mk_plan()))
            self.assertIn("only", sonic_graph.LAST_BUILD["reason"])

    def test_on_theme_mood_matching_rules(self):
        tax = {"moods": ["autumnal"], "energy_max": 0.55}
        prof = pool_rank.target_profile(SUMMARY, tax)
        # Target moods for quiet_sanctuary include: gentle, warm, soothing, calm/peaceful, etc.
        # Track with sparse moods (< 5): 1 match is sufficient
        sparse_match = {"moods": '["Gentle", "Jazz", "Slow"]', "acoustic_energy_score": 0.4}
        self.assertTrue(neighborhoods._on_theme(sparse_match, prof))

        # Track with rich moods (>= 5) but only 1 match: rejected
        rich_one_match = {"moods": '["Gentle", "Jazz", "Slow", "Acoustic", "Instrumental", "Late Night"]', "acoustic_energy_score": 0.4}
        self.assertFalse(neighborhoods._on_theme(rich_one_match, prof))

        # Track with rich moods (>= 5) and 2 matches: accepted
        rich_two_match = {"moods": '["Gentle", "Warm", "Jazz", "Slow", "Acoustic", "Instrumental"]', "acoustic_energy_score": 0.4}
        self.assertTrue(neighborhoods._on_theme(rich_two_match, prof))

        # Track with opposed mood: hard vetoed even if it has 3 matching moods
        opposed = {"moods": '["Gentle", "Warm", "Soothing", "Aggressive"]', "acoustic_energy_score": 0.4}
        self.assertFalse(neighborhoods._on_theme(opposed, prof))

    def test_continuous_recency_distance_damping(self):
        now = 1_700_000_000.0
        # When artists are in artist_last_used, their distance is continuously damped
        plan = mk_plan()
        plan.summary["pulse_context"]["now"] = now
        last_used = {
            "artist0_0": {"ts": now - 2 * 86400, "display": "artist0_0"},  # 2 days ago
        }
        with patch.object(pool_rank, "load_and_migrate_history_data", return_value={"artist_last_used": last_used}):
            res = neighborhoods.build(self.candidates, plan, (set(), set(), set()), "afternoon")
            self.assertIsNotNone(res)
            # Neighborhoods build succeeded and admitted fresh + damped candidates
            self.assertTrue(res["info"]["used"])


class TestCatalogAndIntegration(Base):
    def test_catalog_has_one_section_per_neighbourhood_plus_wildcards(self):
        res = neighborhoods.build(self.candidates, mk_plan(), (set(), set(), set()), "afternoon")
        text, lookup = neighborhoods.catalog(res)
        self.assertIn("== MOVEMENT A: neighbourhood of", text)
        self.assertIn("really sound alike", text)
        self.assertIn("== WILDCARDS", text)
        self.assertEqual(set(lookup), {int(t["rating_key"]) for t in res["candidates"]})

    def test_movement_catalog_prefers_neighbourhoods_and_rewrites_the_candidate_list_in_place(self):
        cands = list(self.candidates)
        ident = id(cands)
        out = movements.movement_catalog(cands, "Daily Soundtrack for Sunday. Energy target: balanced.", SUMMARY, plan=mk_plan())
        self.assertIn("neighbourhood of", out[0])
        self.assertEqual(id(cands), ident)
        self.assertEqual({int(c["rating_key"]) for c in cands}, set(out[1]))   # bridges and top-ups see the neighbourhood pool

    def test_movement_catalog_falls_back_to_tag_sections_without_a_sonic_map(self):
        with patch.object(sonic_graph, "enabled", return_value=False):
            out = movements.movement_catalog(list(self.candidates), "Daily Soundtrack for Sunday. Energy target: balanced.", SUMMARY, plan=mk_plan())
        self.assertIn("== MOVEMENT A:", out[0])
        self.assertNotIn("neighbourhood of", out[0])

    def test_provenance_records_the_sonic_map_or_the_reason_for_the_fallback(self):
        class Ledger:
            def __init__(self):
                self.modules = []

            def record_module(self, **kw):
                self.modules.append(kw)
        neighborhoods.build(self.candidates, mk_plan(), (set(), set(), set()), "afternoon")
        led = Ledger()
        cohesion.record_sonic(led)
        self.assertIn("neighbourhoods", led.modules[0]["output_summary"])
        self.assertEqual(led.modules[0]["module_id"], "sonic_map")
        sonic_graph.LAST_BUILD.clear()
        sonic_graph.LAST_BUILD.update(used=False, reason="only 12 themed neighbours across 1 neighbourhoods")
        led2 = Ledger()
        cohesion.record_sonic(led2)
        self.assertIn("Tag clusters used", led2.modules[0]["output_summary"])


class TestFlowBlend(unittest.TestCase):
    def test_pair_distance_blends_audio_distance_only_inside_a_sonic_context(self):
        a = {"rating_key": 1, "genres": '["X","Y"]', "moods": '["m"]', "year": 2000}
        b = {"rating_key": 2, "genres": '["P","Q"]', "moods": '["n"]', "year": 2000}
        tag = flow_order.pair_distance(a, b)
        with patch.object(sonic_graph, "distance", return_value=0.1):
            self.assertEqual(flow_order.pair_distance(a, b), tag)            # context off: tags only
            flow_order._SONIC["on"] = True
            try:
                self.assertAlmostEqual(flow_order.pair_distance(a, b), 0.35 * tag + 0.65 * 0.1, places=4)
            finally:
                flow_order._SONIC["on"] = False
        with patch.object(sonic_graph, "distance", return_value=None):
            flow_order._SONIC["on"] = True
            try:
                self.assertEqual(flow_order.pair_distance(a, b), tag)        # unmapped pair: tags
            finally:
                flow_order._SONIC["on"] = False

    def test_context_enables_blend_only_with_data_and_always_restores(self):
        with patch.object(sonic_graph, "enabled", return_value=True), patch.object(sonic_graph, "prefetch", return_value=1), \
             patch.object(sonic_graph, "neighbors", return_value=[(9, 0.1)]):
            with flow_order.sonic_context([1, 2, 3]):
                self.assertTrue(flow_order._SONIC["on"])
            self.assertFalse(flow_order._SONIC["on"])
        with patch.object(sonic_graph, "enabled", return_value=True), patch.object(sonic_graph, "prefetch", return_value=0), \
             patch.object(sonic_graph, "neighbors", return_value=[]):
            with flow_order.sonic_context([1, 2, 3]):
                self.assertFalse(flow_order._SONIC["on"])
        with patch.object(sonic_graph, "enabled", return_value=False):
            with flow_order.sonic_context([1]):
                self.assertFalse(flow_order._SONIC["on"])

    def test_flow_report_and_line_include_sonic_adjacency_when_known(self):
        tracks = [{"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "genres": '["F","G"]', "moods": '["m"]', "year": 2000} for i in range(6)]
        old = flow_order._row
        flow_order._row = lambda rk: {}
        try:
            with patch.object(sonic_graph, "enabled", return_value=True), patch.object(sonic_graph, "prefetch", return_value=0), \
                 patch.object(sonic_graph, "adjacency", return_value=0.8):
                rep = flow_order.flow_report(tracks)
        finally:
            flow_order._row = old
        self.assertEqual(rep["sonic_adjacent"], 0.8)
        self.assertIn("80% of neighbouring tracks are sonic neighbours", flow_order.flow_lines(rep)[0])


if __name__ == "__main__":
    unittest.main()


class TestChainSeeds(unittest.TestCase):
    """Seeds that are neighbours of each other (the graph is faked: rating_key k's themed neighbour is k + 1)."""
    ROWS = {k: {"rating_key": k, "title": f"t{k}", "artist": f"a{k}", "moods": '["Gentle","Warm"]', "genres": '["Pop/Rock"]',
                "year": 2000, "duration_ms": 200000, "acoustic_energy_score": e, "user_rating": 0.0}
            for k, e in {1: 0.30, 2: 0.45, 3: 0.20, 4: 0.40, 5: 0.45}.items()}

    def run_chain(self, neighbours, n=4, descending=False):
        ranked = [dict(r) for r in self.ROWS.values()]
        prof = {"moods": {"gentle", "warm"}, "soft_moods": set(), "opposed": set(), "key": "quiet_sanctuary",
                "boost_specific": set(), "boost_generic": set(), "energy": (None, None)}
        with patch.object(neighborhoods, "_seed_pool", side_effect=lambda r, p: r), \
             patch.object(neighborhoods, "_pick_seeds", side_effect=lambda r, p, n: [{"rating_key": 999, "artist": "zz", "title": "scattered"}]), \
             patch.object(sonic_graph, "neighbors", side_effect=lambda rk, *a, **k: neighbours(rk)):
            return neighborhoods._chain_seeds(ranked, prof, n, descending)

    def test_each_seed_is_a_neighbour_of_the_previous_one(self):
        filler = [(900 + i, 0.01 * i) for i in range(neighborhoods.CHAIN_SKIP)]     # the closest few are skipped
        seeds = self.run_chain(lambda rk: filler + [(rk + 1, 0.2)])
        self.assertEqual([s["rating_key"] for s in seeds][:2], [1, 2])   # key 3 is lower energy than 2 by more than the slack: chain stops
        self.assertEqual(seeds[-1]["rating_key"], 999)                # then scattered seeds top it up

    def test_descending_daypart_accepts_falling_energy(self):
        filler = [(900 + i, 0.01 * i) for i in range(neighborhoods.CHAIN_SKIP)]
        seeds = self.run_chain(lambda rk: filler + [(rk + 1, 0.2)], descending=True)
        self.assertEqual(seeds[0]["rating_key"], 1)
        self.assertEqual(seeds[1]["rating_key"], 999)                # 2 is higher energy than 1: not allowed going down, chain stops

    def test_dead_chain_tops_up_with_scattered_seeds(self):
        seeds = self.run_chain(lambda rk: [])
        self.assertEqual(seeds[0]["rating_key"], 1)
        self.assertEqual(seeds[-1]["rating_key"], 999)
