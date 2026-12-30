"""
tests/test_volume_matching.py
Unit tests verifying truthful volume matching telemetry, loudness ingestion,
and zero-default honest fallback across candidate parsing, engine staging,
and playlist archiving.
"""
import os
import sys
import unittest

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from dj.candidates import parse_raw_into_staged_tracks, backfill_duration_gap
from dj.sonic_bridge import annotate_loudness_deltas, smooth_loudness_transitions
from dj.playlist_archive import infer_provenance_from_archive, list_archived_playlists, get_archive_dir
import json
import tempfile
from pathlib import Path


class TestVolumeMatching(unittest.TestCase):
    def test_parse_raw_into_staged_tracks_preserves_loudness_lufs(self):
        lookup = {
            101: {
                "rating_key": 101,
                "title": "Track One",
                "artist": "Artist A",
                "album": "Album A",
                "duration_ms": 200000,
                "user_rating": 8.0,
                "loudness_lufs": -14.2,
                "genres": "Electronic",
                "moods": "Energetic",
            },
            102: {
                "rating_key": 102,
                "title": "Track Two",
                "artist": "Artist B",
                "album": "Album B",
                "duration_ms": 190000,
                "user_rating": 7.0,
                "loudness_lufs": -12.7,
                "genres": "House",
                "moods": "Upbeat",
            },
        }
        raw_dict = {
            "target_phases": [
                {"rating_key": 101, "phase": "ignition", "reason": "Opener"},
                {"rating_key": 102, "phase": "peak", "reason": "Climax"},
            ]
        }
        staged, _ = parse_raw_into_staged_tracks(
            raw_dict=raw_dict,
            lookup=lookup,
            hard_exclude_keys=set(),
            hard_exclude_sigs=set(),
            duration_minutes=10,
        )
        self.assertEqual(len(staged), 2)
        self.assertEqual(staged[0]["loudness_lufs"], -14.2)
        self.assertEqual(staged[1]["loudness_lufs"], -12.7)

    def test_backfill_duration_gap_preserves_loudness_lufs(self):
        candidates = [
            {
                "rating_key": 201,
                "title": "Backfill 1",
                "artist": "Artist C",
                "album": "Album C",
                "duration_ms": 180000,
                "user_rating": 8.0,
                "loudness_lufs": -13.5,
            }
        ]
        staged_tracks = [
            {"rating_key": 101, "title": "Existing", "artist": "Artist A", "duration_ms": 180000, "phase": "flow", "loudness_lufs": -14.0}
        ]
        # Target duration 65 mins so backfill triggers
        target_ms = 65 * 60 * 1000
        filled, _ = backfill_duration_gap(
            staged_tracks=staged_tracks,
            total_dur_ms=180000,
            target_ms=target_ms,
            duration_minutes=65,
            candidates=candidates,
            seen_keys={101},
            seen_signatures=set(),
            artist_counts={"artist a": 1},
        )
        self.assertEqual(len(filled), 2)
        self.assertEqual(filled[1]["loudness_lufs"], -13.5)

    def test_annotate_loudness_deltas_with_and_without_loudness(self):
        # With loudness data
        measured_tracks = [
            {"title": "T1", "loudness_lufs": -14.0},
            {"title": "T2", "loudness_lufs": -12.2},
            {"title": "T3", "loudness_lufs": -13.1},
        ]
        annotated = annotate_loudness_deltas(measured_tracks)
        self.assertIsNone(annotated[0].get("loudness_delta_db"))
        self.assertEqual(annotated[1].get("loudness_delta_db"), 1.8)
        self.assertEqual(annotated[2].get("loudness_delta_db"), -0.9)

        # Without loudness data (unmeasured)
        unmeasured_tracks = [
            {"title": "T1", "loudness_lufs": None},
            {"title": "T2", "loudness_lufs": None},
        ]
        annotated_unmeasured = annotate_loudness_deltas(unmeasured_tracks)
        self.assertIsNone(annotated_unmeasured[0].get("loudness_delta_db"))
        self.assertIsNone(annotated_unmeasured[1].get("loudness_delta_db"))

    def test_infer_provenance_reports_not_measured_when_tracks_lack_loudness(self):
        archive_data = {
            "title": "Summer Run",
            "model": "gemini-2.5-flash",
            "summary": "Outdoor run",
            "tracks": [
                {"title": "Track 1", "artist": "Artist 1", "loudness_lufs": None},
                {"title": "Track 2", "artist": "Artist 2", "loudness_lufs": None},
            ],
        }
        prov = infer_provenance_from_archive(archive_data)
        self.assertFalse(prov["volume_matched"])
        self.assertEqual(prov["volume_label"], "Volume Matching (Not Measured)")
        self.assertEqual(prov["max_loudness_delta_db"], 0.0)
        self.assertIn("not analyzed", prov["volume_summary"].lower())

        # Verify module status in modules list
        loudness_module = next((m for m in prov["modules"] if m["module_id"] == "loudness_matching"), None)
        self.assertIsNotNone(loudness_module)
        self.assertEqual(loudness_module["status"], "standby")
        self.assertEqual(loudness_module["data_returned"], "Not measured")

    def test_infer_provenance_reports_seamless_when_tracks_have_loudness(self):
        archive_data = {
            "title": "Summer Run",
            "model": "gemini-2.5-flash",
            "summary": "Outdoor run",
            "tracks": [
                {"title": "Track 1", "artist": "Artist 1", "loudness_delta_db": 1.4},
                {"title": "Track 2", "artist": "Artist 2", "loudness_delta_db": 2.1},
            ],
        }
        prov = infer_provenance_from_archive(archive_data)
        self.assertTrue(prov["volume_matched"])
        self.assertEqual(prov["volume_label"], "Seamless Volume Matching")
        self.assertEqual(prov["max_loudness_delta_db"], 2.1)
        self.assertIn("2.1 dB", prov["volume_summary"])

        loudness_module = next((m for m in prov["modules"] if m["module_id"] == "loudness_matching"), None)
        self.assertIsNotNone(loudness_module)
        self.assertEqual(loudness_module["status"], "active")
        self.assertIn("2.1 dB", loudness_module["data_returned"])

    def test_legacy_archive_auto_heals_unmeasured_provenance(self):
        archive_dir = get_archive_dir()
        test_file = archive_dir / "legacy_test_archive.json"
        try:
            legacy_payload = {
                "playlist_id": "legacy_test_archive",
                "title": "Legacy Mix",
                "model": "gemini-2.5-flash",
                "summary": "Old mix",
                "pushed_at": "2026-10-01T10:00:00Z",
                "tracks": [
                    {"title": "Track 1", "artist": "Artist 1"},
                    {"title": "Track 2", "artist": "Artist 2"},
                ],
                "curation_provenance": {
                    "volume_matched": True,
                    "volume_label": "Seamless Volume Matching",
                    "volume_summary": "Peak loudness delta constrained to 1.8 dB across track sequence.",
                    "max_loudness_delta_db": 1.8,
                },
            }
            with open(test_file, "w", encoding="utf-8") as f:
                json.dump(legacy_payload, f)

            from dj.playlist_archive import get_archived_playlist
            healed = get_archived_playlist("legacy_test_archive")
            self.assertIsNotNone(healed)
            prov = healed.get("curation_provenance", {})
            self.assertFalse(prov.get("volume_matched"))
            self.assertEqual(prov.get("volume_label"), "Volume Matching (Not Measured)")
            self.assertEqual(prov.get("max_loudness_delta_db"), 0.0)
        finally:
            if test_file.exists():
                test_file.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
