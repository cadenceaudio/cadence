#!/usr/bin/env python3
"""Daily Pulse candidate pool: exclusions, tier energy, pool floor, soft season hints, rotation."""
import json
import os
import random
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import library_db
from dj import pool_plan
from dj.candidates import extract_musical_taxonomy_from_prompt
from pulse.classifier import classify_vibe_archetype

# Shape of a real composed pulse prompt (Sunday, autumn, quiet archetype, balanced tier, exclusions set).
PULSE_PROMPT = (
    "Daily Soundtrack for Sunday (Nov 08, 2026). Time of day: Morning session. "
    "Atmosphere: Chilly autumn morning (44°F, clear) inviting warm analog warmth, rich vocals, and cozy textures. "
    "Vibe Archetype: Quiet Sanctuary — Quiet Sanctuary: soulful folk, orchestral acoustic textures, comforting harmonic resonance, serene space. "
    "Day Mood: Reflective, restorative, warm resonance, and comforting harmonic journey. "
    "Energy target: balanced — progressive listening arc. "
    "Strict exclusions: Absolutely no christmas, holiday."
)

GENRES = {  # genre -> share of library
    "Rock": 0.22, "Electronic": 0.18, "Jazz": 0.12, "Hip-Hop": 0.12, "Soul": 0.10,
    "Folk": 0.10, "Ambient": 0.08, "Classical": 0.04, "Christmas": 0.04,
}


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


def build_library(path, n=3000):
    rng = random.Random(7)
    names = list(GENRES)
    weights = [GENRES[g] for g in names]
    rows = []
    for i in range(n):
        g = rng.choices(names, weights)[0]
        rows.append({
            "rating_key": i + 1, "title": f"Song {i}", "artist": f"Artist {i % 400}", "album": f"Album {i % 300}",
            "year": 1990 + i % 35, "duration_ms": 200000, "genres": json.dumps([g]),
            "styles": json.dumps(["Indie Folk"] if g == "Folk" else []),
            "moods": json.dumps(rng.sample(["Warm", "Reflective", "Bright", "Dark", "Calm/Peaceful"], 2)),
            "acoustic_energy_score": round(rng.uniform(0.1, 0.95), 2),
            "is_holiday": 1 if g == "Christmas" else 0,
        })
    library_db.upsert_tracks_batch(rows, db_path=path)


class TestPoolPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.db = os.path.join(cls.tmp.name, "lib.sqlite")
        build_library(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def extract(self, text):
        return extract_musical_taxonomy_from_prompt(text, db_path=self.db)

    def test_search_text_drops_exclusions_and_archetype_names(self):
        text = pool_plan.search_text(PULSE_PROMPT)
        self.assertNotIn("Strict exclusions", text)
        self.assertNotIn("christmas", text.lower())
        self.assertNotIn("quiet sanctuary", text.lower())
        self.assertNotIn("soulful folk", text.lower())
        self.assertIn("Atmosphere", text)

    def test_exclusions_never_become_wanted_genres_and_holiday_not_applied(self):
        with patch.dict(os.environ, {"EXCLUDED_GENRES": "christmas,holiday"}):
            tax, notes = pool_plan.plan_taxonomy(PULSE_PROMPT, self.extract)
        wanted = [t.lower() for t in tax["genres"] + tax["styles"] + tax["boost_terms"]]
        self.assertFalse(any("christmas" in t or "holiday" in t for t in wanted))
        self.assertNotIn("festive", [m.lower() for m in tax["moods"]])
        self.assertIsNone(tax.get("exclude_holiday"))

    def test_energy_comes_from_tier_not_quiet(self):
        tax = pool_plan.shape_taxonomy(PULSE_PROMPT, self.extract(pool_plan.search_text(PULSE_PROMPT)))[0]
        self.assertEqual((tax["energy_min"], tax["energy_max"]), (0.35, 0.75))
        for tier, expect in (("high", (0.55, None)), ("restorative", (None, 0.55))):
            p = PULSE_PROMPT.replace("Energy target: balanced", f"Energy target: {tier}")
            t = pool_plan.shape_taxonomy(p, self.extract(pool_plan.search_text(p)))[0]
            self.assertEqual((t["energy_min"], t["energy_max"]), expect)
        no_tier = PULSE_PROMPT.replace("Energy target: balanced — progressive listening arc. ", "")
        t = pool_plan.shape_taxonomy(no_tier, self.extract(pool_plan.search_text(no_tier)))[0]
        self.assertEqual((t["energy_min"], t["energy_max"]), (None, None))

    def test_season_styles_become_soft_boost(self):
        raw = self.extract(PULSE_PROMPT)  # unshaped: autumn map hard-filters on folk styles
        self.assertIn("indie folk", [s.lower() for s in raw["styles"]])
        tax = pool_plan.shape_taxonomy(PULSE_PROMPT, raw)[0]
        self.assertNotIn("indie folk", [s.lower() for s in tax["styles"]])
        self.assertIn("indie folk", [s.lower() for s in tax["boost_terms"]])

    def test_archetype_folk_is_soft_boost_not_hard_genre(self):
        tax, _ = pool_plan.plan_taxonomy(PULSE_PROMPT, self.extract)
        self.assertNotIn("folk", [g.lower() for g in tax["genres"]])
        self.assertIn("folk", [t.lower() for t in tax["boost_terms"]])

    def test_todays_prompt_keeps_big_pool_with_little_folk(self):
        with patch.dict(os.environ, {"EXCLUDED_GENRES": "christmas,holiday"}):
            tax, notes = pool_plan.plan_taxonomy(PULSE_PROMPT, self.extract)
            pool, relax = pool_plan.query_with_floor(library_db.query_candidate_pool, dict(
                keywords=tax.get("clean_keywords"), genres=tax["genres"], styles=tax["styles"], moods=tax["moods"],
                energy_min=tax["energy_min"], energy_max=tax["energy_max"], boost_terms=tax["boost_terms"],
                pool_limit=1000, max_per_artist_in_pool=2, db_path=self.db))
        self.assertGreaterEqual(len(pool), 200)
        folk = sum(1 for t in pool if "folk" in (t["genres"] + t["styles"]).lower())
        self.assertLess(folk / len(pool), 0.20, f"folk share {folk}/{len(pool)}")
        self.assertFalse(any("christmas" in t["genres"].lower() for t in pool))

    def test_floor_relaxes_mood_then_energy_and_records(self):
        calls = []

        def fake(**kw):
            calls.append(dict(kw))
            if kw.get("moods"):
                return [{}] * 50
            if kw.get("energy_min") is not None:
                return [{}] * 120
            return [{}] * 400

        pool, notes = pool_plan.query_with_floor(fake, dict(moods=["warm"], energy_min=0.4, energy_max=0.7))
        self.assertEqual(len(pool), 400)
        self.assertEqual(len(notes), 2)
        self.assertIn("mood filter", notes[0])
        self.assertIn("energy limits", notes[1])
        self.assertIsNone(calls[1]["moods"])
        self.assertEqual(calls[1]["energy_min"], 0.4)  # energy kept until moods alone did not help
        ok, none = pool_plan.query_with_floor(lambda **kw: [{}] * 300, dict(moods=["x"]))
        self.assertEqual((len(ok), none), (300, []))

    def test_sunday_rotates_archetypes(self):
        names = {classify_vibe_archetype(dt=datetime(2026, 11, d, 10, 0), weather={"temp_f": 60}).key for d in (1, 8, 15)}
        self.assertEqual(len(names), 3)
        self.assertTrue(names <= {"quiet_sanctuary", "ambient_horizon", "morning_momentum"})

    def test_sonic_query_is_short_description(self):
        q = pool_plan.sonic_query(PULSE_PROMPT)
        self.assertLess(len(q), 230)
        for bad in ("Daily Soundtrack", "Strict exclusions", "christmas", "Quiet Sanctuary"):
            self.assertNotIn(bad, q)
        self.assertIn("autumn", q.lower())

    def test_momentum_terms_keep_only_library_terms(self):
        from pulse import listening_tags
        with patch.object(listening_tags, "artist_tags", side_effect=lambda a, limit=4: ["shoegaze", "seen live", "nonexistent-tag"]):
            self.assertEqual(listening_tags.momentum_terms(["A", "B"], {"shoegaze", "jazz"}), ["shoegaze"])
        prompt = PULSE_PROMPT.replace("Strict", "Recent external listening momentum: incorporate aesthetic cues and subtle affinities from Slowdive, Beach House. Strict")
        self.assertEqual(pool_plan.momentum_artists(prompt), ["Slowdive", "Beach House"])

    def test_compatible_terms_drops_archetype_clashes(self):
        terms = ["hip-hop", "rap", "indie rock", "electronic", "black gospel"]
        # In a high energy tier without archetype, rap is kept
        kept_no_arch, dropped_no_arch = pool_plan.compatible_terms(terms, (0.55, None))
        self.assertIn("rap", kept_no_arch)

        # For kinetic_ignition, rap, hip-hop, and gospel are dropped as archetype clashes
        kept_arch, dropped_arch = pool_plan.compatible_terms(terms, (0.55, None), archetype_key="kinetic_ignition")
        self.assertEqual(kept_arch, ["indie rock", "electronic"])
        self.assertIn("hip-hop", dropped_arch)
        self.assertIn("rap", dropped_arch)
        self.assertIn("black gospel", dropped_arch)

    def test_extract_archetype_key_from_prompt(self):
        prompt = (
            "Daily Soundtrack for Wednesday (Nov 11, 2026). Morning session. "
            "Vibe Archetype: Kinetic Ignition — Kinetic Ignition: driving electronic and energetic indie rock. "
            "Energy target: high."
        )
        self.assertEqual(pool_plan.extract_archetype_key(prompt), "kinetic_ignition")
        self.assertEqual(pool_plan.extract_archetype_key(PULSE_PROMPT), "quiet_sanctuary")


class TestComposeReturnsExclusions(unittest.TestCase):
    @patch("daily_pulse.readiness.get_living_readiness", return_value={"available": True, "readiness": "normal", "sleep_hours": 7.5})
    def test_excluded_genres_returned_separately_and_sunday_has_no_acoustic(self, _bio):
        import daily_pulse
        with patch("pulse.context.EXCLUDED_GENRES", ["christmas", "holiday"]):
            ctx = daily_pulse.compose_daily_pulse_prompt(datetime(2026, 11, 8, 8, 0))
        self.assertEqual(ctx["excluded_genres"], ["christmas", "holiday"])
        self.assertIn("Strict exclusions", ctx["prompt"])
        self.assertNotIn("warm acoustic", ctx["prompt"].lower())
        self.assertNotIn("acoustic and melodic", ctx["prompt"].lower())

    def test_pulse_boilerplate_soundtrack_and_signals_do_not_leak_genres(self):
        prompt = (
            "Daily Soundtrack for Saturday (Dec 19, 2026). Time of day: Morning session. "
            "Atmosphere: Chilly autumn morning (31°F, mainly clear) inviting warm analog warmth. "
            "Vibe Archetype: Analog Warmth — Analog Warmth: rich acoustic resonance. "
            "Energy target: balanced — progressive listening arc. "
            "Signals: readiness live, weather live, workout none, listening live"
        )
        fake_tax = {"genres": {"soundtrack", "live", "indie rock"}, "styles": {"live"}, "moods": set()}
        with patch.object(library_db, "get_library_taxonomy", return_value=fake_tax):
            tax, _notes = pool_plan.plan_taxonomy(prompt, extract_musical_taxonomy_from_prompt)
        self.assertEqual(tax["genres"], [])
        self.assertEqual(tax["styles"], [])

    def test_backfill_last_resort_relaxes_mood_when_critically_short(self):
        from dj.backfill import backfill_duration_gap

        staged = [
            {"rating_key": 1, "title": "Opening", "artist": "Artist A", "duration_ms": 180_000, "phase": "warmup", "moods": "Warm"},
        ]
        cands = [
            {
                "rating_key": i,
                "title": f"Track {i}",
                "artist": f"Artist {i}",
                "duration_ms": 200_000,
                "genres": "Indie Rock",
                "moods": "Exuberant",
                "user_rating": 8.0,
            }
            for i in range(10, 30)
        ]
        prof = {"moods": {"warm"}, "opposed": {"exuberant"}}
        target_ms = 60 * 60 * 1000
        out, total_ms = backfill_duration_gap(
            staged,
            180_000,
            target_ms,
            60,
            cands,
            {1},
            set(),
            {"artist a": 1},
            prof=prof,
        )
        self.assertGreater(len(out), 1)
        self.assertGreaterEqual(total_ms, int(target_ms * 0.5))

    def test_pulse_demotes_incidental_genres_and_strips_recent_listening_artists(self):
        prompt = (
            "Daily Soundtrack for Saturday (Dec 19, 2026). Time of day: Morning session. "
            "Energy target: restorative — warm, smooth acoustic textures. "
            "Recent listening context (organic taste profile; affinities from Beach House, Soulwax). "
            "Shift context updates: weather changed to live."
        )
        fake_tax = {"genres": {"acoustic", "house", "soul", "live"}, "styles": {"groove"}, "moods": set()}
        with patch.object(library_db, "get_library_taxonomy", return_value=fake_tax), \
             patch("pulse.listening_tags.momentum_terms", return_value=[]):
            tax, _notes = pool_plan.plan_taxonomy(prompt, extract_musical_taxonomy_from_prompt)
        self.assertEqual(tax["genres"], [])
        self.assertEqual(tax["styles"], [])
        self.assertFalse(tax["is_explicit_genre_bounded"])
        self.assertNotIn("house", tax["genres"])

    def test_hevy_muscle_and_exercise_names_do_not_trigger_genre_boundary(self):
        prompt = (
            "Hevy workout routine: Upper Body. Target focus: Traps, Back. "
            "Key exercises: Trap Bar Deadlift, Cable Row. Workout length: 45m."
        )
        fake_tax = {"genres": {"trap", "rock"}, "styles": set(), "moods": set()}
        with patch.object(library_db, "get_library_taxonomy", return_value=fake_tax):
            tax, _notes = pool_plan.plan_taxonomy(prompt, extract_musical_taxonomy_from_prompt)
        self.assertEqual(tax["genres"], [])


if __name__ == "__main__":
    unittest.main()
