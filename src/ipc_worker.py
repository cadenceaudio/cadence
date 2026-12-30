#!/usr/bin/env python3
"""Persistent NDJSON IPC worker for high-frequency Cadence Mac companion calls.

Eliminates per-poll Python interpreter cold starts for:
  - now_playing
  - playback_control
  - rate_track
  - resolve_art
  - ping

Protocol:
  Request  (stdin, 1 JSON object per line): {"id": 1, "op": "now_playing", "params": {}}
  Response (stdout, 1 JSON object per line): {"id": 1, "ok": true, "data": {...}}

Stdout is reserved strictly for protocol frames; sys.stdout is redirected to sys.stderr
before dispatching any handler so stray library prints can never corrupt framing.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import threading
from typing import Any, Dict, Optional, Tuple

# Ensure src/ is on sys.path whether invoked from repo root or bundled Resources/scripts/
_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)

import artwork_cache
import config
import now_playing
import playback_control
from commands import cli_staging


def _watched_config_paths() -> Tuple[str, ...]:
    """Config and credential files whose edits require a clean worker restart."""
    app_dir = getattr(config, "APP_SUPPORT_DIR", "")
    repo_root = os.path.dirname(_THIS_DIR)
    candidates = [
        os.path.join(app_dir, "vault.enc") if app_dir else "",
        os.path.join(app_dir, "credentials.env") if app_dir else "",
        os.path.join(app_dir, "cadence_settings.json") if app_dir else "",
        os.path.join(repo_root, ".env"),
    ]
    return tuple(p for p in candidates if p)


def _snapshot_mtimes(paths: Tuple[str, ...]) -> Dict[str, Optional[float]]:
    snap: Dict[str, Optional[float]] = {}
    for p in paths:
        try:
            snap[p] = os.path.getmtime(p)
        except OSError:
            snap[p] = None
    return snap


def dispatch_request(op: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """Executes a single allowlisted IPC operation and returns its JSON payload."""
    name = str(op or "").strip().lower()
    p = params if isinstance(params, dict) else {}

    if name == "ping":
        return {"success": True, "pid": os.getpid()}

    if name == "now_playing":
        return now_playing.get_now_playing()

    if name == "playback_control":
        return playback_control.control_playback(
            command=str(p.get("command") or ""),
            backend=str(p.get("backend") or ""),
            target=str(p.get("target") or ""),
            volume=p.get("volume"),
            offset_ms=p.get("offset_ms"),
        )

    if name == "rate_track":
        return cli_staging.rate_track_payload(
            rating_key=p.get("rating_key"),
            rating_val=p.get("rating"),
            scale=str(p.get("scale") or "10"),
        )

    if name == "resolve_art":
        path = artwork_cache.resolve_artwork(
            rating_key=p.get("rating_key"),
            artist=p.get("artist"),
            album=p.get("album"),
            title=p.get("title"),
        )
        return {"success": bool(path), "path": path}

    raise ValueError(f"Unsupported IPC op: {op}")


def run_worker_loop(
    in_stream=None,
    out_stream=None,
    max_workers: int = 4,
) -> int:
    """Runs the concurrent NDJSON loop until EOF, shutdown op, or config change."""
    reader = in_stream if in_stream is not None else sys.stdin
    proto_out = out_stream if out_stream is not None else sys.stdout
    orig_stdout = sys.stdout
    # Isolate protocol stream from any accidental print() inside handlers
    if out_stream is None:
        sys.stdout = sys.stderr

    write_lock = threading.Lock()
    watched = _watched_config_paths()
    initial_mtimes = _snapshot_mtimes(watched)

    def send_frame(frame: Dict[str, Any]) -> None:
        line = json.dumps(frame, separators=(",", ":")) + "\n"
        with write_lock:
            proto_out.write(line)
            proto_out.flush()

    def handle_one(req_id: Any, op: str, params: Dict[str, Any]) -> None:
        try:
            data = dispatch_request(op, params)
            send_frame({"id": req_id, "ok": True, "data": data})
        except Exception as exc:
            send_frame({"id": req_id, "ok": False, "error": str(exc)})

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    futures = []
    try:
        for raw_line in reader:
            line = raw_line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except json.JSONDecodeError as exc:
                send_frame({"id": None, "ok": False, "error": f"Invalid JSON: {exc}"})
                continue

            req_id = req.get("id")
            op = str(req.get("op") or "").strip().lower()
            params = req.get("params") or {}

            if op == "shutdown":
                send_frame({"id": req_id, "ok": True, "data": {"success": True}})
                break

            if _snapshot_mtimes(watched) != initial_mtimes:
                send_frame({"id": req_id, "ok": False, "stale_config": True, "error": "Config changed; restart worker"})
                break

            futures.append(executor.submit(handle_one, req_id, op, params))
            # Prune completed futures to bound memory over long sessions
            if len(futures) > 64:
                futures = [f for f in futures if not f.done()]
    finally:
        executor.shutdown(wait=True)
        if out_stream is None:
            sys.stdout = orig_stdout
    return 0


if __name__ == "__main__":
    raise SystemExit(run_worker_loop())
