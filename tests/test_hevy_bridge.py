import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import hevy_bridge
from hevy_bridge import (
    _estimate_duration,
    _infer_muscles,
    get_hevy_api_key_info,
    get_hevy_status,
    format_hevy_playlist_title,
)

def setUpModule():
    try:
        import _hermetic
    except ImportError:
        from tests import _hermetic
    _hermetic.no_ip_geolocation()


class TestHevyBridge(unittest.TestCase):
    def setUp(self):
        # Isolate all tests to a temporary directory so live caches are never modified
        self._temp_dir = tempfile.TemporaryDirectory()
        td = self._temp_dir.name
        self._orig_cache = (
            hevy_bridge.HEVY_CACHE_FILE,
            hevy_bridge.HEVY_FOLDERS_CACHE_FILE,
            hevy_bridge.HEVY_WORKOUTS_CACHE_FILE,
        )
        hevy_bridge.HEVY_CACHE_FILE = os.path.join(td, "hevy_routines_cache.json")
        hevy_bridge.HEVY_FOLDERS_CACHE_FILE = os.path.join(td, "hevy_folders_cache.json")
        hevy_bridge.HEVY_WORKOUTS_CACHE_FILE = os.path.join(td, "hevy_workouts_cache.json")

    def tearDown(self):
        (
            hevy_bridge.HEVY_CACHE_FILE,
            hevy_bridge.HEVY_FOLDERS_CACHE_FILE,
            hevy_bridge.HEVY_WORKOUTS_CACHE_FILE,
        ) = self._orig_cache
        self._temp_dir.cleanup()
    def test_estimate_duration_from_title_and_exercises(self):
        # 1. From title explicit duration e.g. "15 min Core"
        dur1 = _estimate_duration("[Peloton] 15 min Core Strength (Ben Alldis)", [])
        self.assertEqual(dur1, 15)

        dur2 = _estimate_duration("[Dumbbell] Upper Body (45 min)", [])
        self.assertEqual(dur2, 45)

        # 2. Inferred from exercise sets: 6 exercises x 3 sets x (55s work + 60s rest) + 6 x 90s transitions = 2610s (~44 mins)
        exercises = [
            {"title": "Bench Press", "sets": [{}, {}, {}], "rest_seconds": 60},
            {"title": "Incline Press", "sets": [{}, {}, {}], "rest_seconds": 60},
            {"title": "Fly", "sets": [{}, {}, {}], "rest_seconds": 60},
            {"title": "Triceps Pushdown", "sets": [{}, {}, {}], "rest_seconds": 60},
            {"title": "Curl", "sets": [{}, {}, {}], "rest_seconds": 60},
            {"title": "Face Pull", "sets": [{}, {}, {}], "rest_seconds": 60},
        ]
        dur3 = _estimate_duration("Chest and Arms", exercises)
        self.assertEqual(dur3, 44)

        # 3. 8-exercise / 24-set superset routine (4x45s, 4x60s rest) -> 3300s = 55 mins
        superset_exercises = [
            {"title": f"A1 Exercise {i}", "sets": [{}, {}, {}], "rest_seconds": 45} for i in range(4)
        ] + [
            {"title": f"A2 Exercise {i}", "sets": [{}, {}, {}], "rest_seconds": 60} for i in range(4)
        ]
        self.assertEqual(_estimate_duration("[Gym] Upper Body & Core Longevity Hypertrophy Split", superset_exercises), 55)

        # 4. 8-exercise / 24-set hypertrophy routine (4x60s, 4x90s rest) -> 3840s = 64 mins
        hypertrophy_exercises = [
            {"title": f"Compound {i}", "sets": [{}, {}, {}], "rest_seconds": 90} for i in range(4)
        ] + [
            {"title": f"Accessory {i}", "sets": [{}, {}, {}], "rest_seconds": 60} for i in range(4)
        ]
        self.assertEqual(_estimate_duration("[Gym] Upper Body Hypertrophy", hypertrophy_exercises), 64)

        # 5. Sets with explicit duration_seconds (2 x 120s timed holds: 2*(120+10) + 2*60 + 90 = 470s -> 8m, clamped to 15m)
        # With 6 exercises of 2x120s holds + 60s rest: 6 * (2*130 + 2*60 + 90) = 6 * 470 = 2820s = 47 mins
        timed_exercises = [
            {"title": f"Timed Hold {i}", "sets": [{"duration_seconds": 120}, {"duration_seconds": 120}], "rest_seconds": 60}
            for i in range(6)
        ]
        self.assertEqual(_estimate_duration("Isometric & Conditioning", timed_exercises), 47)

        # 6. Exercise dicts with empty sets: [] should not add transition time (falls back to default=45)
        empty_set_exercises = [{"title": f"Empty {i}", "sets": [], "rest_seconds": 60} for i in range(6)]
        self.assertEqual(_estimate_duration("Empty Routine", empty_set_exercises, default=45), 45)

    def test_infer_muscles_from_exercises(self):
        exercises = [
            {"title": "Bench Press (Dumbbell)"},
            {"title": "Goblet Squat"},
            {"title": "Bicep Curl"},
            {"title": "Crunch"},
        ]
        muscles = _infer_muscles(exercises, title="Workout")
        self.assertIn("Chest", muscles)
        self.assertIn("Legs", muscles)
        self.assertIn("Arms", muscles)
        self.assertIn("Core", muscles)

    def test_get_hevy_api_key_info_and_status(self):
        info = get_hevy_api_key_info()
        self.assertIsInstance(info, dict)
        self.assertIn("configured", info)
        self.assertIn("source", info)

        status = get_hevy_status()
        self.assertIsInstance(status, dict)
        self.assertIn("configured", status)
        self.assertIn("cached_routine_count", status)

    def test_format_hevy_playlist_title(self):
        # 1. Bracket tag with author/detail
        title1 = format_hevy_playlist_title("[Peloton] 15 min Core Strength (Ben Alldis) strength workout (Core, Cardio)")
        self.assertEqual(title1, "[Continuum Fit] - Peloton - 15 min Core Strength (Ben Alldis)")

        # 2. Dumbbell routine
        title2 = format_hevy_playlist_title("[Dumbbell] Post-Op Extremity Bridge (Week 2 Deload) strength workout (Back, Shoulders, Arms, Legs)")
        self.assertEqual(title2, "[Continuum Fit] - Dumbbell - Post\u2011Op Extremity Bridge (Week 2 Deload)")

        # 3. Gym Machine routine
        title3 = format_hevy_playlist_title("[Gym Machine] Post-Op Extremity Bridge (Week 2 Deload - 100% Pin-Selected) strength workout (Back, Shoulders)")
        self.assertEqual(title3, "[Continuum Fit] - Gym Machine - Post\u2011Op Extremity Bridge (Week 2 Deload \u00b7 100% Pin\u2011Selected)")

        # 3b. Gym Machine routine with hyphenated subcategory breadcrumb
        title3b = format_hevy_playlist_title("[Gym Machine] - Cables & Pins - Upper Body & Core (Recovery Split)")
        self.assertEqual(title3b, "[Continuum Fit] - Gym Machine - Cables & Pins \u00b7 Upper Body & Core (Recovery Split)")

        # 4. Custom clean prefix (e.g. Future strength provider)
        title4 = format_hevy_playlist_title("[Gym] Lower Body & Core", engine_prefix="Cadence Workout")
        self.assertEqual(title4, "[Cadence Workout] - Gym - Lower Body & Core")

        # 5. Untagged routine (stays depth-1; spaced dash becomes middle dot)
        title5 = format_hevy_playlist_title("Full Body Blast")
        self.assertEqual(title5, "[Continuum Fit] - Full Body Blast")
        title5b = format_hevy_playlist_title("Upper Body - Deload Split")
        self.assertEqual(title5b, "[Continuum Fit] - Upper Body \u00b7 Deload Split")

        # 5b. Hyphenated bracket category keeps subfolder at depth 2 without inner split
        title6 = format_hevy_playlist_title("[Pin-Loaded] Legs - Post-Op")
        self.assertEqual(title6, "[Continuum Fit] - Pin\u2011Loaded - Legs \u00b7 Post\u2011Op")

        # 6. Navibeat Invariant: No hyphens or special characters inside brackets, max 2 ASCII '-' separators
        for t in [title1, title2, title3, title3b, title4, title5, title5b, title6]:
            bracket_match = re.match(r"^\[([^\]]+)\]\s*-\s*.+$", t)
            self.assertIsNotNone(bracket_match, f"Failed pattern for {t}")
            self.assertLessEqual(t.count("-"), 2, f"Too many Navibeat folder splits in {t}")
            tag = bracket_match.group(1)
            self.assertNotIn("-", tag, f"Hyphen found inside bracket tag: {tag}")
            self.assertRegex(tag, r"^[A-Za-z0-9 ]+$", f"Tag contains non-alphanumeric chars: {tag}")

    def test_category_tag_and_workout_correlation(self):
        from unittest.mock import patch
        mock_routines = [
            {"id": "r1", "title": "[Home DB] Upper Body & Core", "folder_id": 3822810, "exercises": []},
            {"id": "r2", "title": "[Peloton] 15 min Core", "folder_id": 3835441, "exercises": []},
            {"id": "r3", "title": "Full Body 1", "folder_id": None, "exercises": []},
        ]
        mock_folders = [
            {"id": 3822810, "title": "Dumbbell"},
            {"id": 3835441, "title": "Peloton"},
        ]
        mock_workouts = [
            {"id": "w1", "routine_id": "r1", "title": "[Home DB] Upper Body & Core", "start_time": "2026-10-30T20:30:00Z"},
            {"id": "w2", "routine_id": "r1", "title": "[Home DB] Upper Body & Core", "start_time": "2026-10-28T18:00:00Z"},
        ]

        with patch("hevy_bridge.fetch_routines_from_api", return_value=mock_routines), \
             patch("hevy_bridge.get_hevy_routine_folders", return_value=mock_folders), \
             patch("hevy_bridge.get_recent_hevy_workouts", return_value=mock_workouts), \
             patch("hevy_bridge.get_hevy_api_key", return_value="dummy_key"), \
             patch("os.path.isfile", return_value=False):
            from hevy_bridge import get_all_hevy_routines
            routines = get_all_hevy_routines(force_refresh=True)

            r1 = next(r for r in routines if r["id"] == "r1")
            self.assertEqual(r1["category_tag"], "Home DB")
            self.assertEqual(r1["folder_name"], "Dumbbell")
            self.assertEqual(r1["last_performed_at"], "2026-10-30T20:30:00Z")
            self.assertEqual(r1["times_completed"], 2)

            r2 = next(r for r in routines if r["id"] == "r2")
            self.assertEqual(r2["category_tag"], "Peloton")
            self.assertEqual(r2["folder_name"], "Peloton")
            self.assertEqual(r2["last_performed_at"], "")
            self.assertEqual(r2["times_completed"], 0)

    @patch("hevy_bridge.get_config")
    @patch("navidrome_client.list_navidrome_pulse_playlists")
    def test_enrich_routines_with_navidrome_only(self, mock_nav_pls, mock_cfg):
        """Verifies Hevy routines discover playlists on Navidrome when Plex is disabled."""
        from hevy_bridge import enrich_routines_with_sync_status

        mock_cfg.side_effect = lambda k, d=None: {
            "ENABLE_PLEX": "false",
            "ENABLE_NAVIDROME": "true",
        }.get(k, d)

        mock_nav_pls.return_value = {
            "success": True,
            "playlists": [
                {
                    "title": "[Pulse Hevy] - Home DB - Upper Body Post-Op Recovery & Hypertrophy Split",
                    "rating_key": "nav_pl_100",
                    "web_url": "http://navidrome.test:4533/app/#/playlist/nav_pl_100/show",
                    "duration_ms": 2160000,
                    "updated_at": 1700000000,
                }
            ]
        }

        routines = [
            {
                "id": "r1",
                "title": "[Home DB] Upper Body Post-Op Recovery & Hypertrophy Split",
                "updated_at": "2023-11-14T22:00:00Z",
                "exercises": ["Incline Bench Press"],
                "duration_minutes": 36,
            }
        ]

        enriched = enrich_routines_with_sync_status(routines, snapshot_path="/tmp/nonexistent_snap_test.json")
        self.assertEqual(len(enriched), 1)
        r = enriched[0]
        self.assertEqual(r["sync_status"], "synced")
        self.assertEqual(r["existing_playlist_title"], "[Pulse Hevy] - Home DB - Upper Body Post-Op Recovery & Hypertrophy Split")
        self.assertEqual(r["existing_playlist_id"], "nav_pl_100")
        self.assertIn("navidrome", r["destinations"])
        self.assertEqual(r["navidrome_web_url"], "http://navidrome.test:4533/app/#/playlist/nav_pl_100/show")

    @patch("ai_dj.generate_ai_playlist")
    def test_curate_and_push_hevy_routine_forwards_fit_bridge_mode(self, mock_gen):
        mock_gen.return_value = {
            "success": True,
            "tracks": [{"rating_key": 101, "title": "Lift Song", "artist": "Iron Artist", "duration_ms": 180000}],
            "rationale": "High energy lifting flow",
        }
        self.enterContext(patch("config.GEMINI_API_KEY", "fake_gemini_key"))
        with patch.dict(os.environ, {"GEMINI_API_KEY": "fake_gemini_key", "CADENCE_FIT_BRIDGE_MODE": "subtle"}):
            routine = {
                "id": "routine_123",
                "title": "Leg Day Power",
                "duration_minutes": 50,
                "exercises": [{"title": "Squat", "sets": [{}, {}]}],
            }
            res = hevy_bridge.curate_and_push_hevy_routine(
                routine,
                padding_pct=10,
                curation_mode="discovery",
                sonic_bridge_mode="expressive",
            )
            self.assertTrue(mock_gen.called)
            _, kwargs = mock_gen.call_args
            self.assertEqual(kwargs.get("origin"), "cadence_fit")
            self.assertEqual(kwargs.get("sonic_bridge_mode"), "expressive")
            self.assertEqual(kwargs.get("curation_mode"), "discovery")

    @patch("hevy_bridge.get_config")
    @patch("navidrome_client.list_navidrome_pulse_playlists")
    def test_enrich_routines_playlist_pushed_at_falls_back_to_snapshot(self, mock_nav_pls, mock_cfg):
        """When server playlist metadata omits updated_at/added_at, playlist_pushed_at falls back to snapshot pushed_at."""
        from hevy_bridge import enrich_routines_with_sync_status
        import json, tempfile

        mock_cfg.side_effect = lambda k, d=None: {"ENABLE_PLEX": "false", "ENABLE_NAVIDROME": "true"}.get(k, d)
        mock_nav_pls.return_value = {
            "success": True,
            "playlists": [{
                "title": "[Continuum Fit] - Upper Body",
                "rating_key": "nav_pl_999",
                "web_url": "http://nav.local/pl/999",
                "duration_ms": 1800000,
                "updated_at": 0,
            }],
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump({"id:r999": {"exercises": ["Bench Press"], "duration_minutes": 30, "pushed_at": 1796830345}}, tf)
            snap_path = tf.name
        try:
            routines = [{
                "id": "r999",
                "title": "Upper Body",
                "updated_at": "2026-12-09T15:20:00Z",
                "exercises": ["Bench Press"],
                "duration_minutes": 30,
            }]
            enriched = enrich_routines_with_sync_status(routines, snapshot_path=snap_path)
            self.assertEqual(len(enriched), 1)
            self.assertEqual(enriched[0]["playlist_pushed_at"], 1796830345)
        finally:
            if os.path.exists(snap_path):
                os.remove(snap_path)

if __name__ == "__main__":
    unittest.main()
