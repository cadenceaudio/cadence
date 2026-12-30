"""
Cadence State Management & Persistence Package.
Single Source of Truth for runtime envelopes, atomic file locking, and IPC protocols.
"""
from .models import (
    SCHEMA_VERSION,
    StagedTrack,
    ModelCandidatePayload,
    JudgeEvaluation,
    StagedPlaylistEnvelope,
)
from .repository import StateRepository

__all__ = [
    "SCHEMA_VERSION",
    "StagedTrack",
    "ModelCandidatePayload",
    "JudgeEvaluation",
    "StagedPlaylistEnvelope",
    "StateRepository",
]
