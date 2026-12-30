from __future__ import annotations
import fcntl
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Optional
from .bridge_toggle import set_bridges
from .models import StagedPlaylistEnvelope, StagedTrack
from . import sqlite_store
from dj import track_filters

LARGE_PAYLOAD_THRESHOLD_BYTES = 500_000

class StateRepository:
    """
    Atomic, advisory-locked persistence repository for Cadence state files.
    Eliminates race conditions and torn reads between the Python engine
    and Swift companion app by pairing POSIX advisory locking with
    atomic tempfile replacement.
    """

    def __init__(self, state_dir: Optional[Path | str] = None):
        if state_dir is None:
            from config import APP_SUPPORT_STATE_DIR
            self.state_dir = Path(APP_SUPPORT_STATE_DIR)
        else:
            self.state_dir = Path(state_dir)

        self.pending_playlist_path = self.state_dir / "pending_playlist.json"
        self.lock_path = self.state_dir / ".state.lock"

    @contextmanager
    def _exclusive_lock(self):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        with open(self.lock_path, "w") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                try:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
                except Exception:
                    pass

    def _write_envelope(self, envelope: StagedPlaylistEnvelope) -> None:
        wire = envelope.to_wire_dict()
        raw = json.dumps(wire, indent=2, ensure_ascii=False)
        if len(raw.encode("utf-8")) > LARGE_PAYLOAD_THRESHOLD_BYTES:
            sqlite_store.save_blob(self.state_dir, "pending", raw)
            stub = {
                "_sqlite_backed": True,
                "slot": "pending",
                "schema_version": wire.get("schema_version", 1),
                "origin": wire.get("origin", ""),
                "title": wire.get("title", ""),
                "track_count": wire.get("track_count", 0),
            }
            self._atomic_write_json(self.pending_playlist_path, stub)
        else:
            self._atomic_write_json(self.pending_playlist_path, wire)
            sqlite_store.delete_blob(self.state_dir, "pending")

    def _read_wire_dict(self) -> dict:
        with open(self.pending_playlist_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("_sqlite_backed"):
            raw = sqlite_store.load_blob(self.state_dir, str(data.get("slot") or "pending"))
            if raw is None:
                raise FileNotFoundError("SQLite-backed staged playlist payload missing")
            return json.loads(raw)
        return data

    def save_staged_playlist(self, envelope: StagedPlaylistEnvelope) -> None:
        """Persists the staged playlist envelope atomically under an exclusive lock."""
        with self._exclusive_lock():
            self._write_envelope(envelope)

    def load_staged_playlist(self) -> Optional[StagedPlaylistEnvelope]:
        """Loads and hydrates the staged playlist envelope. Returns None if absent."""
        if not self.pending_playlist_path.exists():
            return None
        with self._exclusive_lock():
            if not self.pending_playlist_path.exists():
                return None
            try:
                data = self._read_wire_dict()
                return StagedPlaylistEnvelope.from_dict(data)
            except Exception:
                return None

    def clear_staged_playlist(self) -> bool:
        """Atomically deletes the pending playlist file and any SQLite spill row if present."""
        with self._exclusive_lock():
            cleared = False
            if self.pending_playlist_path.exists():
                try:
                    self.pending_playlist_path.unlink()
                    cleared = True
                except Exception:
                    pass
            if sqlite_store.delete_blob(self.state_dir, "pending"):
                cleared = True
            return cleared

    def mutate_staged_playlist(
        self, mutator: Callable[[StagedPlaylistEnvelope], StagedPlaylistEnvelope]
    ) -> StagedPlaylistEnvelope:
        """
        Transactional Read-Modify-Write operation under an exclusive advisory lock.
        Used for atomic slot swapping, track exclusions, or metadata augmentation.
        """
        with self._exclusive_lock():
            if not self.pending_playlist_path.exists():
                raise FileNotFoundError(f"No staged playlist found at {self.pending_playlist_path}")
            data = self._read_wire_dict()
            current = StagedPlaylistEnvelope.from_dict(data)
            updated = mutator(current)
            self._write_envelope(updated)
            return updated

    def swap_active_slot(self) -> Optional[StagedPlaylistEnvelope]:
        """Swaps the active candidate between Slot A and Slot B atomically."""
        if not self.pending_playlist_path.exists():
            return None
        return self.mutate_staged_playlist(lambda env: env.swap_active_slot())

    def set_active_slot(self, slot: str) -> Optional[StagedPlaylistEnvelope]:
        """Sets the active candidate slot to Slot A or Slot B explicitly."""
        if not self.pending_playlist_path.exists():
            return None
        return self.mutate_staged_playlist(lambda env: env.set_active_slot(slot))

    def set_staged_bridges(self, include: bool, slot: Optional[str] = None) -> Optional[StagedPlaylistEnvelope]:
        """Includes or excludes sonic bridge tracks in the given (or active) candidate slot."""
        if not self.pending_playlist_path.exists():
            return None
        return self.mutate_staged_playlist(lambda env: set_bridges(env, include, slot))

    def remove_staged_track(self, rating_key: int, slot: Optional[str] = None) -> Optional[StagedPlaylistEnvelope]:
        """
        Removes a track by ratingKey from the specified candidate slot (or active slot).
        Recalculates track_count and duration_minutes atomically.
        """
        if not self.pending_playlist_path.exists():
            return None

        rk = int(rating_key)

        def _mutator(env: StagedPlaylistEnvelope) -> StagedPlaylistEnvelope:
            target_slot = (slot or env.active_slot).upper()
            target_cand = env.candidate_a if target_slot == "A" else env.candidate_b
            if not target_cand:
                return env

            new_tracks = [t for t in target_cand.tracks if t.rating_key != rk]
            target_cand.tracks = new_tracks
            target_cand.track_count = len(new_tracks)
            total_ms = sum(t.duration_ms for t in new_tracks)
            target_cand.duration_minutes = round(total_ms / 60000.0, 1)
            return env

        return self.mutate_staged_playlist(_mutator)

    def swap_staged_track(
        self,
        rating_key: int,
        slot: Optional[str] = None,
        replacement: Optional[StagedTrack] = None,
    ) -> Optional[StagedPlaylistEnvelope]:
        """
        Swaps a track by ratingKey with a replacement track (or automatically discovers
        the next best sonic candidate from SQLite matching phase and acoustic profile).
        """
        if not self.pending_playlist_path.exists():
            return None

        rk = int(rating_key)

        def _mutator(env: StagedPlaylistEnvelope) -> StagedPlaylistEnvelope:
            target_slot = (slot or env.active_slot).upper()
            target_cand = env.candidate_a if target_slot == "A" else env.candidate_b
            if not target_cand:
                return env

            idx = None
            orig_track = None
            for i, t in enumerate(target_cand.tracks):
                if t.rating_key == rk:
                    idx = i
                    orig_track = t
                    break

            if idx is None or orig_track is None:
                return env

            new_track = replacement
            if not new_track:
                import random
                import library_db
                used_keys = {t.rating_key for t in env.candidate_a.tracks if t.rating_key}
                if env.candidate_b:
                    used_keys.update(t.rating_key for t in env.candidate_b.tracks if t.rating_key)

                # Count current artist appearances in target candidate to prevent exceeding artist caps
                current_artist_counts = {}
                for t in target_cand.tracks:
                    if t.rating_key != rk and t.artist:
                        a_norm = library_db.normalize_artist_name(t.artist)
                        current_artist_counts[a_norm] = current_artist_counts.get(a_norm, 0) + 1

                # Cap max per artist in swap (default max 2)
                saturated_artists = {a for a, c in current_artist_counts.items() if c >= 2}

                conn = library_db.get_connection()
                try:
                    import sqlite3 as _sq
                    if conn.row_factory is None:
                        conn.row_factory = _sq.Row

                    # 1. Fetch metadata for the outgoing track to understand its context
                    orig_meta = conn.execute(
                        "SELECT genres, styles, moods, acoustic_energy_score, loudness_lufs FROM tracks WHERE rating_key = ?",
                        (orig_track.rating_key,),
                    ).fetchone()

                    target_genres = set(library_db.parse_tag_list(orig_meta["genres"])) if orig_meta else set()
                    target_styles = set(library_db.parse_tag_list(orig_meta["styles"])) if orig_meta else set()
                    target_energy = float(orig_meta["acoustic_energy_score"]) if (orig_meta and orig_meta["acoustic_energy_score"] is not None) else None

                    placeholders = ",".join("?" for _ in used_keys) if used_keys else "0"
                    query = f"""
                        SELECT rating_key, title, artist, album, duration_ms, user_rating,
                               affinity_score, genres, styles, moods, acoustic_energy_score, loudness_lufs
                        FROM tracks
                        WHERE rating_key NOT IN ({placeholders})
                          AND COALESCE(is_live, 0) = 0
                          AND COALESCE(is_holiday, 0) = 0
                          AND COALESCE(duration_ms, 0) >= 45000
                          AND (user_rating = 0 OR user_rating >= 6.0)
                          AND NOT (skip_count >= 3 AND skip_count > (view_count * 1.5) AND (strftime('%s','now') - last_skipped_at) < 7776000)
                    """
                    rows = conn.execute(query, list(used_keys)).fetchall()
                    if rows:
                        import config as _cfg
                        from dj.history import load_dj_history
                        from dj.cooldown import hard_pacing_artists
                        hist = load_dj_history()
                        excl_keys = set(hist.get("recent_keys") or ())
                        excl_sigs = set(hist.get("recent_signatures") or ()) | {
                            library_db.canonical_track_signature(t.artist, t.title) for t in target_cand.tracks
                        }
                        excl_arts = hard_pacing_artists()
                        excl_genres = [g.strip().lower() for g in str(_cfg.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()] or [
                            str(g).lower() for g in getattr(_cfg, "EXCLUDED_GENRES", [])
                        ]
                        scored_candidates = []
                        phase_name = (orig_track.phase or "flow").lower()

                        for r in rows:
                            if int(r["rating_key"]) in excl_keys:
                                continue
                            sig = library_db.canonical_track_signature(r["artist"], r["title"])
                            if sig in excl_sigs:
                                continue
                            art_norm = library_db.normalize_artist_name(r["artist"])
                            if art_norm in saturated_artists or art_norm in excl_arts:
                                continue
                            if excl_genres:
                                r_tags = [x.lower() for x in (library_db.parse_tag_list(r["genres"]) + library_db.parse_tag_list(r["styles"]))]
                                if any(any(eg in tg for eg in excl_genres) for tg in r_tags):
                                    continue
                            if track_filters.is_instrumental_excluded(dict(r), excluded_genres=excl_genres):
                                continue

                            score = 1.0
                            reasons = []

                            # Style / Genre matching
                            cand_genres = set(library_db.parse_tag_list(r["genres"]))
                            cand_styles = set(library_db.parse_tag_list(r["styles"]))
                            st_match = target_styles & cand_styles
                            gn_match = target_genres & cand_genres

                            if st_match:
                                score += 3.0
                                reasons.append(f"{next(iter(st_match))} style")
                            elif gn_match:
                                score += 2.0
                                reasons.append(f"{next(iter(gn_match))} genre")

                            # Energy / Phase alignment
                            cand_energy = float(r["acoustic_energy_score"]) if r["acoustic_energy_score"] is not None else None
                            if target_energy is not None and cand_energy is not None:
                                e_diff = abs(target_energy - cand_energy)
                                if e_diff <= 0.15:
                                    score += 2.0
                                    reasons.append(f"{phase_name} energy")
                                elif e_diff <= 0.30:
                                    score += 1.0

                            # Affinity weighting (scaled contribution so one track doesn't monopolize)
                            aff = float(r["affinity_score"] or 0.0)
                            score += min(aff, 7.0) * 0.35

                            scored_candidates.append((score, r, reasons))

                        if scored_candidates:
                            scored_candidates.sort(key=lambda x: x[0], reverse=True)
                            top_pool = scored_candidates[:25]
                            weights = [max(item[0], 0.1) ** 2 for item in top_pool]
                            chosen_item = random.choices(top_pool, weights=weights, k=1)[0]
                            chosen_row = chosen_item[1]
                            chosen_reasons = chosen_item[2]

                            reason_detail = ", ".join(chosen_reasons[:2]) if chosen_reasons else f"{orig_track.phase} match"
                            lufs_val = float(chosen_row["loudness_lufs"]) if chosen_row["loudness_lufs"] is not None else None
                            new_track = StagedTrack(
                                rating_key=int(chosen_row["rating_key"]),
                                title=str(chosen_row["title"]),
                                artist=str(chosen_row["artist"]),
                                album=str(chosen_row["album"] or ""),
                                duration_ms=int(chosen_row["duration_ms"] or 210000),
                                phase=orig_track.phase,
                                reason=f"Substituted for {orig_track.title} ({reason_detail})",
                                score=0.90,
                                user_rating=float(chosen_row["user_rating"] or 0.0),
                                loudness_lufs=lufs_val,
                            )
                finally:
                    conn.close()

            if not new_track:
                return env

            target_cand.tracks[idx] = new_track
            if idx > 0:
                prev_l = target_cand.tracks[idx - 1].loudness_lufs
                curr_l = target_cand.tracks[idx].loudness_lufs
                target_cand.tracks[idx].loudness_delta_db = round(curr_l - prev_l, 1) if (curr_l is not None and prev_l is not None) else None
            if idx + 1 < len(target_cand.tracks):
                curr_l = target_cand.tracks[idx].loudness_lufs
                next_l = target_cand.tracks[idx + 1].loudness_lufs
                target_cand.tracks[idx + 1].loudness_delta_db = round(next_l - curr_l, 1) if (next_l is not None and curr_l is not None) else None
            target_cand.track_count = len(target_cand.tracks)
            total_ms = sum(t.duration_ms for t in target_cand.tracks)
            target_cand.duration_minutes = round(total_ms / 60000.0, 1)
            return env

        return self.mutate_staged_playlist(_mutator)

    def update_staged_track_rating(self, rating_key: int, user_rating: float) -> Optional[StagedPlaylistEnvelope]:
        """
        Updates the user rating for a track across all candidates in the staged envelope.
        """
        if not self.pending_playlist_path.exists():
            return None

        rk = int(rating_key)
        ur = float(user_rating)

        def _mutator(env: StagedPlaylistEnvelope) -> StagedPlaylistEnvelope:
            for cand in [env.candidate_a, env.candidate_b]:
                if not cand:
                    continue
                for t in cand.tracks:
                    if t.rating_key == rk:
                        t.user_rating = ur
            return env

        return self.mutate_staged_playlist(_mutator)

    @staticmethod
    def _atomic_write_json(target_path: Path, payload: dict) -> None:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(target_path.parent),
            prefix=f".{target_path.name}.",
            suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                json.dump(payload, tmp_file, indent=2, ensure_ascii=False)
                tmp_file.flush()
                os.fsync(tmp_file.fileno())
            os.replace(tmp_path, target_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except Exception:
                    pass
            raise
