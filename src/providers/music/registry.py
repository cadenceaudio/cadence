#!/usr/bin/env python3
"""
Music Provider Registry for Cadence.
Manages pluggable music providers and delivers system-wide capability envelopes.
Standard library only: zero external dependencies.
"""
from typing import Dict, List, Optional, Any
from providers.music.base import BaseMusicProvider, StandardPlaylist
from providers.music.plex_provider import PlexMusicProvider
from providers.music.navidrome_provider import NavidromeMusicProvider
from providers.music.jellyfin_provider import JellyfinMusicProvider


class MusicProviderRegistry:
    """Central registry and dispatch coordinator for all music providers."""

    def __init__(self):
        self._providers: Dict[str, BaseMusicProvider] = {}
        # Register core built-in and extensible providers
        self.register(PlexMusicProvider())
        self.register(NavidromeMusicProvider())
        self.register(JellyfinMusicProvider())

    def register(self, provider: BaseMusicProvider):
        """Registers a provider instance."""
        self._providers[provider.id] = provider

    def get(self, provider_id: str) -> Optional[BaseMusicProvider]:
        """Retrieves a provider by id."""
        return self._providers.get(provider_id)

    def all_providers(self) -> List[BaseMusicProvider]:
        """Returns all registered providers."""
        return list(self._providers.values())

    def configured_providers(self) -> List[BaseMusicProvider]:
        """Returns providers whose credentials/configurations are present."""
        return [p for p in self._providers.values() if p.is_configured()]

    def active_providers(self) -> List[BaseMusicProvider]:
        """Returns providers that are configured AND healthy/reachable."""
        return [p for p in self.configured_providers() if p.is_healthy()]

    def get_capabilities(self, fresh_health: bool = False) -> Dict[str, Any]:
        """
        Delivers the comprehensive capabilities envelope consumed by the macOS companion
        and CLI --status for dynamic UI conditioning.
        """
        providers_status = {}
        for pid, p in self._providers.items():
            providers_status[pid] = p.get_capabilities(fresh_health=fresh_health)

        configured = [pid for pid, status in providers_status.items() if status["configured"]]
        active = [pid for pid, status in providers_status.items() if status["healthy"]]

        return {
            "providers": providers_status,
            "configured_provider_ids": configured,
            "active_provider_ids": active,
            "total_registered": len(self._providers),
            "total_configured": len(configured),
            "total_active": len(active),
            "has_primary_library": len(configured) > 0,
        }

    def delete_playlist_everywhere(self, title: str, ids: Dict[str, str]) -> Dict[str, bool]:
        """
        Executes unified deletion across all targeted or registered providers.
        ids maps provider_id -> provider-specific playlist ID (e.g. {"plex": "123", "navidrome": "pl_1"}).
        """
        results = {}
        for pid, provider in self._providers.items():
            if not provider.is_configured():
                continue
            target_id = ids.get(pid, "")
            success = provider.delete_playlist(playlist_id=target_id, title=title)
            results[pid] = success
        return results

    def get_all_playlists(self) -> Dict[str, List[StandardPlaylist]]:
        """Collects active playlists categorized by provider."""
        results = {}
        for pid, provider in self._providers.items():
            if provider.is_configured():
                results[pid] = provider.get_playlists()
        return results


# Global singleton instance
_GLOBAL_REGISTRY: Optional[MusicProviderRegistry] = None


def get_music_registry() -> MusicProviderRegistry:
    """Returns the process-wide MusicProviderRegistry singleton."""
    global _GLOBAL_REGISTRY
    if _GLOBAL_REGISTRY is None:
        _GLOBAL_REGISTRY = MusicProviderRegistry()
    return _GLOBAL_REGISTRY
