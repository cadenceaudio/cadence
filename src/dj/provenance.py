"""
src/dj/provenance.py
Extensible Curation Provenance Ledger for Cadence.
Records structured, human-readable data attribution for each integration
(AudioMuse-AI, Plex Sonic, Last.fm, ListenBrainz, Hevy, Weather, LLM, etc.)
without requiring architectural rewrites when modules are added or toggled.
"""
from __future__ import annotations

import contextvars
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

_curation_llm_collector: contextvars.ContextVar[Optional[List[Dict[str, Any]]]] = contextvars.ContextVar(
    "_curation_llm_collector", default=None
)


def record_curation_llm_call(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    total_tokens: int,
    cost_usd: float,
    is_free_tier: bool = False,
    latency_ms: Optional[int] = None,
) -> None:
    """Captures LLM call metadata if an active curation session is in progress."""
    collector = _curation_llm_collector.get()
    if collector is not None:
        collector.append({
            "provider": provider,
            "model": model,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "cost_usd": cost_usd,
            "is_free_tier": is_free_tier,
            "latency_ms": latency_ms,
        })


@contextmanager
def track_curation_llm_usage():
    """Context manager to capture all LLM calls executed during a curation session."""
    calls: List[Dict[str, Any]] = []
    token = _curation_llm_collector.set(calls)
    try:
        yield calls
    finally:
        _curation_llm_collector.reset(token)


