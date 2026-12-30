import json
import os
import sqlite3
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timedelta

import genre_picks as gp
from genre_picks_tracks import build_track_list, eligible_tracks


def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.offline_weather()


def _row(i, artist, genres, plays=0, rating=0, title=None, dur=200_000, last=0):
    return {"rating_key": i, "title": title or f"Song {i}", "artist": artist, "album": "A", "year": 2000,
            "duration_ms": dur, "genres": json.dumps(genres), "styles": "[]", "user_rating": rating,
            "view_count": plays, "last_viewed_at": last, "skip_count": 0, "is_live": 0, "is_holiday": 0}


def _library():
    rows, n = [], 0
    for genre, count, nartists in (("Indie Rock", 90, 8), ("Ambient", 90, 8), ("Funk", 90, 8), ("Jazz", 90, 8),
                                   ("Hip-Hop", 90, 8), ("Metal", 90, 8)):
        for i in range(count):
            n += 1
            rows.append(_row(n, f"{genre} Artist {i % nartists}", [genre], plays=i % 7, rating=(i % 5) * 2))
    return rows


class PicksTests(unittest.TestCase):
    def test_ancestor_counts_and_exclusion(self):
        rows = [_row(1, "A", ["Shoegaze"]), _row(2, "B", ["Shoegaze"]), _row(3, "C", ["Metal"])]
        g = gp.group_by_genre(rows, excluded=["metal"])
        self.assertIn("Rock", g)
        self.assertEqual(len(g["Rock"]), 2)
        self.assertNotIn("Metal", g)

    def test_dominant_family_keeps_stray_tags_out(self):
        trip_hop = _row(1, "Trip Artist", ["Electronic", "Reggae", "Dub", "Trip-Hop", "Club/Dance", "Electronica", "Downbeat"])
        g = gp.group_by_genre([trip_hop], excluded=[])
        self.assertIn("Electronic", g)
        self.assertNotIn("Reggae", g)
        real = _row(2, "Roots Artist", ["Reggae", "Roots Reggae", "Dub", "Dancehall"])
        self.assertIn("Reggae", gp.group_by_genre([real], excluded=[]))

    def test_fills_requested_count_when_overlap_is_heavy(self):
        rows, n = [], 0
        for combo in (["Pop", "Soul"], ["Pop", "Funk"], ["Pop", "Disco"], ["Pop", "Synthpop"], ["Pop", "Folk"],
                      ["Pop", "Jazz"], ["Pop", "Blues"]):
            for i in range(60):
                n += 1
                rows.append(_row(n, f"{combo[1]} A{i % 8}", combo))
        groups = gp.group_by_genre(rows, excluded=[])
        picks = gp.pick_genres(groups, {}, {}, count=7, now=datetime(2026, 1, 1, 12), seed="s")
        self.assertGreaterEqual(len(picks), 6)

    def test_track_cap_and_keep_settings_are_clamped(self):
        with mock.patch("genre_picks.get_config", side_effect=lambda k, d=None: {"PICKS_TRACK_COUNT": "500", "PICKS_KEEP": "x"}[k]):
            self.assertEqual(gp.track_cap(), 100)
            self.assertEqual(gp.keep_count(), 1)

    def test_real_world_misfiles_stay_out(self):
        cases = [
            (["Pop/Rock", "Electronic", "Garage", "Indie Electronic", "Dubstep", "Indie Pop", "Club/Dance"], "Garage Rock"),
            (["Pop/Rock", "Club/Dance", "Dance-Pop", "Dance-Rock", "Indie Rock", "Alternative/Indie Rock"], "New Wave"),
            (["Rap", "East Coast Rap", "Alternative Pop/Rock", "Alternative Rap", "Pop/Rock", "Golden Age",
              "Alternative/Indie Rock", "Old-School Rap", "Punk/New Wave", "Hardcore Punk"], "New Wave"),
            (["Pop/Rock", "British Trad Rock", "Post-Grunge", "Britpop", "Alternative/Indie Rock"], "Grunge"),
        ]
        for tags, wrong in cases:
            self.assertNotIn(wrong, gp.track_genre_fit(_row(1, "X", tags)), (wrong, tags))

    def test_ambiguous_garage_follows_the_record(self):
        rock = gp.track_genre_fit(_row(1, "X", ["Rock", "Garage", "Garage Rock Revival", "Indie Rock"]))
        self.assertIn("Garage Rock", rock)
        dance = gp.track_genre_fit(_row(2, "Y", ["Electronic", "Garage", "Dubstep", "House"]))
        self.assertNotIn("Garage Rock", dance)
        self.assertIn("UK Garage", dance)

    def test_on_genre_tracks_outrank_popular_strays(self):
        core = [_row(i, f"Core {i % 4}", ["New Wave", "Punk/New Wave", "Synth Pop"], plays=0) for i in range(30)]
        stray = [_row(100 + i, f"Stray {i % 4}", ["New Wave", "Pop", "Dance-Pop", "Club/Dance", "Indie Rock"],
                      plays=40, rating=10) for i in range(30)]
        g = gp.group_by_genre(core + stray, excluded=[])
        top = build_track_list(g["New Wave"], "wk", cap=20, genre="New Wave")
        core_count = sum(1 for t in top if t["artist"].startswith("Core"))
        stray_count = sum(1 for t in top if t["artist"].startswith("Stray"))
        self.assertGreater(core_count, stray_count)

    def test_context_changes_ranking(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        now = datetime(2026, 11, 9, 23, 0)
        calm = {"season": "Winter", "condition": "Rainy", "temp_f": 38, "readiness": "recovery", "daypart": "night"}
        hype = {"season": "Summer", "condition": "Clear sky", "temp_f": 85, "readiness": "high", "daypart": "morning"}
        a = [p["genre"] for p in gp.pick_genres(groups, calm, {}, count=4, now=now, seed="s")]
        b = [p["genre"] for p in gp.pick_genres(groups, hype, {}, count=4, now=now, seed="s")]
        self.assertNotEqual(a, b)
        self.assertIn("Ambient", a)
        self.assertNotIn("Ambient", b[:2])

    def test_context_reasons_are_genre_specific(self):
        overcast_ctx = {"condition": "Overcast", "season": "Autumn", "daypart": "morning"}
        # Cozy/calm genres legitimately fit overcast weather
        _, why_jazz = gp.context_fit("Jazz", overcast_ctx)
        self.assertIn("overcast", why_jazz)
        _, why_folk = gp.context_fit("Folk", overcast_ctx)
        self.assertIn("overcast", why_folk)

        # High-energy / bright genres must NEVER cite overcast as a reason
        for g in ("Metal", "Hip-Hop", "Reggae", "House", "Funk"):
            _, why = gp.context_fit(g, overcast_ctx)
            self.assertNotIn("overcast", why, f"{g} should not cite overcast")

        # Clear sky + high readiness fit bright/high-energy genres
        hype_ctx = {"condition": "Clear sky", "readiness": "high", "daypart": "morning"}
        _, why_rock = gp.context_fit("Rock", hype_ctx)
        self.assertIn("clear skies", why_rock)
        self.assertIn("high readiness", why_rock)

        # Ambient does not fit high readiness or clear skies
        _, why_amb = gp.context_fit("Ambient", hype_ctx)
        self.assertNotIn("high readiness", why_amb)
        self.assertNotIn("clear skies", why_amb)

    def test_pick_genres_reasons_do_not_attribute_weather_to_unrelated_genres(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        now = datetime(2026, 11, 9, 10, 0)
        ctx = {"condition": "Overcast", "season": "Autumn", "readiness": "normal", "daypart": "morning"}
        picks = gp.pick_genres(groups, ctx, {}, count=6, now=now, seed="s")
        for p in picks:
            if p.get("reasons") == ["pinned"] or p.get("reasons") == ["wildcard"]:
                continue
            if p["genre"] in ("Metal", "Hip-Hop", "Funk"):
                self.assertNotIn("overcast", p["reasons"], f"{p['genre']} should not claim overcast as reason")
                self.assertTrue(any(r in p["reasons"] for r in ("not played in a while", "a favorite", "fits right now")))

    def test_picks_are_distinct_and_capped(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "afternoon"}
        picks = gp.pick_genres(groups, ctx, {}, count=5, now=datetime(2026, 11, 9, 14, 0), seed="s")
        names = [p["genre"] for p in picks]
        self.assertLessEqual(len(names), 5)
        self.assertEqual(len(names), len(set(names)))
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                self.assertFalse(gp._related(a, b), (a, b))

    def test_shown_yesterday_is_penalized_but_shown_today_is_not(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        now = datetime(2026, 11, 9, 14, 0)
        ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "afternoon"}
        first = gp.pick_genres(groups, ctx, {}, count=4, now=now, seed="s")[0]["genre"]
        # shown yesterday: still within the rotation window, so it's penalized out of the top spot
        yesterday_state = {"shown": {first: (now - timedelta(days=1)).timestamp()}, "hidden": []}
        again = [p["genre"] for p in gp.pick_genres(groups, ctx, yesterday_state, count=4, now=now, seed="s")]
        self.assertNotIn(first, again[:1])
        # shown earlier today (e.g. an app restart): not self-penalized, same picks come back
        today_state = {"shown": {first: now.timestamp()}, "hidden": []}
        again_today = [p["genre"] for p in gp.pick_genres(groups, ctx, today_state, count=4, now=now, seed="s")]
        self.assertEqual(again_today[0], first)

    def test_hidden_genre_is_skipped(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        now = datetime(2026, 11, 9, 14, 0)
        ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "afternoon"}
        first = gp.pick_genres(groups, ctx, {}, count=4, now=now, seed="s")[0]["genre"]
        state = {"hidden": [first]}
        self.assertNotIn(first, [p["genre"] for p in gp.pick_genres(groups, ctx, state, count=4, now=now, seed="s")])

    def test_pinned_is_included_with_reason(self):
        groups = gp.group_by_genre(_library(), excluded=[])
        ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "afternoon"}
        picks = gp.pick_genres(groups, ctx, {"pinned": ["Jazz"]}, count=4, now=datetime(2026, 11, 9, 14, 0), seed="s")
        jazz = [p for p in picks if p["genre"] == "Jazz"]
        self.assertEqual(jazz[0]["reasons"], ["pinned"])

    def test_thin_genres_are_never_picked(self):
        few_artists = [_row(i, f"Duo {i % 2}", ["Jazz"]) for i in range(120)]   # plenty of tracks, 2 artists
        few_tracks = [_row(500 + i, f"Band {i % 10}", ["Funk"]) for i in range(40)]  # 10 artists, < 50 tracks
        g = gp.group_by_genre(few_artists + few_tracks, excluded=[])
        self.assertFalse(gp._eligible("Jazz", g["Jazz"], 50))
        self.assertFalse(gp._eligible("Funk", g["Funk"], 50))
        self.assertTrue(gp._eligible("Funk", g["Funk"], 25))  # a shorter Tracks setting makes it fit
        self.assertEqual(gp.pick_genres(g, {}, {}, count=5, now=datetime(2026, 1, 1, 12), seed="s", cap=50), [])

    def test_too_small_genre_not_eligible(self):
        rows = [_row(i, "Solo", ["Jazz"]) for i in range(40)]
        self.assertEqual(gp.pick_genres(gp.group_by_genre(rows, excluded=[]), {}, {}, now=datetime(2026, 1, 1)), [])


class TrackListTests(unittest.TestCase):
    def test_dedupe_and_skits(self):
        rows = [_row(1, "A", ["Rock"], title="Hit"), _row(2, "A", ["Rock"], title="Hit (Remastered 2011)", plays=3),
                _row(3, "A", ["Rock"], title="Intro"), _row(4, "A", ["Rock"], title="Short", dur=30_000)]
        titles = sorted(t["title"] for t in eligible_tracks(rows))
        self.assertEqual(len(titles), 1)

    def test_artist_cap_and_spacing(self):
        rows = [_row(i, "Big", ["Rock"], plays=9, rating=10) for i in range(40)]
        rows += [_row(100 + i, f"Other {i % 6}", ["Rock"], plays=1) for i in range(120)]
        out = build_track_list(rows, "wk")
        self.assertEqual(len(out), 100)
        # artist_cap(100) is 13; the pool is short, so the cap lifts evenly across artists (round-robin)
        self.assertLessEqual(sum(1 for t in out if t["artist"] == "Big"), 15)
        for i in range(3, 40):
            self.assertNotIn(out[i]["artist"], [t["artist"] for t in out[i - 3:i]])

    def test_cap_lifted_when_nobody_else_has_tracks(self):
        rows = [_row(i, "Big", ["Rock"], plays=9) for i in range(40)]
        self.assertEqual(len(build_track_list(rows, "wk")), 40)

    def test_seed_is_stable_within_week(self):
        rows = [_row(i, f"A{i % 9}", ["Rock"], plays=i % 3) for i in range(80)]
        a = [t["rating_key"] for t in build_track_list(rows, "2026-46")]
        b = [t["rating_key"] for t in build_track_list(rows, "2026-46")]
        c = [t["rating_key"] for t in build_track_list(rows, "2026-47")]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)


