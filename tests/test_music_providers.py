#!/usr/bin/env python3
"""
Unit tests for Cadence pluggable music provider architecture.
Tests BaseMusicProvider, StandardTrack, StandardPlaylist, and MusicProviderRegistry.
Zero external dependencies: uses unittest and unittest.mock standard library only.
"""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from providers.music.base import BaseMusicProvider, StandardTrack, StandardPlaylist
from providers.music.plex_provider import PlexMusicProvider
from providers.music.navidrome_provider import NavidromeMusicProvider
from providers.music.jellyfin_provider import JellyfinMusicProvider
from providers.music.registry import MusicProviderRegistry, get_music_registry


class TestMusicProviders(unittest.TestCase):
    """Test suite for music provider contracts and registry."""

    def test_standard_track_entity(self):
        """Verifies StandardTrack serialization and deserialization."""
        track = StandardTrack(
            title="Solaris Drift",
            artist="Synthwave Collective",
            album="Neon Nights",
            duration_ms=214000,
            provider="navidrome",
            provider_track_id="trk_999",
            rating=9.5,
            rating_key="rk_123",
            web_url="http://navidrome.local/#/track/trk_999",
            extra={"bpm": 128},
        )
        d = track.to_dict()
        self.assertEqual(d["title"], "Solaris Drift")
        self.assertEqual(d["artist"], "Synthwave Collective")
        self.assertEqual(d["duration_ms"], 214000)
        self.assertEqual(d["provider"], "navidrome")
        self.assertEqual(d["rating"], 9.5)
        self.assertEqual(d["extra"]["bpm"], 128)

        reconstructed = StandardTrack.from_dict(d)
        self.assertEqual(reconstructed.title, track.title)
        self.assertEqual(reconstructed.artist, track.artist)
        self.assertEqual(reconstructed.rating, 9.5)
        self.assertEqual(reconstructed.extra["bpm"], 128)

    def test_standard_playlist_entity(self):
        """Verifies StandardPlaylist serialization and deserialization."""
        pl = StandardPlaylist(
            id="pl_42",
            title="Morning Momentum",
            track_count=18,
            duration_ms=3600000,
            web_url="https://app.plex.tv/desktop/#!/playlist/pl_42",
            provider="plex",
            description="Upbeat morning routine tracks",
            extra={"vibe": "optimistic"},
        )
        d = pl.to_dict()
        self.assertEqual(d["id"], "pl_42")
        self.assertEqual(d["title"], "Morning Momentum")
        self.assertEqual(d["track_count"], 18)
        self.assertEqual(d["provider"], "plex")

        reconstructed = StandardPlaylist.from_dict(d)
        self.assertEqual(reconstructed.id, "pl_42")
        self.assertEqual(reconstructed.title, "Morning Momentum")
        self.assertEqual(reconstructed.track_count, 18)

    def test_music_provider_registry_initialization(self):
        """Verifies default provider registration in MusicProviderRegistry."""
        registry = MusicProviderRegistry()
        all_p = registry.all_providers()
        self.assertGreaterEqual(len(all_p), 3)

        pids = [p.id for p in all_p]
        self.assertIn("plex", pids)
        self.assertIn("navidrome", pids)

        plex_p = registry.get("plex")
        self.assertIsInstance(plex_p, PlexMusicProvider)
        self.assertEqual(plex_p.id, "plex")
        self.assertEqual(plex_p.display_name, "Plex Media Server")

        nav_p = registry.get("navidrome")
        self.assertIsInstance(nav_p, NavidromeMusicProvider)
        self.assertEqual(nav_p.id, "navidrome")

        jelly_p = registry.get("jellyfin")
        self.assertIsInstance(jelly_p, JellyfinMusicProvider)
        self.assertEqual(jelly_p.id, "jellyfin")
        self.assertEqual(jelly_p.display_name, "Jellyfin Media Server")

    def test_capabilities_envelope(self):
        """Verifies get_capabilities envelope structure for UI conditioning."""
        registry = MusicProviderRegistry()
        caps = registry.get_capabilities()
        self.assertIn("providers", caps)
        self.assertIn("configured_provider_ids", caps)
        self.assertIn("active_provider_ids", caps)
        self.assertIn("total_registered", caps)
        self.assertGreaterEqual(caps["total_registered"], 3)

        plex_caps = caps["providers"]["plex"]
        self.assertEqual(plex_caps["id"], "plex")
        self.assertTrue(plex_caps["has_sonic_analysis"])
        self.assertEqual(plex_caps["icon"], "play.circle.fill")

        nav_caps = caps["providers"]["navidrome"]
        self.assertEqual(nav_caps["id"], "navidrome")
        self.assertFalse(nav_caps["has_sonic_analysis"])
        self.assertEqual(nav_caps["icon"], "antenna.radiowaves.left.and.right")

    @patch.object(PlexMusicProvider, "delete_playlist", return_value=True)
    @patch.object(NavidromeMusicProvider, "delete_playlist", return_value=True)
    @patch.object(PlexMusicProvider, "is_configured", return_value=True)
    @patch.object(NavidromeMusicProvider, "is_configured", return_value=True)
    def test_delete_playlist_everywhere(self, mock_nav_cfg, mock_plex_cfg, mock_nav_del, mock_plex_del):
        """Verifies coordinated delete_playlist_everywhere across configured providers."""
        registry = MusicProviderRegistry()
        results = registry.delete_playlist_everywhere(
            title="Heavy Pull Day",
            ids={"plex": "plex_pl_100", "navidrome": "nav_pl_200"}
        )
        self.assertIn("plex", results)
        self.assertIn("navidrome", results)
        self.assertTrue(results["plex"])
        self.assertTrue(results["navidrome"])


if __name__ == "__main__":
    unittest.main()
