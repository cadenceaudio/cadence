"""Stdlib-only playback control for Sonos (UPnP/SOAP) and Plex Companion players."""
from __future__ import annotations

import concurrent.futures
import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional, Tuple

import config
from core.atomic_io import atomic_write_json
import playback_plex_direct
import playback_seek
import plex_client

_SSDP_ADDR = ("239.255.255.250", 1900)
_SSDP_ST = "urn:schemas-upnp-org:device:ZonePlayer:1"
_TOPOLOGY_TTL_S = 300.0
_PROBE_BUDGET_S = 1.5
_VALID_COMMANDS = frozenset({"play", "pause", "toggle", "next", "previous"})
_ALL_CONTROL_COMMANDS = _VALID_COMMANDS | frozenset({"volume", "seek_forward", "seek_backward", "seek_to"})
_PLEX_CMD_MAP = {"play": "play", "pause": "pause", "next": "skipNext", "previous": "skipPrevious"}


def _norm_title(title: str) -> str:
    return " ".join(str(title or "").strip().lower().split())


def _is_private_ipv4(ip: str) -> bool:
    """Reject non-IPv4, unspecified, multicast, or public IPs to prevent SSRF."""
    try:
        addr = ipaddress.ip_address(str(ip or "").strip())
    except ValueError:
        return False
    return (
        addr.version == 4
        and addr.is_private
        and not addr.is_unspecified
        and not addr.is_multicast
    )


def _topology_cache_path() -> str:
    return os.path.join(config.APP_SUPPORT_CACHE_DIR, "sonos_topology_cache.json")


def _sonos_soap(
    ip: str,
    path: str,
    service: str,
    action: str,
    inner_xml: str = "<InstanceID>0</InstanceID>",
    timeout: float = 2.0,
) -> str:
    if not _is_private_ipv4(ip):
        raise ValueError(f"Invalid private IPv4 target: {ip!r}")
    envelope = (
        '<?xml version="1.0" encoding="utf-8"?>'
        '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
        's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
        f'<s:Body><u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">'
        f"{inner_xml}</u:{action}></s:Body></s:Envelope>"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"http://{ip}:1400{path}",
        data=envelope,
        headers={
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"',
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _ssdp_discover_sonos_ips(timeout: float = 1.0) -> List[str]:
    if os.environ.get("CADENCE_ENV") == "test":
        return []
    msg = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        f"ST: {_SSDP_ST}\r\n\r\n"
    ).encode("ascii")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    ips: List[str] = []
    seen = set()
    try:
        sock.settimeout(timeout)
        sock.sendto(msg, _SSDP_ADDR)
        while True:
            data, addr = sock.recvfrom(4096)
            ip = addr[0]
            text = data.decode("utf-8", errors="ignore")
            if ip not in seen and _is_private_ipv4(ip) and ("Sonos" in text or "ZonePlayer" in text):
                seen.add(ip)
                ips.append(ip)
    except OSError:
        pass
    finally:
        sock.close()
    return ips


def _parse_zone_group_state(soap_xml: str) -> List[Dict[str, str]]:
    root = ET.fromstring(soap_xml)
    state_el = root.find(".//ZoneGroupState")
    if state_el is None or not state_el.text:
        return []
    zroot = ET.fromstring(state_el.text)
    coordinators: List[Dict[str, str]] = []
    seen_ips = set()
    for zg in zroot.findall(".//ZoneGroup"):
        coord_uuid = zg.attrib.get("Coordinator", "")
        for member in zg.findall("ZoneGroupMember"):
            if member.attrib.get("UUID") != coord_uuid:
                continue
            loc = member.attrib.get("Location", "")
            ip = loc.split("://", 1)[-1].split(":", 1)[0].strip()
            room = str(member.attrib.get("ZoneName") or "").strip()
            if _is_private_ipv4(ip) and ip not in seen_ips:
                seen_ips.add(ip)
                coordinators.append({"ip": ip, "room": room})
            break
    return coordinators


def _discover_sonos_coordinators(force_refresh: bool = False) -> Tuple[List[Dict[str, str]], bool]:
    """Returns (coordinators, from_cache)."""
    if os.environ.get("CADENCE_ENV") == "test":
        return [], False
    cache_path = _topology_cache_path()
    if not force_refresh and os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, dict) and time.time() - float(cached.get("saved_at") or 0) < _TOPOLOGY_TTL_S:
                coords = cached.get("coordinators")
                if isinstance(coords, list) and coords:
                    return coords, True
        except Exception:
            pass

    for ip in _ssdp_discover_sonos_ips():
        try:
            topo_xml = _sonos_soap(ip, "/ZoneGroupTopology/Control", "ZoneGroupTopology", "GetZoneGroupState")
            coords = _parse_zone_group_state(topo_xml)
            if coords:
                try:
                    atomic_write_json(cache_path, {"saved_at": time.time(), "coordinators": coords})
                except Exception:
                    pass
                return coords, False
        except Exception:
            continue
    return [], False


