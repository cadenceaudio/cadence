#!/usr/bin/env python3
"""Persistent NDJSON worker executing CLI action argvs without Python cold-start tax.

Protocol (1 JSON object per line):
  Request:  {"id": 1, "argv": ["--list-playlists"]}
  Response: {"id": 1, "ok": true, "data": {...}}
            {"id": 1, "ok": false, "stale_config": true, "error": "..."}
"""
from __future__ import annotations

import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_SRC_DIR = os.path.dirname(_THIS_DIR)
_PROJECT_DIR = os.path.dirname(_SRC_DIR)
for _p in (_PROJECT_DIR, _SRC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import importlib  # noqa: E402

import config  # noqa: E402
from web import cli as web_cli  # noqa: E402


def _cli_actions():
    """Lazy: cli_actions lives at the repo root and must not load at import time."""
    return importlib.import_module("cli_actions")


def watched_config_paths() -> Tuple[str, ...]:
    """Files whose modification requires restarting the warm worker for fresh module globals."""
    app_dir = getattr(config, "APP_SUPPORT_DIR", "")
    state_dir = getattr(config, "APP_SUPPORT_STATE_DIR", "")
    candidates = [
        os.path.join(state_dir, "vault.enc") if state_dir else "",
        os.path.join(app_dir, "vault.enc") if app_dir else "",
        os.path.join(app_dir, "credentials.env") if app_dir else "",
        os.path.join(app_dir, "cadence_settings.json") if app_dir else "",
        os.path.join(app_dir, "web", "settings.json") if app_dir else "",
        os.path.join(_PROJECT_DIR, ".env"),
        *(getattr(config, "ENV_CANDIDATES", ()) or ()),
    ]
    seen = []
    for p in candidates:
        if p and p not in seen:
            seen.append(p)
    return tuple(seen)


def _snapshot_mtimes(paths: Tuple[str, ...]) -> Dict[str, Optional[float]]:
    snap: Dict[str, Optional[float]] = {}
    for p in paths:
        try:
            snap[p] = os.path.getmtime(p)
        except OSError:
            snap[p] = None
    return snap


def _parse_json_envelope(raw_out: str, stderr_tail: str = "") -> Dict[str, Any]:
    out = (raw_out or "").strip()
    for line in reversed(out.splitlines()):
        s = line.strip()
        if s.startswith("{"):
            try:
                return json.loads(s)
            except ValueError:
                break
    msg = (stderr_tail or "no output")[:300]
    return {"success": False, "error": f"Internal CLI Fault: {msg}"}


def execute_argv(argv: List[str]) -> Dict[str, Any]:
    """Runs one CLI argv invocation in-process while capturing stdout cleanly."""
    clean_argv = [str(a) for a in (argv or [])]
    buf = io.StringIO()
    prev_stdout = sys.stdout
    prev_argv = sys.argv
    exit_code = 0

    def _emit(data: Any) -> None:
        buf.write(json.dumps(data) + "\n")

    try:
        sys.stdout = buf
        sys.argv = [os.path.join(_PROJECT_DIR, "cli_actions.py"), *clean_argv]
        if not web_cli.run(clean_argv, _emit):
            _cli_actions().main()
    except SystemExit as exc:
        code = exc.code
        exit_code = code if isinstance(code, int) else (0 if code is None else 1)
    except Exception as exc:
        return {"success": False, "error": f"Internal CLI Fault: {exc}"}
    finally:
        sys.stdout = prev_stdout
        sys.argv = prev_argv

    raw = buf.getvalue()
    env = _parse_json_envelope(raw)
    if exit_code != 0 and env.get("success") is not False and "error" not in env:
        return {"success": False, "error": f"Internal CLI Fault (exit {exit_code})"}
    return env


def run_worker_loop(in_stream=None, out_stream=None) -> int:
    """Sequential NDJSON loop per worker process so sys.argv and stdout remain strictly isolated."""
    reader = in_stream if in_stream is not None else sys.stdin
    proto_out = out_stream if out_stream is not None else sys.stdout
    orig_stdout = sys.stdout
    if out_stream is None:
        sys.stdout = sys.stderr

    watched = watched_config_paths()
    initial_mtimes = _snapshot_mtimes(watched)

    def send_frame(frame: Dict[str, Any]) -> None:
        proto_out.write(json.dumps(frame, separators=(",", ":")) + "\n")
        proto_out.flush()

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
            if req.get("op") == "shutdown":
                send_frame({"id": req_id, "ok": True, "data": {"success": True}})
                break
            if req.get("op") == "ping":
                send_frame({"id": req_id, "ok": True, "data": {"success": True, "pid": os.getpid()}})
                continue

            if _snapshot_mtimes(watched) != initial_mtimes:
                send_frame({"id": req_id, "ok": False, "stale_config": True, "error": "Config changed"})
                break

            argv = req.get("argv")
            if not isinstance(argv, list):
                send_frame({"id": req_id, "ok": False, "error": "argv must be a list"})
                continue

            data = execute_argv(argv)
            send_frame({"id": req_id, "ok": True, "data": data})
    finally:
        if out_stream is None:
            sys.stdout = orig_stdout
    return 0


if __name__ == "__main__":
    raise SystemExit(run_worker_loop())
