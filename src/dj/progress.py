#!/usr/bin/env python3
"""Atomic writer and reader for AI DJ curation synthesis progress."""
import json
import logging
import os
import tempfile
import time
from typing import Optional, Dict, Any, List, Tuple

import config

logger = logging.getLogger(__name__)


def _llm_activity_path() -> str:
    return getattr(config, "LLM_ACTIVITY_FILE", os.path.join(config.APP_SUPPORT_STATE_DIR, "llm_activity.json"))


def write_llm_activity(
    active: bool,
    kind: str = "curation",
    label: str = "",
    provider: str = "",
    model: str = "",
    stage_index: int = 0,
    stage_total: int = 0,
    stage_title: str = "",
    progress_pct: float = 0.0,
    message: str = "",
    started_at: Optional[int] = None,
) -> None:
    """Atomically writes unified background LLM query status to state/llm_activity.json."""
    now = int(time.time())
    path = _llm_activity_path()
    if active and started_at is None:
        existing = read_llm_activity()
        if existing and existing.get("active") and existing.get("kind") == kind:
            started_at = existing.get("started_at") or now
        else:
            started_at = now
    payload: Dict[str, Any] = {
        "active": bool(active),
        "kind": kind,
        "label": label,
        "provider": provider,
        "model": model,
        "stage_index": stage_index,
        "stage_total": stage_total,
        "stage_title": stage_title,
        "progress_pct": round(progress_pct, 1),
        "message": message,
        "started_at": started_at or now,
        "updated_at": now,
    }
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp_p = path + ".tmp"
        with open(tmp_p, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_p, path)
    except Exception as exc:
        logger.debug("Failed writing llm activity: %s", exc)


def read_llm_activity() -> Optional[Dict[str, Any]]:
    """Reads active background LLM query status if present and not stale (<=300s)."""
    path = _llm_activity_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or not data.get("active"):
            return None
        if time.time() - float(data.get("updated_at") or 0) > 300:
            return None
        return data
    except Exception as exc:
        logger.debug("Failed reading llm activity: %s", exc)
        return None


class llm_discovery_activity:
    """Context manager that reports Crate Digger LLM activity to state/llm_activity.json."""
    def __init__(self, provider: str, model: Optional[str] = None):
        self.provider, self.model = provider, model or ""
    def __enter__(self):
        write_llm_activity(True, kind="discovery", label="Crate Digger", provider=self.provider, model=self.model,
                           stage_index=1, stage_total=3, stage_title="Discovering", progress_pct=35.0,
                           message=f"Querying {self.model or self.provider} for artist discoveries...")
    def __exit__(self, *args):
        write_llm_activity(False, kind="discovery", label="Crate Digger", provider=self.provider, model=self.model,
                           stage_index=3, stage_total=3, stage_title="Complete", progress_pct=100.0)


def write_generation_progress(
    active: bool,
    stage_index: int = 0,
    stage_title: str = "",
    progress_pct: float = 0.0,
    message: str = "",
    duration_minutes: int = 45,
    provider: str = "",
) -> None:
    """Atomically writes synthesis phase updates to generation_progress.json."""
    payload: Dict[str, Any] = {
        "active": active,
        "stage_index": stage_index,
        "stage_title": stage_title,
        "progress_pct": round(progress_pct, 1),
        "message": message,
        "duration_minutes": duration_minutes,
        "provider": provider,
        "updated_at": int(time.time()),
    }
    try:
        os.makedirs(config.APP_SUPPORT_STATE_DIR, exist_ok=True)
        tmp_p = config.GENERATION_PROGRESS_FILE + ".tmp"
        with open(tmp_p, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_p, config.GENERATION_PROGRESS_FILE)
    except Exception as exc:
        logger.debug("Failed writing generation progress: %s", exc)
    write_llm_activity(
        active=active, kind="curation", label="AI Curation", provider=provider,
        stage_index=stage_index, stage_total=3, stage_title=stage_title,
        progress_pct=progress_pct, message=message,
    )


def report_stage(stage_idx: int, title: str, pct: float, msg: str, dur: int, prov: str) -> None:
    write_generation_progress(active=True, stage_index=stage_idx, stage_title=title, progress_pct=pct, message=msg, duration_minutes=dur, provider=prov)