def _extract_didl_title(meta_xml: str) -> str:
    if not meta_xml or "<" not in meta_xml:
        return ""
    try:
        mroot = ET.fromstring(meta_xml)
        for el in mroot.iter():
            if el.tag.endswith("}title") or el.tag == "title":
                return str(el.text or "").strip()
    except Exception:
        pass
    return ""


def get_sonos_volume(ip: str) -> Optional[int]:
    """Read 0-100 volume from GroupRenderingControl, falling back to RenderingControl."""
    if not _is_private_ipv4(ip):
        return None
    queries = (
        ("/MediaRenderer/GroupRenderingControl/Control", "GroupRenderingControl", "GetGroupVolume", "<InstanceID>0</InstanceID>"),
        ("/MediaRenderer/RenderingControl/Control", "RenderingControl", "GetVolume", "<InstanceID>0</InstanceID><Channel>Master</Channel>"),
    )
    for path, service, action, inner_xml in queries:
        try:
            xml_text = _sonos_soap(ip, path, service, action, inner_xml, timeout=1.2)
            val_text = str(ET.fromstring(xml_text).findtext(".//CurrentVolume") or "").strip()
            if val_text:
                return max(0, min(100, int(float(val_text))))
        except Exception:
            continue
    return None


def _probe_sonos_coordinator(coord: Dict[str, str]) -> Tuple[Optional[Dict[str, Any]], bool]:
    """Returns (probe_info_if_active, ok). ok=False indicates network/SOAP failure."""
    ip = str(coord.get("ip") or "").strip()
    room = str(coord.get("room") or "").strip()
    if not _is_private_ipv4(ip):
        return None, False
    try:
        ti_xml = _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetTransportInfo", timeout=1.2)
        t_state = str(ET.fromstring(ti_xml).findtext(".//CurrentTransportState") or "").strip().upper()
    except Exception:
        return None, False

    if t_state not in ("PLAYING", "PAUSED_PLAYBACK", "TRANSITIONING"):
        return None, True

    title = ""
    try:
        pi_xml = _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetPositionInfo", timeout=1.2)
        meta = ET.fromstring(pi_xml).findtext(".//TrackMetaData") or ""
        title = _extract_didl_title(meta)
    except Exception:
        pass
    vol = get_sonos_volume(ip)
    return {"ip": ip, "room": room, "transport_state": t_state, "title": title, "volume": vol}, True