def summarize_llm_usage(records: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Summarizes prompt tokens, completion tokens, total tokens, and estimated cost across records."""
    recs = records or []
    prompt_tokens = sum(int(r.get("prompt_tokens") or 0) for r in recs)
    completion_tokens = sum(int(r.get("completion_tokens") or 0) for r in recs)
    total_tokens = sum(int(r.get("total_tokens") or 0) for r in recs)
    cost = sum(float(r.get("cost_usd") or 0.0) for r in recs)

    if cost >= 0.01:
        cost_str = f"${cost:.3f}"
    elif cost > 0:
        cost_str = f"${cost:.4f}"
    else:
        cost_str = "$0.00"

    return {
        "total_prompt_tokens": prompt_tokens,
        "total_completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": cost,
        "formatted_cost": cost_str,
    }


def record_curator_module(
    ledger: "ProvenanceLedger",
    curator_model_name: str,
    staged_tracks: List[Dict[str, Any]],
    candidates: List[Dict[str, Any]],
    clean_prompt: str,
    duration_minutes: int,
    curation_mode: str,
    start_t: float,
    llm_summary: Optional[Dict[str, Any]] = None,
) -> None:
    """Records the AI Curator module telemetry including token counts and estimated costs."""
    summary = llm_summary or {}
    curator_returned_desc = f"Selected {len(staged_tracks)} tracks from candidate pool of {len(candidates)} tracks across {len(set(t.get('artist', '') for t in staged_tracks))} distinct artists."
    curator_metrics = [
        {"label": "Model", "value": curator_model_name},
        {"label": "Duration Target", "value": f"{duration_minutes} min"},
        {"label": "Tracks Selected", "value": str(len(staged_tracks))},
    ]
    if summary.get("total_tokens", 0) > 0:
        curator_metrics.extend([
            {"label": "Prompt Tokens", "value": f"{summary.get('total_prompt_tokens', 0):,}"},
            {"label": "Completion Tokens", "value": f"{summary.get('total_completion_tokens', 0):,}"},
            {"label": "Total Tokens", "value": f"{summary.get('total_tokens', 0):,}"},
            {"label": "Est. Cost", "value": summary.get("formatted_cost", "$0.00")},
        ])
    ledger.record_module(
        module_id="llm_curator",
        display_name=f"AI Curator ({curator_model_name})",
        category="llm",
        status="active",
        latency_ms=round((time.time() - start_t) * 1000),
        input_summary=f"Prompt: {clean_prompt} (Target: {duration_minutes}m, Mode: {curation_mode})",
        output_summary=f"Curated {len(staged_tracks)} tracks sequencing energy flow and thematic continuity.",
        data_returned=curator_returned_desc,
        metrics=curator_metrics,
    )


def build_provenance_payload(
    ledger: "ProvenanceLedger",
    llm_summary: Optional[Dict[str, Any]] = None,
    sonic_engine: str = "",
    sonic_label: str = "",
    sonic_status: str = "",
    sonic_summary: str = "",
    total_bridges: int = 0,
    audiomuse_bridges: int = 0,
    plex_bridges: int = 0,
    volume_matched: bool = False,
    volume_label: str = "",
    volume_summary: str = "",
    max_delta: float = 0.0,
    skip_label: str = "",
    skip_summary: str = "",
    quarantined_count: int = 0,
    bio_label: str = "",
    bio_summary: str = "",
    weather_summary: str = "",
    model: str = "",
) -> Dict[str, Any]:
    """Assembles unified curation provenance dictionary including LLM token and cost telemetry."""
    summary = llm_summary or summarize_llm_usage(None)
    curator_model = model or ""
    modules_list = ledger.to_modules_list()
    if not curator_model:
        for m in modules_list:
            if m.get("module_id") == "llm_curator" or m.get("category") == "llm":
                for metric in m.get("metrics") or []:
                    if (metric.get("label") or "").lower() == "model":
                        curator_model = metric.get("value") or ""
                        break
                if curator_model:
                    break

    return {
        "model": curator_model,
        "sonic_engine": sonic_engine,
        "sonic_label": sonic_label,
        "sonic_status": sonic_status,
        "sonic_summary": sonic_summary,
        "bridges_count": total_bridges,
        "audiomuse_bridges": audiomuse_bridges,
        "plex_bridges": plex_bridges,
        "volume_matched": volume_matched,
        "volume_label": volume_label,
        "volume_summary": volume_summary,
        "max_loudness_delta_db": max_delta,
        "skip_protection_label": skip_label,
        "skip_summary": skip_summary,
        "benched_skips_count": quarantined_count,
        "biometric_label": bio_label,
        "biometric_summary": bio_summary,
        "weather_summary": weather_summary,
        "modules": modules_list,
        "total_prompt_tokens": summary.get("total_prompt_tokens", 0),
        "total_completion_tokens": summary.get("total_completion_tokens", 0),
        "total_tokens": summary.get("total_tokens", 0),
        "estimated_cost_usd": summary.get("estimated_cost_usd", 0.0),
        "llm_usage": summary,
    }


@dataclass
class ProvenanceMetric:
    label: str
    value: str

    def to_dict(self) -> Dict[str, str]:
        return {"label": self.label, "value": self.value}


@dataclass
class CurationModuleProvenance:
    module_id: str
    display_name: str
    category: str  # "acoustic" | "cultural" | "catalog" | "biometric" | "llm" | "mastering"
    status: str  # "active" | "fallback" | "bypassed" | "error"
    latency_ms: Optional[int] = None
    input_summary: str = ""
    output_summary: str = ""
    data_returned: str = ""  # Human-readable specific data returned by the service/source
    metrics: List[Dict[str, str]] = field(default_factory=list)
    sample_items: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "module_id": self.module_id,
            "display_name": self.display_name,
            "category": self.category,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "input_summary": self.input_summary,
            "output_summary": self.output_summary,
            "data_returned": self.data_returned,
            "metrics": self.metrics,
            "sample_items": self.sample_items,
        }


class ProvenanceLedger:
    """
    Context container for assembling playlist curation provenance.
    Maintains legacy summary fields for backward compatibility while
    recording a dynamic list of module audit entries.
    """

    def __init__(self):
        self.modules: List[CurationModuleProvenance] = []
        self.llm_usage: Optional[Dict[str, Any]] = None

    def set_llm_usage(self, usage: Dict[str, Any]) -> None:
        self.llm_usage = usage

    def record_module(
        self,
        module_id: str,
        display_name: str,
        category: str,
        status: str,
        latency_ms: Optional[int] = None,
        input_summary: str = "",
        output_summary: str = "",
        data_returned: str = "",
        metrics: Optional[List[Dict[str, str]]] = None,
        sample_items: Optional[List[str]] = None,
    ) -> None:
        # Avoid duplicate module IDs if updated multiple times
        self.modules = [m for m in self.modules if m.module_id != module_id]
        self.modules.append(
            CurationModuleProvenance(
                module_id=module_id,
                display_name=display_name,
                category=category,
                status=status,
                latency_ms=latency_ms,
                input_summary=input_summary,
                output_summary=output_summary,
                data_returned=data_returned,
                metrics=metrics or [],
                sample_items=sample_items or [],
            )
        )

    def to_modules_list(self) -> List[Dict[str, Any]]:
        return [m.to_dict() for m in self.modules]

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "modules": self.to_modules_list(),
            "recorded_at": int(time.time()),
        }
        if self.llm_usage:
            payload["llm_usage"] = self.llm_usage
            payload["total_prompt_tokens"] = self.llm_usage.get("total_prompt_tokens", 0)
            payload["total_completion_tokens"] = self.llm_usage.get("total_completion_tokens", 0)
            payload["total_tokens"] = self.llm_usage.get("total_tokens", 0)
            payload["estimated_cost_usd"] = self.llm_usage.get("estimated_cost_usd", 0.0)
        return payload
