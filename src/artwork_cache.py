"""Artwork caching and resolution engine for Cadence.

Provides local thumbnail caching for track and album covers from Plex and Navidrome.
Storage is deduplicated by album and strictly bounded by an automatic LRU limit.
Zero external dependencies (Python stdlib only).
"""
import hashlib
import json
import os
import shutil
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional, Tuple

import config
from core import tls_policy
from logger import get_logger
import navidrome_client

logger = get_logger("artwork_cache", category="ART")

# Cap disk footprint to 100 MB (~10,000 200x200 Retina thumbnails)
MAX_CACHE_BYTES = 100 * 1024 * 1024
DEFAULT_THUMB_SIZE = 200
MIN_RETINA_UPGRADE_PX = 140


def get_cache_dir() -> str:
    """Returns the persistent artwork cache directory, ensuring it exists."""
    path = os.path.join(config.APP_SUPPORT_CACHE_DIR, "album_art")
    os.makedirs(path, exist_ok=True)
    return path


def compute_art_key(artist: Optional[str] = None, album: Optional[str] = None, rating_key: Optional[Any] = None) -> str:
    """
    Computes a deterministic cache key. Prefers (artist::album) to share artwork
    across all tracks from the same album, falling back to rating_key.
    """
    art_clean = (artist or "").strip().lower()
    alb_clean = (album or "").strip().lower()
    if art_clean and alb_clean:
        raw = f"{art_clean}::{alb_clean}".encode("utf-8")
        return hashlib.sha256(raw).hexdigest()[:20]
    if rating_key is not None and str(rating_key).strip():
        rk_clean = str(rating_key).strip()
        return f"rk_{rk_clean}"
    return "unknown"


def get_cached_path(key: str) -> Optional[str]:
    """Returns the absolute file path if the cached image exists, touching its access time."""
    if not key or key == "unknown":
        return None
    file_path = os.path.join(get_cache_dir(), f"{key}.jpg")
    if os.path.isfile(file_path):
        try:
            # Touch atime for LRU tracking
            now = time.time()
            os.utime(file_path, (now, os.path.getmtime(file_path)))
        except OSError:
            pass
        return file_path
    return None


def prune_lru_if_needed(max_bytes: int = MAX_CACHE_BYTES) -> int:
    """
    Checks cache directory size. If it exceeds max_bytes, prunes least recently
    accessed files until total usage is below 80% of max_bytes.
    Returns the number of pruned files.
    """
    cache_dir = get_cache_dir()
    try:
        entries = []
        total_size = 0
        for entry in os.scandir(cache_dir):
            if entry.is_file() and entry.name.endswith(".jpg"):
                stat = entry.stat()
                total_size += stat.st_size
                entries.append((entry.path, stat.st_atime, stat.st_size))

        if total_size <= max_bytes:
            return 0

        # Sort ascending by atime (oldest accessed first)
        entries.sort(key=lambda x: x[1])
        target_size = int(max_bytes * 0.8)
        pruned_count = 0

        for path, _, size in entries:
            try:
                os.remove(path)
                total_size -= size
                pruned_count += 1
                if total_size <= target_size:
                    break
            except OSError:
                continue

        logger.info(f"LRU artwork cache pruned: {pruned_count} files removed, new size: {round(total_size / (1024 * 1024), 2)} MB")
        return pruned_count
    except Exception as exc:
        logger.warning(f"Error during LRU artwork cache prune: {exc}")
        return 0


