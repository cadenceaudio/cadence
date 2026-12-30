#!/usr/bin/env python3
"""
Zero-dependency Plex Media Server REST Client for Cadence.
Uses Python built-in urllib.request, json, and xml.etree.ElementTree only.
Supports:
  - Plex OAuth PIN flow for 1-click GUI authentication
  - Server discovery and resource resolution
  - Music Library Section identification
  - Complete audio track metadata ingestion (type=10)
  - Plex native Sonic Analysis endpoints (similar tracks & computePath)
  - Audio playlist creation, updates, and roster management for Plexamp
"""
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.atomic_io import atomic_write_json
from core import tls_policy

from config import (
    CACHE_DIR,
    PLEX_URL,
    PLEX_TOKEN,
    PLEX_MUSIC_SECTION_ID,
    PLEX_MACHINE_IDENTIFIER,
    MAX_AI_PLAYLISTS,
    get_config,
)

try:
    from logger import plex_logger
except ImportError:
    try:
        from .logger import plex_logger
    except Exception:
        plex_logger = None

PLEX_TV_BASE = "https://plex.tv/api/v2"
CLIENT_IDENTIFIER = "com.cadenceaudio.cadence"
PRODUCT_NAME = "Cadence"
DEVICE_NAME = "Mac"

def _make_headers(token=None, content_type="application/json"):
    tok = token if token is not None else get_config("PLEX_TOKEN")
    headers = {
        "X-Plex-Client-Identifier": CLIENT_IDENTIFIER,
        "X-Plex-Product": PRODUCT_NAME,
        "X-Plex-Device": DEVICE_NAME,
        "X-Plex-Version": "1.0.0",
        "Accept": "application/json",
    }
    if content_type:
        headers["Content-Type"] = content_type
    if tok:
        headers["X-Plex-Token"] = tok
    return headers

def _is_transient_network_error(exc):
    """Detects transient network / socket errors like Errno 65 No route to host or timeouts."""
    msg = str(exc).lower()
    return any(term in msg for term in [
        "no route to host",
        "errno 65",
        "errno 61",
        "connection refused",
        "timed out",
        "timeout",
        "temporary failure in name resolution",
        "network is unreachable",
        "errno 51",
    ])

CONNECTIONS_CACHE_FILE = os.path.join(CACHE_DIR, "plex_server_connections.json")

