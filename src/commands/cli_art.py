"""CLI handlers for album artwork caching, retrieval, and storage pruning."""
import argparse
from typing import Any

import artwork_cache
from commands.cli_common import emit_json


def register_args(parser: argparse.ArgumentParser) -> None:
    """Registers artwork management CLI flags into the root argument parser."""
    parser.add_argument("--art-cache-stats", action="store_true", help="Get artwork disk cache usage, count, and LRU limits")
    parser.add_argument("--purge-art-cache", action="store_true", help="Purge all cached album artwork thumbnails")
    parser.add_argument("--resolve-art", action="store_true", help="Resolve and cache artwork for a given track or album")
    parser.add_argument("--art-key", type=str, default=None, help="Deterministic art cache key")
    parser.add_argument("--art-rating-key", type=str, default=None, help="Rating key for art resolution")
    parser.add_argument("--art-artist", type=str, default=None, help="Artist name for art resolution")
    parser.add_argument("--art-album", type=str, default=None, help="Album name for art resolution")
    parser.add_argument("--art-title", type=str, default=None, help="Track title for art resolution")


def handle(args: Any) -> bool:
    """Dispatches artwork commands if requested. Returns True if handled."""
    if getattr(args, "art_cache_stats", False):
        emit_json(artwork_cache.get_cache_stats())
        return True

    if getattr(args, "purge_art_cache", False):
        emit_json(artwork_cache.purge_cache())
        return True

    if getattr(args, "resolve_art", False):
        rk = getattr(args, "art_rating_key", None) or getattr(args, "rating_key", None)
        artist = getattr(args, "art_artist", None) or getattr(args, "artist", None)
        album = getattr(args, "art_album", None) or getattr(args, "album", None)
        title = getattr(args, "art_title", None) or getattr(args, "title", None)

        dest = artwork_cache.resolve_artwork(rating_key=rk, artist=artist, album=album, title=title)
        key = artwork_cache.compute_art_key(artist=artist, album=album, rating_key=rk)
        emit_json({
            "success": bool(dest),
            "path": dest,
            "key": key,
        })
        return True

    return False
