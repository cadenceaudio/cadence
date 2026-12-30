"""Stdlib-only relative seek helpers (+30s / -30s) for Sonos and Plex Companion players."""
from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple
import urllib.request
import xml.etree.ElementTree as ET

import config
import playback_control
import playback_plex_direct
import plex_client


def _parse_hms(text: str) -> Optional[int]:
    """Parse 'H:MM:SS' or 'MM:SS' into total seconds, returning None when invalid."""
    raw = str(text or "").strip()
    if not raw or raw.upper() == "NOT_IMPLEMENTED":
        return None
    parts = raw.split(":")
    if len(parts) not in (2, 3):
        return None
    try:
        nums = [int(float(p)) for p in parts]
    except ValueError:
        return None
    if any(n < 0 for n in nums):
        return None
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    return nums[0] * 3600 + nums[1] * 60 + nums[2]


def _format_hms(seconds: int) -> str:
    """Format non-negative integer seconds as 'H:MM:SS'."""
    total = max(0, int(seconds))
    h = total // 3600
    m = (total % 3600) // 60
    s = total % 60
    return f"{h}:{m:02d}:{s:02d}"


def seek_sonos_relative(ip: str, delta_seconds: int) -> Dict[str, Any]:
    """Seek a Sonos coordinator forward or backward by `delta_seconds`."""
    if not playback_control._is_private_ipv4(ip):
        return {"success": False, "error": "Invalid Sonos player IP"}
    cmd = "seek_forward" if delta_seconds >= 0 else "seek_backward"
    try:
        pi_xml = playback_control._sonos_soap(
            ip,
            "/MediaRenderer/AVTransport/Control",
            "AVTransport",
            "GetPositionInfo",
            timeout=1.5,
        )
        root = ET.fromstring(pi_xml)
        rel_s = _parse_hms(root.findtext(".//RelTime") or "")
        if rel_s is None:
            return {"success": False, "error": "Unable to read Sonos playback position"}
        dur_s = _parse_hms(root.findtext(".//TrackDuration") or "")
        target_s = max(0, rel_s + int(delta_seconds))
        if dur_s is not None and dur_s > 1:
            target_s = min(dur_s - 1, target_s)
        target_hms = _format_hms(target_s)
        playback_control._sonos_soap(
            ip,
            "/MediaRenderer/AVTransport/Control",
            "AVTransport",
            "Seek",
            f"<InstanceID>0</InstanceID><Unit>REL_TIME</Unit><Target>{target_hms}</Target>",
            timeout=2.0,
        )
        return {"success": True, "backend": "sonos", "command": cmd, "offset_ms": target_s * 1000}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def _plex_session_position(base: str, token: str, machine_id: str) -> Tuple[Optional[int], Optional[int]]:
    """Return (viewOffset_ms, duration_ms) for an active Plex session matching `machine_id`."""
    try:
        headers = plex_client._make_headers(token)
        raw, _ = plex_client._send_resilient_request(
            f"{base.rstrip('/')}/status/sessions",
            headers=headers,
            method="GET",
            timeout=1.5,
            max_retries=1,
            base_url=base,
        )
        data = json.loads(raw.decode("utf-8"))
        for s in data.get("MediaContainer", {}).get("Metadata", []) or []:
            if not isinstance(s, dict):
                continue
            player = s.get("Player") if isinstance(s.get("Player"), dict) else {}
            if str(player.get("machineIdentifier") or "").strip() == machine_id:
                offset = s.get("viewOffset")
                duration = s.get("duration")
                off_ms = int(offset) if offset is not None else None
                dur_ms = int(duration) if duration is not None else None
                return off_ms, dur_ms
    except Exception:
        pass
    return None, None


def seek_sonos_absolute(ip: str, offset_ms: int) -> Dict[str, Any]:
    """Seek a Sonos coordinator to an absolute offset in milliseconds."""
    if not playback_control._is_private_ipv4(ip):
        return {"success": False, "error": "Invalid Sonos player IP"}
    target_s = max(0, int(offset_ms) // 1000)
    target_hms = _format_hms(target_s)
    try:
        playback_control._sonos_soap(
            ip,
            "/MediaRenderer/AVTransport/Control",
            "AVTransport",
            "Seek",
            f"<InstanceID>0</InstanceID><Unit>REL_TIME</Unit><Target>{target_hms}</Target>",
            timeout=2.0,
        )
        return {"success": True, "backend": "sonos", "command": "seek_to", "offset_ms": target_s * 1000}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def seek_plex_absolute(target: str, offset_ms: int) -> Dict[str, Any]:
    """Seek a Plex Companion player to an absolute offset in milliseconds."""
    mid, direct_host, direct_port = playback_plex_direct.parse_plex_target(target)
    if not mid:
        return {"success": False, "error": "Missing Plex client identifier"}
    base = config.get_config("PLEX_URL", "").rstrip("/")
    token = config.get_config("PLEX_TOKEN", "")
    if not base or not token:
        return {"success": False, "error": "Plex is not configured"}

    target_ms = max(0, int(offset_ms))
    path = f"/player/playback/seekTo?offset={target_ms}&commandID=1&type=music"
    return _dispatch_plex_seek_path(base, token, mid, direct_host, direct_port, path, "seek_to", target_ms)


def _dispatch_plex_seek_path(
    base: str,
    token: str,
    mid: str,
    direct_host: Optional[str],
    direct_port: int,
    path: str,
    cmd: str,
    target_ms: int,
) -> Dict[str, Any]:
    if direct_host:
        try:
            playback_plex_direct.send_plex_direct_path(direct_host, direct_port, mid, path, token, timeout=2.0)
            return {"success": True, "backend": "plex", "command": cmd, "offset_ms": target_ms}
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
        return {"success": True, "backend": "plex", "command": cmd, "offset_ms": target_ms}
    except Exception as first_exc:
        clients = playback_control.fetch_plex_controllable_clients(base, token)
        info = clients.get(mid)
        if info and playback_control._is_private_ipv4(info.get("host", "")):
            try:
                playback_plex_direct.send_plex_direct_path(
                    info["host"], int(info.get("port") or 32500), mid, path, token, timeout=2.0
                )
                return {"success": True, "backend": "plex", "command": cmd, "offset_ms": target_ms}
            except Exception as direct_exc:
                return {"success": False, "error": str(direct_exc)}
        return {"success": False, "error": str(first_exc)}


def seek_plex_relative(machine_id: str, delta_seconds: int) -> Dict[str, Any]:
    """Seek a Plex Companion player forward or backward by `delta_seconds`."""
    mid, direct_host, direct_port = playback_plex_direct.parse_plex_target(machine_id)
    if not mid:
        return {"success": False, "error": "Missing Plex client identifier"}
    base = config.get_config("PLEX_URL", "").rstrip("/")
    token = config.get_config("PLEX_TOKEN", "")
    if not base or not token:
        return {"success": False, "error": "Plex is not configured"}

    offset_ms, duration_ms = _plex_session_position(base, token, mid)
    if offset_ms is None:
        return {"success": False, "error": "No active Plex session position found"}

    target_ms = max(0, offset_ms + int(delta_seconds) * 1000)
    if duration_ms is not None and duration_ms > 1000:
        target_ms = min(duration_ms - 1000, target_ms)

    cmd = "seek_forward" if delta_seconds >= 0 else "seek_backward"
    path = f"/player/playback/seekTo?offset={target_ms}&commandID=1&type=music"
    return _dispatch_plex_seek_path(base, token, mid, direct_host, direct_port, path, cmd, target_ms)
