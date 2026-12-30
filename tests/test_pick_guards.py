"""
tests/test_pick_guards.py
Hermetic unit tests for post-pick guards: mood opposition, duplicate titles, duration bounds,
artist caps, adjacent opposite moods, movement style budget, repair by sonic neighbours, and
fixture replay.
"""
from __future__ import annotations

import json
import os
import unittest

os.environ["CADENCE_ENV"] = "test"

from dj import pick_guards, pool_rank


def _make_track(
    rk: int,
    artist: str,
    title: str,
    duration_ms: int = 240000,
    moods: str = '["Warm", "Calm/Peaceful"]',
    genres: str = '["Pop/Rock", "Indie Rock"]',
    phase: str = "main",
) -> dict:
    return {
        "rating_key": rk,
        "artist": artist,
        "title": title,
        "duration_ms": duration_ms,
        "moods": moods,
        "genres": genres,
        "phase": phase,
        "is_sonic_bridge": False,
        "user_rating": 8.0,
    }


class TestPickGuards(unittest.TestCase):
    def setUp(self):
        self.calm_profile = {
            "key": "quiet_sanctuary",
            "moods": {"calm/peaceful", "warm", "gentle"},
            "opposed": set(pool_rank._CALM_OPPOSED),
        }

    def test_normalize_title_strips_editions_and_parentheses(self):
        self.assertEqual(pick_guards.normalize_title("Private Life"), "private life")
        self.assertEqual(pick_guards.normalize_title("Private Life (long version)"), "private life")
        self.assertEqual(pick_guards.normalize_title("Around the World [Remastered 2021]"), "around the world")
        self.assertEqual(pick_guards.normalize_title("Kelly Watch the Stars (12\" Mix)"), "kelly watch the stars")
        self.assertEqual(pick_guards.normalize_title("Song Name (Live at BBC)"), "song name")
        self.assertEqual(pick_guards.normalize_title("Song Name - Dub Edit"), "song name")
        self.assertEqual(pick_guards.normalize_title("Song Name - 2017 Remaster"), "song name")

    def test_opposed_moods_detected_and_repaired(self):
        t1 = _make_track(1, "Artist A", "Song 1")
        t_bad = _make_track(2, "Artist B", "Angry Song", moods='["Aggressive", "Bleak"]')
        t3 = _make_track(3, "Artist C", "Song 3")
        tracks = [t1, t_bad, t3]

        cand_good = _make_track(4, "Artist D", "Gentle Song", moods='["Warm", "Gentle"]')
        repaired, _ = pick_guards.apply(tracks, [cand_good], self.calm_profile, duration_minutes=45)

        self.assertEqual(len(repaired), 3)
        self.assertEqual(repaired[1]["artist"], "Artist D")
        self.assertEqual(pick_guards.LAST_RUN["violations_by_guard"].get("opposed_mood"), 1)

    def test_duplicate_song_versions_detected_and_repaired(self):
        t1 = _make_track(10, "Grace Jones", "Private Life")
        t2 = _make_track(11, "Barrington Levy", "Cool Song")
        t3 = _make_track(12, "Grace Jones", "Private Life (long version)")
        tracks = [t1, t2, t3]

        cand = _make_track(13, "Air", "La Femme d'Argent")
        repaired, _ = pick_guards.apply(tracks, [cand], self.calm_profile, duration_minutes=90)

        self.assertEqual(len(repaired), 3)
        self.assertNotIn("Private Life (long version)", [t["title"] for t in repaired])
        self.assertEqual(repaired[2]["artist"], "Air")
        self.assertGreaterEqual(pick_guards.LAST_RUN["violations_by_guard"].get("duplicate_song", 0), 1)

    def test_duration_bounds_detected_and_repaired(self):
        t_short = _make_track(20, "Duke Dumont", "Overture", duration_ms=58000)  # 58s < 90s
        t_ok = _make_track(21, "Daft Punk", "One More Time", duration_ms=320000)
        t_long = _make_track(22, "Can", "Halleluhwah", duration_ms=1100000)     # > 480s
        tracks = [t_short, t_ok, t_long]

        cand1 = _make_track(23, "Air", "Playground Love", duration_ms=210000)
        cand2 = _make_track(24, "Boards of Canada", "Dayvan Cowboy", duration_ms=300000)
        repaired, _ = pick_guards.apply(tracks, [cand1, cand2], self.calm_profile, duration_minutes=45)

        self.assertEqual(len(repaired), 3)
        durations = [t["duration_ms"] for t in repaired]
        self.assertTrue(all(90000 <= d <= 480000 for d in durations))
        self.assertEqual(pick_guards.LAST_RUN["violations_by_guard"].get("duration_bounds"), 2)

    def test_artist_cap_in_standard_mix(self):
        # In a 45 min mix, max 1 track per artist
        t1 = _make_track(30, "Barrington Levy", "Song A")
        t2 = _make_track(31, "Massive Attack", "Teardrop")
        t3 = _make_track(32, "Barrington Levy", "Song B")
        tracks = [t1, t2, t3]

        cand = _make_track(33, "Portishead", "Glory Box")
        repaired, _ = pick_guards.apply(tracks, [cand], self.calm_profile, duration_minutes=45)

        self.assertEqual(len(repaired), 3)
        artists = [t["artist"] for t in repaired]
        self.assertEqual(artists.count("Barrington Levy"), 1)
        self.assertIn("Portishead", artists)

    def test_artist_spacing_in_extended_mix(self):
        # In 90 min mix, max 2 tracks per artist, but must be spaced by at least 4 tracks
        t1 = _make_track(40, "Barrington Levy", "Song A")
        t2 = _make_track(41, "Barrington Levy", "Song B")  # adjacent repeat: violation
        tracks = [t1, t2]

        cand = _make_track(42, "Thievery Corporation", "Lebanese Blonde")
        repaired, _ = pick_guards.apply(tracks, [cand], self.calm_profile, duration_minutes=90)

        self.assertEqual(len(repaired), 2)
        artists = [t["artist"] for t in repaired]
        self.assertEqual(artists, ["Barrington Levy", "Thievery Corporation"])

    def test_adjacent_opposite_mood_repaired(self):
        # t1 is sleepy/calm, t2 is aggressive/fiery -> jarring transition
        t1 = _make_track(50, "Artist A", "Sleepy Song", moods='["Sleepy", "Calm/Peaceful"]')
        t2 = _make_track(51, "Artist B", "Angry Song", moods='["Aggressive", "Fiery"]')
        tracks = [t1, t2]

        cand = _make_track(52, "Artist C", "Gentle Song", moods='["Warm", "Gentle"]')
        repaired, _ = pick_guards.apply(tracks, [cand], self.calm_profile, duration_minutes=45)

        self.assertEqual(len(repaired), 2)
        self.assertNotIn("Angry Song", [t["title"] for t in repaired])

    def test_clean_tracks_pass_unmodified(self):
        tracks = [
            _make_track(60, "Artist A", "Song 1"),
            _make_track(61, "Artist B", "Song 2"),
            _make_track(62, "Artist C", "Song 3"),
        ]
        repaired, _ = pick_guards.apply(tracks, [], self.calm_profile, duration_minutes=45)
        self.assertEqual(repaired, tracks)
        self.assertEqual(pick_guards.LAST_RUN.get("violations_count"), 0)

    def test_macro_movement_windowing_for_continuous_mixes(self):
        # A 40-track continuous mix with phase='flow' spanning 4 distinct families across quarters
        # Each quarter has 10 tracks of 1 family -> should NOT trigger style_family_budget
        tracks = []
        families = ["Indie Rock", "Electronic", "Synthpop", "Dream Pop"]
        for q, fam in enumerate(families):
            for i in range(10):
                rk = 800 + q * 10 + i
                tracks.append(_make_track(rk, f"Artist_{q}_{i}", f"Song_{q}_{i}", genres=f'["{fam}"]', phase="flow"))

        violations = pick_guards.find_violations(tracks, self.calm_profile, duration_minutes=180)
        style_violations = [v for v in violations if v[1] == "style_family_budget"]
        self.assertEqual(style_violations, [], "Macro-movement windowing should prevent false style budget violations across continuous quarters")

    def test_post_bridge_drops_violating_bridge_tracks(self):
        # Imagine bridges added a duplicate artist or duplicate title
        staged = [
            _make_track(70, "Grace Jones", "Private Life"),
            _make_track(71, "Air", "La Femme d'Argent"),
            _make_track(72, "Grace Jones", "Private Life (long version)"),  # duplicate title
            _make_track(73, "Grace Jones", "Warm Leatherette"),           # 3rd track by Grace Jones
        ]
        clean, _ = pick_guards.apply_post_bridge(staged, duration_minutes=45)
        self.assertEqual(len(clean), 2)
        self.assertEqual([t["artist"] for t in clean], ["Grace Jones", "Air"])

    def test_fixture_11_10_mix_violations_repaired(self):
        fixture_path = os.path.join(os.path.dirname(__file__), "fixtures", "playlist_65026_tracks.json")
        if not os.path.exists(fixture_path):
            self.skipTest("Fixture playlist_65026_tracks.json not found")
        with open(fixture_path, "r", encoding="utf-8") as f:
            fixture_tracks = json.load(f)

        # 1. Verify find_violations flags the known violations in this un-guarded mix
        initial_violations = pick_guards.find_violations(fixture_tracks, self.calm_profile, duration_minutes=180)
        self.assertGreater(len(initial_violations), 0)
        guards_hit = {v[1] for v in initial_violations}
        self.assertTrue("duration_bounds" in guards_hit or "artist_cap" in guards_hit or "duplicate_song" in guards_hit)

        # 2. Run apply with a pool of clean candidates to repair
        clean_cands = [
            _make_track(900 + i, f"Clean Artist {i}", f"Clean Song {i}")
            for i in range(25)
        ]
        repaired, total_dur = pick_guards.apply(fixture_tracks, clean_cands, self.calm_profile, duration_minutes=180)

        # 3. Post-apply check: remaining violations must be 0!
        remaining = pick_guards.find_violations(repaired, self.calm_profile, duration_minutes=180)
        self.assertEqual(remaining, [])
        # Short tracks (< 90s) must be gone
        self.assertFalse(any(int(t.get("duration_ms", 0)) < 90000 for t in repaired))
        # Long tracks (> 480s) must be gone
        self.assertFalse(any(int(t.get("duration_ms", 0)) > 480000 for t in repaired))


if __name__ == "__main__":
    unittest.main()
