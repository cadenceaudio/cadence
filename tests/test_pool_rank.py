"""Pool ranking: on-theme tracks first, unknown energy is neutral, only pulse prompts are re-ranked."""
import random
import unittest

from dj import pool_rank

PULSE = "Daily Soundtrack for Sunday. Vibe Archetype: Quiet Sanctuary — x. Energy target: balanced."
SUMMARY = {"archetype_key": "quiet_sanctuary"}
TAX = {"moods": ["autumnal"], "boost_terms": ["indie folk", "pop/rock"], "energy_min": 0.35, "energy_max": 0.75}


def trk(i, moods, genres='["Pop/Rock"]', energy=0.5, year=2005):
    return {"rating_key": i, "title": f"t{i}", "artist": f"a{i}", "moods": moods, "genres": genres,
            "acoustic_energy_score": energy, "year": year}


class TestPoolRank(unittest.TestCase):
    def pool(self, n_calm=40, n_loud=400):
        calm = [trk(i, '["Gentle","Intimate","Dreamy"]') for i in range(n_calm)]
        loud = [trk(1000 + i, '["Boisterous","Ecstatic","Energetic"]') for i in range(n_loud)]
        mixed = calm + loud
        random.Random(3).shuffle(mixed)
        return mixed

    def test_calm_tracks_fill_the_shortlist_and_opposed_moods_sink(self):
        out, notes = pool_rank.rank_pool(self.pool(), SUMMARY, TAX, PULSE, keep=60, rng=random.Random(1))
        self.assertEqual(len(out), 60)
        calm_kept = sum(1 for t in out if t["rating_key"] < 1000)
        self.assertEqual(calm_kept, 40)  # every on-theme track makes the cut
        self.assertTrue(notes and "Ranked 440" in notes[0])

    def test_exploration_slice_present_and_small(self):
        out, _ = pool_rank.rank_pool(self.pool(n_calm=200, n_loud=300), SUMMARY, TAX, PULSE, keep=100, explore_share=0.2, rng=random.Random(2))
        self.assertEqual(len(out), 100)
        self.assertGreaterEqual(sum(1 for t in out if t["rating_key"] >= 1000), 1)

    def test_placeholder_energy_is_neutral_not_penalised(self):
        prof = pool_rank.target_profile(SUMMARY, TAX)
        unknown = pool_rank.score_track(trk(1, '["Gentle"]', energy=0.5), prof)
        in_band = pool_rank.score_track(trk(2, '["Gentle"]', energy=0.6), prof)
        too_loud = pool_rank.score_track(trk(3, '["Gentle"]', energy=0.95), prof)
        self.assertGreater(in_band, unknown)
        self.assertGreater(unknown, too_loud)

    def test_generic_top_level_genre_gets_almost_no_boost(self):
        prof = pool_rank.target_profile(SUMMARY, TAX)
        generic = pool_rank.score_track(trk(1, "[]", genres='["Pop/Rock"]'), prof)
        specific = pool_rank.score_track(trk(2, "[]", genres='["Indie Folk"]'), prof)
        self.assertGreater(specific, generic + 0.5)

    def test_non_pulse_prompts_and_small_pools_pass_through(self):
        pool = self.pool()
        self.assertEqual(pool_rank.rank_pool(pool, SUMMARY, TAX, "make me a rock playlist", keep=60), (pool, []))
        small = pool[:50]
        self.assertEqual(pool_rank.rank_pool(small, SUMMARY, TAX, PULSE, keep=60), (small, []))

    def test_compilation_year_ignored(self):
        # Normal track returns year
        normal = {"title": "Song", "album": "Studio Album", "year": 2010}
        self.assertEqual(pool_rank._year(normal), 2010)

        # Release format compilation ignored
        comp_fmt = {"title": "Song", "album": "Studio Album", "release_format": "compilation", "year": 2010}
        self.assertIsNone(pool_rank._year(comp_fmt))

        # Album title compilation keywords ignored
        for title in ("The Best of Daft Punk", "Greatest Hits 1990-2000", "Collection Vol 1", "Anthology", "Essential Singles"):
            t = {"title": "Song", "album": title, "year": 2020}
            self.assertIsNone(pool_rank._year(t), f"Failed to ignore year for album: {title}")

    def test_artist_soft_recency_damping_decay(self):
        now = 1_700_000_000.0
        # Profile with Daft Punk played 0 days ago (full penalty), Air played 10.5 days ago (half penalty),
        # Phoenix played 21 days ago (zero penalty), and Justice bypassed
        last_used = {
            "daftpunk": {"ts": now, "display": "Daft Punk"},
            "air": {"ts": now - 10.5 * 86400, "display": "Air"},
            "phoenix": {"ts": now - 21.0 * 86400, "display": "Phoenix"},
            "justice": {"ts": now, "display": "Justice"},
        }
        prof = pool_rank.target_profile(
            SUMMARY, TAX, artist_last_used=last_used, cooldown_days=21, now=now
        )
        prof["bypass_artists"] = {"justice"}

        t_fresh = {"artist": "Fresh Artist", "moods": '["Gentle"]', "genres": '["Indie Folk"]', "acoustic_energy_score": 0.5}
        t_dp = {"artist": "Daft Punk", "moods": '["Gentle"]', "genres": '["Indie Folk"]', "acoustic_energy_score": 0.5}
        t_air = {"artist": "Air", "moods": '["Gentle"]', "genres": '["Indie Folk"]', "acoustic_energy_score": 0.5}
        t_phx = {"artist": "Phoenix", "moods": '["Gentle"]', "genres": '["Indie Folk"]', "acoustic_energy_score": 0.5}
        t_just = {"artist": "Justice", "moods": '["Gentle"]', "genres": '["Indie Folk"]', "acoustic_energy_score": 0.5}

        s_fresh = pool_rank.score_track(t_fresh, prof)
        s_dp = pool_rank.score_track(t_dp, prof)
        s_air = pool_rank.score_track(t_air, prof)
        s_phx = pool_rank.score_track(t_phx, prof)
        s_just = pool_rank.score_track(t_just, prof)

        # Fresh artist has no penalty
        # Daft Punk played 0s ago has max penalty ~2.0
        self.assertAlmostEqual(s_fresh - s_dp, 2.0, places=2)
        # Air played 10.5 days ago has half penalty ~1.0
        self.assertAlmostEqual(s_fresh - s_air, 1.0, places=2)
        # Phoenix played 21 days ago has 0.0 penalty
        self.assertAlmostEqual(s_fresh, s_phx, places=2)
        # Justice is bypassed: zero penalty
        self.assertAlmostEqual(s_fresh, s_just, places=2)

    def test_archetype_clashing_styles_penalized(self):
        ignition_prof = pool_rank.target_profile(
            {"archetype_key": "kinetic_ignition"},
            {"energy_min": 0.65, "energy_max": 0.90},
        )
        t_indie = {"title": "Indie Track", "artist": "Editors", "moods": '["Energetic"]', "genres": '["Indie Rock"]', "acoustic_energy_score": 0.75}
        t_rap = {"title": "Rap Track", "artist": "OutKast", "moods": '["Energetic"]', "genres": '["Hip-Hop", "Rap"]', "acoustic_energy_score": 0.75}

        s_indie = pool_rank.score_track(t_indie, ignition_prof)
        s_rap = pool_rank.score_track(t_rap, ignition_prof)
        self.assertGreater(s_indie, s_rap + 2.5, "Clashing hip-hop/rap style should receive a significant rank penalty for Kinetic Ignition")


if __name__ == "__main__":
    unittest.main()
