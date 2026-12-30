#!/usr/bin/env python3
"""
Navidrome / Subsonic Music Provider for Cadence.
Implements BaseMusicProvider using NavidromeClient.
Standard library only: zero external dependencies.
"""
from typing import Optional, Dict, Any, List
import config
from providers.music.base import BaseMusicProvider, StandardTrack, StandardPlaylist


class NavidromeMusicProvider(BaseMusicProvider):
    """Music provider implementation for Navidrome (Subsonic API)."""

    @property
    def id(self) -> str:
        return "navidrome"

    @property
    def display_name(self) -> str:
        return "Navidrome"

    @property
    def icon_name(self) -> str:
        return "antenna.radiowaves.left.and.right"

    @property
    def color_hex(self) -> str:
        return "#00A8FF"

    def is_configured(self) -> bool:
        url = config.get_config("NAVIDROME_URL", "")
        user = config.get_config("NAVIDROME_USER", "")
        return bool(url.strip() and user.strip())

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        try:
            from navidrome_client import check_navidrome_health
            res = check_navidrome_health()
            return bool(res.get("success") or res.get("status") == "ok")
        except Exception:
            return False

    def get_web_url(self) -> Optional[str]:
        raw = config.get_config("NAVIDROME_URL", "")
        return raw.strip().rstrip("/") if raw else None

    def get_playlist_web_url(self, playlist_id: str) -> Optional[str]:
        base = self.get_web_url()
        if not base or not playlist_id:
            return None
        return f"{base}/#/playlist/{playlist_id}"

    def sync_library(self, force: bool = False) -> Dict[str, Any]:
        # Navidrome library is synced via Subsonic index / URI cache
        try:
            from navidrome_client import refresh_navidrome_cache
            return refresh_navidrome_cache(force=force)
        except Exception as e:
            return {"status": "error", "message": str(e), "total_synced": 0}

    def search_tracks(self, query: str, limit: int = 10) -> List[StandardTrack]:
        try:
            from navidrome_client import search_navidrome_tracks
            raw = search_navidrome_tracks(query=query, count=limit)
            return [
                StandardTrack(
                    title=t.get("title", ""),
                    artist=t.get("artist", ""),
                    album=t.get("album", ""),
                    duration_ms=int(t.get("duration", 0)) * 1000 if int(t.get("duration", 0)) < 100000 else int(t.get("duration", 0)),
                    provider="navidrome",
                    provider_track_id=str(t.get("id", "")),
                    web_url=t.get("web_url"),
                    extra=t,
                )
                for t in raw
            ]
        except Exception:
            return []

    def get_playlists(self) -> List[StandardPlaylist]:
        try:
            from navidrome_client import get_navidrome_playlists
            raw = get_navidrome_playlists()
            return [
                StandardPlaylist(
                    id=str(p.get("id", "")),
                    title=p.get("name", ""),
                    track_count=int(p.get("songCount", 0)),
                    duration_ms=int(p.get("duration", 0)) * 1000,
                    web_url=self.get_playlist_web_url(str(p.get("id", ""))),
                    provider="navidrome",
                    description=p.get("comment", ""),
                    extra=p,
                )
                for p in raw
            ]
        except Exception:
            return []

    def create_playlist(self, title: str, tracks: List[Dict[str, Any]], description: str = "") -> Optional[str]:
        try:
            from navidrome_client import create_navidrome_playlist
            track_ids = [str(t.get("provider_track_id") or t.get("id")) for t in tracks if t.get("provider_track_id") or t.get("id")]
            res = create_navidrome_playlist(title=title, track_ids=track_ids, comment=description)
            return str(res.get("id")) if isinstance(res, dict) else (str(res) if res else None)
        except Exception:
            return None

    def delete_playlist(self, playlist_id: str, title: str = "") -> bool:
        try:
            from navidrome_client import delete_navidrome_playlist
            return delete_navidrome_playlist(playlist_id=playlist_id, title=title)
        except Exception:
            return False