def match_sonos_player(title: str, state: str = "playing") -> Optional[Dict[str, Any]]:
    """Find the active Sonos ZoneGroup coordinator playing or pausing `title`."""
    coords, from_cache = _discover_sonos_coordinators(force_refresh=False)
    if not coords:
        return None

    for attempt in range(2):
        active_probes: List[Dict[str, Any]] = []
        any_ok = False
        executor = concurrent.futures.ThreadPoolExecutor(max_workers=min(8, len(coords)))
        futs = [executor.submit(_probe_sonos_coordinator, c) for c in coords]
        deadline = time.monotonic() + _PROBE_BUDGET_S
        for fut in futs:
            remaining = max(0.05, deadline - time.monotonic())
            try:
                info, ok = fut.result(timeout=remaining)
                if ok:
                    any_ok = True
                if info:
                    active_probes.append(info)
            except Exception:
                pass
        executor.shutdown(wait=False, cancel_futures=True)

        want_title = _norm_title(title)
        if want_title:
            for p in active_probes:
                if _norm_title(p.get("title", "")) == want_title:
                    return p

        want_tstate = "PAUSED_PLAYBACK" if str(state or "").lower() == "paused" else "PLAYING"
        state_matches = [p for p in active_probes if p.get("transport_state") == want_tstate]
        if len(state_matches) == 1:
            return state_matches[0]
        if len(active_probes) == 1:
            return active_probes[0]

        if attempt == 0 and from_cache and not any_ok:
            coords, from_cache = _discover_sonos_coordinators(force_refresh=True)
            if coords:
                continue
        break
    return None


def send_sonos_command(ip: str, command: str) -> Dict[str, Any]:
    cmd = str(command or "").strip().lower()
    if cmd not in _VALID_COMMANDS:
        return {"success": False, "error": f"Invalid command: {command}"}
    if not _is_private_ipv4(ip):
        return {"success": False, "error": "Invalid Sonos player IP"}
    try:
        new_state = None
        if cmd == "toggle":
            ti_xml = _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "GetTransportInfo")
            t_state = str(ET.fromstring(ti_xml).findtext(".//CurrentTransportState") or "").strip().upper()
            resolved = "pause" if t_state == "PLAYING" else "play"
        else:
            resolved = cmd

        if resolved == "play":
            _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "Play", "<InstanceID>0</InstanceID><Speed>1</Speed>")
            new_state = "playing"
        elif resolved == "pause":
            _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "Pause")
            new_state = "paused"
        elif resolved == "next":
            _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "Next")
        elif resolved == "previous":
            _sonos_soap(ip, "/MediaRenderer/AVTransport/Control", "AVTransport", "Previous")
        return {"success": True, "backend": "sonos", "command": cmd, "state": new_state}
    except Exception as exc:
        return {"success": False, "error": str(exc)}


def fetch_plex_controllable_clients(base: str, token: str) -> Dict[str, Dict[str, Any]]:
    """Return {machineIdentifier: {host, port, name}} for Plex Companion clients supporting playback."""
    if not base or not token:
        return {}
    try:
        headers = plex_client._make_headers(token)
        raw, _ = plex_client._send_resilient_request(
            f"{base.rstrip('/')}/clients",
            headers=headers,
            method="GET",
            timeout=1.5,
            max_retries=1,
            base_url=base,
        )
        data = json.loads(raw.decode("utf-8"))
        servers = data.get("MediaContainer", {}).get("Server", []) or []
        out: Dict[str, Dict[str, Any]] = {}
        for s in servers:
            if not isinstance(s, dict):
                continue
            mid = str(s.get("machineIdentifier") or "").strip()
            caps = str(s.get("protocolCapabilities") or "").lower()
            if mid and "playback" in caps:
                out[mid] = {
                    "host": str(s.get("host") or s.get("address") or "").strip(),
                    "port": int(s.get("port") or 32500),
                    "name": str(s.get("name") or "").strip(),
                }
        return out
    except Exception:
        return {}


def _plex_session_state(base: str, token: str, machine_id: str) -> str:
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
            player = s.get("Player") if isinstance(s, dict) and isinstance(s.get("Player"), dict) else {}
            if str(player.get("machineIdentifier") or "").strip() == machine_id:
                return str(player.get("state") or "playing").strip().lower()
    except Exception:
        pass
    return "playing"


