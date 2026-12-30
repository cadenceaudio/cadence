"""Single-artist mix straight from the library (no AI): the chosen album first, then the artist's other tracks.

Used by Crate Digger's "Curate Mix" on Dust Off cards. Asking the LLM to "center on" an artist fails when the
candidate pool misses them, so this builds the playlist deterministically and stages it like Song Path does.
"""
import sqlite3
from typing import Any, Dict, List, Optional

from config import get_active_db_path
from core import playlist_classes
from genre_picks_tracks import eligible_tracks, track_score
from state.models import ModelCandidatePayload, StagedPlaylistEnvelope, StagedTrack
from state.repository import StateRepository

MAX_MINUTES = 240


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().replace("&", "and").split())


def load_artist_tracks(artist: str, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Every library track by `artist` (exact name, case-insensitive), in album order (rating_key ≈ track order)."""
    conn = sqlite3.connect(db_path or get_active_db_path())
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT rating_key, title, artist, album, year, duration_ms, user_rating, view_count, skip_count, "
            "is_live, loudness_lufs FROM tracks WHERE lower(artist) = lower(?) ORDER BY year, album, rating_key",
            (artist.strip(),))]
    finally:
        conn.close()
    want = _norm(artist)
    return [r for r in rows if _norm(r.get("artist")) == want]


def order_tracks(tracks: List[Dict[str, Any]], album: Optional[str], minutes: int) -> List[Dict[str, Any]]:
    """Named album in its own order first, then the best-loved remaining tracks, up to `minutes`."""
    pool = eligible_tracks(tracks)  # drops skits/very short cuts and remaster/live duplicates
    by_key = {t["rating_key"]: t for t in pool}
    pool = [t for t in tracks if t["rating_key"] in by_key]  # keep album order
    want = _norm(album) if album else ""
    lead = [t for t in pool if want and _norm(t.get("album")) == want]
    rest = sorted((t for t in pool if t not in lead), key=lambda t: (-track_score(t), t["rating_key"]))
    out, total_ms, limit_ms = [], 0, max(10, min(MAX_MINUTES, int(minutes))) * 60000
    for t in lead + rest:
        if out and total_ms + int(t.get("duration_ms") or 0) > limit_ms:
            break
        out.append(t)
        total_ms += int(t.get("duration_ms") or 0)
    return out


def build_artist_mix(artist: str, album: Optional[str] = None, minutes: int = 60,
                     db_path: Optional[str] = None, stage: bool = True) -> Dict[str, Any]:
    artist = str(artist or "").strip()
    if not artist:
        return {"success": False, "error": "No artist given"}
    tracks = load_artist_tracks(artist, db_path)
    if not tracks:
        return {"success": False, "error": f"No tracks by {artist} found in your library"}
    chosen = order_tracks(tracks, album, minutes)
    name = tracks[0].get("artist") or artist
    album_hit = bool(album) and any(_norm(t.get("album")) == _norm(album) for t in chosen)
    staged = [StagedTrack(rating_key=int(t["rating_key"]), title=t.get("title") or "", artist=t.get("artist") or "",
                          album=t.get("album") or "", duration_ms=int(t.get("duration_ms") or 0),
                          user_rating=float(t.get("user_rating") or 0), loudness_lufs=t.get("loudness_lufs"),
                          reason=("Album to spin" if album_hit and _norm(t.get("album")) == _norm(album) else "From your library"))
              for t in chosen]
    rationale = (f"A {name} mix from your own library: "
                 + (f"the album \"{album}\" first, then " if album_hit else "")
                 + f"the rest of their catalog you own, best-loved first ({len(staged)} of {len(tracks)} tracks).")
    candidate = ModelCandidatePayload(model_id="cadence-artist-mix", provider="smart_local",
                                      playlist_title=playlist_classes.normalize_title(f"[Continuum] - Dust Off • {name}"),
                                      rationale=rationale,
                                      tracks=staged)
    envelope = StagedPlaylistEnvelope(candidate_a=candidate, origin="artist_mix",
                                      prompt_used=f"Artist mix: {name}" + (f" (album: {album})" if album else ""),
                                      target_duration_minutes=int(minutes), curation_mode="balanced")
    if stage:
        StateRepository().save_staged_playlist(envelope)
    wire = envelope.to_wire_dict()
    wire.update({"success": True, "artist": name, "track_count": len(staged), "album_found": album_hit})
    return wire
