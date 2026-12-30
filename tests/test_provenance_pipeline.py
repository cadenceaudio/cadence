"""
tests/test_provenance_pipeline.py
Unit tests for end-to-end curation provenance persistence and envelope transformations.
"""
from datetime import datetime, timezone
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

SRC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import smart_dj
from state.models import (
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)
from state.repository import StateRepository


class TestProvenancePipeline(unittest.TestCase):
    def test_envelope_to_wire_dict_and_from_dict_preserves_provenance(self):
        cand = ModelCandidatePayload(
            model_id="gemini-2.5-flash",
            provider="gemini",
            playlist_title="Test Mix",
            rationale="Flow test",
            tracks=[StagedTrack(rating_key=101, title="Track 1", artist="Artist A")],
            track_count=1,
            duration_minutes=3.5,
        )
        prov = {
            "sonic_engine": "audiomuse",
            "sonic_label": "AudioMuse-AI Sound Match",
            "sonic_status": "active",
            "sonic_summary": "1 sound-alike bridge track placed.",
            "bridges_count": 1,
            "audiomuse_bridges": 1,
            "plex_bridges": 0,
            "volume_matched": True,
            "volume_label": "Seamless Volume Matching",
            "volume_summary": "Volume normalized.",
            "max_loudness_delta_db": 1.2,
            "skip_protection_label": "Smart Skip Protection Active",
            "skip_summary": "Fresh tracks.",
            "benched_skips_count": 0,
            "biometric_label": "High Energy Morning",
            "biometric_summary": "Oura Readiness: 88",
            "weather_summary": "55°F Crisp Autumn Morning",
            "modules": [
                {
                    "module_id": "llm_curator",
                    "display_name": "AI Curator (Gemini 2.5 Flash)",
                    "category": "llm",
                    "status": "active",
                    "data_returned": "Selected 15 tracks from candidate pool",
                },
                {
                    "module_id": "oura_biometrics",
                    "display_name": "Oura Ring Biometrics",
                    "category": "biometric",
                    "status": "active",
                    "data_returned": "Readiness: 88",
                },
            ],
        }

        env = StagedPlaylistEnvelope(
            candidate_a=cand,
            origin="daily_pulse",
            prompt_used="Autumn energy",
            curation_provenance=prov,
        )

        wire = env.to_wire_dict()
        self.assertIn("curation_provenance", wire)
        self.assertEqual(wire["curation_provenance"]["sonic_engine"], "audiomuse")
        self.assertEqual(len(wire["curation_provenance"]["modules"]), 2)

        # Hydrate back
        hydrated = StagedPlaylistEnvelope.from_dict(wire)
        self.assertIsNotNone(hydrated.curation_provenance)
        self.assertEqual(hydrated.curation_provenance["sonic_engine"], "audiomuse")
        self.assertEqual(len(hydrated.curation_provenance["modules"]), 2)
        self.assertEqual(hydrated.curation_provenance["modules"][0]["module_id"], "llm_curator")

    def test_state_repository_roundtrip_preserves_provenance(self):
        cand = ModelCandidatePayload(
            model_id="gemini-2.5-flash",
            provider="gemini",
            playlist_title="Repo Test",
            rationale="Rationale",
            tracks=[],
            track_count=0,
            duration_minutes=0.0,
        )
        prov = {
            "sonic_engine": "plex",
            "sonic_label": "Plex Sonic Analysis",
            "sonic_status": "active",
            "modules": [{"module_id": "plex_sonic", "display_name": "Plex Sonic"}],
        }
        env = StagedPlaylistEnvelope(candidate_a=cand, curation_provenance=prov)

        repo = StateRepository()
        repo.save_staged_playlist(env)

        loaded = repo.load_staged_playlist()
        self.assertIsNotNone(loaded)
        self.assertIsNotNone(loaded.curation_provenance)
        self.assertEqual(loaded.curation_provenance["sonic_engine"], "plex")
        self.assertEqual(len(loaded.curation_provenance["modules"]), 1)

        repo.clear_staged_playlist()
        self.assertIsNone(repo.load_staged_playlist())

    def test_infer_provenance_from_ai_archive_sets_llm_module_and_model(self):
        from dj.archive_inference import infer_provenance_from_archive
        data = {
            "title": "[Cadence AI] - Midnight Drift: Hushed Trip-Hop for After Hours",
            "model": "gemini-3.5-flash",
            "tracks": [{"title": "Track 1", "artist": "Artist 1", "duration_ms": 180000}],
        }
        prov = infer_provenance_from_archive(data)
        self.assertEqual(prov["model"], "gemini-3.5-flash")
        llm_mod = next((m for m in prov["modules"] if m["module_id"] == "llm_curator"), None)
        self.assertIsNotNone(llm_mod)
        self.assertEqual(llm_mod["category"], "llm")
        self.assertEqual(llm_mod["status"], "active")
        self.assertIn("gemini-3.5-flash", llm_mod["display_name"])

    def test_infer_provenance_from_local_archive_sets_local_curator(self):
        from dj.archive_inference import infer_provenance_from_archive
        data = {
            "title": "My Favorite Tracks",
            "model": "smart_local",
            "tracks": [{"title": "Track 1", "artist": "Artist 1", "duration_ms": 180000}],
        }
        prov = infer_provenance_from_archive(data)
        self.assertEqual(prov["model"], "")
        local_mod = next((m for m in prov["modules"] if m["module_id"] == "local_curator"), None)
        self.assertIsNotNone(local_mod)
        self.assertEqual(local_mod["category"], "acoustic")
        self.assertEqual(local_mod["display_name"], "Local Sonic DJ")

    def test_build_provenance_payload_resolves_model(self):
        from dj.provenance import ProvenanceLedger, build_provenance_payload
        ledger = ProvenanceLedger()
        ledger.record_module(
            module_id="llm_curator",
            display_name="AI Curator (gemini-3.5-flash)",
            category="llm",
            status="active",
            metrics=[{"label": "Model", "value": "gemini-3.5-flash"}],
        )
        prov = build_provenance_payload(ledger=ledger)
        self.assertEqual(prov["model"], "gemini-3.5-flash")


if __name__ == "__main__":
    unittest.main()
