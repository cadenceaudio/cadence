#!/usr/bin/env python3
"""
Base classes and contract interfaces for pluggable music providers in Cadence.
Standard library only: zero external dependencies.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import time
from typing import Optional, Dict, Any, List


@dataclass
class StandardTrack:
    """Standardized track entity across all music sources."""
    title: str
    artist: str
    album: str = ""
    duration_ms: int = 0
    provider: str = ""
    provider_track_id: str = ""
    rating: Optional[float] = None
    rating_key: Optional[str] = None
    web_url: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "duration_ms": self.duration_ms,
            "provider": self.provider,
            "provider_track_id": self.provider_track_id,
            "rating": self.rating,
            "rating_key": self.rating_key,
            "web_url": self.web_url,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandardTrack":
        return cls(
            title=data.get("title", ""),
            artist=data.get("artist", ""),
            album=data.get("album", ""),
            duration_ms=int(data.get("duration_ms") or 0),
            provider=data.get("provider", ""),
            provider_track_id=str(data.get("provider_track_id") or ""),
            rating=float(data["rating"]) if data.get("rating") is not None else None,
            rating_key=str(data.get("rating_key")) if data.get("rating_key") else None,
            web_url=data.get("web_url"),
            extra=data.get("extra") or {},
        )


@dataclass
class StandardPlaylist:
    """Standardized playlist metadata entity across all music servers."""
    id: str
    title: str
    track_count: int = 0
    duration_ms: int = 0
    web_url: Optional[str] = None
    provider: str = ""
    description: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "track_count": self.track_count,
            "duration_ms": self.duration_ms,
            "web_url": self.web_url,
            "provider": self.provider,
            "description": self.description,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandardPlaylist":
        return cls(
            id=str(data.get("id", "")),
            title=data.get("title", ""),
            track_count=int(data.get("track_count") or 0),
            duration_ms=int(data.get("duration_ms") or 0),
            web_url=data.get("web_url"),
            provider=data.get("provider", ""),
            description=data.get("description", ""),
            extra=data.get("extra") or {},
        )


class BaseMusicProvider(ABC):
    """
    Abstract interface for pluggable music providers (Plex, Navidrome, Jellyfin).
    """

    @property
    @abstractmethod
    def id(self) -> str:
        """Unique provider identifier (e.g. 'plex', 'navidrome', 'jellyfin')."""
        pass

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable display name (e.g. 'Plex Media Server')."""
        pass

    @property
    def icon_name(self) -> str:
        """System SF Symbol icon name."""
        return "music.note"

    @property
    def color_hex(self) -> str:
        """Default accent branding hex color."""
        return "#E5A00D"

    @abstractmethod
    def is_configured(self) -> bool:
        """Returns True if the required credentials/tokens/URLs exist."""
        pass

    _health_cache: Dict[str, Any] = {}

    @abstractmethod
    def is_healthy(self) -> bool:
        """Returns True if the server/service is online and reachable."""
        pass

    def cached_is_healthy(self, max_age_seconds: float = 60.0) -> bool:
        """Returns cached health status if checked within max_age_seconds, otherwise pings."""
        now = time.time()
        cached = self._health_cache.get(self.id)
        if cached:
            ts, val = cached
            if (now - ts) < max_age_seconds:
                return val
        val = self.is_healthy()
        self._health_cache[self.id] = (now, val)
        return val

    def get_web_url(self) -> Optional[str]:
        """Returns the base web app URL for the provider if available."""
        return None

    def get_playlist_web_url(self, playlist_id: str) -> Optional[str]:
        """Generates a deep link to view or play the playlist in the web client."""
        return None

    def get_capabilities(self, fresh_health: bool = False) -> Dict[str, Any]:
        """Returns capability flags for UI conditioning."""
        healthy = self.is_healthy() if fresh_health else self.cached_is_healthy()
        return {
            "id": self.id,
            "display_name": self.display_name,
            "configured": self.is_configured(),
            "healthy": healthy,
            "can_sync_library": True,
            "can_create_playlists": True,
            "can_delete_playlists": True,
            "can_sync_ratings": True,
            "has_sonic_analysis": False,
            "icon": self.icon_name,
            "color_hex": self.color_hex,
            "web_url": self.get_web_url(),
        }

    @abstractmethod
    def sync_library(self, force: bool = False) -> Dict[str, Any]:
        """Synchronizes tracks into the local SQLite database cache."""
        pass

    @abstractmethod
    def search_tracks(self, query: str, limit: int = 10) -> List[StandardTrack]:
        """Searches for tracks matching query string."""
        pass

    @abstractmethod
    def get_playlists(self) -> List[StandardPlaylist]:
        """Fetches active playlists on the provider."""
        pass

    @abstractmethod
    def create_playlist(self, title: str, tracks: List[Dict[str, Any]], description: str = "") -> Optional[str]:
        """Creates a playlist on the provider. Returns playlist ID or None."""
        pass

    @abstractmethod
    def delete_playlist(self, playlist_id: str, title: str = "") -> bool:
        """Deletes a playlist from the provider by ID or title. Returns True if succeeded."""
        pass

    def sync_ratings(self) -> Dict[str, Any]:
        """Synchronizes ratings. Subclasses can override if supported."""
        return {"synced": 0, "status": "unsupported"}
