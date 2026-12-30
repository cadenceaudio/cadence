#!/usr/bin/env python3
"""
scripts/generate_golden_fixtures.py
Generates canonical golden JSON fixtures directly from Python's state models and CLI schemas.
Used by Swift & Python contract tests to guarantee zero schema drift.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# Add src to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR / "src"))

from state.models import (
    JudgeEvaluation,
    ModelCandidatePayload,
    StagedPlaylistEnvelope,
    StagedTrack,
)

FIXTURES_DIR = BASE_DIR / "tests" / "fixtures" / "ipc"

def generate_golden_staged_envelope() -> Path:
    FIXTURES_DIR.mkdir(parents=True, exist_ok=True)
    out_path = FIXTURES_DIR / "golden_staged_envelope.json"

    cand_a = ModelCandidatePayload(
        model_id="gemini-3.5-flash",
        provider="gemini",
        playlist_title="[Pulse Daily] Monday",
        rationale="Melodic morning build with warm progression.",
        tracks=[
            StagedTrack(
                rating_key=101,
                title="Solaris Drift",
                artist="Tycho",
                album="Epoch",
                duration_ms=245000,
                phase="flow",
                reason="Warm morning ambient opener",
                is_sonic_bridge=False,
                score=9.5,
            ),
            StagedTrack(
                rating_key=102,
                title="Breathe",
                artist="Telepopmusik",
                album="Genetic World",
                duration_ms=280000,
                phase="flow",
                reason="Downtempo momentum",
                is_sonic_bridge=False,
                score=8.9,
            ),
        ],
        track_count=2,
        duration_minutes=8.8,
        latency_ms=1240,
        estimated_cost_usd=0.00032,
    )

    cand_b = ModelCandidatePayload(
        model_id="gpt-4o-mini",
        provider="openai",
        playlist_title="[Pulse AI] ChatGPT Alternative",
        rationale="Rhythmic drive and punchy dynamic pace.",
        tracks=[
            StagedTrack(
                rating_key=201,
                title="Teardrop",
                artist="Massive Attack",
                album="Mezzanine",
                duration_ms=330000,
                phase="flow",
                reason="Sub-bass rhythm",
                is_sonic_bridge=False,
                score=9.2,
            ),
            StagedTrack(
                rating_key=202,
                title="Angel",
                artist="Massive Attack",
                album="Mezzanine",
                duration_ms=379000,
                phase="flow",
                reason="Heavy groove transition",
                is_sonic_bridge=True,
                score=9.0,
            ),
        ],
        track_count=2,
        duration_minutes=11.8,
        latency_ms=1100,
        estimated_cost_usd=0.00045,
    )

    judge = JudgeEvaluation(
        judge_model="gemini",
        judge_rationale="• **Option A (Gemini)**: Melodic and warm.\n\n• **Option B (ChatGPT)**: Deep rhythmic bass.\n\n• **The Trade-off**: Melody vs. sub-bass drive.",
    )

    envelope = StagedPlaylistEnvelope(
        schema_version=2,
        created_at_iso="2026-10-26T12:00:00+00:00",
        origin="daily_pulse",
        prompt_used="Daily Soundtrack for Monday",
        routine_title=None,
        target_duration_minutes=45,
        curation_mode="balanced",
        active_slot="A",
        candidate_a=cand_a,
        candidate_b=cand_b,
        judge_evaluation=judge,
        daily_context_summary={
            "readiness": "high",
            "hrv_ms": 54.0,
            "weather": "Clear 60F",
        },
    )

    wire_dict = envelope.to_wire_dict()
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(wire_dict, f, indent=2, ensure_ascii=False)

    print(f"Generated: {out_path}")
    return out_path

def generate_golden_status_envelope() -> Path:
    out_path = FIXTURES_DIR / "golden_status_envelope.json"
    status_payload = {
        "success": True,
        "enable_plex": True,
        "library_source": "plex",
        "plex_configured": True,
        "ai_configured": True,
        "ai_provider": "gemini",
        "gemini_configured": True,
        "openai_configured": True,
        "server_name": "Mac Studio",
        "server_url": "http://plex.test:32400",
        "machine_identifier": "c98919bb798cabf443aaae7bdf89a39610611bbf",
        "has_pending_playlist": True,
        "default_dual_compare": True,
        "library_stats": {
            "total_tracks": 47055,
            "total_artists": 1331,
            "total_albums": 4149,
            "sonic_tracks": 46991,
            "sonic_coverage_pct": 99.9,
            "total_hours": 3288.0,
        },
        "daily_pulse_status": {
            "enabled": True,
            "duration_minutes": 120,
            "schedule_time": "07:00",
            "model": "default",
            "window_days": 7,
            "completed_today": True,
            "last_completed_date": "2026-10-26",
            "last_completed_title": "[Pulse Daily] Monday",
            "last_completed_at": "2026-10-26T09:22:37",
            "pending_offline_push": False,
            "last_status": "staged",
        },
        "ai_usage": {
            "today_requests": 29,
            "today_tokens": 424064,
            "today_cost_usd": 0.059405,
            "today_429_hits": 0,
            "days30_requests": 36,
            "days30_tokens": 535481,
            "days30_cost_usd": 0.077669,
            "days30_429_hits": 0,
            "daily_limit": 250,
            "limit_reached": False,
            "models": [
                {
                    "model": "gemini-3.5-flash-lite",
                    "provider": "gemini",
                    "requests": 17,
                    "prompt_tokens": 163277,
                    "completion_tokens": 9836,
                    "total_tokens": 173113,
                    "estimated_cost_usd": 0.015195,
                    "last_used_at": "2026-10-26T10:40:09",
                    "last_status": "ok",
                }
            ],
        },
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(status_payload, f, indent=2, ensure_ascii=False)

    print(f"Generated: {out_path}")
    return out_path

def generate_golden_error_envelope() -> Path:
    out_path = FIXTURES_DIR / "golden_error_envelope.json"
    error_payload = {
        "success": False,
        "error": "Server unreachable: connection timeout (12s)",
        "command": "test_plex",
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(error_payload, f, indent=2, ensure_ascii=False)

    print(f"Generated: {out_path}")
    return out_path

if __name__ == "__main__":
    generate_golden_staged_envelope()
    generate_golden_status_envelope()
    generate_golden_error_envelope()
