"""Push one staged playlist dict to one server (plex, navidrome or jellyfin).

The staged playlist's ``rating_key`` values belong to the *main* server's catalog. Navidrome and
Jellyfin pushes resolve by artist/title, so they are unaffected. Plex needs real ratingKeys, so keys
that came from another server's synthetic range are re-resolved through a Plex search.
"""
from typing import Any, Dict, List

import jellyfin_playlists
import navidrome_client
import plex_client

# Navidrome keys start at 2_000_000_000; Jellyfin keys at 10_000_000_000_000. Plex keys are far below both.
FOREIGN_KEY_FLOOR = 2_000_000_000


def plex_rating_keys(tracks: List[Dict[str, Any]]) -> List[Any]:
    keys: List[Any] = []
    seen: set = set()
    for t in tracks:
        rk = t.get("rating_key")
        if rk is not None and str(rk).isdigit() and int(rk) < FOREIGN_KEY_FLOOR:
            sk = str(rk)
            if sk not in seen:
                seen.add(sk)
                keys.append(rk)
            continue
        hit = plex_client.search_track(t.get("title", ""), t.get("artist")) if t.get("title") else None
        if hit and hit.get("ratingKey"):
            sk = str(hit["ratingKey"])
            if sk not in seen:
                seen.add(sk)
                keys.append(hit["ratingKey"])
    return keys


def push_to_server(server: str, p_data: Dict[str, Any], source: str = "staged_push") -> Dict[str, Any]:
    title = p_data.get("title", "[AI] Playlist")
    tracks = p_data.get("tracks", [])
    comment = p_data.get("rationale", "")
    meta = {"source": source}
    is_non_ai_auto = source in ("cadence_picks", "personal_mixes")
    if server == "plex":
        return plex_client.create_audio_playlist(
            registry_meta=meta, title=title, rating_keys=plex_rating_keys(tracks),
            summary=comment, replace_rating_key=p_data.get("replace_playlist_id"),
        )
    try:
        if server == "navidrome":
            return navidrome_client.push_playlist_to_navidrome(
                registry_meta=meta, title=title, tracks=tracks, comment=comment,
                archive=not is_non_ai_auto,
            )
        if server == "jellyfin":
            return jellyfin_playlists.push_playlist_to_jellyfin(
                registry_meta=meta, title=title, tracks=tracks, comment=comment,
                archive=not is_non_ai_auto, record_history=not is_non_ai_auto,
            )
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    return {"success": False, "error": f"Unknown server '{server}'"}
