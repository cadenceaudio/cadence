"""Album cover art proxy for Plex, Navidrome, and Jellyfin.

Fetches cover art from the appropriate upstream music server, resizes server-side,
and serves to the web client same-origin to satisfy Content-Security-Policy.
Never leaks upstream server URLs, tokens, or credentials across the wire.
"""
from collections import OrderedDict
import contextlib
import hashlib
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

import config
from core import tls_policy
import library_db
import library_server_ids

logger = logging.getLogger("cadence.art")

_lock = threading.Lock()
_CACHE: OrderedDict = OrderedDict()
_CACHE_MAX = 256
_TTL = 3600 * 24  # 24 hours

_PLEX_THUMB_MAP: Dict[int, str] = {}


def _placeholder_svg(title: str = "Cadence") -> bytes:
    """Generates an elegant fallback SVG cover art placeholder."""
    safe = re.sub(r"[^\w\s]", "", title)[:12] or "Music"
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300" width="300" height="300">'
        f'<defs>'
        f'<linearGradient id="g" x1="0%" y1="0%" x2="100%" y2="100%">'
        f'<stop offset="0%" stop-color="#1e1e24"/>'
        f'<stop offset="100%" stop-color="#121216"/>'
        f'</linearGradient>'
        f'</defs>'
        f'<rect width="300" height="300" rx="16" fill="url(#g)"/>'
        f'<circle cx="150" cy="140" r="48" fill="none" stroke="#d69438" stroke-width="3" opacity="0.4"/>'
        f'<circle cx="150" cy="140" r="16" fill="#d69438" opacity="0.6"/>'
        f'<text x="150" y="235" text-anchor="middle" fill="#888890" font-family="-apple-system, sans-serif" font-size="14" font-weight="600">{safe}</text>'
        f'</svg>'
    )
    return svg.encode("utf-8")


def _fetch_plex_art(rating_key: int, size: int, title: str = "", artist: str = "") -> Tuple[Optional[bytes], str]:
    plex_url = config.get_config("PLEX_URL", "").rstrip("/")
    plex_token = config.get_config("PLEX_TOKEN", "")
    if not plex_url or not plex_token:
        return None, "image/jpeg"

    thumb_path = _PLEX_THUMB_MAP.get(rating_key)
    if not thumb_path:
        # Check track/album/artist/playlist metadata in Plex
        for ep in (f"/library/metadata/{rating_key}", f"/playlists/{rating_key}"):
            req = urllib.request.Request(
                f"{plex_url}{ep}",
                headers={"X-Plex-Token": plex_token, "Accept": "application/json"}
            )
            try:
                with tls_policy.urlopen(req, timeout=3.0, allow_self_signed=True) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode("utf-8"))
                        items = data.get("MediaContainer", {}).get("Metadata", [])
                        if items:
                            meta = items[0]
                            thumb_path = meta.get("thumb") or meta.get("composite") or meta.get("parentThumb") or meta.get("grandparentThumb") or meta.get("art")
                            if thumb_path:
                                _PLEX_THUMB_MAP[rating_key] = thumb_path
                                break
            except Exception:
                pass

    # If key was not found in Plex, attempt title/artist search via local FTS
    if not thumb_path and (title or artist):
        try:
            query = f"{title} {artist}".strip()
            clean_query = re.sub(r"[^\w\s]", " ", query).strip()
            if clean_query:
                with contextlib.closing(library_db.get_connection()) as conn:
                    row = conn.execute(
                        "SELECT rating_key FROM tracks_fts WHERE tracks_fts MATCH ? LIMIT 1",
                        (clean_query,)
                    ).fetchone()
                if row and row[0] and row[0] != rating_key:
                    return _fetch_plex_art(int(row[0]), size)
        except Exception:
            pass

    guessed = not thumb_path
    if guessed:
        thumb_path = f"/library/metadata/{rating_key}/thumb"

    quoted = urllib.parse.quote(thumb_path, safe="")
    target = f"{plex_url}/photo/:/transcode?url={quoted}&width={size}&height={size}&minSize=1&upscale=1"
    req = urllib.request.Request(target, headers={"X-Plex-Token": plex_token})
    try:
        with tls_policy.urlopen(req, timeout=4.0, allow_self_signed=True) as resp:
            if resp.status == 200:
                ct = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
                body = resp.read()
                if not ct.startswith("image/"):
                    return None, "image/jpeg"
                if guessed and _is_plex_generic(plex_url, plex_token, size, body):
                    return None, "image/jpeg"
                return body, ct
    except Exception:
        pass
    return None, "image/jpeg"


_GENERIC_HASH: dict = {}


def _is_plex_generic(plex_url: str, plex_token: str, size: int, body: bytes) -> bool:
    """True when `body` is Plex's own "?" placeholder (what it returns for items with no art)."""
    if size not in _GENERIC_HASH:
        probe = urllib.parse.quote("/library/metadata/0/thumb", safe="")
        req = urllib.request.Request(
            f"{plex_url}/photo/:/transcode?url={probe}&width={size}&height={size}&minSize=1&upscale=1",
            headers={"X-Plex-Token": plex_token})
        try:
            with tls_policy.urlopen(req, timeout=4.0, allow_self_signed=True) as resp:
                _GENERIC_HASH[size] = hashlib.md5(resp.read()).hexdigest() if resp.status == 200 else ""
        except Exception:
            return False
    return bool(_GENERIC_HASH[size]) and hashlib.md5(body).hexdigest() == _GENERIC_HASH[size]