def send_plex_command(machine_id: str, command: str) -> Dict[str, Any]:
    cmd = str(command or "").strip().lower()
    if cmd not in _VALID_COMMANDS:
        return {"success": False, "error": f"Invalid command: {command}"}
    mid, direct_host, direct_port = playback_plex_direct.parse_plex_target(machine_id)
    if not mid:
        return {"success": False, "error": "Missing Plex client identifier"}
    base = config.get_config("PLEX_URL", "").rstrip("/")
    token = config.get_config("PLEX_TOKEN", "")
    if not base or not token:
        return {"success": False, "error": "Plex is not configured"}

    resolved = ("pause" if _plex_session_state(base, token, mid) == "playing" else "play") if cmd == "toggle" else cmd
    plex_cmd = _PLEX_CMD_MAP[resolved]
    new_state = "playing" if resolved == "play" else ("paused" if resolved == "pause" else None)

    path = f"/player/playback/{plex_cmd}?commandID=1&type=music"
    return playback_plex_direct.dispatch_plex_command_path(
        machine_id,
        path,
        {"success": True, "backend": "plex", "command": cmd, "state": new_state},
    )


def set_sonos_volume(ip: str, volume: int) -> Dict[str, Any]:
    if not _is_private_ipv4(ip):
        return {"success": False, "error": "Invalid Sonos player IP"}
    vol = max(0, min(100, int(volume)))
    try:
        _sonos_soap(
            ip,
            "/MediaRenderer/GroupRenderingControl/Control",
            "GroupRenderingControl",
            "SetGroupVolume",
            f"<InstanceID>0</InstanceID><DesiredVolume>{vol}</DesiredVolume>",
        )
        return {"success": True, "backend": "sonos", "command": "volume", "volume": vol}
    except Exception:
        try:
            _sonos_soap(
                ip,
                "/MediaRenderer/RenderingControl/Control",
                "RenderingControl",
                "SetVolume",
                f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>{vol}</DesiredVolume>",
            )
            return {"success": True, "backend": "sonos", "command": "volume", "volume": vol}
        except Exception as exc:
            return {"success": False, "error": str(exc)}


def set_plex_volume(machine_id: str, volume: int) -> Dict[str, Any]:
    vol = max(0, min(100, int(volume)))
    path = f"/player/playback/setParameters?volume={vol}&commandID=1&type=music"
    return playback_plex_direct.dispatch_plex_command_path(
        machine_id,
        path,
        {"success": True, "backend": "plex", "command": "volume", "volume": vol},
    )


def control_playback(
    command: str,
    backend: str,
    target: str,
    volume: Optional[int] = None,
    offset_ms: Optional[int] = None,
) -> Dict[str, Any]:
    cmd = str(command or "").strip().lower()
    b = str(backend or "").strip().lower()
    if cmd not in _ALL_CONTROL_COMMANDS:
        return {"success": False, "error": f"Invalid command: {command}"}
    if cmd == "volume":
        if volume is None or isinstance(volume, bool):
            return {"success": False, "error": "Missing volume level (0-100)"}
        try:
            vol_int = int(volume)
        except (TypeError, ValueError):
            return {"success": False, "error": f"Invalid volume: {volume}"}
        if b == "sonos":
            return set_sonos_volume(target, vol_int)
        if b == "plex":
            return set_plex_volume(target, vol_int)
        return {"success": False, "error": f"Unsupported playback backend: {backend}"}
    if cmd == "seek_to":
        if offset_ms is None or isinstance(offset_ms, bool):
            return {"success": False, "error": "Missing offset_ms for seek_to"}
        try:
            off_int = max(0, int(offset_ms))
        except (TypeError, ValueError):
            return {"success": False, "error": f"Invalid offset_ms: {offset_ms}"}
        if b == "sonos":
            return playback_seek.seek_sonos_absolute(target, off_int)
        if b == "plex":
            return playback_seek.seek_plex_absolute(target, off_int)
        return {"success": False, "error": f"Unsupported playback backend: {backend}"}
    if cmd in ("seek_forward", "seek_backward"):
        delta = 30 if cmd == "seek_forward" else -30
        if b == "sonos":
            return playback_seek.seek_sonos_relative(target, delta)
        if b == "plex":
            return playback_seek.seek_plex_relative(target, delta)
        return {"success": False, "error": f"Unsupported playback backend: {backend}"}
    if b == "sonos":
        return send_sonos_command(target, cmd)
    if b == "plex":
        return send_plex_command(target, cmd)
    return {"success": False, "error": f"Unsupported playback backend: {backend}"}
