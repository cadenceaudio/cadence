"""Recent listening -> pool search terms.

Momentum artists (Last.fm / ListenBrainz top artists of the week) are turned into artist tags
(Last.fm when switched on, otherwise MusicBrainz community tags; both cached 30 days) and, when
AudioMuse is on, into the genres of their acoustic twins. Terms are only kept when they exist in the
library taxonomy.
"""
import logging
from typing import Iterable, List, Set

import config
import lastfm_client
import musicbrainz_meta

logger = logging.getLogger(__name__)

_NOISE_TAGS = {"seen live", "favorites", "favourite", "favourites", "albums i own", "under 2000 listeners"}


def artist_tags(artist: str, limit: int = 4) -> List[str]:
    """Top tags for one artist: Last.fm when switched on, else MusicBrainz ([] when offline/unknown)."""
    if not artist or not artist.strip():
        return []
    if not config.lastfm_enabled():
        return [t for t in musicbrainz_meta.artist_tags(artist.strip(), min_count=2, limit=limit + 4) if t not in _NOISE_TAGS][:limit]
    res = lastfm_client._send_lastfm_request(
        {"method": "artist.getTopTags", "artist": artist.strip(), "autocorrect": 1},
        cache_ttl=lastfm_client.GRAPH_TTL_SECONDS,
    )
    if not res.get("success"):
        return []
    nodes = res.get("data", {}).get("toptags", {}).get("tag", [])
    if isinstance(nodes, dict):
        nodes = [nodes]
    tags = [str(n.get("name", "")).strip().lower() for n in nodes if int(n.get("count", 0) or 0) >= 20]
    return [t for t in tags if t and t not in _NOISE_TAGS][:limit]


def acoustic_twin_artists(artist: str, limit: int = 5) -> List[str]:
    from dj import audiomuse_client
    rows = audiomuse_client.get_acoustic_similar_artists(artist, limit=limit)
    return [str(r.get("artist") or r.get("name") or "").strip() for r in rows if isinstance(r, dict)]


def library_genres_for_artist(artist: str, db_path=None, limit: int = 40) -> List[str]:
    """Genres/styles tagged on this artist's tracks in the local library."""
    import library_db
    conn = library_db.get_connection(db_path) if db_path else library_db.get_connection()
    try:
        rows = conn.execute("SELECT genres, styles FROM tracks WHERE artist = ? COLLATE NOCASE LIMIT ?", (artist, limit)).fetchall()
    finally:
        conn.close()
    seen: List[str] = []
    for r in rows:
        for t in library_db.parse_tag_list(r["genres"]) + library_db.parse_tag_list(r["styles"]):
            t = str(t).lower()
            if t and t not in seen:
                seen.append(t)
    return seen


def momentum_terms(artists: Iterable[str], library_terms: Set[str], audiomuse: bool = False, max_terms: int = 8) -> List[str]:
    """Library-known genre/style terms implied by the artists' tags (and their acoustic twins)."""
    lib = {t.lower() for t in library_terms}
    out: List[str] = []

    def add(term: str) -> None:
        if term in lib and term not in out:
            out.append(term)

    for a in list(artists)[:5]:
        try:
            for t in artist_tags(a):
                add(t)
        except Exception as exc:  # noqa: BLE001 - listening hints are best effort
            logger.debug("momentum tags for %s failed: %s", a, exc)
        if audiomuse:
            try:
                for twin in acoustic_twin_artists(a):
                    for g in library_genres_for_artist(twin)[:6]:
                        add(g)
            except Exception as exc:  # noqa: BLE001
                logger.debug("acoustic twins for %s failed: %s", a, exc)
    return out[:max_terms]
