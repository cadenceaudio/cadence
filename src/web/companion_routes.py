"""HTTP handlers for Tier-2 native Mac Companion routes (/api/companion/*).

Security invariants:
- Strictly isolated from Tier-1 Web devices (web_devices.json tokens are rejected with 403).
- Requires host_mode or companion_enabled on the server.
- Requires HTTPS on non-loopback peers (or Tailscale Serve loopback with Tailscale-User-Login,
  or reverse proxy with X-Forwarded-Proto: https when trust_reverse_proxy is enabled).
- RPC executes [sys.executable, cli_actions.py, *argv] with shell=False and stdin piping
  (never arbitrary shell commands or recursive server flags).
"""
from __future__ import annotations

import base64
import json
import os
import platform
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs

import artwork_cache
import config
import ipc_worker
from web import access_log, alerts, art, companion_devices, companion_events, companion_helpers, read_cache, settings, tls
from web.auth import bearer

MAX_RPC_BODY = 2 * 1024 * 1024  # 2 MB (supports backup imports & large payloads)
MAX_COMPANION_STREAMS = 8
FORBIDDEN_FLAGS = frozenset({"--web-server", "--daemon"})
WORKER_OPS = frozenset({"ping", "now_playing", "playback_control", "rate_track", "resolve_art"})
_READ_ONLY_RPC_FLAGS = frozenset({
    "--status", "--now-playing", "--web-alerts", "--living-context",
    "--list-playlists", "--list-archived-playlists", "--pending-playlist",
    "--genre-picks", "--picks-status", "--personal-mixes", "--personal-mix-status",
    "--app-settings-get", "--theme-pref", "--host-logs", "--health", "--diagnostics",
    "--daily-pulse-history", "--shootout-history", "--list-hevy-routines",
    "--wishlist-list", "--taste-profile", "--last-discoveries", "--provider-summary",
})

_SERVER_STARTED_AT = time.time()
_active_lock = threading.Lock()
_active_procs: Dict[str, subprocess.Popen] = {}
_stream_lock = threading.Lock()
_active_streams = 0


def _cli_path() -> str:
    return os.path.join(config.PROJECT_DIR, "cli_actions.py")


def _version_string() -> str:
    path = os.path.join(config.PROJECT_DIR, "VERSION")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip() or "2.0.0"
    except OSError:
        return "2.0.0"


def _host_name(cfg: Dict[str, Any]) -> str:
    custom = str(cfg.get("host_name") or "").strip()
    if custom:
        return custom
    return socket.gethostname().split(".")[0] or "Cadence Host"


def _is_loopback(addr: str) -> bool:
    return addr in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def is_transport_secure(handler: Any, cfg: Dict[str, Any], peer: str, ts_user: str) -> bool:
    """True when the request arrived over TLS, Tailscale Serve, trusted HTTPS proxy, or loopback."""
    if isinstance(getattr(handler, "connection", None), ssl.SSLSocket):
        return True
    if _is_loopback(peer):
        return True
    if cfg.get("trust_tailscale_serve") and ts_user:
        return True
    if cfg.get("trust_reverse_proxy"):
        proto = (handler.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        if proto == "https":
            return True
    return False


def _read_json_body(handler: Any, limit: int = MAX_RPC_BODY) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        cl = int(handler.headers.get("Content-Length") or 0)
    except ValueError:
        return None, "Invalid Content-Length"
    if cl < 0 or cl > limit:
        return None, f"Payload exceeds {limit} byte limit"
    raw = handler.rfile.read(cl) if cl > 0 else b"{}"
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None, "Invalid JSON body"
    if not isinstance(parsed, dict):
        return None, "JSON body must be an object"
    return parsed, None


def validate_rpc_argv(raw_argv: Any) -> Tuple[Optional[List[str]], Optional[str]]:
    """Normalizes and validates CLI arguments for /api/companion/rpc."""
    if not isinstance(raw_argv, list) or not raw_argv:
        return None, "argv must be a non-empty list of strings"
    argv: List[str] = []
    for item in raw_argv:
        if not isinstance(item, str) or "\x00" in item:
            return None, "argv items must be strings without NUL bytes"
        argv.append(item)
    if argv and os.path.basename(argv[0]) == "cli_actions.py":
        argv = argv[1:]
    if not argv or not argv[0].startswith("--"):
        return None, "First CLI argument must be a --flag"
    for arg in argv:
        flag = arg.split("=", 1)[0]
        if flag in FORBIDDEN_FLAGS:
            return None, f"Flag {flag} is not allowed over remote RPC"
    return argv, None


def _run_rpc(argv: List[str], stdin_bytes: Optional[bytes], timeout: float, req_id: str) -> Dict[str, Any]:
    start = time.monotonic()
    cmd = [sys.executable, _cli_path()] + argv
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE if stdin_bytes is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=config.PROJECT_DIR,
        start_new_session=True,
    )
    if req_id:
        with _active_lock:
            _active_procs[req_id] = proc
    try:
        out_b, err_b = proc.communicate(input=stdin_bytes, timeout=timeout)
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        out_b, err_b = proc.communicate()
        return {
            "success": False,
            "error": f"Remote CLI timed out after {int(timeout)}s",
            "exit_code": -1,
            "stdout": out_b.decode("utf-8", errors="replace"),
            "stderr": err_b.decode("utf-8", errors="replace"),
            "duration_ms": int((time.monotonic() - start) * 1000),
        }
    finally:
        if req_id:
            with _active_lock:
                _active_procs.pop(req_id, None)

    return {
        "success": True,
        "exit_code": exit_code,
        "stdout": out_b.decode("utf-8", errors="replace"),
        "stderr": err_b.decode("utf-8", errors="replace"),
        "duration_ms": int((time.monotonic() - start) * 1000),
    }


