"""Staged playlist edits (reorder / add) done as one atomic read-modify-write under the state lock."""
from typing import Optional

from state.models import StagedTrack
from state.repository import StateRepository


class EditError(ValueError):
    pass


def _candidate(env, slot):
    target = (slot or env.active_slot).upper()
    cand = env.candidate_a if target == "A" else env.candidate_b
    if cand is None:
        raise EditError("That candidate does not exist")
    return cand


def _refresh(cand):
    cand.track_count = len(cand.tracks)
    cand.duration_minutes = round(sum(t.duration_ms for t in cand.tracks) / 60000.0, 1)


def move_track(rating_key: int, to_index: int, slot: Optional[str] = None, repo=None):
    """Moves a track to a 0-based position. Count and duration never change."""
    repo = repo or StateRepository()
    if not repo.pending_playlist_path.exists():
        raise EditError("No staged playlist")

    def mutator(env):
        cand = _candidate(env, slot)
        idx = next((i for i, t in enumerate(cand.tracks) if t.rating_key == rating_key), None)
        if idx is None:
            raise EditError("Track is not in this playlist")
        track = cand.tracks.pop(idx)
        cand.tracks.insert(max(0, min(int(to_index), len(cand.tracks))), track)
        return env

    return repo.mutate_staged_playlist(mutator)


def add_track(rating_key: int, index: Optional[int] = None, slot: Optional[str] = None, repo=None, lookup=None):
    """Adds a library track (validated against the library DB). Duplicates are refused."""
    repo = repo or StateRepository()
    if not repo.pending_playlist_path.exists():
        raise EditError("No staged playlist")
    if lookup is None:
        import library_db
        lookup = library_db.get_track_by_rating_key
    row = lookup(int(rating_key))
    if not row:
        raise EditError("That track is not in your library")

    def mutator(env):
        cand = _candidate(env, slot)
        if any(t.rating_key == int(rating_key) for t in cand.tracks):
            raise EditError("That track is already in the playlist")
        track = StagedTrack(rating_key=int(rating_key), title=row.get("title") or "", artist=row.get("artist") or "",
                            album=row.get("album") or "", duration_ms=int(row.get("duration_ms") or 0), phase="flow",
                            reason="Added by you", user_rating=float(row.get("user_rating") or 0.0))
        pos = len(cand.tracks) if index is None else max(0, min(int(index), len(cand.tracks)))
        cand.tracks.insert(pos, track)
        _refresh(cand)
        return env

    return repo.mutate_staged_playlist(mutator)