def _fetch_from_plex(rating_key: Optional[Any], size: int = DEFAULT_THUMB_SIZE) -> Optional[bytes]:
    """Attempts to fetch a resized artwork thumbnail from Plex."""
    base_url = getattr(config, "PLEX_URL", None)
    token = getattr(config, "PLEX_TOKEN", None)
    if not base_url or not token or not rating_key:
        return None

    rk_str = str(rating_key).strip()
    if not rk_str:
        return None

    # 1. Probe track metadata to find parentThumb or thumb path
    meta_url = f"{base_url.rstrip('/')}/library/metadata/{rk_str}"
    headers = {"X-Plex-Token": token, "Accept": "application/json", "User-Agent": "Cadence/1.0"}
    thumb_path = None

    try:
        req = urllib.request.Request(meta_url, headers=headers)
        with tls_policy.urlopen(req, timeout=5, allow_self_signed=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            items = data.get("MediaContainer", {}).get("Metadata", [])
            if items:
                m = items[0]
                thumb_path = m.get("thumb") or m.get("parentThumb") or m.get("grandparentThumb") or m.get("art")
    except Exception:
        pass

    # If no specific thumb path was discovered, try default parent / rating_key thumb
    if not thumb_path:
        thumb_path = f"/library/metadata/{rk_str}/thumb"

    # 2. Fetch using Plex's hardware photo transcode endpoint for tiny file size
    transcode_q = urllib.parse.quote_plus(thumb_path)
    transcode_url = (
        f"{base_url.rstrip('/')}/photo/:/transcode?url={transcode_q}"
        f"&width={size}&height={size}&minSize=1&upscale=1"
    )

    for target_url in [transcode_url, f"{base_url.rstrip('/')}{thumb_path}"]:
        try:
            req = urllib.request.Request(target_url, headers=headers)
            with tls_policy.urlopen(req, timeout=6, allow_self_signed=True) as resp:
                if resp.status == 200:
                    data = resp.read()
                    if len(data) > 200:
                        return data
        except Exception:
            continue

    return None


def _fetch_from_navidrome(rating_key: Optional[Any], artist: Optional[str], title: Optional[str], size: int = DEFAULT_THUMB_SIZE) -> Optional[bytes]:
    """Attempts to fetch artwork from Navidrome via getCoverArt."""
    try:
        if not navidrome_client.check_navidrome_health().get("connected"):
            return None

        song_id = None
        if rating_key:
            rk_str = str(rating_key)
            if not rk_str.isdigit():
                song_id = rk_str

        if not song_id and artist and title:
            song_id = navidrome_client.resolve_navidrome_song_id(artist, title)

        if not song_id:
            return None

        # Request getCoverArt with size
        params = navidrome_client._get_auth_params()
        params["id"] = song_id
        params["size"] = str(size)
        base = navidrome_client._get_base_url()
        query = urllib.parse.urlencode(params)
        url = f"{base}/rest/getCoverArt?{query}"

        req = urllib.request.Request(url, headers={"User-Agent": "Cadence/1.0"})
        with tls_policy.urlopen(req, timeout=6, allow_self_signed=True) as resp:
            if resp.status == 200:
                data = resp.read()
                if len(data) > 200:
                    return data
    except Exception:
        pass

    return None


def _jpeg_dimensions(path: str) -> Optional[Tuple[int, int]]:
    """Parses JPEG SOF header dimensions using stdlib only; returns None for non-JPEGs."""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return None
            while True:
                b = f.read(1)
                if not b:
                    return None
                while b != b"\xff":
                    b = f.read(1)
                    if not b:
                        return None
                while b == b"\xff":
                    b = f.read(1)
                    if not b:
                        return None
                marker = b[0]
                if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                    continue
                seg_len_bytes = f.read(2)
                if len(seg_len_bytes) < 2:
                    return None
                seg_len = int.from_bytes(seg_len_bytes, "big")
                if seg_len < 2:
                    return None
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    sof = f.read(5)
                    if len(sof) < 5:
                        return None
                    height = int.from_bytes(sof[1:3], "big")
                    width = int.from_bytes(sof[3:5], "big")
                    return (width, height)
                f.seek(seg_len - 2, os.SEEK_CUR)
    except OSError:
        return None


def resolve_artwork(
    rating_key: Optional[Any] = None,
    artist: Optional[str] = None,
    album: Optional[str] = None,
    title: Optional[str] = None,
    size: int = DEFAULT_THUMB_SIZE,
) -> Optional[str]:
    """
    Main entry point to resolve and ensure artwork on disk.
    Returns the absolute path to the cached JPEG, or None if unavailable.
    """
    key = compute_art_key(artist=artist, album=album, rating_key=rating_key)
    if not key or key == "unknown":
        return None

    cached = get_cached_path(key)
    if cached:
        dims = _jpeg_dimensions(cached)
        if dims is None or max(dims) >= min(size, MIN_RETINA_UPGRADE_PX):
            return cached

    # Attempt fetch across active sources (Plex first, then Navidrome)
    img_data = _fetch_from_plex(rating_key, size=size)
    if not img_data:
        img_data = _fetch_from_navidrome(rating_key, artist=artist, title=title, size=size)

    if not img_data:
        return cached

    cache_dir = get_cache_dir()
    dest_path = os.path.join(cache_dir, f"{key}.jpg")
    tmp_path = os.path.join(cache_dir, f".tmp_{key}_{os.getpid()}.jpg")

    try:
        with open(tmp_path, "wb") as f:
            f.write(img_data)
        os.replace(tmp_path, dest_path)
        prune_lru_if_needed()
        return dest_path
    except OSError as exc:
        logger.warning(f"Failed to write cached artwork: {exc}")
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return None


def get_cache_stats() -> Dict[str, Any]:
    """Returns disk cache usage, file counts, and limit metrics for the Setup GUI."""
    cache_dir = get_cache_dir()
    total_bytes = 0
    count = 0

    if os.path.isdir(cache_dir):
        for entry in os.scandir(cache_dir):
            if entry.is_file() and entry.name.endswith(".jpg"):
                try:
                    total_bytes += entry.stat().st_size
                    count += 1
                except OSError:
                    pass

    mb = round(total_bytes / (1024.0 * 1024.0), 1)
    max_mb = round(MAX_CACHE_BYTES / (1024.0 * 1024.0), 0)

    return {
        "success": True,
        "count": count,
        "bytes": total_bytes,
        "size_mb": mb,
        "formatted_size": f"{mb} MB" if mb >= 1.0 else f"{round(total_bytes / 1024.0, 1)} KB",
        "max_mb": int(max_mb),
        "path": cache_dir,
    }


def purge_cache() -> Dict[str, Any]:
    """Purges all cached artwork files and returns freed statistics."""
    cache_dir = get_cache_dir()
    deleted_count = 0
    freed_bytes = 0

    if os.path.isdir(cache_dir):
        for entry in os.scandir(cache_dir):
            if entry.is_file():
                try:
                    size = entry.stat().st_size
                    os.remove(entry.path)
                    deleted_count += 1
                    freed_bytes += size
                except OSError:
                    pass

    return {
        "success": True,
        "deleted_count": deleted_count,
        "freed_bytes": freed_bytes,
        "freed_mb": round(freed_bytes / (1024.0 * 1024.0), 2),
    }