def cancel_rpc(req_id: str) -> bool:
    with _active_lock:
        proc = _active_procs.get(req_id)
    if not proc:
        return False
    try:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except OSError:
            proc.terminate()
        return True
    except OSError:
        return False


def _save_synced_theme(payload: Dict[str, Any]) -> None:
    if str(payload.get("theme_id") or "") == "dynamic_wallpaper":
        return
    state_dir = os.path.join(config.APP_SUPPORT_DIR, "state")
    os.makedirs(state_dir, exist_ok=True)
    path = os.path.join(state_dir, "synced_theme.json")
    settings._atomic_write(path, json.dumps(payload, indent=2), mode=0o600)


def _read_progress(kind: str) -> Dict[str, Any]:
    return companion_helpers.read_progress(kind)


def _handle_art(handler: Any, url: Any, cfg: Dict[str, Any]) -> None:
    qs = parse_qs(url.query or "")
    rk_raw = (qs.get("rating_key") or qs.get("key") or [""])[0]
    rk = int(rk_raw) if rk_raw.isdigit() else None
    artist = (qs.get("artist") or [""])[0] or None
    album = (qs.get("album") or [""])[0] or None
    title = (qs.get("title") or [""])[0] or None

    resolved = artwork_cache.resolve_artwork(rating_key=rk, artist=artist, album=album, title=title)
    if resolved and os.path.isfile(resolved):
        try:
            with open(resolved, "rb") as fh:
                data = fh.read()
            handler._send(200, data, ctype="image/jpeg", extra={"Cache-Control": "private, max-age=86400"})
            return
        except OSError:
            pass
    art.handle_art(handler, url, cfg)


def _stream_events(handler: Any, url: Any, ip: str, ts_user: str) -> None:
    global _active_streams
    with _stream_lock:
        if _active_streams >= MAX_COMPANION_STREAMS:
            handler._log(ip, "companion/events", "rate_limited", 429, ts_user)
            handler._json(429, {"success": False, "error": "Companion stream limit reached"})
            return
        _active_streams += 1
    try:
        conn = getattr(handler, "connection", None)
        if conn is not None:
            try:
                conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                conn.settimeout(10.0)
            except OSError:
                pass
        qs = parse_qs(url.query or "")
        raw_since = (qs.get("since") or [handler.headers.get("Last-Event-ID") or "0"])[0]
        last_id = int(raw_since) if str(raw_since).isdigit() else 0

        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-cache, no-transform")
        handler.send_header("Connection", "keep-alive")
        handler.send_header("X-Accel-Buffering", "no")
        handler.end_headers()
        handler.wfile.write(b": connected\n\n")
        handler.wfile.flush()

        while True:
            events, last_id = companion_events.wait_for_events(last_id, timeout=15.0)
            if not events:
                handler.wfile.write(b": ping\n\n")
                handler.wfile.flush()
                continue
            for evt in events:
                frame = (
                    f"id: {evt['id']}\n"
                    f"event: {evt['kind']}\n"
                    f"data: {json.dumps(evt)}\n\n"
                ).encode("utf-8")
                handler.wfile.write(frame)
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, ssl.SSLError, OSError):
        pass
    finally:
        with _stream_lock:
            _active_streams -= 1


