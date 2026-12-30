#!/usr/bin/env python3
"""
Plex Media Server Music Provider for Cadence.
Implements BaseMusicProvider using PlexClient and LibraryDB.
Standard library only: zero external dependencies.
"""
from typing import Optional, Dict, Any, List
import config
from providers.music.base import BaseMusicProvider, StandardTrack, StandardPlaylist


class PlexMusicProvider(BaseMusicProvider):
    """Music provider implementation for Plex Media Server."""

    @property
    def id(self) -> str:
        return "plex"

    @property
    def display_name(self) -> str:
        return "Plex Media Server"

    @property
    def icon_name(self) -> str:
        return "play.circle.fill"

    @property
    def color_hex(self) -> str:
        return "#E5A00D"

    def is_configured(self) -> bool:
        url = config.get_config("PLEX_URL", "")
        token = config.get_config("PLEX_TOKEN", "")
        return bool(url.strip() and token.strip())

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        try:
            import plex_client
            res = plex_client.test_connection()
            return bool(res.get("success"))
        except Exception:
            return False

    def get_web_url(self) -> Optional[str]:
        try:
            import plex_client
            base_url = config.get_config("PLEX_URL", "")
            return plex_client.resolve_local_web_url(base_url)
        except Exception:
            return config.get_config("PLEX_URL", None)

    def get_playlist_web_url(self, playlist_id: str) -> Optional[str]:
        try:
            import plex_client
            base_url = config.get_config("PLEX_URL", "")
            return plex_client.resolve_local_web_url(base_url, rating_key=playlist_id)
        except Exception:
            return None

    def get_capabilities(self, fresh_health: bool = False) -> Dict[str, Any]:
        caps = super().get_capabilities(fresh_health=fresh_health)
        caps["has_sonic_analysis"] = True
        return caps

    def sync_library(self, force: bool = False) -> Dict[str, Any]:
        try:
            from library_db import LibraryDB
            db = LibraryDB()
            return db.sync_full_library(force=force)
        except Exception as e:
            return {"status": "error", "message": str(e), "total_synced": 0}

    def search_tracks(self, query: str, limit: int = 10) -> List[StandardTrack]:
        try:
            from library_db import LibraryDB
            db = LibraryDB()
            raw_tracks = db.search_tracks(query=query, limit=limit)
            return [
                StandardTrack(
                    title=t.get("title", ""),
                    artist=t.get("artist", ""),
                    album=t.get("album", ""),
                    duration_ms=int(t.get("duration_ms") or 0),
                    provider="plex",
                    provider_track_id=str(t.get("rating_key", "")),
                    rating=t.get("rating"),
                    rating_key=str(t.get("rating_key", "")),
                    extra=t,
                )
                for t in raw_tracks
            ]
        except Exception:
            return []

    def get_playlists(self) -> List[StandardPlaylist]:
        try:
            import plex_client
            raw_pls = plex_client.list_ai_playlists()
            playlists = []
            for pl in raw_pls:
                rk = str(pl.get("rating_key") or pl.get("id") or "")
                playlists.append(
                    StandardPlaylist(
                        id=rk,
                        title=pl.get("title", ""),
                        track_count=int(pl.get("track_count") or pl.get("leafCount") or 0),
                        duration_ms=int(pl.get("duration") or 0),
                        web_url=self.get_playlist_web_url(rk),
                        provider="plex",
                        description=pl.get("summary", ""),
                        extra=pl,
                    )
                )
            return playlists
        except Exception:
            return []

    def create_playlist(self, title: str, tracks: List[Dict[str, Any]], description: str = "") -> Optional[str]:
        try:
            import plex_client
            track_keys = [str(t.get("rating_key") or t.get("id")) for t in tracks if t.get("rating_key") or t.get("id")]
            res = plex_client.create_audio_playlist(title=title, rating_keys=track_keys, summary=description)
            if res and isinstance(res, dict):
                return str(res.get("rating_key") or res.get("id") or "")
            return str(res) if res else None
        except Exception:
            return None

    def delete_playlist(self, playlist_id: str, title: str = "") -> bool:
        try:
            import plex_client
            return plex_client.delete_playlist(playlist_rating_key=playlist_id)
        except Exception:
            return False

    def sync_ratings(self) -> Dict[str, Any]:
        try:
            from ratings_sync import sync_ratings_between_services
            return sync_ratings_between_services()
        except Exception as e:
            return {"status": "error", "message": str(e)}