def load_server_connections_cache():
    try:
        if os.path.exists(CONNECTIONS_CACHE_FILE):
            with open(CONNECTIONS_CACHE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {"updated_at": 0, "servers": {}}

def save_server_connections_cache(cache_data):
    try:
        atomic_write_json(CONNECTIONS_CACHE_FILE, cache_data)
    except Exception:
        pass

def update_connections_from_resources(resource_items):
    """
    Parses plex.tv resource items and updates data/cache/plex_server_connections.json.
    Extracts all local LAN endpoints (e.g. Ethernet + Wi-Fi) and plex.direct secure URIs.
    """
    cache = load_server_connections_cache()
    servers = cache.setdefault("servers", {})
    now = int(time.time())
    cache["updated_at"] = now

    for item in resource_items:
        provides = item.get("provides", "")
        if "server" not in provides:
            continue
        mid = item.get("clientIdentifier")
        if not mid:
            continue
        name = item.get("name", "Plex Server")
        conns = item.get("connections", [])

        endpoints = []
        # First priority: direct local HTTP (bypasses DNS rebinding)
        for c in conns:
            if c.get("local"):
                addr = c.get("address")
                port = c.get("port", 32400)
                if addr:
                    u = f"http://{addr}:{port}"
                    if u not in endpoints:
                        endpoints.append(u)
        # Second priority: local plex.direct HTTPS
        for c in conns:
            if c.get("local") and c.get("uri"):
                u = c.get("uri").rstrip("/")
                if u not in endpoints:
                    endpoints.append(u)
        # Third priority: remote / relay fallback
        for c in conns:
            if not c.get("local") and c.get("uri"):
                u = c.get("uri").rstrip("/")
                if u not in endpoints:
                    endpoints.append(u)

        servers[mid] = {
            "name": name,
            "machine_identifier": mid,
            "endpoints": endpoints,
            "last_updated": now,
        }

    save_server_connections_cache(cache)
    return cache

def _get_alternate_base_urls(primary_url, token=None):
    """
    Dynamically returns candidate fallback URLs for the server using cached
    multi-homed endpoints from plex.tv, with zero hardcoded IPs.
    """
    candidates = []
    if not primary_url:
        return candidates

    clean_p = primary_url.rstrip("/")
    parsed = urllib.parse.urlparse(clean_p)
    clean_host = parsed.hostname or ""

    cache = load_server_connections_cache()
    servers = cache.get("servers", {})

    target_endpoints = []
    m_id = get_config("PLEX_MACHINE_IDENTIFIER")
    if m_id and m_id in servers:
        target_endpoints = servers[m_id].get("endpoints", [])
    else:
        for mid, s_data in servers.items():
            for ep in s_data.get("endpoints", []):
                if clean_host in ep:
                    target_endpoints = s_data.get("endpoints", [])
                    break
            if target_endpoints:
                break

    # If no endpoints in cache and token is provided, query plex.tv live to refresh DHCP leases
    if not target_endpoints and token:
        try:
            disc = discover_servers(token)
            if disc.get("success"):
                cache = load_server_connections_cache()
                servers = cache.get("servers", {})
                if m_id and m_id in servers:
                    target_endpoints = servers[m_id].get("endpoints", [])
                else:
                    for mid, s_data in servers.items():
                        for ep in s_data.get("endpoints", []):
                            if clean_host in ep:
                                target_endpoints = s_data.get("endpoints", [])
                                break
                        if target_endpoints:
                            break
        except Exception:
            pass

    for ep in target_endpoints:
        ep_clean = ep.rstrip("/")
        if ep_clean != clean_p and ep_clean not in candidates:
            candidates.append(ep_clean)

    # Append loopback if not already local
    if clean_host not in ("127.0.0.1", "localhost"):
        port = parsed.port or 32400
        candidates.append(f"http://127.0.0.1:{port}")

    return candidates

def _send_resilient_request(url, headers, method="GET", data=None, timeout=15, max_retries=2, base_url=None):
    """
    Executes an HTTP request with automatic transient network retry (e.g. Errno 65 No route to host)
    and automatic fallback across multi-homed server candidate IPs.
    Returns (response_bytes, working_base_url).
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    current_url = url
    current_base = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    alternate_bases = _get_alternate_base_urls(current_base)
    urls_to_try = [current_url]
    for alt_b in alternate_bases:
        alt_url = current_url.replace(current_base, alt_b)
        if alt_url != current_url and alt_url not in urls_to_try:
            urls_to_try.append(alt_url)

    last_exc = None
    for target_url in urls_to_try:
        req_base = current_base
        for alt_b in alternate_bases:
            if target_url.startswith(alt_b):
                req_base = alt_b
                break

        for attempt in range(max_retries + 1):
            try:
                req = urllib.request.Request(target_url, data=data, headers=headers, method=method)
                with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                    resp_bytes = resp.read()
                    # If an alternate base URL succeeded, persist it
                    if req_base != current_base:
                        try:
                            from config import set_env_variable
                            set_env_variable("PLEX_URL", req_base)
                            import config
                            config.PLEX_URL = req_base
                        except Exception:
                            pass
                    return resp_bytes, req_base
            except urllib.error.HTTPError as he:
                raise he
            except Exception as e:
                last_exc = e
                if _is_transient_network_error(e) and attempt < max_retries:
                    time.sleep(0.4 * (attempt + 1))
                    continue
                break  # try next candidate URL if any

    if last_exc:
        if _is_transient_network_error(last_exc):
            raise ConnectionError(f"Plex server at {current_base} was unreachable (No route to host). Check network/Wi-Fi connection and retry.")
        raise last_exc
    raise ConnectionError(f"Failed to connect to Plex at {current_base}")

# -----------------------------------------------------------------------------
# 1. Plex OAuth PIN Flow (1-Click Login)
# -----------------------------------------------------------------------------

def start_pin_login():
    """
    Starts an OAuth PIN session.
    Returns dict with pin_id, code, and auth_url for the browser/WebView.
    """
    url = f"{PLEX_TV_BASE}/pins?strong=true"
    headers = _make_headers(token=None)
    req = urllib.request.Request(url, data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            pin_id = data.get("id")
            code = data.get("code")
            auth_url = f"https://app.plex.tv/auth#?clientID={CLIENT_IDENTIFIER}&code={code}&context%5Bdevice%5D%5Bproduct%5D={PRODUCT_NAME}"
            return {
                "success": True,
                "pin_id": pin_id,
                "code": code,
                "auth_url": auth_url,
            }
    except Exception as e:
        return {"success": False, "error": str(e)}

def poll_pin_login(pin_id):
    """
    Polls PIN status. Once authorized, returns the permanent authToken.
    """
    url = f"{PLEX_TV_BASE}/pins/{pin_id}"
    headers = _make_headers(token=None)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with tls_policy.urlopen(req, timeout=10, allow_self_signed=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            auth_token = data.get("authToken")
            if auth_token:
                return {"success": True, "status": "authorized", "token": auth_token}
            return {"success": True, "status": "waiting"}
    except Exception as e:
        return {"success": False, "error": str(e)}

# -----------------------------------------------------------------------------
# 1B. Plex Home & Fast User Switching (Managed Users / Profile Selection)
# -----------------------------------------------------------------------------

def get_current_user(token=None):
    """
    Returns current user info (title, username, uuid, email, thumb) for the configured Plex token.
    Fast lookup against plex.tv/api/v2/user with fallback to local server.
    """
    tok = token if token is not None else get_config("PLEX_TOKEN")
    if not tok:
        return {"success": False, "title": "Guest", "username": "Guest"}
    headers = _make_headers(token=tok)
    url = f"{PLEX_TV_BASE}/user"
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            title = data.get("title") or data.get("username") or data.get("email") or "Plex User"
            return {
                "success": True,
                "title": title,
                "username": data.get("username", title),
                "uuid": data.get("uuid", ""),
                "email": data.get("email", ""),
                "thumb": data.get("thumb", ""),
            }
    except Exception:
        fallback_name = get_config("PLEX_USER_NAME", "Plex User")
        return {"success": True, "title": fallback_name, "username": fallback_name}

def get_home_users(admin_token=None):
    """
    Lists all users in the Plex Home (Admin + Managed Users + Home Members).
    Returns their uuid, title, admin status, and whether a PIN is required.
    """
    tok = admin_token or get_config("PLEX_ADMIN_TOKEN") or get_config("PLEX_TOKEN")
    if not tok:
        return {"success": False, "error": "No Plex token provided."}

    url = f"{PLEX_TV_BASE}/home/users"
    headers = _make_headers(token=tok)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with tls_policy.urlopen(req, timeout=10, allow_self_signed=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            users = []
            # Plex returns either users array or users inside home object
            user_list = data.get("users", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            for u in user_list:
                users.append({
                    "id": u.get("id"),
                    "uuid": u.get("uuid"),
                    "title": u.get("title") or u.get("friendlyName") or u.get("username", "Plex User"),
                    "admin": bool(u.get("admin")),
                    "guest": bool(u.get("guest")),
                    "restricted": bool(u.get("restricted")),
                    "protected": bool(u.get("protected")), # true if 4-digit PIN required
                    "thumb": u.get("thumb"),
                })
            return {"success": True, "users": users}
    except Exception as e:
        return {"success": False, "error": str(e), "users": []}

def switch_home_user(user_uuid, pin=None, admin_token=None):
    """
    Switches context to a target Managed User or Home User in the Plex Home.
    Returns the user-scoped authToken required so playlists created in Plexamp
    appear strictly in that user's Plexamp app.
    """
    tok = admin_token or get_config("PLEX_ADMIN_TOKEN") or get_config("PLEX_TOKEN")
    if not tok:
        return {"success": False, "error": "No Plex token provided."}

    # Remember the admin token so future switches and home queries always work
    if not get_config("PLEX_ADMIN_TOKEN"):
        from config import set_env_variable
        set_env_variable("PLEX_ADMIN_TOKEN", tok)

    query = urllib.parse.urlencode({"pin": str(pin)}) if pin else ""
    url = f"{PLEX_TV_BASE}/home/users/{user_uuid}/switch" + (f"?{query}" if query else "")
    headers = _make_headers(token=tok)
    req = urllib.request.Request(url, data=b"", headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            user_token = data.get("authToken")
            user_title = data.get("title") or data.get("friendlyName") or "User"
            if user_token:
                from config import set_env_variable
                set_env_variable("PLEX_TOKEN", user_token)
                set_env_variable("PLEX_USER_NAME", user_title)
                set_env_variable("PLEX_USER_UUID", user_uuid)
                return {
                    "success": True,
                    "uuid": user_uuid,
                    "title": user_title,
                    "user_token": user_token
                }
            return {"success": False, "error": "No authToken returned for user."}
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return {"success": False, "error": "Invalid PIN for this user profile."}
        return {"success": False, "error": f"HTTP {e.code}: {e.reason}"}
    except Exception as e:
        return {"success": False, "error": str(e)}

def discover_servers(auth_token):
    """
    Queries plex.tv resources to discover all Plex Media Servers for the authenticated user.
    Races connection URIs to prefer plain local HTTP IP when DNS rebinding blocks .plex.direct.
    """
    url = f"{PLEX_TV_BASE}/resources?includeHttps=1"
    headers = _make_headers(token=auth_token)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            # Dynamically update multi-homed connection cache
            try:
                update_connections_from_resources(data)
            except Exception:
                pass
            servers = []
            for item in data:
                provides = item.get("provides", "")
                if "server" in provides:
                    conns = item.get("connections", [])
                    # Find local connections
                    local_conns = [c for c in conns if c.get("local")]
                    
                    # Synthesize clean plain HTTP IP address to bypass DNS rebinding issues
                    best_uri = None
                    if local_conns:
                        first_loc = local_conns[0]
                        addr = first_loc.get("address")
                        port = first_loc.get("port", 32400)
                        if addr:
                            best_uri = f"http://{addr}:{port}"
                    
                    if not best_uri:
                        best_uri = conns[0].get("uri") if conns else None

                    servers.append({
                        "name": item.get("name"),
                        "machine_identifier": item.get("clientIdentifier"),
                        "uri": best_uri,
                        "access_token": item.get("accessToken", auth_token),
                        "connections": conns,
                    })
            return {"success": True, "servers": servers}
    except Exception as e:
        return {"success": False, "error": str(e)}

# -----------------------------------------------------------------------------
# 2. Server Connection & Library Discovery
# -----------------------------------------------------------------------------

def test_connection(base_url=None, token=None):
    """
    Tests connection to local/remote Plex Server, returns machine identifier and server name.
    Automatically handles SSL certificate bypass, dynamically resolves multi-homed interfaces
    via plex.tv resource graph, and retries on transient Errno 65.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")  # a saved empty PLEX_URL must not become "/identity"
    tok = token if token is not None else get_config("PLEX_TOKEN")
    if not tok:
        return {"success": False, "error": "No Plex token configured."}

    # Prepare candidate URLs including alternate multi-homed interfaces and local loopback
    candidate_urls = [b_url]
    for alt in _get_alternate_base_urls(b_url):
        if alt not in candidate_urls:
            candidate_urls.append(alt)

    if "plex.direct" in b_url:
        match = re.search(r"(\d+)-(\d+)-(\d+)-(\d+)", b_url)
        port_match = re.search(r":(\d+)$", b_url)
        port = port_match.group(1) if port_match else "32400"
        if match:
            clean_ip = f"{match.group(1)}.{match.group(2)}.{match.group(3)}.{match.group(4)}"
            for proto in ["http", "https"]:
                c_url = f"{proto}://{clean_ip}:{port}"
                if c_url not in candidate_urls:
                    candidate_urls.append(c_url)

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    headers = _make_headers(token=tok)
    last_err = None
    transient_detected = False

    for target_url in candidate_urls:
        url = f"{target_url}/identity"
        for attempt in range(2):  # 2 attempts per candidate URL for transient ARP/wake lag
            try:
                req = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(req, timeout=5, context=ctx) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    mc = data.get("MediaContainer", {})
                    machine_id = mc.get("machineIdentifier")

                    # Get server friendly name
                    server_name = "Plex Media Server"
                    try:
                        name_url = f"{target_url}/"
                        req_name = urllib.request.Request(name_url, headers=headers, method="GET")
                        with urllib.request.urlopen(req_name, timeout=4, context=ctx) as resp_n:
                            root_data = json.loads(resp_n.read().decode("utf-8"))
                            server_name = root_data.get("MediaContainer", {}).get("friendlyName", server_name)
                    except Exception:
                        pass

                    # If an alternate fallback URL succeeded, auto-save to config
                    if target_url != b_url:
                        try:
                            from config import set_env_variable
                            set_env_variable("PLEX_URL", target_url)
                            import config
                            config.PLEX_URL = target_url
                        except Exception:
                            pass

                    if plex_logger:
                        plex_logger.info(f"Connected to Plex: '{server_name}' ({target_url})")

                    return {
                        "success": True,
                        "machine_identifier": machine_id,
                        "server_name": server_name,
                        "base_url": target_url,
                        "fallback_used": target_url != b_url,
                    }
            except urllib.error.HTTPError as e:
                return {"success": False, "status_code": e.code, "error": f"HTTP {e.code}: {e.reason}"}
            except Exception as e:
                last_err = str(e)
                if _is_transient_network_error(e):
                    transient_detected = True
                    time.sleep(0.4)
                    continue
                break

    if transient_detected:
        checked_ips = ", ".join(candidate_urls[:3])
        return {
            "success": False,
            "error_code": "LOCAL_NETWORK_PRIVACY_BLOCKED",
            "error": f"Server unreachable (No route to host at {checked_ips}). If reachable in browser, macOS Local Network Privacy is blocking the app. Please open System Settings → Privacy & Security → Local Network and enable Cadence.",
        }

    return {"success": False, "error": last_err or "Could not reach Plex Server."}

def get_music_sections(base_url=None, token=None):
    """
    Lists all library sections where type == 'artist' (Music).
    Uses resilient request with fallback.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    url = f"{b_url}/library/sections"
    headers = _make_headers(token=tok)
    try:
        resp_bytes, _ = _send_resilient_request(url, headers=headers, method="GET", timeout=10, max_retries=2, base_url=b_url)
        data = json.loads(resp_bytes.decode("utf-8"))
        dirs = data.get("MediaContainer", {}).get("Directory", [])
        sections = []
        for d in dirs:
            if d.get("type") == "artist":
                sections.append({
                    "id": str(d.get("key")),
                    "title": d.get("title"),
                    "language": d.get("language"),
                    "agent": d.get("agent"),
                })
        return {"success": True, "sections": sections}
    except Exception as e:
        return {"success": False, "error": str(e)}

# -----------------------------------------------------------------------------
# 3. Audio Track Metadata Ingestion (type=10) & Hierarchical Tag Inheritance
# -----------------------------------------------------------------------------

def _dedupe_preserve_order(items, limit=12):
    """Deduplicates string tags case-insensitively while preserving original order."""
    seen = set()
    out = []
    for item in items:
        if not item:
            continue
        val = str(item).strip()
        if not val:
            continue
        key = val.lower()
        if key not in seen:
            seen.add(key)
            out.append(val)
            if limit and len(out) >= limit:
                break
    return out


def _batch_fetch_metadata_tags(base_url, headers, ctx, rating_keys, batch_size=200, max_workers=8):
    """
    Fetches full Genre, Mood, and Style arrays for a list of ratingKeys via
    batched GET /library/metadata/{comma_separated_keys} calls.
    Returns dict: {int(ratingKey): {"genres": [...], "moods": [...], "styles": [...]}}
    """
    unique_keys = sorted({int(k) for k in rating_keys if k})
    if not unique_keys:
        return {}

    chunks = [unique_keys[i : i + batch_size] for i in range(0, len(unique_keys), batch_size)]
    tag_map = {}

    def _fetch_chunk(chunk):
        keys_str = ",".join(str(k) for k in chunk)
        url = f"{base_url}/library/metadata/{keys_str}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        local_res = {}
        try:
            with urllib.request.urlopen(req, timeout=25, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for item in data.get("MediaContainer", {}).get("Metadata", []):
                    rk_raw = item.get("ratingKey")
                    if not rk_raw:
                        continue
                    rk = int(rk_raw)
                    local_res[rk] = {
                        "genres": [g.get("tag") for g in item.get("Genre", []) if g.get("tag")],
                        "moods": [m.get("tag") for m in item.get("Mood", []) if m.get("tag")],
                        "styles": [s.get("tag") for s in item.get("Style", []) if s.get("tag")],
                    }
        except Exception:
            pass
        return local_res

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_fetch_chunk, ch) for ch in chunks]
        for fut in as_completed(futures):
            tag_map.update(fut.result())

    return tag_map


def fetch_batched_stream_telemetry(rating_keys, base_url=None, token=None, batch_size=200, max_workers=8):
    """
    Fetches full ITU-R BS.1770 stream telemetry (loudness LUFS, LRA, peak, gain),
    lyrics availability, skip counts, and global popularity for ratingKeys in batches of 200.
    Returns dict: {int(ratingKey): {...telemetry...}}
    """
    unique_keys = sorted({int(k) for k in rating_keys if k})
    if not unique_keys:
        return {}

    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    headers = _make_headers(token=tok)

    chunks = [unique_keys[i : i + batch_size] for i in range(0, len(unique_keys), batch_size)]
    results = {}

    def _safe_float(val):
        if val is None:
            return None
        try:
            return float(val)
        except (ValueError, TypeError):
            return None

    def _fetch_chunk(chunk):
        keys_str = ",".join(str(k) for k in chunk)
        url = f"{b_url}/library/metadata/{keys_str}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        local_res = {}
        try:
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                for item in data.get("MediaContainer", {}).get("Metadata", []):
                    rk_raw = item.get("ratingKey")
                    if not rk_raw:
                        continue
                    rk = int(rk_raw)
                    stream_data = {
                        "rating_key": rk,
                        "global_rating_count": int(item.get("ratingCount", 0)),
                        "skip_count": int(item.get("skipCount", 0)),
                        "last_skipped_at": int(item.get("lastSkippedAt", 0)),
                        "view_count": int(item.get("viewCount", 0)),
                        "user_rating": float(item.get("userRating", 0.0)),
                        "loudness_lufs": None,
                        "lra_lu": None,
                        "peak_amplitude": None,
                        "replay_gain_db": None,
                        "has_synced_lyrics": 0,
                        "audio_codec": None,
                    }
                    for media in item.get("Media", []):
                        for part in media.get("Part", []):
                            for stream in part.get("Stream", []):
                                stype = stream.get("streamType")
                                if stype == 2 and stream_data["loudness_lufs"] is None:
                                    stream_data["loudness_lufs"] = _safe_float(stream.get("loudness"))
                                    stream_data["lra_lu"] = _safe_float(stream.get("lra"))
                                    stream_data["peak_amplitude"] = _safe_float(stream.get("peak"))
                                    stream_data["replay_gain_db"] = _safe_float(stream.get("gain"))
                                    stream_data["audio_codec"] = stream.get("codec")
                                elif stype == 4 and stream.get("codec") == "lrc":
                                    stream_data["has_synced_lyrics"] = 1
                    local_res[rk] = stream_data
        except Exception:
            pass
        return local_res

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(_fetch_chunk, ch) for ch in chunks]
        for fut in as_completed(futures):
            results.update(fut.result())

    return results


def fetch_hierarchy_tag_maps(base_url, token, section_id, batch_size=200):
    """
    Builds in-memory lookup maps for hierarchical tag inheritance (Track -> Album -> Artist):
      1. artist_tags (type=8): {rating_key: {"genres": [...], "moods": [...], "styles": [...]}}
      2. album_tags  (type=9): {rating_key: {"genres": [...], "moods": [...], "styles": [...]}}
      3. track_mood_map (type=10): {rating_key: [mood_str, ...]}
         (Necessary because Plex's bulk /library/sections/{id}/all?type=10 serializer
          strips track-level Mood tags even when tracks have them in Plex's database.)
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    headers = _make_headers(token=token)

    artist_tags = {}
    album_tags = {}
    track_mood_map = {}

    def _collect_section_entities(media_type, target_dict):
        start = 0
        page_size = 5000
        while True:
            url = (
                f"{base_url}/library/sections/{section_id}/all?type={media_type}"
                f"&X-Plex-Container-Start={start}&X-Plex-Container-Size={page_size}"
            )
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=25, context=ctx) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    mc = data.get("MediaContainer", {})
                    meta = mc.get("Metadata", [])
                    if not meta:
                        break
                    total_sz = mc.get("totalSize", len(meta))
                    for item in meta:
                        rk_raw = item.get("ratingKey")
                        if not rk_raw:
                            continue
                        rk = int(rk_raw)
                        target_dict[rk] = {
                            "genres": [g.get("tag") for g in item.get("Genre", []) if g.get("tag")],
                            "moods": [m.get("tag") for m in item.get("Mood", []) if m.get("tag")],
                            "styles": [s.get("tag") for s in item.get("Style", []) if s.get("tag")],
                        }
                    start += len(meta)
                    if start >= total_sz or len(meta) < page_size:
                        break
            except Exception:
                break

    # 1. Collect all Artist (type=8) and Album (type=9) ratingKeys & baseline tags
    _collect_section_entities(8, artist_tags)
    _collect_section_entities(9, album_tags)

    # 2. Enrich Artist & Album tags via batched /library/metadata/{keys} calls
    #    (Plex's /all endpoint omits Mood & Style on Albums/Artists unless /library/metadata is queried)
    all_hierarchy_keys = list(artist_tags.keys()) + list(album_tags.keys())
    if all_hierarchy_keys:
        enriched = _batch_fetch_metadata_tags(
            base_url, headers, ctx, all_hierarchy_keys, batch_size=batch_size, max_workers=8
        )
        for rk, tags in enriched.items():
            if rk in artist_tags:
                artist_tags[rk] = {
                    "genres": _dedupe_preserve_order(artist_tags[rk]["genres"] + tags["genres"]),
                    "moods": _dedupe_preserve_order(artist_tags[rk]["moods"] + tags["moods"]),
                    "styles": _dedupe_preserve_order(artist_tags[rk]["styles"] + tags["styles"]),
                }
            if rk in album_tags:
                album_tags[rk] = {
                    "genres": _dedupe_preserve_order(album_tags[rk]["genres"] + tags["genres"]),
                    "moods": _dedupe_preserve_order(album_tags[rk]["moods"] + tags["moods"]),
                    "styles": _dedupe_preserve_order(album_tags[rk]["styles"] + tags["styles"]),
                }

    # 3. Collect track-level Moods via /library/sections/{id}/mood directory facets
    try:
        mood_dir_url = f"{base_url}/library/sections/{section_id}/mood"
        req = urllib.request.Request(mood_dir_url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            mood_dirs = json.loads(resp.read().decode("utf-8")).get("MediaContainer", {}).get("Directory", [])
    except Exception:
        mood_dirs = []

    if mood_dirs:
        def _fetch_mood_tracks(m_dir):
            m_key = m_dir.get("key")
            m_title = m_dir.get("title")
            if not m_key or not m_title:
                return m_title, []
            url = (
                f"{base_url}/library/sections/{section_id}/all?type=10&mood={urllib.parse.quote(str(m_key))}"
                f"&X-Plex-Container-Start=0&X-Plex-Container-Size=50000"
            )
            req = urllib.request.Request(url, headers=headers, method="GET")
            try:
                with urllib.request.urlopen(req, timeout=25, context=ctx) as resp:
                    meta = json.loads(resp.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
                    return m_title, [int(it["ratingKey"]) for it in meta if it.get("ratingKey")]
            except Exception:
                return m_title, []

        with ThreadPoolExecutor(max_workers=12) as pool:
            futures = [pool.submit(_fetch_mood_tracks, md) for md in mood_dirs]
            for fut in as_completed(futures):
                m_title, rks = fut.result()
                if m_title and rks:
                    for rk in rks:
                        track_mood_map.setdefault(rk, []).append(m_title)

    return artist_tags, album_tags, track_mood_map


def fetch_all_tracks(section_id=None, base_url=None, token=None, batch_size=2000, max_tracks=None, updated_since=None):
    """
    Fetches audio tracks (type=10) with full hierarchical tag metadata (Genre, Mood, Style, Sonic).
    Cascades Track -> Album (type=9) -> Artist (type=8) tags so tracks on albums where Plex only
    stores Genres/Moods/Styles at the Album or Artist level inherit rich metadata.
    Supports incremental delta queries via updated_since (epoch timestamp).
    Yields batches of track dictionaries.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    sec_id = section_id or get_config("PLEX_MUSIC_SECTION_ID")
    if not sec_id:
        raise ValueError("PLEX_MUSIC_SECTION_ID not configured.")

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    headers = _make_headers(token=tok)
    start = 0
    total_fetched = 0

    is_incremental = bool(updated_since and int(updated_since) > 0)
    filter_param = f"&updatedAt>>={int(updated_since)}" if is_incremental else ""

    # Pre-fetch hierarchy tag maps for full syncs (takes ~12-14s for 47k tracks)
    if not is_incremental:
        artist_tags, album_tags, track_mood_map = fetch_hierarchy_tag_maps(b_url, tok, sec_id)
    else:
        artist_tags, album_tags, track_mood_map = {}, {}, {}

    while True:
        url = (
            f"{b_url}/library/sections/{sec_id}/all?type=10&includeMeta=1{filter_param}"
            f"&X-Plex-Container-Start={start}&X-Plex-Container-Size={batch_size}"
        )
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=30, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            mc = data.get("MediaContainer", {})
            meta = mc.get("Metadata", [])
            if not meta:
                break

            total_size = mc.get("totalSize", len(meta))

            # For incremental syncs, batch-fetch full metadata for the delta tracks, albums, and artists
            delta_track_tags = {}
            if is_incremental:
                delta_keys = set()
                for it in meta:
                    if it.get("ratingKey"):
                        delta_keys.add(int(it["ratingKey"]))
                    if it.get("parentRatingKey"):
                        delta_keys.add(int(it["parentRatingKey"]))
                    if it.get("grandparentRatingKey"):
                        delta_keys.add(int(it["grandparentRatingKey"]))
                if delta_keys:
                    delta_fetched = _batch_fetch_metadata_tags(b_url, headers, ctx, delta_keys)
                    for it in meta:
                        rk_i = int(it["ratingKey"]) if it.get("ratingKey") else 0
                        prk_i = int(it["parentRatingKey"]) if it.get("parentRatingKey") else 0
                        grk_i = int(it["grandparentRatingKey"]) if it.get("grandparentRatingKey") else 0
                        if rk_i in delta_fetched:
                            delta_track_tags[rk_i] = delta_fetched[rk_i]
                        if prk_i in delta_fetched:
                            album_tags[prk_i] = delta_fetched[prk_i]
                        if grk_i in delta_fetched:
                            artist_tags[grk_i] = delta_fetched[grk_i]

            batch_tracks = []
            for item in meta:
                rating_key = int(item.get("ratingKey"))
                parent_rk = int(item["parentRatingKey"]) if item.get("parentRatingKey") else 0
                grandparent_rk = int(item["grandparentRatingKey"]) if item.get("grandparentRatingKey") else 0

                # 1. Track-level tags
                t_genres = [g.get("tag") for g in item.get("Genre", []) if g.get("tag")]
                t_moods = [m.get("tag") for m in item.get("Mood", []) if m.get("tag")]
                t_styles = [s.get("tag") for s in item.get("Style", []) if s.get("tag")]

                if rating_key in track_mood_map:
                    t_moods.extend(track_mood_map[rating_key])
                if rating_key in delta_track_tags:
                    t_genres.extend(delta_track_tags[rating_key].get("genres", []))
                    t_moods.extend(delta_track_tags[rating_key].get("moods", []))
                    t_styles.extend(delta_track_tags[rating_key].get("styles", []))

                # 2. Parent Album (type=9) & Grandparent Artist (type=8) tags
                alb_info = album_tags.get(parent_rk, {})
                art_info = artist_tags.get(grandparent_rk, {})

                alb_genres = alb_info.get("genres", [])
                alb_moods = alb_info.get("moods", [])
                alb_styles = alb_info.get("styles", [])

                art_genres = art_info.get("genres", [])
                art_moods = art_info.get("moods", [])
                art_styles = art_info.get("styles", [])

                # 3. Hierarchical Inheritance Union (Track -> Album -> Artist)
                # Fold Styles into genres after primary genres so FTS5 & LLM candidate tables
                # see rich sub-genres (e.g., "Indie Electronic", "Synthpop", "Trip Hop").
                styles = _dedupe_preserve_order(t_styles + alb_styles + art_styles, limit=10)
                genres = _dedupe_preserve_order(
                    t_genres + alb_genres + alb_styles + art_genres + art_styles,
                    limit=10,
                )
                moods = _dedupe_preserve_order(t_moods + alb_moods + art_moods, limit=10)

                # Detect Sonic Analysis presence
                # Plex sets musicAnalysisVersion or hasSonicAnalysis on tracks or parent albums
                has_sonic = bool(
                    item.get("hasSonicAnalysis")
                    or item.get("musicAnalysisVersion")
                    or item.get("audioAnalysisVersion")
                )

                title = item.get("title", "Untitled Track")
                artist = item.get("grandparentTitle") or item.get("originalTitle") or "Unknown Artist"
                album = item.get("parentTitle", "Unknown Album")
                duration_ms = item.get("duration", 0)
                year = item.get("parentYear") or item.get("year") or 0
                rating_key = int(item.get("ratingKey"))
                user_rating = float(item.get("userRating", 0.0))
                view_count = int(item.get("viewCount", 0))
                last_viewed_at = int(item.get("lastViewedAt", 0))

                # Heuristic tag flags
                title_lower = title.lower()
                album_lower = album.lower()
                is_live = "live" in title_lower or "(live" in album_lower or " live)" in album_lower or "live at" in title_lower
                is_holiday = any(h in title_lower or h in album_lower for h in ("christmas", "xmas", "holiday", "santa", "noel"))

                batch_tracks.append({
                    "rating_key": rating_key,
                    "title": title,
                    "artist": artist,
                    "album": album,
                    "year": year,
                    "duration_ms": duration_ms,
                    "genres": json.dumps(genres),
                    "moods": json.dumps(moods),
                    "styles": json.dumps(styles),
                    "user_rating": user_rating,
                    "view_count": view_count,
                    "last_viewed_at": last_viewed_at,
                    "added_at": int(item.get("addedAt") or 0),
                    "is_favorite": 1 if user_rating >= 8.0 else 0,
                    "has_sonic": 1 if has_sonic else 0,
                    "is_live": 1 if is_live else 0,
                    "is_holiday": 1 if is_holiday else 0,
                })

            yield batch_tracks, total_size
            total_fetched += len(meta)
            start += len(meta)

            if max_tracks and total_fetched >= max_tracks:
                break
            if start >= total_size or len(meta) < batch_size:
                break

# -----------------------------------------------------------------------------
# 4. Plex Native Sonic Analysis Endpoints
# -----------------------------------------------------------------------------

def get_sonically_similar_tracks(rating_key, limit=10, max_distance=0.25, base_url=None, token=None):
    """
    Calls Plex sonic analysis: /library/metadata/{ratingKey}/nearest (the old /similar path 404s)
    Returns a list of ratingKeys of sonically similar tracks in the library.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    url = f"{b_url}/library/metadata/{rating_key}/nearest?limit={limit}&maxDistance={max_distance}"
    headers = _make_headers(token=tok)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with tls_policy.urlopen(req, timeout=10, allow_self_signed=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            meta = data.get("MediaContainer", {}).get("Metadata", [])
            return [int(item["ratingKey"]) for item in meta if "ratingKey" in item]
    except Exception:
        return []

def compute_sonic_path(start_rk, end_rk, section_id=None, base_url=None, token=None):
    """
    Calls Plex's Sonic Adventure path computation:
    /library/sections/{section_id}/computePath?startID={start}&endID={end}
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    sec_id = section_id or get_config("PLEX_MUSIC_SECTION_ID")
    url = f"{b_url}/library/sections/{sec_id}/computePath?startID={start_rk}&endID={end_rk}"
    headers = _make_headers(token=tok)
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with tls_policy.urlopen(req, timeout=12, allow_self_signed=True) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            meta = data.get("MediaContainer", {}).get("Metadata", [])
            return [int(item["ratingKey"]) for item in meta if "ratingKey" in item]
    except Exception:
        return []

# -----------------------------------------------------------------------------
# 5. Playlist Management & Plex Web Integration
# -----------------------------------------------------------------------------

def resolve_local_web_url(base_url, machine_id=None, rating_key=None, use_hosted=None):
    """
    Returns the web URL for Plex.
    If use_hosted is True (or PLEX_USE_HOSTED_WEB is enabled by default) and machine_id is available,
    returns the official https://app.plex.tv/desktop/ link.
    Otherwise, returns the clean local Plex Web URL avoiding plex.direct DNS rebinding issues.
    """
    if use_hosted is None:
        use_hosted = get_config("PLEX_USE_HOSTED_WEB", "true").lower() in ("true", "1", "yes")

    m_id = str(machine_id or get_config("PLEX_MACHINE_IDENTIFIER", "") or "").strip()

    if use_hosted and m_id:
        if rating_key:
            return f"https://app.plex.tv/desktop/#!/server/{m_id}/playlist?key=%2Fplaylists%2F{rating_key}&context=source%3Acontent.playlists~0~0"
        else:
            return f"https://app.plex.tv/desktop/#!/media/{m_id}"

    b_url = (base_url or "").rstrip("/")
    m = re.search(r"(\d+)-(\d+)-(\d+)-(\d+)\.[a-f0-9]+\.plex\.direct(?::(\d+))?", b_url)
    if m:
        ip = f"{m.group(1)}.{m.group(2)}.{m.group(3)}.{m.group(4)}"
        port = m.group(5) or "32400"
        b_url = f"http://{ip}:{port}"
    elif not b_url:
        b_url = "http://127.0.0.1:32400"

    if rating_key and m_id:
        return f"{b_url}/web/index.html#!/server/{m_id}/playlist?key=%2Fplaylists%2F{rating_key}&context=source%3Acontent.playlists~0~0"
    else:
        # Server-root deep links (#!/server/<id>) 404 in current Plex Web; land on the app home instead.
        return f"{b_url}/web/index.html"

def rate_track(rating_key, rating, base_url=None, token=None, is_ten_point=False):
    """
    Sets the user rating for a track on Plex Media Server.
    Pass is_ten_point=True for canonical 0.0-10.0 ratings; otherwise <= 5.0 is treated as 1-5 stars.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    if not tok:
        return {"success": False, "error": "Missing Plex Token."}

    try:
        rk = int(rating_key)
        r_val = float(rating)
    except (ValueError, TypeError) as conv_err:
        return {"success": False, "error": f"Invalid rating parameter: {conv_err}"}

    if r_val <= 0.0:
        plex_rating = -1
    elif is_ten_point or r_val > 5.0:
        plex_rating = min(10.0, round(r_val, 1))
    else:
        plex_rating = round(r_val * 2.0, 1)

    query = urllib.parse.urlencode({
        "key": rk,
        "identifier": "com.plexapp.plugins.library",
        "rating": plex_rating,
    })
    url = f"{b_url}/:/rate?{query}"
    headers = _make_headers(token=tok)

    try:
        _send_resilient_request(
            url,
            headers=headers,
            method="GET",
            data=b"",
            timeout=8,
            max_retries=1,
            base_url=b_url,
        )
        if plex_logger:
            plex_logger.info(f"Updated rating for track {rk} to {plex_rating} on Plex")
        return {
            "success": True,
            "rating_key": rk,
            "user_rating": plex_rating if plex_rating >= 0 else 0.0,
            "five_star_rating": round(plex_rating / 2.0, 1) if plex_rating >= 0 else 0.0,
        }
    except Exception as e:
        clean_err = str(e)
        if _is_transient_network_error(e):
            clean_err = f"Plex server at {b_url} unreachable. Please retry."
        return {"success": False, "error": clean_err, "rating_key": rk}


def get_rated_tracks(section_id=None, base_url=None, token=None):
    """
    Fetches all tracks in the Plex music library section that have a userRating >= 0.1.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    sec_id = section_id or get_config("PLEX_MUSIC_SECTION_ID", "2")
    url = f"{b_url}/library/sections/{sec_id}/search?type=10&userRating%3E=0.1"
    headers = _make_headers(token=tok)
    try:
        resp_bytes, _ = _send_resilient_request(url, headers=headers, method="GET", timeout=15, max_retries=2, base_url=b_url)
        data = json.loads(resp_bytes.decode("utf-8"))
        return data.get("MediaContainer", {}).get("Metadata", [])
    except Exception as e:
        if plex_logger:
            plex_logger.warning(f"Failed to fetch rated tracks from Plex: {e}")
        return []


def search_track(title, artist=None, section_id=None, base_url=None, token=None):
    """
    Searches for a track in Plex by title, matching against artist if supplied.
    """
    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    sec_id = section_id or get_config("PLEX_MUSIC_SECTION_ID", "2")
    q = urllib.parse.quote(title.strip())
    url = f"{b_url}/library/sections/{sec_id}/search?type=10&title={q}"
    headers = _make_headers(token=tok)
    try:
        resp_bytes, _ = _send_resilient_request(url, headers=headers, method="GET", timeout=10, max_retries=1, base_url=b_url)
        data = json.loads(resp_bytes.decode("utf-8"))
        tracks = data.get("MediaContainer", {}).get("Metadata", [])
        if not tracks:
            return None
        if not artist:
            return tracks[0]
        c_art = artist.strip().lower()
        for t in tracks:
            t_art = (t.get("grandparentTitle") or t.get("originalTitle") or "").strip().lower()
            if c_art in t_art or t_art in c_art:
                return t
        return None
    except Exception as e:
        if plex_logger:
            plex_logger.debug(f"Plex track search notice for '{title}': {e}")
        return None


# -----------------------------------------------------------------------------
# 7. Similar Artists Graph & Album Metadata Fast Ingestion
# -----------------------------------------------------------------------------

def sync_artist_similarity_and_albums(base_url=None, token=None, section_id=None, batch_size=200, max_workers=8, progress_cb=None):
    """
    Harvests Similar artist edges (type=8) and Album critic ratings/labels (type=9)
    from Plex Media Server without requiring a full 47k track resync.
    Populates artist_similarity and enriches tracks with album_critic_rating and studio in SQLite.
    Returns summary dict with count of edges and albums enriched.
    """
    import library_db

    b_url = (base_url or get_config("PLEX_URL", "") or "http://127.0.0.1:32400").rstrip("/")
    tok = token if token is not None else get_config("PLEX_TOKEN")
    sec_id = section_id or get_config("PLEX_MUSIC_SECTION_ID")
    if not sec_id:
        return {"success": False, "error": "No music section configured."}

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    headers = _make_headers(token=tok)

    # 1. Fetch all Artists (type=8)
    artist_url = f"{b_url}/library/sections/{sec_id}/all?type=8"
    req_art = urllib.request.Request(artist_url, headers=headers)
    with urllib.request.urlopen(req_art, timeout=15, context=ctx) as resp:
        art_meta = json.loads(resp.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
        art_keys = [str(m["ratingKey"]) for m in art_meta if m.get("ratingKey")]

    art_chunks = [art_keys[i : i + batch_size] for i in range(0, len(art_keys), batch_size)]
    similarity_pairs = []
    if progress_cb: progress_cb("plex_artists", 0, len(art_keys), 0, 0)

    def _fetch_artist_chunk(chunk):
        k_str = ",".join(chunk)
        u = f"{b_url}/library/metadata/{k_str}"
        r = urllib.request.Request(u, headers=headers)
        pairs = []
        try:
            with urllib.request.urlopen(r, timeout=20, context=ctx) as res:
                items = json.loads(res.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
                for item in items:
                    art_title = item.get("title")
                    if not art_title:
                        continue
                    for sim in item.get("Similar", []):
                        sim_name = sim.get("tag")
                        if sim_name and sim_name != art_title:
                            pairs.append((art_title, sim_name))
        except Exception:
            pass
        return pairs

    done_art = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_fetch_artist_chunk, ch): len(ch) for ch in art_chunks}
        for fut in as_completed(futures):
            similarity_pairs.extend(fut.result())
            done_art += futures[fut]
            if progress_cb: progress_cb("plex_artists", done_art, len(art_keys), len(similarity_pairs), 0)

    edges_stored = library_db.populate_artist_similarity(similarity_pairs)

    # 2. Fetch all Albums (type=9)
    album_url = f"{b_url}/library/sections/{sec_id}/all?type=9"
    req_alb = urllib.request.Request(album_url, headers=headers)
    with urllib.request.urlopen(req_alb, timeout=15, context=ctx) as resp:
        alb_meta = json.loads(resp.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
        alb_keys = [str(m["ratingKey"]) for m in alb_meta if m.get("ratingKey")]

    alb_chunks = [alb_keys[i : i + batch_size] for i in range(0, len(alb_keys), batch_size)]
    album_updates = []
    if progress_cb: progress_cb("plex_albums", 0, len(alb_keys), edges_stored, 0)

    def _fetch_album_chunk(chunk):
        k_str = ",".join(chunk)
        u = f"{b_url}/library/metadata/{k_str}"
        r = urllib.request.Request(u, headers=headers)
        updates = []
        try:
            with urllib.request.urlopen(r, timeout=20, context=ctx) as res:
                items = json.loads(res.read().decode("utf-8")).get("MediaContainer", {}).get("Metadata", [])
                for item in items:
                    alb_title = item.get("title")
                    art_title = item.get("parentTitle")
                    if not alb_title or not art_title:
                        continue
                    critic_r = None
                    if item.get("rating") is not None:
                        try:
                            critic_r = float(item["rating"])
                        except (ValueError, TypeError):
                            critic_r = None
                    studio = item.get("studio") or ""
                    orig_date = item.get("originallyAvailableAt") or ""
                    orig_year = None
                    if orig_date and len(orig_date) >= 4 and orig_date[:4].isdigit():
                        orig_year = int(orig_date[:4])
                    elif item.get("year"):
                        orig_year = int(item["year"])

                    formats = [f.get("tag") for f in item.get("Format", []) if f.get("tag")]
                    rel_format = formats[0] if formats else "Album"

                    updates.append({
                        "artist": art_title,
                        "album": alb_title,
                        "critic_rating": critic_r,
                        "studio": studio,
                        "original_year": orig_year,
                        "release_format": rel_format,
                    })
        except Exception:
            pass
        return updates

    done_alb = 0
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {pool.submit(_fetch_album_chunk, ch): len(ch) for ch in alb_chunks}
        for fut in as_completed(futures):
            album_updates.extend(fut.result())
            done_alb += futures[fut]
            if progress_cb: progress_cb("plex_albums", done_alb, len(alb_keys), edges_stored, len(album_updates))

    albums_updated = library_db.update_album_metadata_batch(album_updates)

    return {
        "success": True,
        "total_artists_checked": len(art_keys),
        "similarity_edges_harvested": edges_stored,
        "total_albums_checked": len(alb_keys),
        "albums_updated": albums_updated,
    }

# Playlist operations live in plex_playlists.py; re-exported here so `plex_client.<name>` keeps working.
# (Bottom import on purpose: plex_playlists imports this module for its helpers.)
from plex_playlists import (  # noqa: E402
    create_audio_playlist, delete_playlist, enforce_ai_roster_limit,
    get_playlist_items, list_ai_playlists, push_staged_playlist, rename_plex_playlist,
)
get_ai_playlists = list_ai_playlists
