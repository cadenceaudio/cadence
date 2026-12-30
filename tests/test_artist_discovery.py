"""
tests/test_artist_discovery.py
Unit tests for Crate Digger artist discovery and wishlist modules.
Tests taste profile aggregation, similarity graph missing-neighbor scoring,
dormant artist ranking, zero-leakage filtering, and wishlist persistence.
"""
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import library_db
from dj import discovery, discovery_styles, wishlist


class TestArtistDiscovery(unittest.TestCase):
    def setUp(self):
        self.temp_db_fd, self.temp_db_path = tempfile.mkstemp(suffix=".sqlite")
        library_db.init_db(self.temp_db_path)

        # Seed sample tracks
        sample_tracks = [
            # High rotation artist 1: Washed Out
            {
                "rating_key": 101,
                "title": "Feel It All Around",
                "artist": "Washed Out",
                "album": "Life of Leisure",
                "year": 2009,
                "duration_ms": 195000,
                "genres": '["Indie Electronic", "Chillwave"]',
                "moods": '["Dreamy", "Hypnotic"]',
                "styles": '["Chillwave", "Synthpop"]',
                "user_rating": 10.0,
                "view_count": 25,
                "album_critic_rating": 8.5,
                "studio": "Sub Pop",
            },
            # High rotation artist 2: Cut Copy
            {
                "rating_key": 102,
                "title": "Lights & Music",
                "artist": "Cut Copy",
                "album": "In Ghost Colours",
                "year": 2008,
                "duration_ms": 277000,
                "genres": '["Alternative Dance", "Indie Electronic"]',
                "moods": '["Energetic", "Euphoric"]',
                "styles": '["Alternative Dance", "Nu-Disco"]',
                "user_rating": 9.0,
                "view_count": 18,
                "album_critic_rating": 9.0,
                "studio": "Modular",
            },
            # Dormant artist in library (0 plays): Small Black
            {
                "rating_key": 201,
                "title": "Despicable Dogs",
                "artist": "Small Black",
                "album": "Small Black EP",
                "year": 2009,
                "duration_ms": 210000,
                "genres": '["Indie Pop", "Chillwave"]',
                "moods": '["Atmospheric"]',
                "styles": '["Chillwave"]',
                "user_rating": 0.0,
                "view_count": 0,
                "album_critic_rating": 8.0,
                "studio": "Jagjaguwar",
            },
            # Dormant artist in library (2 plays): Toro y Moi
            {
                "rating_key": 202,
                "title": "Blessa",
                "artist": "Toro y Moi",
                "album": "Causers of This",
                "year": 2010,
                "duration_ms": 163000,
                "genres": '["Chillwave", "Indie Electronic"]',
                "moods": '["Chill"]',
                "styles": '["Chillwave"]',
                "user_rating": 0.0,
                "view_count": 2,
                "album_critic_rating": 8.2,
                "studio": "Carpark",
            },
        ]
        library_db.upsert_tracks_batch(sample_tracks, db_path=self.temp_db_path)

        # Seed similarity graph edges
        similarity_edges = [
            ("Washed Out", "Craft Spells"),
            ("Washed Out", "Small Black"),  # Already in library
            ("Washed Out", "Neon Indian"),  # Unowned
            ("Cut Copy", "Neon Indian"),    # Unowned, co-occurrence = 2!
            ("Cut Copy", "The Presets"),    # Unowned
        ]
        library_db.populate_artist_similarity(similarity_edges, db_path=self.temp_db_path)

    def tearDown(self):
        os.close(self.temp_db_fd)
        if os.path.exists(self.temp_db_path):
            os.remove(self.temp_db_path)

    def test_taste_profile_and_missing_neighbors(self):
        profile = discovery.get_taste_profile(db_path=self.temp_db_path)
        self.assertEqual(profile["total_library_artists"], 4)
        self.assertEqual(profile["active_rotation_artists_count"], 2)
        self.assertEqual(profile["dormant_artists_count"], 2)

        # Check missing neighbors
        neighbors = profile["top_missing_neighbors"]
        # Neon Indian should have shared_favorites_count = 2 (Washed Out + Cut Copy)
        neon = next((n for n in neighbors if n["artist_name"] == "Neon Indian"), None)
        self.assertIsNotNone(neon)
        self.assertEqual(neon["shared_favorites_count"], 2)

        # Small Black should NOT be in missing neighbors because it is owned!
        small_black_missing = next((n for n in neighbors if n["artist_name"] == "Small Black"), None)
        self.assertIsNone(small_black_missing)

    def test_dormant_artist_ranking(self):
        profile = discovery.get_taste_profile(db_path=self.temp_db_path)
        dormant = profile["dormant_candidates_sample"]
        self.assertEqual(len(dormant), 2)
        dormant_names = {d["artist_name"] for d in dormant}
        self.assertIn("Small Black", dormant_names)
        self.assertIn("Toro y Moi", dormant_names)

    def test_artist_stem_extraction(self):
        stems1 = library_db.extract_artist_stems("Daft Punk Feat. Pharrell & Nile Rodgers")
        self.assertEqual(stems1, ["Daft Punk", "Pharrell", "Nile Rodgers"])

        stems2 = library_db.extract_artist_stems("Röyksopp & Robyn")
        self.assertEqual(stems2, ["Röyksopp", "Robyn"])

        stems3 = library_db.extract_artist_stems("Ciara (Feat. Justin Timberlake)")
        self.assertEqual(stems3, ["Ciara", "Justin Timberlake"])

    def test_daft_punk_and_compound_artist_zero_leakage(self):
        # Add compound track
        compound_track = [{
            "rating_key": 301,
            "title": "Get Lucky",
            "artist": "Daft Punk Feat. Pharrell & Nile Rodgers",
            "album": "Random Access Memories",
            "year": 2013,
            "duration_ms": 248000,
            "genres": '["Nu-Disco"]',
            "moods": '["Groovy"]',
            "styles": '["French House"]',
            "user_rating": 10.0,
            "view_count": 40,
            "album_critic_rating": 9.5,
            "studio": "Columbia",
        }]
        library_db.upsert_tracks_batch(compound_track, db_path=self.temp_db_path)

        profile = discovery.get_taste_profile(db_path=self.temp_db_path)
        owned_exact = {library_db.normalize_artist_name(a): a for a in profile["owned_artists_manifest"]}
        owned_tokens = profile["owned_artists_tokens"]
        owned_albums = {library_db.normalize_artist_name(alb) for alb in profile["owned_albums_manifest"]}

        # 1. Plain "Daft Punk" must be recognized as owned
        self.assertTrue(discovery.is_artist_owned("Daft Punk", owned_exact, owned_tokens, owned_albums))

        # 2. Featured artists must be recognized as owned
        self.assertTrue(discovery.is_artist_owned("Pharrell", owned_exact, owned_tokens, owned_albums))
        self.assertTrue(discovery.is_artist_owned("Nile Rodgers", owned_exact, owned_tokens, owned_albums))

        # 3. Album collision check (e.g. recommending "Random Access Memories")
        self.assertTrue(discovery.is_artist_owned("Unknown Entity", owned_exact, owned_tokens, owned_albums, candidate_albums=["Random Access Memories"]))

        # 4. Genuine unowned artist is unowned
        self.assertFalse(discovery.is_artist_owned("Passion Pit", owned_exact, owned_tokens, owned_albums))

    def test_wishlist_lifecycle(self):
        art_sample = {
            "artist_name": "Test Artist Discovery",
            "lineage_category": "modern_scion",
            "connected_library_artists": ["Washed Out"],
            "essential_albums": [{"album_title": "Test Album", "release_year": 2024}],
        }
        # Add to wishlist
        ok = wishlist.add_to_wishlist(art_sample)
        self.assertTrue(ok)

        items = wishlist.get_wishlist_items()
        self.assertTrue(any(i["artist_name"] == "Test Artist Discovery" for i in items))

        # Export markdown
        md = wishlist.export_wishlist_markdown()
        self.assertIn("Test Artist Discovery", md)
        self.assertIn("Test Album", md)

        # Dismiss
        dismiss_ok = wishlist.dismiss_artist("Test Artist Discovery")
        self.assertTrue(dismiss_ok)
        dismissed = wishlist.get_dismissed_artist_names()
        self.assertIn("test artist discovery", dismissed)

        # Cleanup
        wishlist.remove_from_wishlist("Test Artist Discovery")

    def test_dismissal_context_cap_and_post_filtering(self):
        """Verifies prompt injection is capped to 40 items to safeguard LLM context window."""
        with patch("dj.discovery.get_dismissed_artist_names") as mock_dismissed:
            # Simulate 100 dismissed artists
            mock_dismissed.return_value = [f"Dismissed Artist {i}" for i in range(100)]
            profile = discovery.get_taste_profile(db_path=self.temp_db_path)
            sys_inst, user_query = discovery.build_crate_digger_prompt(profile)

            # Prompt should only include the first 40 to protect context window
            self.assertIn("Dismissed Artist 0", user_query)
            self.assertIn("Dismissed Artist 39", user_query)
            self.assertNotIn("Dismissed Artist 40", user_query)
            self.assertNotIn("Dismissed Artist 99", user_query)

    def test_discovery_reports_real_error_on_total_failure(self):
        """A failed discovery surfaces the real cause, not a bare generic message (regression: the toast
        used to just say "AI provider failed to generate structured discoveries." with nothing to act on)."""
        def fake_gemini(candidate_models, payload, key, timeout=120, is_free_tier=False, error_out=None):
            if error_out is not None:
                error_out.append("gemini-3.5-flash: HTTP 402")
            return None, None

        with patch("dj.discovery.get_taste_profile", return_value={}), \
                patch("dj.discovery.get_config", side_effect=lambda k, d="": {"GEMINI_API_KEY": "k"}.get(k, d)), \
                patch("dj.discovery.call_gemini_generate", side_effect=fake_gemini):
            result = discovery.discover_artists(unowned_count=4, dormant_count=2)
        self.assertFalse(result["success"])
        self.assertIn("HTTP 402", result["error"])

    def test_discovery_retries_smaller_after_a_failed_full_attempt(self):
        """Overlong requests are a frequent, recoverable cause of failure: retry once with fewer candidates
        before giving up, rather than failing outright on the first attempt."""
        calls = []

        def fake_gemini(candidate_models, payload, key, timeout=120, is_free_tier=False, error_out=None):
            calls.append(payload)
            if len(calls) == 1:
                if error_out is not None:
                    error_out.append("gemini-3.5-flash: timed out after 120s")
                return None, None
            return {"curation_overview": "x", "unowned_artists": [], "dormant_library_revisits": []}, "gemini-3.5-flash"

        with patch("dj.discovery.get_taste_profile", return_value={}), \
                patch("dj.discovery.get_config", side_effect=lambda k, d="": {"GEMINI_API_KEY": "k"}.get(k, d)), \
                patch("dj.discovery.call_gemini_generate", side_effect=fake_gemini):
            result = discovery.discover_artists(unowned_count=16, dormant_count=6)
        self.assertTrue(result["success"])
        self.assertEqual(len(calls), 2)

    def test_discovery_does_not_retry_an_already_small_request(self):
        """A request that was already small doesn't get retried smaller still -- there's nothing left to trim."""
        calls = []

        def fake_gemini(candidate_models, payload, key, timeout=120, is_free_tier=False, error_out=None):
            calls.append(payload)
            if error_out is not None:
                error_out.append("gemini-3.5-flash: HTTP 402")
            return None, None

        with patch("dj.discovery.get_taste_profile", return_value={}), \
                patch("dj.discovery.get_config", side_effect=lambda k, d="": {"GEMINI_API_KEY": "k"}.get(k, d)), \
                patch("dj.discovery.call_gemini_generate", side_effect=fake_gemini):
            result = discovery.discover_artists(unowned_count=6, dormant_count=2)
        self.assertFalse(result["success"])
        self.assertEqual(len(calls), 1)

    def test_gemini_timeout_scales_with_requested_candidate_count(self):
        seen_timeouts = []

        def fake_gemini(candidate_models, payload, key, timeout=120, is_free_tier=False, error_out=None):
            seen_timeouts.append(timeout)
            return {"curation_overview": "x", "unowned_artists": [], "dormant_library_revisits": []}, "gemini-3.5-flash"

        with patch("dj.discovery.get_taste_profile", return_value={}), \
                patch("dj.discovery.get_config", side_effect=lambda k, d="": {"GEMINI_API_KEY": "k"}.get(k, d)), \
                patch("dj.discovery.call_gemini_generate", side_effect=fake_gemini):
            discovery.discover_artists(unowned_count=4, dormant_count=2)
            discovery.discover_artists(unowned_count=16, dormant_count=6)
        self.assertLess(seen_timeouts[0], seen_timeouts[1])
        self.assertGreater(seen_timeouts[1], 120)

    def test_discovery_schemas_include_styles_and_prompt_spread(self):
        gem_props = discovery.DISCOVERY_SCHEMA_GEMINI["properties"]["unowned_artists"]["items"]["properties"]
        gem_req = discovery.DISCOVERY_SCHEMA_GEMINI["properties"]["unowned_artists"]["items"]["required"]
        self.assertIn("styles", gem_props)
        self.assertIn("styles", gem_req)

        oai_props = discovery.DISCOVERY_SCHEMA_OPENAI["schema"]["properties"]["unowned_artists"]["items"]["properties"]
        oai_req = discovery.DISCOVERY_SCHEMA_OPENAI["schema"]["properties"]["unowned_artists"]["items"]["required"]
        self.assertIn("styles", oai_props)
        self.assertIn("styles", oai_req)

        prof = {"top_style_clusters": ["Trip-Hop", "Indie Electronic", "Dance-Rock"], "active_artists_sample": [], "dormant_candidates_sample": [], "top_missing_neighbors": []}
        _, q_all = discovery.build_crate_digger_prompt(prof, style_lens="All")
        self.assertIn("Trip-Hop, Indie Electronic, Dance-Rock", q_all)
        _, q_one = discovery.build_crate_digger_prompt(prof, style_lens="Trip-Hop")
        self.assertNotIn("Preferred Style Clusters", q_one)

    def test_hydrate_discovery_styles_and_merge_sessions(self):
        style_map = discovery_styles.build_artist_style_map(self.temp_db_path)
        unowned = [
            {"artist_name": "Neon Indian", "styles": ["Chillwave", "chillwave", "Synth-Pop"], "connected_library_artists": ["Washed Out"]},
            {"artist_name": "Craft Spells", "connected_library_artists": ["Washed Out"]},
        ]
        dormant = [{"artist_name": "Small Black", "connected_library_artists": ["Washed Out"]}]

        discovery_styles.hydrate_discovery_styles(unowned, dormant, style_lens="Trip-Hop", artist_style_map=style_map)
        self.assertEqual(unowned[0]["styles"], ["Trip-Hop", "Chillwave", "Synth-Pop"])
        self.assertEqual(unowned[1]["styles"], ["Trip-Hop", "Chillwave", "Synthpop"])
        self.assertEqual(dormant[0]["styles"], ["Trip-Hop", "Chillwave"])

        existing = {
            "success": True,
            "curation_overview": "Old",
            "unowned_artists": [{"artist_name": "Neon Indian"}, {"artist_name": "Com Truise"}],
            "dormant_library_revisits": [{"artist_name": "Small Black"}],
        }
        incoming = {
            "success": True,
            "curation_overview": "Trip-Hop focus",
            "unowned_artists": [{"artist_name": "Portishead"}, {"artist_name": "Neon Indian"}],
            "dormant_library_revisits": [{"artist_name": "Toro y Moi"}],
        }
        merged = discovery_styles.merge_discovery_sessions(existing, incoming)
        self.assertEqual([a["artist_name"] for a in merged["unowned_artists"]], ["Portishead", "Neon Indian", "Com Truise"])
        self.assertEqual([a["artist_name"] for a in merged["dormant_library_revisits"]], ["Toro y Moi", "Small Black"])
        self.assertEqual(merged["total_unowned"], 3)
        self.assertEqual(merged["total_dormant"], 2)


if __name__ == "__main__":
    from unittest.mock import patch
    unittest.main()
