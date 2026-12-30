"""Links to an artist's page in the user's own library (Plex / Navidrome / Jellyfin), for Crate Digger cards.

Plexamp's `plexamp://search` scheme is unreliable, so cards link to the library's own artist page instead.
Plex needs the artist's ratingKey, found by searching the music section; if that fails, the library home.
"""
import json
import urllib.parse
from typing import Any, Dict, Optional

import config
import navidrome_client as nc
import plex_client as pc


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().replace("&", "and").split())


def plex_artist_key(name: str) -> Optional[str]:
    """ratingKey of the Plex artist whose name matches `name` (exact, case-insensitive), else None."""
    b_url = (config.get_config("PLEX_URL", "") or "").rstrip("/")
    tok = config.get_config("PLEX_TOKEN", "")
    sec = config.get_config("PLEX_MUSIC_SECTION_ID", "")
    if not (b_url and tok and sec and str(name or "").strip()):
        return None
    url = f"{b_url}/library/sections/{sec}/search?type=8&query={urllib.parse.quote(name.strip())}"
    try:
        raw, _ = pc._send_resilient_request(url, headers=pc._make_headers(token=tok), method="GET",
                                            timeout=8, max_retries=1, base_url=b_url)
        items = json.loads(raw.decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
    except Exception:
        return None
    want = _norm(name)
    for it in items:
        if _norm(it.get("title")) == want and it.get("ratingKey"):
            return str(it["ratingKey"])
    return None


def plex_artist_url(name: str) -> Optional[str]:
    """Plex Web page for the artist, or the library home when the artist can't be found; None if Plex isn't set up."""
    if not (config.get_config("PLEX_URL", "") and config.get_config("PLEX_TOKEN", "")):
        return None
    key = plex_artist_key(name)
    base = pc.resolve_local_web_url(config.get_config("PLEX_URL", ""), config.get_config("PLEX_MACHINE_IDENTIFIER", ""))
    m_id = str(config.get_config("PLEX_MACHINE_IDENTIFIER", "") or "").strip()
    if not key or not m_id:
        return base
    root = "https://app.plex.tv/desktop" if base.startswith("https://app.plex.tv") else base.split("#")[0].rstrip("/")
    return f"{root}/#!/server/{m_id}/details?key=%2Flibrary%2Fmetadata%2F{key}"


def navidrome_artist_id(name: str) -> Optional[str]:
    """Navidrome artist id whose name matches `name` exactly (case-insensitive), via Subsonic search3."""
    try:
        ok, resp, _ = nc._send_subsonic_request(
            "search3", params={"query": str(name).strip(), "artistCount": 8, "albumCount": 0, "songCount": 0})
    except Exception:
        return None
    if not ok:
        return None
    found = (resp.get("searchResult3") or {}).get("artist") or []
    if isinstance(found, dict):
        found = [found]
    want = _norm(name)
    for a in found:
        if _norm(a.get("name")) == want and a.get("id"):
            return str(a["id"])
    return None


def navidrome_artist_url(name: str) -> Optional[str]:
    """Direct Navidrome artist page; falls back to the artist list filtered by name when the id isn't found."""
    base = (config.get_config("NAVIDROME_URL", "") or "").rstrip("/")
    if not base or config.get_config("ENABLE_NAVIDROME", "false").lower() not in ("true", "1", "yes"):
        return None
    artist_id = navidrome_artist_id(name)
    if artist_id:
        return f"{base}/app/#/artist/{urllib.parse.quote(artist_id, safe='')}/show"
    flt = json.dumps({"role": "albumartist", "name": str(name or "").strip().lower()}, separators=(",", ":"))
    return (f"{base}/app/#/artist?displayedFilters=%7B%7D&filter={urllib.parse.quote(flt, safe='')}"
            "&order=ASC&page=1&perPage=50&sort=name")


def artist_links(name: str) -> Dict[str, Any]:
    return {"success": True, "artist": name, "plex": plex_artist_url(name), "navidrome": navidrome_artist_url(name)}
