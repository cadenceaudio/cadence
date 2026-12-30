"""Flow ordering, outlier repair, flow score and movement clustering (library rows are faked; no DB, no network)."""
import random
import unittest

from dj import flow_order, movements


def row(i, genres, moods, year, energy=0.6, loud=-12.0, dur=200000, artist=None):
    return {"rating_key": i, "title": f"t{i}", "artist": artist or f"a{i}", "genres": genres, "moods": moods,
            "year": year, "acoustic_energy_score": energy, "loudness_lufs": loud, "duration_ms": dur}


FAMILIES = [
    ('["Pop/Rock","Dream Pop"]', '["Dreamy","Gentle"]', 2015),
    ('["Electronic","Downtempo"]', '["Atmospheric","Hypnotic"]', 2008),
    ('["R&B","Neo-Soul"]', '["Warm","Sensual"]', 2003),
    ('["Pop/Rock","Soft Rock"]', '["Sweet","Calm/Peaceful"]', 1975),
]
ROWS = {}
for f, (g, m, y) in enumerate(FAMILIES):
    for k in range(30):
        i = f * 100 + k
        ROWS[i] = row(i, g, m, y + (k % 3))


def tr(i):
    return {"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "phase": "flow", "duration_ms": 200000}


class FlowBase(unittest.TestCase):
    def setUp(self):
        self._old = flow_order._row
        flow_order._row = lambda rk: ROWS.get(int(rk), {})
        self.addCleanup(lambda: setattr(flow_order, "_row", self._old))


class TestFlowOrder(FlowBase):
    def test_distance_generic_genre_alone_is_not_similarity(self):
        a = row(1, '["Pop/Rock"]', "[]", 2000)
        b = row(2, '["Pop/Rock"]', "[]", 2000)
        c = row(3, '["Pop/Rock","Dream Pop"]', "[]", 2000)
        d = row(4, '["Pop/Rock","Dream Pop"]', "[]", 2000)
        self.assertGreater(flow_order.pair_distance(c, d), -1)
        self.assertEqual(flow_order.pair_distance(c, d), 0.0)
        self.assertEqual(flow_order.pair_distance(a, b), 0.0)  # same generic-only tags: nothing to distinguish
        self.assertGreater(flow_order.pair_distance(a, row(5, '["Electronic","House"]', "[]", 2000)), 0.2)

    def test_missing_components_are_skipped_not_zeroed(self):
        a = {"rating_key": 1, "genres": '["Jazz","Bebop"]'}
        b = {"rating_key": 2, "genres": '["Electronic","House"]'}
        self.assertEqual(flow_order.pair_distance(a, b), 1.0)
        self.assertEqual(flow_order.pair_distance({}, {}), 0.5)

    def test_reorder_lowers_mean_step_keeps_opener_set_and_bridges(self):
        keys = [f * 100 + k for f in range(4) for k in range(10)]  # 40 tracks, 10 per family
        random.Random(5).shuffle(keys)
        tracks = [tr(k) for k in keys]
        tracks.insert(20, {**tr(999), "is_sonic_bridge": True})
        before = flow_order.flow_report([t for t in tracks])  # bridge has no row: neutral
        out = flow_order.reorder_for_flow(tracks)
        self.assertEqual(out[0]["rating_key"], tracks[0]["rating_key"])
        self.assertEqual(out[20]["rating_key"], 999)
        self.assertEqual(sorted(t["rating_key"] for t in out), sorted(t["rating_key"] for t in tracks))
        self.assertLess(flow_order.flow_report(out)["mean_step"], before["mean_step"])

    def test_short_lists_and_errors_pass_through(self):
        few = [tr(1), tr(2), tr(3)]
        self.assertEqual(flow_order.reorder_for_flow(few), few)

    def test_repair_swaps_a_misfit_for_a_closer_shortlist_track(self):
        calm = [tr(k) for k in range(12)]           # dream-pop family
        calm[6] = tr(100)                            # electronic outlier in the middle
        pool = {k for k in range(12, 24)} | {100}
        out = flow_order.repair_outliers(calm, pool)
        self.assertNotEqual(out[6]["rating_key"], 100)
        self.assertLess(out[6]["rating_key"], 24)
        self.assertIn("Flow swap", out[6]["reason"])
        self.assertEqual(out[0]["rating_key"], calm[0]["rating_key"])

    def test_repair_never_repeats_an_artist_or_swaps_without_a_pool(self):
        calm = [tr(k) for k in range(12)]
        calm[6] = tr(100)
        self.assertEqual(flow_order.repair_outliers(calm, None), calm)
        saved = ROWS[12]
        self.addCleanup(lambda: ROWS.__setitem__(12, saved))
        ROWS[12] = {**ROWS[12], "artist": "a3"}      # only candidate shares an artist with track 3
        out = flow_order.repair_outliers(calm, {12})
        self.assertEqual(out[6]["rating_key"], 100)

    def test_flow_report_counts_jumps_and_names_worst_transitions(self):
        seq = [tr(0), tr(1), tr(2), tr(100), tr(101), tr(200)]
        rep = flow_order.flow_report([{**t, "title": t["title"]} for t in seq])
        self.assertEqual(rep["transitions"], 5)
        self.assertGreaterEqual(rep["jumps"], 2)
        self.assertEqual(len(rep["worst"]), 2)
        summary, details = flow_order.flow_lines(rep)
        self.assertIn("smooth", summary)
        self.assertTrue(details[0].startswith("Roughest transition"))
        self.assertEqual(flow_order.flow_lines({}), ("", []))


class TestArtistSpacing(FlowBase):
    def test_reorder_and_repair_never_put_the_same_artist_closer_than_the_gap(self):
        rows = {}
        for n in range(30):  # one tight family, six artists cycling every 6 tracks
            rows[500 + n] = row(500 + n, '["Pop/Rock","Dream Pop"]', '["Dreamy"]', 2010, artist=f"x{n % 6}")
        ROWS.update(rows)
        self.addCleanup(lambda: [ROWS.pop(k, None) for k in rows])
        tracks = [{**tr(500 + n), "artist": f"x{n % 6}"} for n in range(30)]
        out = flow_order.reorder_for_flow(tracks, {500 + n for n in range(30)})
        names = [t["artist"] for t in out]
        gap = flow_order.artist_gap()
        self.assertEqual(flow_order._violations(names, gap), 0, names)
        self.assertEqual(sorted(t["rating_key"] for t in out), sorted(t["rating_key"] for t in tracks))

    def test_a_reorder_that_would_break_spacing_is_discarded(self):
        orig = [{**tr(500 + n), "artist": f"x{n % 6}"} for n in range(30)]
        self.assertEqual(flow_order._violations([t["artist"] for t in orig], 5), 0)
        self.assertEqual(flow_order._violations(["a", "b", "a"], 3), 1)
        self.assertEqual(flow_order._violations(["a", "b", "c", "a"], 3), 0)


class TestMovements(FlowBase):
    def pool(self):
        cands = [dict(ROWS[i]) for i in ROWS]
        random.Random(2).shuffle(cands)
        return cands

    def test_sections_group_by_sound_and_cover_every_candidate(self):
        secs = movements.cluster_movements(self.pool(), k=4, daypart="morning")
        self.assertEqual(sorted(t["rating_key"] for s in secs for t in s), sorted(ROWS))
        self.assertGreaterEqual(len(secs), 2)
        for s in secs:  # every section is dominated by one family
            fam = [t["rating_key"] // 100 for t in s]
            self.assertGreaterEqual(max(fam.count(f) for f in set(fam)) / len(fam), 0.7)

    def test_order_ascends_by_energy_in_the_morning_and_descends_at_night(self):
        for k, t in ROWS.items():
            ROWS[k] = {**t, "acoustic_energy_score": 0.3 + 0.1 * (k // 100)}
        up = movements.cluster_movements(self.pool(), k=4, daypart="morning")
        down = movements.cluster_movements(self.pool(), k=4, daypart="night")
        e = lambda secs: [sum(t["acoustic_energy_score"] for t in s) / len(s) for s in secs]  # noqa: E731
        self.assertEqual(e(up), sorted(e(up)))
        self.assertEqual(e(down), sorted(e(down), reverse=True))

    def test_catalog_only_for_pulse_prompts_with_enough_candidates(self):
        pulse = "Daily Soundtrack for Sunday. Energy target: balanced."
        self.assertIsNone(movements.movement_catalog(self.pool(), "make me a rock playlist"))
        self.assertIsNone(movements.movement_catalog(self.pool()[:10], pulse))
        text, lookup = movements.movement_catalog(self.pool(), pulse)
        self.assertIn("== MOVEMENT A", text)
        self.assertIn("MOVEMENT B", text)
        self.assertEqual(set(lookup), set(ROWS))


    def test_order_sections_for_smooth_handoff_minimizes_boundary_distance(self):
        # Create 3 sections with distinct genres
        # sec_a: Indie Rock (0.60 energy)
        # sec_b: Electronic / Synthpop (0.65 energy) - closer to Indie Rock than Gospel
        # sec_c: Gospel (0.63 energy) - far from Indie Rock
        sec_a = [
            {"rating_key": 1, "title": "A1", "artist": "Band A", "genres": '["Indie Rock"]', "moods": '["Energetic"]', "acoustic_energy_score": 0.60, "year": 2015},
            {"rating_key": 2, "title": "A2", "artist": "Band B", "genres": '["Indie Rock"]', "moods": '["Energetic"]', "acoustic_energy_score": 0.60, "year": 2016},
        ]
        sec_b = [
            {"rating_key": 3, "title": "B1", "artist": "Synth C", "genres": '["Electronic", "Synthpop"]', "moods": '["Energetic"]', "acoustic_energy_score": 0.65, "year": 2018},
            {"rating_key": 4, "title": "B2", "artist": "Synth D", "genres": '["Electronic", "Synthpop"]', "moods": '["Energetic"]', "acoustic_energy_score": 0.65, "year": 2019},
        ]
        sec_c = [
            {"rating_key": 5, "title": "C1", "artist": "Gospel E", "genres": '["Gospel", "Traditional"]', "moods": '["Lively"]', "acoustic_energy_score": 0.63, "year": 1960},
            {"rating_key": 6, "title": "C2", "artist": "Gospel F", "genres": '["Gospel", "Traditional"]', "moods": '["Lively"]', "acoustic_energy_score": 0.63, "year": 1962},
        ]
        ordered = movements.order_sections_for_smooth_handoff([sec_a, sec_c, sec_b], descending=False)
        # sec_a and sec_b should be adjacent rather than sec_a adjacent to sec_c
        a_idx = ordered.index(sec_a)
        b_idx = ordered.index(sec_b)
        self.assertEqual(abs(a_idx - b_idx), 1, "Indie Rock and Electronic should be placed adjacent for smooth handoff")


if __name__ == "__main__":
    unittest.main()