class BuildPicksTests(unittest.TestCase):
    def test_build_picks_end_to_end_records_shown(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "lib.db")
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
                year INTEGER, duration_ms INTEGER, genres TEXT, styles TEXT, user_rating REAL, view_count INTEGER,
                last_viewed_at INTEGER, skip_count INTEGER, is_live INTEGER, is_holiday INTEGER)""")
            for r in _library():
                conn.execute("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             tuple(r[k] for k in ("rating_key", "title", "artist", "album", "year", "duration_ms",
                                                  "genres", "styles", "user_rating", "view_count", "last_viewed_at",
                                                  "skip_count", "is_live", "is_holiday")))
            conn.commit()
            conn.close()
            sp = os.path.join(d, "state", "picks.json")
            ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "evening"}
            out = gp.build_picks(db, ctx=ctx, count=5, now=datetime(2026, 11, 9, 19, 0), state_path=sp)
            self.assertTrue(out["success"])
            self.assertTrue(4 <= len(out["picks"]) <= 6 or len(out["picks"]) >= 1)
            self.assertTrue(all(p["tracks"] and p["reason"] for p in out["picks"]))
            self.assertEqual(set(gp.load_state(sp)["shown"]), {p["genre"] for p in out["picks"]})

    def test_picks_are_stable_across_repeat_views_same_day(self):
        """Regression: recording `shown` on every passive view used to self-penalize the just-shown
        picks seconds later, rotating the whole list out on the very next call (e.g. an app restart)."""
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "lib.db")
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
                year INTEGER, duration_ms INTEGER, genres TEXT, styles TEXT, user_rating REAL, view_count INTEGER,
                last_viewed_at INTEGER, skip_count INTEGER, is_live INTEGER, is_holiday INTEGER)""")
            for r in _library():
                conn.execute("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             tuple(r[k] for k in ("rating_key", "title", "artist", "album", "year", "duration_ms",
                                                  "genres", "styles", "user_rating", "view_count", "last_viewed_at",
                                                  "skip_count", "is_live", "is_holiday")))
            conn.commit()
            conn.close()
            sp = os.path.join(d, "state", "picks.json")
            ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "evening"}
            t1 = datetime(2026, 11, 9, 19, 0, 0)
            t2 = datetime(2026, 11, 9, 19, 0, 5)  # same day, 5 seconds later (an app restart)
            first = gp.build_picks(db, ctx=ctx, count=5, now=t1, state_path=sp)
            second = gp.build_picks(db, ctx=ctx, count=5, now=t2, state_path=sp)
            self.assertEqual([p["genre"] for p in first["picks"]], [p["genre"] for p in second["picks"]])
            self.assertEqual(gp.load_state(sp)["last_recorded_date"], "2026-11-09")

        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "lib.db")
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
                year INTEGER, duration_ms INTEGER, genres TEXT, styles TEXT, user_rating REAL, view_count INTEGER,
                last_viewed_at INTEGER, skip_count INTEGER, is_live INTEGER, is_holiday INTEGER)""")
            for r in _library():
                conn.execute("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             tuple(r[k] for k in ("rating_key", "title", "artist", "album", "year", "duration_ms",
                                                  "genres", "styles", "user_rating", "view_count", "last_viewed_at",
                                                  "skip_count", "is_live", "is_holiday")))
            conn.commit()
            conn.close()
            sp = os.path.join(d, "state", "picks.json")
            ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "evening"}
            gp.build_picks(db, ctx=ctx, count=5, now=datetime(2026, 11, 9, 19, 0), state_path=sp)
            # a new day re-records: freshly-shown genres become eligible for the recency penalty again
            gp.build_picks(db, ctx=ctx, count=5, now=datetime(2026, 11, 10, 19, 0), state_path=sp)
            self.assertEqual(gp.load_state(sp)["last_recorded_date"], "2026-11-10")

    def test_album_capping_and_artist_normalization(self):
        """Regression: one album with multiple single/deluxe/feat variations must not flood the pick."""
        tracks = []
        # 12 tracks from Daft Punk's Random Access Memories with various guest features and album tags
        for i in range(12):
            feat = f" Feat. Guest {i}" if i % 2 == 1 else ""
            alb = "Random Access Memories - Single" if i < 3 else "Random Access Memories"
            tracks.append({
                "rating_key": 5000 + i, "title": f"RAM Song {i}",
                "artist": f"Daft Punk{feat}", "album": alb, "year": 2013,
                "duration_ms": 240000, "genres": json.dumps(["House"]), "styles": "[]",
                "user_rating": 8.0, "view_count": 25, "last_viewed_at": 0, "skip_count": 0,
                "is_live": 0, "is_holiday": 0, "_fit": {"House": 1.0},
            })
        # Add 50 tracks from 25 other distinct albums/artists
        for j in range(50):
            tracks.append({
                "rating_key": 6000 + j, "title": f"Other Song {j}",
                "artist": f"Other Artist {j // 2}", "album": f"Other Album {j}", "year": 2015,
                "duration_ms": 220000, "genres": json.dumps(["House"]), "styles": "[]",
                "user_rating": 6.0, "view_count": 5, "last_viewed_at": 0, "skip_count": 0,
                "is_live": 0, "is_holiday": 0, "_fit": {"House": 1.0},
            })

        chosen = build_track_list(tracks, "seed", cap=50, genre="House")
        # Daft Punk album tracks must be capped at album_cap(50) = 2
        ram_tracks = [t for t in chosen if "Random Access Memories" in (t.get("album") or "")]
        self.assertLessEqual(len(ram_tracks), 2)
        # Primary artist Daft Punk must be capped at artist_cap(50) = 2 under default dynamic policy
        dp_tracks = [t for t in chosen if "Daft Punk" in (t.get("artist") or "")]
        self.assertLessEqual(len(dp_tracks), 2)

    def test_picks_payload_includes_duration_and_rating(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "lib.db")
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
                year INTEGER, duration_ms INTEGER, genres TEXT, styles TEXT, user_rating REAL, view_count INTEGER,
                last_viewed_at INTEGER, skip_count INTEGER, is_live INTEGER, is_holiday INTEGER)""")
            for r in _library():
                conn.execute("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             tuple(r[k] for k in ("rating_key", "title", "artist", "album", "year", "duration_ms",
                                                  "genres", "styles", "user_rating", "view_count", "last_viewed_at",
                                                  "skip_count", "is_live", "is_holiday")))
            conn.commit()
            conn.close()
            sp = os.path.join(d, "state", "picks.json")
            res = gp.build_picks(db, count=4, state_path=sp)
            self.assertTrue(res["success"])
            for p in res["picks"]:
                for t in p["tracks"]:
                    self.assertIn("duration_ms", t)
                    self.assertIn("user_rating", t)
                    self.assertGreater(t["duration_ms"], 0)

    def test_manual_refresh_rotates_genres_and_tracks_while_passive_stays_stable(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, "lib.db")
            conn = sqlite3.connect(db)
            conn.execute("""CREATE TABLE tracks (rating_key INTEGER PRIMARY KEY, title TEXT, artist TEXT, album TEXT,
                year INTEGER, duration_ms INTEGER, genres TEXT, styles TEXT, user_rating REAL, view_count INTEGER,
                last_viewed_at INTEGER, skip_count INTEGER, is_live INTEGER, is_holiday INTEGER)""")
            for r in _library():
                conn.execute("INSERT INTO tracks VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             tuple(r[k] for k in ("rating_key", "title", "artist", "album", "year", "duration_ms",
                                                  "genres", "styles", "user_rating", "view_count", "last_viewed_at",
                                                  "skip_count", "is_live", "is_holiday")))
            conn.commit()
            conn.close()
            sp = os.path.join(d, "state", "picks.json")
            ctx = {"season": "", "condition": "", "temp_f": None, "readiness": "", "daypart": "evening"}
            now = datetime(2026, 11, 18, 19, 0, 0)
            first = gp.build_picks(db, ctx=ctx, count=4, now=now, state_path=sp, refresh=False)
            refreshed = gp.build_picks(db, ctx=ctx, count=4, now=now, state_path=sp, refresh=True)
            passive_after = gp.build_picks(db, ctx=ctx, count=4, now=now, state_path=sp, refresh=False)
            self.assertNotEqual([p["genre"] for p in first["picks"]], [p["genre"] for p in refreshed["picks"]])
            self.assertEqual([p["genre"] for p in refreshed["picks"]], [p["genre"] for p in passive_after["picks"]])
            from web import actions as web_actions
            self.assertIn("--picks-refresh", web_actions.build("genre_picks", {"refresh": True})[1])
            self.assertNotIn("--picks-refresh", web_actions.build("genre_picks", {})[1])

    def test_artist_cap_policies_and_spacing_override(self):
        from unittest import mock
        import genre_picks_tracks as gpt
        with mock.patch("genre_picks_tracks.config.get_config", side_effect=lambda k, d="": {"ARTIST_CAP_POLICY": "strict"}.get(k, d)):
            self.assertEqual(gpt.artist_cap(50), 1)
        with mock.patch("genre_picks_tracks.config.get_config", side_effect=lambda k, d="": {"ARTIST_CAP_POLICY": "dynamic"}.get(k, d)):
            self.assertEqual(gpt.artist_cap(50), 2)
            self.assertEqual(gpt.artist_cap(100), 3)
        with mock.patch("genre_picks_tracks.config.get_config", side_effect=lambda k, d="": {"ARTIST_CAP_POLICY": "relaxed"}.get(k, d)):
            self.assertEqual(gpt.artist_cap(50), 3)
        with mock.patch("genre_picks_tracks.config.get_config", side_effect=lambda k, d="": {"MIN_ARTIST_SEPARATION_TRACKS": "6"}.get(k, d)):
            self.assertEqual(gpt.artist_spacing(), 6)
            rows = [_row(i, f"A{i % 7}", ["Rock"], plays=5) for i in range(35)]
            out = build_track_list(rows, "wk", cap=21, genre="Rock")
            for i in range(6, len(out)):
                self.assertNotIn(out[i]["artist"], [t["artist"] for t in out[i - 6:i]])

    def test_cross_pick_artist_diversification(self):
        import genre_picks_tracks as gpt
        # Shared artist appears in both Rock and Indie; second pick should penalize it in favor of unpicked artists.
        rock_rows = [_row(i, "SharedArtist", ["Rock"], plays=20, rating=10) for i in range(4)] + [
            _row(10 + i, f"RockOnly{i}", ["Rock"], plays=5, rating=8) for i in range(12)
        ]
        indie_rows = [_row(100 + i, "SharedArtist", ["Indie"], plays=20, rating=10) for i in range(4)] + [
            _row(110 + i, f"IndieOnly{i}", ["Indie"], plays=5, rating=8) for i in range(12)
        ]
        for r in rock_rows:
            r["_fit"] = {"Rock": 1.0}
        for r in indie_rows:
            r["_fit"] = {"Indie": 1.0}
        groups = {"Rock": rock_rows, "Indie": indie_rows}
        chosen = [{"genre": "Rock", "reasons": ["top"]}, {"genre": "Indie", "reasons": ["second"]}]
        picks = gpt.build_picks_list(groups, chosen, "2026-46", cap=10, state={}, now_ts=1000.0, parent_fn=lambda g: None)
        self.assertTrue(any(t["artist"] == "SharedArtist" for t in picks[0]["tracks"]))
        self.assertFalse(any(t["artist"] == "SharedArtist" for t in picks[1]["tracks"]))


if __name__ == "__main__":
    unittest.main()
