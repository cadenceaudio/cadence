"""Helper handlers for Tier-2 native Mac Companion routes (/api/companion/*)."""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
from typing import Any, Callable, Dict, List
import zipfile

import config
from core import backup_manager
from dj import progress as dj_progress
from web import settings, tls

MAX_RESTORE_BODY = 16 * 1024 * 1024  # 16 MB base64-encoded zip backup


def pair_host_urls(cfg: Dict[str, Any]) -> List[str]:
    """Ordered host URLs returned on pairing, consistent with --host-status & --web-info."""
    addrs = settings.connection_addresses()
    urls: List[str] = []
    for key in ("custom", "lan", "tailscale_name", "tailscale"):
        u = str(addrs.get(key) or "").strip().rstrip("/")
        if u and u not in urls:
            urls.append(u)
    if not urls:
        scheme = settings.url_scheme(cfg)
        urls.append(f"{scheme}://{settings.lan_ip()}:{cfg.get('port', 8765)}")
    return urls


def read_progress(kind: str) -> Dict[str, Any]:
    """Reads host progress telemetry for long-running background operations."""
    if kind == "graph_sync":
        path = os.path.join(config.APP_SUPPORT_DIR, "state", "graph_sync_progress.json")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return {"success": True, "progress": json.load(fh)}
        except (OSError, ValueError):
            return {"success": True, "progress": None}
    if kind == "generation":
        return {"success": True, "progress": dj_progress.read_generation_progress()}
    if kind == "benchmark":
        return {"success": True, "progress": dj_progress.read_benchmark_progress()}
    if kind == "llm":
        return {"success": True, "progress": dj_progress.read_llm_activity()}
    return {"success": False, "error": f"Unknown progress kind: {kind}"}


def send_cert(handler: Any) -> None:
    """Serves the host's public DER TLS certificate to an authenticated Companion client."""
    der = tls.cert_der()
    if not der:
        handler._json(404, {"success": False, "error": "No TLS certificate available on host."})
        return
    handler._send(
        200,
        der,
        ctype="application/x-x509-ca-cert",
        extra={"Content-Disposition": 'attachment; filename="cadence-ca.cer"'},
    )


def restore_uploaded_backup(
    handler: Any,
    read_json_body: Callable[..., Any],
) -> Dict[str, Any]:
    """Accepts a base64-encoded backup .zip uploaded by a paired Companion and restores it."""
    body, err = read_json_body(handler, limit=MAX_RESTORE_BODY)
    if err or body is None:
        return {"success": False, "error": err or "Invalid backup upload payload"}
    raw_b64 = body.get("zip_b64")
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        return {"success": False, "error": "zip_b64 is required"}
    try:
        zip_bytes = base64.b64decode(raw_b64, validate=True)
    except ValueError:
        return {"success": False, "error": "Invalid base64 backup payload"}
    if not zip_bytes:
        return {"success": False, "error": "Backup payload is empty"}

    os.makedirs(config.APP_SUPPORT_DIR, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=config.APP_SUPPORT_DIR, prefix=".restore_", suffix=".zip")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(zip_bytes)
        if not zipfile.is_zipfile(tmp_path):
            return {"success": False, "error": "Uploaded file is not a valid zip archive."}
        return backup_manager.restore_backup(tmp_path)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def handle_tailscale_serve(
    handler: Any,
    cfg: Dict[str, Any],
    read_json_body: Callable[..., Any],
) -> Dict[str, Any]:
    """Configures `tailscale serve` on the Host itself (not on a remote Mac client)."""
    body, err = read_json_body(handler, limit=4096)
    if err or body is None:
        return {"success": False, "error": err or "Invalid request"}
    enable = bool(body.get("enable"))
    cli = next(
        (
            c
            for c in (
                shutil.which("tailscale"),
                "/usr/local/bin/tailscale",
                "/opt/homebrew/bin/tailscale",
                "/Applications/Tailscale.app/Contents/MacOS/Tailscale",
            )
            if c and os.path.exists(c)
        ),
        None,
    )
    if not cli:
        return {"success": False, "message": "Tailscale CLI was not found on the Cadence Host."}
    port = int(cfg.get("port") or 8765)
    target = f"https+insecure://127.0.0.1:{port}" if cfg.get("tls") else f"http://127.0.0.1:{port}"
    args = [cli, "serve", "--bg", target] if enable else [cli, "serve", "reset"]
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=15, check=False)
        msg = (proc.stdout or proc.stderr or "").strip()
        if not msg:
            msg = "Tailscale HTTPS enabled on Host." if enable else "Tailscale HTTPS removed on Host."
        return {"success": proc.returncode == 0, "message": msg}
    except (OSError, subprocess.SubprocessError) as exc:
        return {"success": False, "message": f"Could not run Tailscale on Host: {exc}"}
