from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = 2

@dataclass
class StagedTrack:
    rating_key: int
    title: str
    artist: str
    album: str = ""
    duration_ms: int = 0
    phase: str = "flow"
    reason: str = ""
    is_sonic_bridge: bool = False
    score: float = 0.0
    user_rating: float = 0.0
    is_shared_pick: bool = False
    sonic_provider: str = ""
    sonic_anchor_title: str = ""
    loudness_lufs: Optional[float] = None
    loudness_delta_db: Optional[float] = None
    bpm: Optional[float] = None
    camelot_key: Optional[str] = None
    bridge_options: List[Dict[str, Any]] = field(default_factory=list)  # Plex/Navidrome candidates weighed for this gap

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> StagedTrack:
        rk = data.get("rating_key") or 0
        try:
            rk_int = int(rk)
        except (ValueError, TypeError):
            rk_int = 0
        return cls(
            rating_key=rk_int,
            title=str(data.get("title") or "Unknown Title"),
            artist=str(data.get("artist") or "Unknown Artist"),
            album=str(data.get("album") or ""),
            duration_ms=int(data.get("duration_ms") or 0),
            phase=str(data.get("phase") or "flow"),
            reason=str(data.get("reason") or ""),
            is_sonic_bridge=bool(data.get("is_sonic_bridge", False)),
            score=float(data.get("score") or 0.0),
            user_rating=float(data.get("user_rating") or 0.0),
            is_shared_pick=bool(data.get("is_shared_pick", False)),
            sonic_provider=str(data.get("sonic_provider") or ""),
            sonic_anchor_title=str(data.get("sonic_anchor_title") or ""),
            loudness_lufs=float(data["loudness_lufs"]) if data.get("loudness_lufs") is not None else None,
            loudness_delta_db=float(data["loudness_delta_db"]) if data.get("loudness_delta_db") is not None else None,
            bpm=float(data["bpm"]) if data.get("bpm") is not None else None,
            camelot_key=str(data["camelot_key"]) if data.get("camelot_key") else None,
            bridge_options=[dict(o) for o in (data.get("bridge_options") or []) if isinstance(o, dict)],
        )

@dataclass
class ModelCandidatePayload:
    model_id: str
    provider: str
    playlist_title: str
    rationale: str
    tracks: List[StagedTrack]
    track_count: int = 0
    duration_minutes: float = 0.0
    latency_ms: int = 0
    estimated_cost_usd: float = 0.0

    def __post_init__(self):
        if not self.track_count:
            self.track_count = len(self.tracks)
        if not self.duration_minutes and self.tracks:
            total_ms = sum(t.duration_ms for t in self.tracks)
            self.duration_minutes = round(total_ms / 60000.0, 1)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ModelCandidatePayload:
        raw_tracks = data.get("tracks") or []
        parsed_tracks = [StagedTrack.from_dict(t) for t in raw_tracks]
        dur = float(data.get("duration_minutes") or 0.0)
        cnt = int(data.get("track_count") or len(parsed_tracks))
        return cls(
            model_id=str(data.get("model") or data.get("model_id") or "unknown"),
            provider=str(data.get("provider") or "gemini"),
            playlist_title=str(data.get("title") or data.get("playlist_title") or "Curated Playlist"),
            rationale=str(data.get("rationale") or ""),
            tracks=parsed_tracks,
            track_count=cnt,
            duration_minutes=dur,
            latency_ms=int(data.get("latency_ms") or 0),
            estimated_cost_usd=float(data.get("estimated_cost_usd") or 0.0),
        )

@dataclass
class JudgeEvaluation:
    judge_model: str
    judge_rationale: str = ""
    routine_delta_summary: Optional[str] = None

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> JudgeEvaluation:
        return cls(
            judge_model=str(data.get("judge_model") or "gemini"),
            judge_rationale=str(data.get("judge_rationale") or data.get("comparison_summary") or ""),
            routine_delta_summary=data.get("routine_delta_summary"),
        )