def handle_companion(
    handler: Any,
    route: str,
    url: Any,
    cfg: Dict[str, Any],
    peer: str,
    ip: str,
    ts_user: str,
    throttle: Any,
    scheduler_status_fn: Any = None,
) -> None:
    """Entry point for all /api/companion/* requests."""
    sub = route[len("companion"):].lstrip("/")

    if not (cfg.get("host_mode") or cfg.get("companion_enabled")):
        handler._log(ip, route, "companion_disabled", 403, ts_user)
        handler._json(403, {"success": False, "code": "companion_disabled",
                            "error": "Companion Host Mode is not enabled on this Cadence server."})
        return

    if not is_transport_secure(handler, cfg, peer, ts_user):
        handler._log(ip, route, "https_required", 426, ts_user)
        handler._json(426, {"success": False, "code": "https_required",
                            "error": "HTTPS is required for Mac Companion connections."})
        return

    if sub == "pair" and handler.command == "POST":
        body, err = _read_json_body(handler, limit=4096)
        if err or body is None:
            handler._json(400, {"success": False, "error": err or "Invalid request"})
            return
        code = str(body.get("code") or "")
        name = str(body.get("name") or access_log.device_label(handler.headers.get("User-Agent")))
        res = companion_devices.redeem(
            code,
            name=name,
            client_os=str(body.get("client_os") or ""),
            app_version=str(body.get("app_version") or ""),
        )
        if not res:
            if throttle.fail(ip):
                alerts.add("login_burst", f"Too many wrong Mac Companion pairing codes from {ip}", ip)
            handler._log(ip, route, "bad_key", 401, ts_user)
            handler._json(401, {"success": False, "error": "Pairing code is invalid or expired."})
            return
        throttle.ok(ip)
        handler._log(ip, route, "ok", 200, ts_user)
        alerts.add("device_paired", f"Mac Companion '{res['name']}' paired from {ip}", ip)
        tls_info = tls.status() if cfg.get("tls") else {}
        host_urls = companion_helpers.pair_host_urls(cfg)
        handler._json(200, {
            "success": True,
            "token": res["token"],
            "device_id": res["id"],
            "host_name": _host_name(cfg),
            "host_os": platform.system(),
            "cadence_version": _version_string(),
            "tls_fingerprint": tls_info.get("fingerprint", ""),
            "host_urls": host_urls,
        })
        return

    # Strictly require a Tier-2 companion token (reject Tier-1 Web tokens with 403).
    q_tok = (parse_qs(url.query or "").get("token") or [""])[0]
    presented = bearer(handler.headers.get("Authorization")) or q_tok
    dev = companion_devices.verify(presented)
    if not dev:
        if throttle.fail(ip):
            alerts.add("login_burst", f"Unauthorized Companion attempts from {ip}", ip)
        handler._log(ip, route, "companion_forbidden", 403, ts_user)
        handler._json(403, {"success": False, "code": "companion_token_required",
                            "error": "Valid Mac Companion token required."})
        return

    throttle.ok(ip)
    handler._device, handler._device_id = dev["name"], dev["id"]

    if sub == "ping" and handler.command == "GET":
        sched = scheduler_status_fn() if callable(scheduler_status_fn) else {"active": False}
        handler._json(200, {
            "success": True,
            "host_name": _host_name(cfg),
            "host_os": platform.system(),
            "cadence_version": _version_string(),
            "host_mode": bool(cfg.get("host_mode")),
            "companion_enabled": bool(cfg.get("companion_enabled") or cfg.get("host_mode")),
            "web_enabled": bool(cfg.get("enabled")),
            "scheduler": sched,
            "uptime_s": int(time.time() - _SERVER_STARTED_AT),
            "device_id": dev["id"],
            "device_name": dev["name"],
        })
        return

    if sub == "worker" and handler.command == "POST":
        body, err = _read_json_body(handler, limit=64 * 1024)
        if err or body is None:
            handler._json(400, {"success": False, "error": err or "Invalid request"})
            return
        op = str(body.get("op") or "").strip().lower()
        if op not in WORKER_OPS:
            handler._json(400, {"success": False, "error": f"Unsupported worker op: {op}"})
            return
        params = body.get("params") if isinstance(body.get("params"), dict) else {}
        try:
            payload = ipc_worker.dispatch_request(op, params)
            handler._json(200, {"success": True, "data": payload})
        except Exception as exc:
            handler._json(500, {"success": False, "error": str(exc)})
        return

    if sub == "rpc" and handler.command == "POST":
        body, err = _read_json_body(handler, limit=MAX_RPC_BODY)
        if err or body is None:
            handler._json(400, {"success": False, "error": err or "Invalid request"})
            return
        argv, v_err = validate_rpc_argv(body.get("argv"))
        if v_err or argv is None:
            handler._log(ip, route, "bad_rpc_argv", 400, ts_user)
            handler._json(400, {"success": False, "error": v_err or "Invalid argv"})
            return
        stdin_bytes = None
        if body.get("stdin_b64") is not None:
            try:
                stdin_bytes = base64.b64decode(str(body["stdin_b64"]), validate=True)
            except ValueError:
                handler._json(400, {"success": False, "error": "Invalid base64 stdin_b64"})
                return
        raw_to = body.get("timeout", 35.0)
        try:
            timeout = max(1.0, min(float(raw_to), 600.0))
        except (TypeError, ValueError):
            timeout = 35.0
        req_id = str(body.get("request_id") or "")[:64]
        res = _run_rpc(argv, stdin_bytes, timeout, req_id)
        head_flag = argv[0].split("=", 1)[0]
        if res.get("exit_code") == 0 and head_flag not in _READ_ONLY_RPC_FLAGS:
            read_cache.clear()
            if head_flag in ("--set-env-batch", "--set-env-variable", "--app-settings-set", "--vault-save"):
                companion_events.publish("settings_updated", {"flag": head_flag})
            elif head_flag == "--benchmark-model":
                companion_events.publish("model_catalog_updated", {"flag": head_flag})
        if argv[0] not in ("--status", "--now-playing", "--web-alerts", "--living-context"):
            handler._log(ip, f"companion/rpc:{argv[0]}", "ok" if res.get("exit_code") == 0 else "rpc_err", 200, ts_user)
        handler._json(200, res)
        return

    if sub.startswith("rpc/") and sub.endswith("/cancel") and handler.command == "POST":
        parts = sub.split("/")
        req_id = parts[1] if len(parts) == 3 else ""
        handler._json(200, {"success": True, "cancelled": cancel_rpc(req_id)})
        return

    if sub == "art" and handler.command == "GET":
        _handle_art(handler, url, cfg)
        return

    if sub.startswith("progress/") and handler.command == "GET":
        kind = sub.split("/", 1)[1]
        handler._json(200, _read_progress(kind))
        return

    if sub == "theme" and handler.command == "POST":
        body, err = _read_json_body(handler, limit=64 * 1024)
        if err or body is None:
            handler._json(400, {"success": False, "error": err or "Invalid theme payload"})
            return
        _save_synced_theme(body)
        handler._json(200, {"success": True})
        return

    if sub == "events" and handler.command == "GET":
        _stream_events(handler, url, ip, ts_user)
        return

    if sub == "cert" and handler.command == "GET":
        companion_helpers.send_cert(handler)
        return

    if sub == "restore" and handler.command == "POST":
        res = companion_helpers.restore_uploaded_backup(handler, _read_json_body)
        handler._log(ip, "companion/restore", "ok" if res.get("success") else "err", 200 if res.get("success") else 400, ts_user)
        handler._json(200 if res.get("success") else 400, res)
        return

    if sub == "tailscale-serve" and handler.command == "POST":
        res = companion_helpers.handle_tailscale_serve(handler, cfg, _read_json_body)
        handler._json(200, res)
        return

    handler._json(404, {"success": False, "error": "Unknown companion route"})
