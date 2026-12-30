#!/usr/bin/env python3
"""
Jellyfin Music Provider for Cadence (Phase 6 Ecosystem Extension).
Implements BaseMusicProvider using Jellyfin's REST API.
Standard library only: zero external dependencies.
"""
import json
import urllib.request
import urllib.parse
from typing import Optional, Dict, Any, List
import config
from core import tls_policy
from providers.music.base import BaseMusicProvider, StandardTrack, StandardPlaylist


class JellyfinMusicProvider(BaseMusicProvider):
    """
    Music provider implementation for Jellyfin Media Server.
    Communicates via Jellyfin REST API (/System/Info, /Users/{userId}/Items, /Playlists).
    """

    @property
    def id(self) -> str:
        return "jellyfin"

    @property
    def display_name(self) -> str:
        return "Jellyfin Media Server"

    @property
    def icon_name(self) -> str:
        return "play.tv.fill"

    @property
    def color_hex(self) -> str:
        return "#AA5CC3"

    def is_configured(self) -> bool:
        url = config.get_config("JELLYFIN_URL", "").strip()
        api_key = config.get_config("JELLYFIN_API_KEY", "").strip()
        return bool(url and api_key)

    def _headers(self) -> Dict[str, str]:
        api_key = config.get_config("JELLYFIN_API_KEY", "").strip()
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Emby-Token": api_key,
            "User-Agent": "Cadence/1.0.0",
        }

    def _request(self, endpoint: str, method: str = "GET", data: Optional[Dict[str, Any]] = None, timeout: float = 4.0) -> Optional[Any]:
        url_base = config.get_config("JELLYFIN_URL", "").strip().rstrip("/")
        if not url_base:
            return None
        full_url = f"{url_base}{endpoint}"
        payload = json.dumps(data).encode("utf-8") if data is not None else None
        req = urllib.request.Request(full_url, data=payload, headers=self._headers(), method=method)
        try:
            with tls_policy.urlopen(req, timeout=timeout, allow_self_signed=True) as response:
                if response.status in (200, 204):
                    if response.status == 204:
                        return {}
                    raw = response.read()
                    if raw:
                        return json.loads(raw.decode("utf-8"))
                    return {}
        except Exception:
            return None
        return None

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        res = self._request("/System/Info/Public", timeout=3.0)
        return bool(res and isinstance(res, dict) and ("Version" in res or "ServerName" in res or "Id" in res))

    def get_web_url(self) -> Optional[str]:
        raw = config.get_config("JELLYFIN_URL", "").strip()
        return raw.rstrip("/") if raw else None

    def get_playlist_web_url(self, playlist_id: str) -> Optional[str]:
        base = self.get_web_url()
        if not base or not playlist_id:
            return None
        return f"{base}/web/index.html#!/details?id={playlist_id}"

    def sync_library(self, force: bool = False) -> Dict[str, Any]:
        """Fetches Audio items from Jellyfin catalog."""
        if not self.is_configured():
            return {"status": "unconfigured", "total_synced": 0}
        user_id = config.get_config("JELLYFIN_USER_ID", "").strip()
        endpoint = f"/Users/{user_id}/Items?IncludeItemTypes=Audio&Recursive=true&Fields=MediaSources,Tags" if user_id else "/Items?IncludeItemTypes=Audio&Recursive=true"
        res = self._request(endpoint, timeout=10.0)
        if not res or "Items" not in res:
            return {"status": "error", "message": "Failed to fetch audio items from Jellyfin", "total_synced": 0}
        items = res.get("Items", [])
        return {"status": "ok", "total_synced": len(items)}

    def search_tracks(self, query: str, limit: int = 10) -> List[StandardTrack]:
        if not self.is_configured():
            return []
        user_id = config.get_config("JELLYFIN_USER_ID", "").strip()
        encoded = urllib.parse.quote_plus(query)
        endpoint = f"/Users/{user_id}/Items?searchTerm={encoded}&IncludeItemTypes=Audio&Limit={limit}&Recursive=true" if user_id else f"/Items?searchTerm={encoded}&IncludeItemTypes=Audio&Limit={limit}&Recursive=true"
        res = self._request(endpoint)
        if not res or "Items" not in res:
            return []
        tracks: List[StandardTrack] = []
        for item in res.get("Items", []):
            item_id = str(item.get("Id", ""))
            ticks = item.get("RunTimeTicks", 0)
            duration_ms = int(ticks / 10_000) if ticks else 0
            tracks.append(
                StandardTrack(
                    title=item.get("Name", ""),
                    artist=item.get("Artists", [""])[0] if item.get("Artists") else (item.get("AlbumArtist") or ""),
                    album=item.get("Album", ""),
                    duration_ms=duration_ms,
                    provider="jellyfin",
                    provider_track_id=item_id,
                    rating=item.get("CommunityRating"),
                    web_url=f"{self.get_web_url()}/web/index.html#!/details?id={item_id}" if self.get_web_url() else None,
                    extra=item,
                )
            )
        return tracks

    def get_playlists(self) -> List[StandardPlaylist]:
        if not self.is_configured():
            return []
        user_id = config.get_config("JELLYFIN_USER_ID", "").strip()
        endpoint = f"/Users/{user_id}/Items?IncludeItemTypes=Playlist&Recursive=true" if user_id else "/Items?IncludeItemTypes=Playlist&Recursive=true"
        res = self._request(endpoint)
        if not res or "Items" not in res:
            return []
        playlists: List[StandardPlaylist] = []
        for pl in res.get("Items", []):
            pl_id = str(pl.get("Id", ""))
            playlists.append(
                StandardPlaylist(
                    id=pl_id,
                    title=pl.get("Name", ""),
                    track_count=int(pl.get("ChildCount", 0)),
                    duration_ms=int(pl.get("RunTimeTicks", 0) / 10_000) if pl.get("RunTimeTicks") else 0,
                    web_url=self.get_playlist_web_url(pl_id),
                    provider="jellyfin",
                    description=pl.get("Overview", ""),
                    extra=pl,
                )
            )
        return playlists

    def create_playlist(self, title: str, tracks: List[Dict[str, Any]], description: str = "") -> Optional[str]:
        if not self.is_configured():
            return None
        user_id = config.get_config("JELLYFIN_USER_ID", "").strip()
        ids = [str(t.get("provider_track_id") or t.get("id")) for t in tracks if t.get("provider_track_id") or t.get("id")]
        encoded_name = urllib.parse.quote_plus(title)
        ids_param = ",".join(ids)
        endpoint = f"/Playlists?name={encoded_name}&ids={ids_param}"
        if user_id:
            endpoint += f"&userId={user_id}"
        res = self._request(endpoint, method="POST")
        if res and isinstance(res, dict) and "Id" in res:
            return str(res["Id"])
        return None

    def delete_playlist(self, playlist_id: str, title: str = "") -> bool:
        if not self.is_configured():
            return False
        if not playlist_id and title:
            existing = self.get_playlists()
            matched = [p for p in existing if p.title.strip().lower() == title.strip().lower()]
            if matched:
                playlist_id = matched[0].id
        if not playlist_id:
            return False
        endpoint = f"/Items/{playlist_id}"
        res = self._request(endpoint, method="DELETE")
        return res is not None
