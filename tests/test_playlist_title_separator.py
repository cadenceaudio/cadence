"""Every Cadence playlist title is `[Tag] - Name`: normalised at creation, classified consistently."""
import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

import jellyfin_playlists
import navidrome_client
import plex_client
from core import playlist_classes as pc


class NormalizeTitleTests(unittest.TestCase):
    def test_adds_missing_separator(self):
        self.assertEqual(pc.normalize_title("[Sonic Depth] Flashflood (Close Sonic Match)"), "[Sonic Depth] - Flashflood (Close Sonic Match)")
        self.assertEqual(pc.normalize_title("[Song Path] A → B"), "[Song Path] - A → B")

    def test_fixes_spacing_variants(self):
        for raw in ("[Cadence Fit]-Leg Day", "[Cadence Fit] -Leg Day", "[Cadence Fit]   -   Leg Day", "  [Cadence Fit] - Leg Day "):
            self.assertEqual(pc.normalize_title(raw), "[Cadence Fit] - Leg Day", raw)

    def test_already_correct_and_special_titles_unchanged(self):
        for t in (
            "[Cadence] - Continuous",
            "[Cadence] - Continuous · Morning",
            "[Cadence] - Daily • Monday",
            "[Cadence AI] - Mellow",
            "[Cadence]",
            "My own playlist",
            "My - Own - Hyphenated Playlist",
            "",
        ):
            self.assertEqual(pc.normalize_title(t), t)
        self.assertEqual(pc.normalize_title(pc.normalize_title("[AI] Chill")), "[AI] - Chill")  # idempotent

    def test_navibeat_two_level_cap_and_leaf_sanitization(self):
        cases = [
            (
                "[Cadence AI] - Krush Hour: Abstract Beats & Nocturnal Trip-Hop",
                "[Cadence AI] - Krush Hour: Abstract Beats & Nocturnal Trip\u2011Hop",
                1,
            ),
            (
                "[Cadence Fit] - Cables/Pins - Upper Body & Core Post-Op Recovery Split",
                "[Cadence Fit] - Cables/Pins - Upper Body & Core Post\u2011Op Recovery Split",
                2,
            ),
            (
                "[Cadence Fit] - Gym Machine - 100% Pin-Selected - Lower Body & Core",
                "[Cadence Fit] - Gym Machine - 100% Pin\u2011Selected \u00b7 Lower Body & Core",
                2,
            ),
            (
                "[Cadence Fit] - Gym Machine - 100% Pin-Selected - Post-Op Extremity Bridge (Week 2 Deload)",
                "[Cadence Fit] - Gym Machine - 100% Pin\u2011Selected \u00b7 Post\u2011Op Extremity Bridge (Week 2 Deload)",
                2,
            ),
            (
                "[Cadence Fit] - Home DB - Full Body & Core",
                "[Cadence Fit] - Home DB - Full Body & Core",
                2,
            ),
            (
                "[Cadence] - Picks • Art Pop",
                "[Cadence] - Picks \u00b7 Art Pop",
                1,
            ),
            (
                "[Cadence] - Picks • Hip-Hop",
                "[Cadence] - Picks \u00b7 Hip\u2011Hop",
                1,
            ),
            (
                "[Cadence] - Dust Off • Alt-J",
                "[Cadence] - Dust Off \u2022 Alt\u2011J",
                1,
            ),
        ]
        for raw, expected, expected_hyphens in cases:
            out = pc.normalize_title(raw)
            self.assertEqual(out, expected)
            self.assertEqual(out.count("-"), expected_hyphens, out)
            self.assertEqual(pc.normalize_title(out), out)  # idempotent

    def test_sonic_depth_and_song_path_are_managed(self):
        self.assertEqual(pc.classify("[Sonic Depth] - Flashflood (Close Sonic Match)"), "managed")
        self.assertEqual(pc.classify("[Song Path] - A → B"), "managed")


class CreatePathsNormalizeTests(unittest.TestCase):
    def test_navidrome_push_creates_normalised_name_and_replaces_legacy_hyphen_title(self):
        legacy = "[Cadence AI] - Nocturnal Trip-Hop"
        with patch("navidrome_client.resolve_tracks_to_navidrome", return_value=["s1"]), \
             patch("navidrome_client.get_navidrome_playlists", return_value={"success": True, "playlists": [{"id": "old1", "name": legacy}]}), \
             patch("navidrome_client.delete_navidrome_playlist") as delete_pl, \
             patch("navidrome_client._send_subsonic_request", return_value=(True, {"playlist": {"id": "p1"}}, None)) as send:
            navidrome_client.push_playlist_to_navidrome(legacy, [{"title": "t"}])
        create = [c for c in send.call_args_list if c.args[0] == "createPlaylist"][0]
        self.assertEqual(create.kwargs["params"]["name"], "[Cadence AI] - Nocturnal Trip\u2011Hop")
        delete_pl.assert_called_once()
        self.assertEqual(delete_pl.call_args.args[0], "old1")

    def test_plex_create_normalises_and_replaces_legacy_hyphen_title(self):
        legacy = "[Cadence AI] - Nocturnal Trip-Hop"
        reply = json.dumps({"MediaContainer": {"Metadata": [{"ratingKey": "9", "leafCount": 1}]}}).encode(), "http://plex.test"
        with patch("plex_client._send_resilient_request", return_value=reply) as send, \
             patch("plex_client.list_ai_playlists", return_value={"success": True, "playlists": [{"rating_key": "5", "title": legacy}]}), \
             patch("plex_client.delete_playlist") as delete_pl, \
             patch("plex_client.enforce_ai_roster_limit"):
            res = plex_client.create_audio_playlist(legacy, ["1"], machine_id="m", base_url="http://plex.test", token="t")
        self.assertEqual(res["title"], "[Cadence AI] - Nocturnal Trip\u2011Hop")
        self.assertIn("Trip", send.call_args_list[0].args[0])
        delete_pl.assert_called_once()
        self.assertEqual(delete_pl.call_args.args[0], "5")

    def test_jellyfin_is_same_slot_matches_legacy_and_normalized(self):
        self.assertTrue(
            jellyfin_playlists._is_same_slot(
                "[Cadence] - Picks \u00b7 Hip\u2011Hop",
                "[Cadence] - Picks \u2022 Hip-Hop",
            )
        )


if __name__ == "__main__":
    unittest.main()