def read_generation_progress() -> Optional[Dict[str, Any]]:
    """Reads current generation progress if file exists and is recent."""
    if not os.path.exists(config.GENERATION_PROGRESS_FILE):
        return None
    try:
        with open(config.GENERATION_PROGRESS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            # If older than 5 minutes and active, consider stale
            if data.get("active") and (time.time() - data.get("updated_at", 0) > 300):
                return None
            return data
    except Exception as exc:
        logger.debug("Failed reading generation progress: %s", exc)
        return None


def write_benchmark_progress(
    active: bool,
    stage_index: int = 0,
    stage_title: str = "",
    progress_pct: float = 0.0,
    message: str = "",
    model: str = "",
    elapsed_seconds: float = 0.0,
) -> None:
    """Atomically writes benchmark phase updates to benchmark_progress.json."""
    payload: Dict[str, Any] = {
        "active": active,
        "stage_index": stage_index,
        "stage_title": stage_title,
        "progress_pct": round(progress_pct, 1),
        "message": message,
        "model": model,
        "elapsed_seconds": round(elapsed_seconds, 1),
        "updated_at": int(time.time()),
    }
    try:
        os.makedirs(config.APP_SUPPORT_STATE_DIR, exist_ok=True)
        bench_file = getattr(config, "BENCHMARK_PROGRESS_FILE", os.path.join(config.APP_SUPPORT_STATE_DIR, "benchmark_progress.json"))
        tmp_p = bench_file + ".tmp"
        with open(tmp_p, "w", encoding="utf-8") as f:
            json.dump(payload, f)
        os.replace(tmp_p, bench_file)
    except Exception as exc:
        logger.debug("Failed writing benchmark progress: %s", exc)
    write_llm_activity(
        active=active, kind="benchmark", label="Model Benchmark", model=model,
        stage_index=stage_index, stage_total=4, stage_title=stage_title,
        progress_pct=progress_pct, message=message,
    )


def read_benchmark_progress() -> Optional[Dict[str, Any]]:
    """Reads current benchmark progress if file exists and is recent."""
    bench_file = getattr(config, "BENCHMARK_PROGRESS_FILE", os.path.join(config.APP_SUPPORT_STATE_DIR, "benchmark_progress.json"))
    if not os.path.exists(bench_file):
        return None
    try:
        with open(bench_file, "r", encoding="utf-8") as f:
            data = json.load(f)
            if data.get("active") and (time.time() - data.get("updated_at", 0) > 180):
                return None
            return data
    except Exception as exc:
        logger.debug("Failed reading benchmark progress: %s", exc)
        return None


def _graph_sync_progress_path() -> str:
    return getattr(
        config,
        "GRAPH_SYNC_PROGRESS_FILE",
        os.path.join(config.APP_SUPPORT_STATE_DIR, "graph_sync_progress.json"),
    )


def write_graph_sync_progress(
    active: bool,
    phase: str = "",
    provider: str = "",
    provider_label: str = "",
    current_item: str = "",
    processed: int = 0,
    total: int = 0,
    progress_pct: float = 0.0,
    edges_harvested: int = 0,
    albums_updated: int = 0,
    providers: Optional[List[Dict[str, Any]]] = None,
    message: str = "",
    started_at: Optional[int] = None,
) -> None:
    """Atomically writes similar-graph sync progress to graph_sync_progress.json."""
    now = int(time.time())
    payload: Dict[str, Any] = {
        "active": active,
        "phase": phase,
        "provider": provider,
        "provider_label": provider_label,
        "current_item": current_item,
        "processed": int(processed),
        "total": int(total),
        "progress_pct": round(max(0.0, min(100.0, float(progress_pct))), 1),
        "edges_harvested": int(edges_harvested),
        "albums_updated": int(albums_updated),
        "providers": providers if providers is not None else [],
        "message": message,
        "started_at": int(started_at) if started_at is not None else now,
        "updated_at": now,
    }
    target_file = _graph_sync_progress_path()
    state_dir = os.path.dirname(target_file) or config.APP_SUPPORT_STATE_DIR
    tmp_path: Optional[str] = None
    try:
        os.makedirs(state_dir, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_dir,
            prefix=".graph_sync_progress.",
            suffix=".tmp",
            delete=False,
        ) as f:
            tmp_path = f.name
            json.dump(payload, f)
        os.replace(tmp_path, target_file)
    except Exception as exc:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        logger.debug("Failed writing graph sync progress: %s", exc)


def read_graph_sync_progress() -> Optional[Dict[str, Any]]:
    """Reads current graph sync progress if file exists and is recent."""
    target_file = _graph_sync_progress_path()
    if not os.path.exists(target_file):
        return None
    try:
        with open(target_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("active") and (time.time() - data.get("updated_at", 0) > 300):
            return None
        return data
    except Exception as exc:
        logger.debug("Failed reading graph sync progress: %s", exc)
        return None


_GRAPH_STEP_WEIGHTS = {
    "plex_artists": 25.0,
    "plex_albums": 25.0,
    "navidrome": 12.0,
    "jellyfin": 12.0,
    "lastfm": 15.0,
    "listenbrainz": 25.0,
    "audiomuse": 15.0,
    "finalize": 5.0,
}

_GRAPH_PROVIDER_LABELS = {
    "plex": "Plex",
    "navidrome": "Navidrome",
    "jellyfin": "Jellyfin",
    "lastfm": "Last.fm",
    "listenbrainz": "ListenBrainz",
    "audiomuse": "AudioMuse-AI",
}


class GraphSyncTracker:
    """Computes weighted progress across enabled similarity providers and throttles atomic writes."""

    def __init__(self, enabled_ids: List[str]):
        self.started_at = int(time.time())
        self._last_write = 0.0
        self.edges_base = 0
        self.albums_base = 0
        self.providers: List[Dict[str, Any]] = [
            {"id": pid, "label": _GRAPH_PROVIDER_LABELS[pid], "status": "pending", "processed": 0, "total": 0, "edges": 0}
            for pid in enabled_ids
        ]
        self._by_id = {p["id"]: p for p in self.providers}
        steps: List[str] = []
        for pid in enabled_ids:
            steps.extend(["plex_artists", "plex_albums"] if pid == "plex" else [pid])
        steps.append("finalize")
        total_w = sum(_GRAPH_STEP_WEIGHTS[s] for s in steps) or 1.0
        cursor = 0.0
        self._ranges: Dict[str, Tuple[float, float]] = {}
        for s in steps:
            span = (_GRAPH_STEP_WEIGHTS[s] / total_w) * 100.0
            self._ranges[s] = (cursor, span)
            cursor += span
        self.last_phase = "Starting"
        self.last_pct = 1.0

    def _pct_for(self, step: str, processed: int, total: int) -> float:
        start, span = self._ranges.get(step, (0.0, 0.0))
        frac = (processed / total) if total > 0 else 0.0
        return max(1.0, min(99.0, start + span * max(0.0, min(1.0, frac))))

    def emit(
        self,
        *,
        active: bool = True,
        phase: str,
        provider: str = "",
        current_item: str = "",
        processed: int = 0,
        total: int = 0,
        progress_pct: float = 0.0,
        edges_delta: int = 0,
        albums_delta: int = 0,
        message: str = "",
        force: bool = False,
    ) -> None:
        now = time.monotonic()
        if not force and (now - self._last_write) < 0.25:
            return
        self._last_write = now
        self.last_phase = phase
        self.last_pct = progress_pct
        write_graph_sync_progress(
            active=active,
            phase=phase,
            provider=provider,
            provider_label=_GRAPH_PROVIDER_LABELS.get(provider, provider),
            current_item=current_item,
            processed=processed,
            total=total,
            progress_pct=progress_pct,
            edges_harvested=self.edges_base + edges_delta,
            albums_updated=self.albums_base + albums_delta,
            providers=[dict(p) for p in self.providers],
            message=message,
            started_at=self.started_at,
        )

    def reset_throttle(self) -> None:
        self._last_write = 0.0

    def start_provider(self, pid: str, phase: str, step: str, total: int = 0) -> None:
        if pid in self._by_id:
            self._by_id[pid]["status"] = "running"
            self._by_id[pid]["total"] = total
        self.emit(
            phase=phase,
            provider=pid,
            processed=0,
            total=total,
            progress_pct=self._pct_for(step, 0, total or 1),
            message=f"Syncing {_GRAPH_PROVIDER_LABELS.get(pid, pid)}...",
            force=True,
        )

    def update_provider(
        self, pid: str, phase: str, step: str, processed: int, total: int, current_item: str, edges: int, albums: int = 0
    ) -> None:
        if pid in self._by_id:
            self._by_id[pid].update({"processed": processed, "total": total, "edges": edges})
        force = total > 0 and processed >= total
        self.emit(
            phase=phase,
            provider=pid,
            current_item=current_item,
            processed=processed,
            total=total,
            progress_pct=self._pct_for(step, processed, total),
            edges_delta=edges,
            albums_delta=albums,
            message=current_item or phase,
            force=force,
        )

    def finish_provider(self, pid: str, edges: int, albums: int = 0, status: str = "done") -> None:
        self.edges_base += edges
        self.albums_base += albums
        if pid in self._by_id:
            self._by_id[pid]["status"] = status
            self._by_id[pid]["edges"] = edges
