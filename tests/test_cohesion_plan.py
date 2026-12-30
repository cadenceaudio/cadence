"""Cohesion plan for every curation: kinds, levels, plan-aware ranking/sections, phase windows, discovery exemption."""
import random
import unittest
from unittest.mock import patch

from dj import cohesion, flow_order, movements, pool_rank, sonic_bridge

PULSE = "Daily Soundtrack for Sunday. Vibe Archetype: Quiet Sanctuary — x. Energy target: balanced."
MANUAL_TAX = {"moods": ["mellow", "dreamy"], "genres": ["dream pop"], "styles": [], "energy_max": 0.6}


def mk_plan(prompt="chill dream pop for a rainy evening", tax=None, mode="balanced", minutes=60, routine=None, level="balanced"):
    with patch.object(cohesion, "get_config", return_value=level):
        return cohesion.plan(prompt, {}, MANUAL_TAX if tax is None else tax, "manual_dj", mode, minutes, routine)


class TestPlanKinds(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(mk_plan(PULSE).kind, "pulse")
        self.assertEqual(mk_plan().kind, "manual")
        self.assertEqual(mk_plan("Heavy lifting leg day, strong drive", {"energy_min": 0.7}, routine="Leg Day").kind, "workout")
        keyword = mk_plan("songs with a colour in the title", {})
        self.assertEqual(keyword.kind, "keyword")
        self.assertFalse(keyword.enabled)
        self.assertIsNone(keyword.flow_plan)
        self.assertEqual(keyword.prompt_rule, "")

    def test_prompt_rule_only_for_typed_prompts(self):
        self.assertIn("COHESION", mk_plan().prompt_rule)
        self.assertEqual(mk_plan(PULSE).prompt_rule, "")


class TestLevels(unittest.TestCase):
    def test_levels_scale_shortlist_with_playlist_length_and_strictness(self):
        loose, bal, tight = (mk_plan(level=l, minutes=180) for l in ("loose", "balanced", "tight"))
        self.assertGreater(loose.keep, bal.keep)
        self.assertGreater(bal.keep, tight.keep)
        self.assertEqual((loose.movements, bal.movements, tight.movements), (3, 4, 4))
        self.assertLess(loose.explore, 0.5)
        self.assertGreater(loose.explore, bal.explore)
        self.assertGreater(bal.explore, tight.explore)
        self.assertGreater(mk_plan(minutes=180).keep, mk_plan(minutes=45).keep)
        self.assertGreaterEqual(mk_plan(minutes=15, level="tight").keep, cohesion.MIN_SHORTLIST)
        self.assertLessEqual(mk_plan(minutes=600, level="loose").keep, cohesion.MAX_SHORTLIST)

    def test_balanced_three_hour_daily_mix_is_about_double_the_old_250(self):
        self.assertGreaterEqual(mk_plan(minutes=180).keep, 400)
        self.assertEqual(mk_plan(minutes=15).keep, cohesion.MIN_SHORTLIST)  # short playlists still get a workable shortlist

    def test_invalid_setting_falls_back_to_balanced(self):
        self.assertEqual(mk_plan(level="extreme").level, "balanced")

    def test_discovery_and_deep_cuts_widen_the_exploratory_share(self):
        base = mk_plan().explore
        self.assertAlmostEqual(mk_plan(mode="discovery").explore, base + cohesion.DISCOVERY_EXPLORE_BONUS)
        self.assertAlmostEqual(mk_plan(mode="deep_cuts").explore, base + cohesion.DISCOVERY_EXPLORE_BONUS)


def trk(i, moods, genres='["Dream Pop"]', energy=0.4, year=2010):
    return {"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "moods": moods, "genres": genres,
            "acoustic_energy_score": energy, "year": year, "duration_ms": 200000}


class TestLocalPlan(unittest.TestCase):
    def test_local_generators_always_get_an_enabled_plan(self):
        with patch.object(cohesion, "get_config", return_value="balanced"):
            self.assertEqual(cohesion.local_plan("songs with a colour in the title", 45).kind, "manual")
            self.assertEqual(cohesion.local_plan("Heavy lifting leg day", 45, "Leg Day").kind, "workout")
        self.assertTrue(cohesion.local_plan("anything", 30).enabled)


class TestPlanAwareRankingAndSections(unittest.TestCase):
    def pool(self):
        rows = [trk(i, '["Mellow","Dreamy"]') for i in range(60)] + [trk(1000 + i, '["Aggressive","Intense"]', '["Metal"]', 0.9) for i in range(600)]
        random.Random(4).shuffle(rows)
        return rows

    def test_typed_prompt_is_ranked_toward_the_moods_and_genres_it_names(self):
        plan = mk_plan(minutes=20, level="tight")  # keep clamps to 200
        out, notes = pool_rank.rank_pool(self.pool(), {}, MANUAL_TAX, "chill dream pop", plan=plan, rng=random.Random(1))
        self.assertEqual(len(out), plan.keep)
        self.assertEqual(sum(1 for t in out if t["rating_key"] < 1000), 60)
        self.assertIn("Ranked", notes[0])

    def test_keyword_prompts_pass_through_untouched(self):
        pool = self.pool()
        plan = mk_plan("songs with a colour in the title", {})
        self.assertEqual(pool_rank.rank_pool(pool, {}, {}, "songs with a colour in the title", plan=plan), (pool, []))
        self.assertIsNone(movements.movement_catalog(pool, "songs with a colour in the title", plan=plan))

    def test_typed_prompt_gets_movement_sections_and_workouts_get_energy_ordered_sections(self):
        pool = self.pool()[:200]
        text, lookup = movements.movement_catalog(pool, "chill dream pop", plan=mk_plan())
        self.assertIn("== MOVEMENT A", text)
        self.assertEqual(set(lookup), {t["rating_key"] for t in pool})
        wtext, _ = movements.movement_catalog(pool, "leg day", plan=mk_plan("Heavy lifting leg day", {"energy_min": 0.7}, routine="Leg Day"))
        self.assertIn("== SECTION A", wtext)
        self.assertIn("lower to higher energy", wtext)
        self.assertLessEqual(wtext.count("== SECTION"), 3)


class TestPhaseWindowsAndDiscovery(unittest.TestCase):
    def setUp(self):
        self.rows = {}
        for i in range(40):
            fam = i // 10
            self.rows[i] = {"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "genres": f'["F{fam}","G{fam}"]',
                            "moods": f'["m{fam}"]', "year": 2000 + fam * 8, "duration_ms": 200000}
        for i in range(100, 110):  # spare family-0 tracks for swaps
            self.rows[i] = {**self.rows[i - 100], "rating_key": i, "artist": f"a{i}"}
        old = flow_order._row
        flow_order._row = lambda rk: self.rows.get(int(rk), {})
        self.addCleanup(lambda: setattr(flow_order, "_row", old))

    def tracks(self, phases):
        keys = list(range(40))
        random.Random(8).shuffle(keys)
        return [{"rating_key": k, "title": f"t{k}", "artist": f"a{k}", "phase": phases(n), "duration_ms": 200000} for n, k in enumerate(keys)]

    def test_reorder_never_crosses_a_real_phase_boundary(self):
        tracks = self.tracks(lambda n: "warmup" if n < 12 else "peak")
        out = flow_order.reorder_for_flow(tracks, plan=mk_plan())
        self.assertEqual({t["rating_key"] for t in out[:12]}, {t["rating_key"] for t in tracks[:12]})
        self.assertEqual({t["rating_key"] for t in out[12:]}, {t["rating_key"] for t in tracks[12:]})
        self.assertEqual(out[0], tracks[0])

    def test_without_phases_movements_follow_the_plan(self):
        self.assertEqual(len(flow_order._windows([{"phase": "flow"}] * 40, 4)), 4)
        self.assertEqual(len(flow_order._windows([{"phase": "flow"}] * 40, 3)), 3)

    def test_tiny_phase_runs_merge_into_a_neighbour(self):
        phases = ["intro"] * 2 + ["flow"] * 30 + ["outro"] * 2
        wins = flow_order._windows([{"phase": p} for p in phases], 4)
        self.assertEqual(sum(len(w) for w in wins), 34)
        self.assertTrue(all(len(w) >= 3 for w in wins))

    def test_discovery_phase_tracks_are_never_swapped_out(self):
        base = [{"rating_key": k, "title": f"t{k}", "artist": f"a{k}", "phase": "flow", "duration_ms": 200000} for k in range(10)]
        base[5] = {"rating_key": 30, "title": "t30", "artist": "a30", "phase": "discovery", "duration_ms": 200000}  # off-family surprise
        out = flow_order.repair_outliers(base, set(range(100, 110)))
        self.assertEqual(out[5]["rating_key"], 30)
        base[5] = {**base[5], "phase": "flow"}
        self.assertNotEqual(flow_order.repair_outliers(base, set(range(100, 110)))[5]["rating_key"], 30)


class TestBridgeToggleNeverReorders(unittest.TestCase):
    def test_apply_sonic_bridges_only_reorders_when_generation_passes_a_flow_plan(self):
        rows = {i: {"rating_key": i, "genres": f'["F{i % 3}","G{i % 3}"]', "moods": f'["m{i % 3}"]', "year": 2000 + (i % 3) * 9} for i in range(30)}
        old = flow_order._row
        flow_order._row = lambda rk: rows.get(int(rk), {})
        self.addCleanup(lambda: setattr(flow_order, "_row", old))
        tracks = [{"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "phase": "flow", "duration_ms": 200000} for i in range(30)]
        args = (tracks, 6_000_000, 3_600_000, set(range(30)), set())
        kept, _ = sonic_bridge.apply_sonic_bridges(*args, sonic_bridge_mode="off", origin="daily_pulse")
        self.assertEqual([t["rating_key"] for t in kept], list(range(30)))  # review-window toggle path: order untouched
        moved, _ = sonic_bridge.apply_sonic_bridges(*args, sonic_bridge_mode="off", origin="manual_dj", flow=mk_plan())
        self.assertEqual(sorted(t["rating_key"] for t in moved), list(range(30)))
        self.assertNotEqual([t["rating_key"] for t in moved], list(range(30)))


class TestFlowProvenance(unittest.TestCase):
    def test_record_flow_writes_a_flow_module_for_any_origin(self):
        class Ledger:
            modules = []

            def record_module(self, **kw):
                self.modules.append(kw)

        rows = {i: {"rating_key": i, "genres": '["Dream Pop"]', "moods": '["Mellow"]', "year": 2010} for i in range(6)}
        old = flow_order._row
        flow_order._row = lambda rk: rows.get(int(rk), {})
        try:
            ledger = Ledger()
            tracks = [{"rating_key": i, "title": f"t{i}", "artist": f"a{i}"} for i in range(6)]
            cohesion.record_flow(ledger, tracks, mk_plan())
        finally:
            flow_order._row = old
        flow = next(m for m in ledger.modules if m["module_id"] == "flow")
        self.assertIn("sonic_map", [m["module_id"] for m in ledger.modules])
        self.assertIn("Flow:", flow["output_summary"])
        self.assertIn("Cohesion: balanced", flow["input_summary"])


if __name__ == "__main__":
    unittest.main()