@dataclass
class StagedPlaylistEnvelope:
    """
    Single Source of Truth for pending_playlist.json.
    Maintains full typed structural parity while emitting backward-compatible
    wire representations for Swift Companion and legacy scripts.
    """
    candidate_a: ModelCandidatePayload
    candidate_b: Optional[ModelCandidatePayload] = None
    judge_evaluation: Optional[JudgeEvaluation] = None
    schema_version: int = SCHEMA_VERSION
    created_at_iso: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    origin: str = "manual_dj"
    prompt_used: str = ""
    routine_title: Optional[str] = None
    replace_playlist_id: Optional[str] = None
    target_duration_minutes: int = 45
    curation_mode: str = "balanced"
    active_slot: str = "A"
    daily_context_summary: Optional[Dict[str, Any]] = None
    curation_provenance: Optional[Dict[str, Any]] = None

    @property
    def active_candidate(self) -> ModelCandidatePayload:
        if self.active_slot == "B" and self.candidate_b is not None:
            return self.candidate_b
        return self.candidate_a

    @property
    def alternate_candidate(self) -> Optional[ModelCandidatePayload]:
        if self.candidate_b is None:
            return None
        return self.candidate_a if self.active_slot == "B" else self.candidate_b

    def swap_active_slot(self) -> StagedPlaylistEnvelope:
        """Toggles the active candidate between Slot A and Slot B."""
        if self.candidate_b is None:
            return self
        new_slot = "B" if self.active_slot == "A" else "A"
        return StagedPlaylistEnvelope(
            schema_version=self.schema_version,
            created_at_iso=self.created_at_iso,
            origin=self.origin,
            prompt_used=self.prompt_used,
            routine_title=self.routine_title,
            replace_playlist_id=self.replace_playlist_id,
            target_duration_minutes=self.target_duration_minutes,
            curation_mode=self.curation_mode,
            active_slot=new_slot,
            candidate_a=self.candidate_a,
            candidate_b=self.candidate_b,
            judge_evaluation=self.judge_evaluation,
            daily_context_summary=self.daily_context_summary,
            curation_provenance=self.curation_provenance,
        )

    def set_active_slot(self, slot: str) -> StagedPlaylistEnvelope:
        """Sets the active candidate to Slot A or Slot B explicitly."""
        target = slot.strip().upper()
        if target not in ("A", "B"):
            return self
        if target == "B" and self.candidate_b is None:
            return self
        if self.active_slot == target:
            return self
        return StagedPlaylistEnvelope(
            schema_version=self.schema_version,
            created_at_iso=self.created_at_iso,
            origin=self.origin,
            prompt_used=self.prompt_used,
            routine_title=self.routine_title,
            replace_playlist_id=self.replace_playlist_id,
            target_duration_minutes=self.target_duration_minutes,
            curation_mode=self.curation_mode,
            active_slot=target,
            candidate_a=self.candidate_a,
            candidate_b=self.candidate_b,
            judge_evaluation=self.judge_evaluation,
            daily_context_summary=self.daily_context_summary,
            curation_provenance=self.curation_provenance,
        )

    def to_wire_dict(self) -> Dict[str, Any]:
        """
        Emits a dictionary compatible with both v2 consumers AND legacy readers.
        Synthesizes top-level 'title', 'rationale', 'tracks', and 'alternative'
        dynamically based on the current active_slot.
        """
        active = self.active_candidate
        alt = self.alternate_candidate

        comp_text = (
            self.judge_evaluation.judge_rationale
            if (self.judge_evaluation and self.judge_evaluation.judge_rationale) else None
        )
        routine_delta_text = (
            self.judge_evaluation.routine_delta_summary
            if (self.judge_evaluation and self.judge_evaluation.routine_delta_summary) else None
        )

        # Detect Shared Picks between Candidate A and Candidate B
        shared_keys = set()
        shared_sigs = set()
        if self.candidate_b is not None:
            def _norm_sig(art: str, tit: str) -> str:
                return f"{(art or '').strip().lower()} - {(tit or '').strip().lower()}"

            keys_a = {t.rating_key for t in self.candidate_a.tracks if t.rating_key}
            keys_b = {t.rating_key for t in self.candidate_b.tracks if t.rating_key}
            shared_keys = keys_a.intersection(keys_b)

            sigs_a = {_norm_sig(t.artist, t.title) for t in self.candidate_a.tracks}
            sigs_b = {_norm_sig(t.artist, t.title) for t in self.candidate_b.tracks}
            shared_sigs = sigs_a.intersection(sigs_b)

        def _serialize_track(t: StagedTrack) -> Dict[str, Any]:
            d = asdict(t)
            is_shared = False
            if self.candidate_b is not None:
                def _norm_sig(art: str, tit: str) -> str:
                    return f"{(art or '').strip().lower()} - {(tit or '').strip().lower()}"
                if (t.rating_key and t.rating_key in shared_keys) or (_norm_sig(t.artist, t.title) in shared_sigs):
                    is_shared = True
            d["is_shared_pick"] = is_shared
            return d

        alt_dict = None
        if alt is not None:
            alt_dict = {
                "title": alt.playlist_title,
                "model": alt.model_id,
                "provider": alt.provider,
                "rationale": alt.rationale,
                "track_count": alt.track_count,
                "duration_minutes": alt.duration_minutes,
                "tracks": [_serialize_track(t) for t in alt.tracks],
                "comparison_summary": comp_text,
                "routine_delta_summary": routine_delta_text,
            }

        payload: Dict[str, Any] = {
            "schema_version": self.schema_version,
            "created_at_iso": self.created_at_iso,
            "origin": self.origin,
            "prompt_used": self.prompt_used,
            "prompt": self.prompt_used,
            "routine_title": self.routine_title,
            "replace_playlist_id": self.replace_playlist_id,
            "target_duration_minutes": self.target_duration_minutes,
            "curation_mode": self.curation_mode,
            "active_slot": self.active_slot,
            "title": active.playlist_title,
            "rationale": active.rationale,
            "model": active.model_id,
            "provider": active.provider,
            "track_count": active.track_count,
            "duration_minutes": active.duration_minutes,
            "tracks": [_serialize_track(t) for t in active.tracks],
            "candidate_a": {
                "model_id": self.candidate_a.model_id,
                "provider": self.candidate_a.provider,
                "playlist_title": self.candidate_a.playlist_title,
                "rationale": self.candidate_a.rationale,
                "track_count": self.candidate_a.track_count,
                "duration_minutes": self.candidate_a.duration_minutes,
                "tracks": [_serialize_track(t) for t in self.candidate_a.tracks],
                "latency_ms": self.candidate_a.latency_ms,
                "estimated_cost_usd": self.candidate_a.estimated_cost_usd,
            },
        }

        if self.candidate_b is not None:
            payload["candidate_b"] = {
                "model_id": self.candidate_b.model_id,
                "provider": self.candidate_b.provider,
                "playlist_title": self.candidate_b.playlist_title,
                "rationale": self.candidate_b.rationale,
                "track_count": self.candidate_b.track_count,
                "duration_minutes": self.candidate_b.duration_minutes,
                "tracks": [_serialize_track(t) for t in self.candidate_b.tracks],
                "latency_ms": self.candidate_b.latency_ms,
                "estimated_cost_usd": self.candidate_b.estimated_cost_usd,
            }
            payload["alternative"] = alt_dict

        if comp_text or routine_delta_text:
            if comp_text:
                payload["comparison_summary"] = comp_text
                payload["judge_rationale"] = comp_text
            if routine_delta_text:
                payload["routine_delta_summary"] = routine_delta_text
            payload["judge_evaluation"] = {
                "judge_model": self.judge_evaluation.judge_model if self.judge_evaluation else "gemini",
                "judge_rationale": comp_text or "",
                "routine_delta_summary": routine_delta_text,
            }

        if self.daily_context_summary:
            payload["daily_context_summary"] = self.daily_context_summary

        if self.curation_provenance:
            payload["curation_provenance"] = self.curation_provenance

        return payload

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> StagedPlaylistEnvelope:
        """
        Hydrates a StagedPlaylistEnvelope.
        Supports seamless, transparent auto-upgrade from legacy v1 flat dictionaries.
        """
        if not data:
            raise ValueError("Cannot hydrate StagedPlaylistEnvelope from empty dictionary")

        # Check for explicit v2 candidate_a block
        if "candidate_a" in data and isinstance(data["candidate_a"], dict):
            cand_a = ModelCandidatePayload.from_dict(data["candidate_a"])
            cand_b = None
            if data.get("candidate_b") and isinstance(data["candidate_b"], dict):
                cand_b = ModelCandidatePayload.from_dict(data["candidate_b"])
            elif data.get("alternative") and isinstance(data["alternative"], dict):
                cand_b = ModelCandidatePayload.from_dict(data["alternative"])

            judge = None
            if data.get("judge_evaluation") and isinstance(data["judge_evaluation"], dict):
                judge = JudgeEvaluation.from_dict(data["judge_evaluation"])
                if not judge.routine_delta_summary and data.get("routine_delta_summary"):
                    judge.routine_delta_summary = str(data["routine_delta_summary"])
            elif data.get("comparison_summary") or data.get("routine_delta_summary"):
                judge = JudgeEvaluation(
                    judge_model="gemini",
                    judge_rationale=str(data.get("comparison_summary") or ""),
                    routine_delta_summary=str(data["routine_delta_summary"]) if data.get("routine_delta_summary") else None,
                )

            return cls(
                schema_version=SCHEMA_VERSION,
                created_at_iso=str(data.get("created_at_iso") or datetime.now(timezone.utc).isoformat()),
                origin=str(data.get("origin") or "manual_dj"),
                prompt_used=str(data.get("prompt_used") or data.get("prompt") or ""),
                routine_title=data.get("routine_title"),
                replace_playlist_id=data.get("replace_playlist_id"),
                target_duration_minutes=int(data.get("target_duration_minutes") or 45),
                curation_mode=str(data.get("curation_mode") or "balanced"),
                active_slot=str(data.get("active_slot") or "A"),
                candidate_a=cand_a,
                candidate_b=cand_b,
                judge_evaluation=judge,
                daily_context_summary=data.get("daily_context_summary"),
                curation_provenance=data.get("curation_provenance"),
            )

        # Legacy v1 Upgrade Path
        raw_tracks = [StagedTrack.from_dict(t) for t in data.get("tracks", [])]
        cand_a = ModelCandidatePayload(
            model_id=str(data.get("model") or "unknown"),
            provider=str(data.get("provider") or "gemini"),
            playlist_title=str(data.get("title") or "Curated Playlist"),
            rationale=str(data.get("rationale") or ""),
            tracks=raw_tracks,
            track_count=int(data.get("track_count") or len(raw_tracks)),
            duration_minutes=float(data.get("duration_minutes") or 0.0),
        )

        cand_b = None
        if data.get("alternative") and isinstance(data["alternative"], dict):
            alt_data = data["alternative"]
            alt_tracks = [StagedTrack.from_dict(t) for t in alt_data.get("tracks", [])]
            cand_b = ModelCandidatePayload(
                model_id=str(alt_data.get("model") or "chatgpt"),
                provider=str(alt_data.get("provider") or "openai"),
                playlist_title=str(alt_data.get("title") or "Alternative Playlist"),
                rationale=str(alt_data.get("rationale") or ""),
                tracks=alt_tracks,
                track_count=int(alt_data.get("track_count") or len(alt_tracks)),
                duration_minutes=float(alt_data.get("duration_minutes") or 0.0),
            )

        judge = None
        if data.get("comparison_summary") or data.get("routine_delta_summary"):
            judge = JudgeEvaluation(
                judge_model="gemini",
                judge_rationale=str(data.get("comparison_summary") or ""),
                routine_delta_summary=str(data["routine_delta_summary"]) if data.get("routine_delta_summary") else None,
            )

        return cls(
            schema_version=SCHEMA_VERSION,
            created_at_iso=str(data.get("created_at_iso") or datetime.now(timezone.utc).isoformat()),
            origin=str(data.get("origin") or "manual_dj"),
            prompt_used=str(data.get("prompt") or ""),
            routine_title=data.get("routine_title"),
            replace_playlist_id=data.get("replace_playlist_id"),
            target_duration_minutes=int(data.get("target_duration_minutes") or 45),
            curation_mode=str(data.get("curation_mode") or "balanced"),
            active_slot="A",
            candidate_a=cand_a,
            candidate_b=cand_b,
            judge_evaluation=judge,
            daily_context_summary=data.get("daily_context_summary"),
            curation_provenance=data.get("curation_provenance"),
        )
