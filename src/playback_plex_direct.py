"""Direct local Plexamp / Plex Companion probing and HTTP dispatch."""
from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple
import urllib.request
import xml.etree.ElementTree as ET

import playback_control
import plex_client


def parse_plex_target(target: str) -> Tuple[str, Optional[str], int]:
    """Parse '<machine_id>' or '<machine_id>@<ipv4>[:<port>]' into (machine_id, private_host, port)."""
    raw = str(target or "").strip()
    if "@" not in raw:
        return raw, None, 32500
    mid, hostport = raw.split("@", 1)
    mid = mid.strip()
    hostport = hostport.strip()
    port = 32500
    host = hostport
    if ":" in hostport:
        h_part, p_part = hostport.rsplit(":", 1)
        host = h_part.strip()
        try:
            p_val = int(p_part.strip())
            if 1 <= p_val <= 65535:
                port = p_val
        except ValueError:
            pass
    if not playback_control._is_private_ipv4(host):
        return mid, None, 32500
    return mid, host, port


def probe_plex_direct_client(
    address: str,
    machine_id: str,
    port: int = 32500,
    timeout: float = 0.8,
) -> Optional[Dict[str, Any]]:
    """Probe a local Plexamp/Plex Companion HTTP endpoint directly on LAN."""
    if os.environ.get("CADENCE_ENV") == "test":
        return None
    addr = str(address or "").strip()
    mid = str(machine_id or "").strip()
    if not mid or not playback_control._is_private_ipv4(addr):
        return None
    try:
        req = urllib.request.Request(
            f"http://{addr}:{int(port)}/resources",
            headers={"X-Plex-Client-Identifier": "cadence-companion"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        root = ET.fromstring(raw.decode("utf-8", errors="replace"))
        for player in root.findall(".//Player"):
            caps = str(player.attrib.get("protocolCapabilities") or "").lower()
            p_mid = str(player.attrib.get("machineIdentifier") or "").strip()
            if "playback" in caps and (not p_mid or p_mid == mid):
                return {"host": addr, "port": int(port), "machine_id": mid}
    except Exception:
        pass
    return None


def send_plex_direct_path(
    host: str,
    port: int,
    machine_id: str,
    path: str,
    token: str,
    timeout: float = 2.0,
) -> bool:
    """Send a Plex Companion playback/seek/volume command directly to a private LAN IP."""
    if not playback_control._is_private_ipv4(host):
        raise ValueError(f"Invalid private IPv4 host: {host!r}")
    headers = plex_client._make_headers(token)
    headers["X-Plex-Target-Client-Identifier"] = machine_id
    direct_url = f"http://{host}:{int(port)}{path}"
    req = urllib.request.Request(direct_url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout):
        return True


def _format_plex_error(exc: Exception) -> Tuple[str, str]:
    """Maps raw socket/HTTP exceptions to user-friendly playback error messages and codes."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if "timed out" in low or "timeout" in low:
        return ("Player didn't respond (asleep or locked)", "player_timeout")
    if "connection refused" in low or "no route to host" in low or "unreachable" in low:
        return ("Player unreachable on local network", "player_unreachable")
    return (raw or "Playback command failed", "playback_error")


def dispatch_plex_command_path(
    target: str,
    path: str,
    success_payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Dispatch a Plex Companion path with direct-LAN-first, server-relay, and /clients fallback."""
    mid, direct_host, direct_port = parse_plex_target(target)
    if not mid:
        return {"success": False, "error": "Missing Plex client identifier"}
    base = playback_control.config.get_config("PLEX_URL", "").rstrip("/")
    token = playback_control.config.get_config("PLEX_TOKEN", "")
    if not base or not token:
        return {"success": False, "error": "Plex is not configured"}

    if direct_host:
        try:
            send_plex_direct_path(direct_host, direct_port, mid, path, token, timeout=2.0)
            return dict(success_payload)
        except Exception:
            pass

    headers = plex_client._make_headers(token)
    headers["X-Plex-Target-Client-Identifier"] = mid
    try:
        plex_client._send_resilient_request(
            f"{base}{path}",
            headers=headers,
            method="GET",
            timeout=2.0,
            max_retries=1,
            base_url=base,
        )
        return dict(success_payload)
    except Exception as first_exc:
        clients = playback_control.fetch_plex_controllable_clients(base, token)
        info = clients.get(mid)
        if info and playback_control._is_private_ipv4(info.get("host", "")):
            try:
                send_plex_direct_path(
                    info["host"], int(info.get("port") or 32500), mid, path, token, timeout=2.0
                )
                return dict(success_payload)
            except Exception as direct_exc:
                msg, code = _format_plex_error(direct_exc)
                return {"success": False, "error": msg, "code": code}
        msg, code = _format_plex_error(first_exc)
        return {"success": False, "error": msg, "code": code}