def _fetch_navidrome_art(cover_art_id: str, size: int) -> Tuple[Optional[bytes], str]:
    navi_url = config.get_config("NAVIDROME_URL", "").rstrip("/")
    user = config.get_config("NAVIDROME_USER", "")
    pw = config.get_config("NAVIDROME_PASSWORD", "")
    if not navi_url or not user or not pw:
        return None, "image/jpeg"

    salt = hashlib.md5(str(time.time()).encode("utf-8")).hexdigest()[:12]
    token = hashlib.md5((pw + salt).encode("utf-8")).hexdigest()
    query = urllib.parse.urlencode({
        "u": user, "t": token, "s": salt, "v": "1.16.1", "c": "Cadence",
        "id": cover_art_id, "size": size,
    })
    target = f"{navi_url}/rest/getCoverArt.view?{query}"
    try:
        with tls_policy.urlopen(target, timeout=4.0, allow_self_signed=True) as resp:
            if resp.status == 200:
                ct = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
                return resp.read(), ct
    except Exception:
        pass
    return None, "image/jpeg"


def _fetch_jellyfin_art(item_id: str, size: int) -> Tuple[Optional[bytes], str]:
    jf_url = config.get_config("JELLYFIN_URL", "").rstrip("/")
    api_key = config.get_config("JELLYFIN_API_KEY", "")
    if not jf_url or not api_key:
        return None, "image/jpeg"

    query = urllib.parse.urlencode({
        "maxWidth": size, "maxHeight": size, "quality": 90, "api_key": api_key,
    })
    target = f"{jf_url}/Items/{item_id}/Images/Primary?{query}"
    try:
        with tls_policy.urlopen(target, timeout=4.0, allow_self_signed=True) as resp:
            if resp.status == 200:
                ct = resp.headers.get("Content-Type", "image/jpeg").split(";")[0]
                return resp.read(), ct
    except Exception:
        pass
    return None, "image/jpeg"


def get_art(raw_key: Any, size: int = 300, title: str = "", artist: str = "") -> Tuple[bytes, str]:
    """Retrieves art bytes and content-type for a track or playlist identifier."""
    str_key = str(raw_key).strip()
    cache_key = (str_key, size)
    now = time.time()
    with _lock:
        if cache_key in _CACHE:
            data, ctype, ts = _CACHE[cache_key]
            if now - ts < _TTL:
                _CACHE.move_to_end(cache_key)
                return data, ctype
            _CACHE.pop(cache_key, None)

    data = None
    ctype = "image/jpeg"

    # 1. Check server_ids table for Navidrome or Jellyfin mapping
    if str_key.isdigit():
        mapping = library_server_ids.get_server_id(int(str_key))
        if mapping:
            stype = mapping.get("server_type")
            sid = mapping.get("server_id")
            cid = mapping.get("cover_art_id") or sid
            if stype == "navidrome":
                data, ctype = _fetch_navidrome_art(cid, size)
            elif stype == "jellyfin":
                data, ctype = _fetch_jellyfin_art(sid, size)

        # 2. Try Plex (where numeric keys originate)
        if not data:
            data, ctype = _fetch_plex_art(int(str_key), size, title, artist)

    # 3. Non-numeric IDs or fallback: try Navidrome (e.g. playlist ID or coverArt ID)
    if not data:
        data, ctype = _fetch_navidrome_art(str_key, size)

    # 4. Try Jellyfin (e.g. item UUID)
    if not data:
        data, ctype = _fetch_jellyfin_art(str_key, size)

    # An error document from a server is not art.
    if data and not str(ctype).startswith("image/"):
        data = None

    # 5. Cache real image data
    if data:
        with _lock:
            _CACHE[cache_key] = (data, ctype, now)
            if len(_CACHE) > _CACHE_MAX:
                _CACHE.popitem(last=False)
        return data, ctype

    # 6. Fallback placeholder (do not cache long-term)
    return _placeholder_svg(title or "Cadence"), "image/svg+xml"


def handle_art(handler, url, cfg):
    """Processes GET /api/art?rating_key=... requests."""
    params = urllib.parse.parse_qs(url.query)
    raw_key = params.get("rating_key", [""])[0].strip()
    raw_id = params.get("id", [""])[0].strip()

    if raw_key:
        if not raw_key.isdigit():
            return handler._json(400, {"success": False, "error": "Invalid rating_key"})
        target_id = raw_key
    elif raw_id:
        if not re.match(r"^[A-Za-z0-9_\-\.:]+$", raw_id):
            return handler._json(400, {"success": False, "error": "Invalid id"})
        target_id = raw_id
    else:
        return handler._json(400, {"success": False, "error": "Missing rating_key or id"})

    try:
        size = min(max(int(params.get("size", ["300"])[0] or 300), 20), 1000)
    except ValueError:
        size = 300

    title = params.get("title", [""])[0].strip()
    artist = params.get("artist", [""])[0].strip()

    data, ctype = get_art(target_id, size, title=title, artist=artist)
    if params.get("fallback", [""])[0] == "none" and ctype == "image/svg+xml":
        return handler._json(404, {"success": False, "error": "No art"})
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "public, max-age=86400")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Referrer-Policy", "no-referrer")
    csp = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
    handler.send_header("Content-Security-Policy", csp)
    handler.end_headers()
    if handler.command != "HEAD":
        handler.wfile.write(data)
