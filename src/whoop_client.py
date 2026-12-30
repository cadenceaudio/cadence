#!/usr/bin/env python3
"""
Zero-Dependency WHOOP 4.0 Developer API v1 Client with OAuth 2.0 Authorization Code Flow
and Automatic Token Refresh on HTTP 401. Standard library only.
"""
import http.server
import json
import os
import re
import secrets
import ssl
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import date
from typing import Any, Dict, Optional, Tuple, List

import config

WHOOP_API_BASE = "https://api.prod.whoop.com/developer/v1"
WHOOP_AUTH_URL = "https://api.prod.whoop.com/oauth/oauth2/auth"
WHOOP_TOKEN_URL = "https://api.prod.whoop.com/oauth/oauth2/token"
WHOOP_DEFAULT_REDIRECT_URI = "https://localhost:8977/callback"
WHOOP_DEFAULT_SCOPES = "offline read:profile read:recovery read:cycles read:workout read:sleep"


class WhoopAuthError(RuntimeError):
    """Raised when WHOOP OAuth 2.0 authentication or token exchange fails."""


def get_whoop_config() -> Dict[str, str]:
    """Returns resolved WHOOP credentials."""
    cid = config.get_config("WHOOP_CLIENT_ID", "").strip()
    csecret = config.get_config("WHOOP_CLIENT_SECRET", "").strip()
    token = (
        config.get_config("WHOOP_OAUTH_ACCESS_TOKEN", "").strip()
        or config.get_config("WHOOP_ACCESS_TOKEN", "").strip()
        or config.get_config("WHOOP_API_TOKEN", "").strip()
    )
    refresh_tok = config.get_config("WHOOP_OAUTH_REFRESH_TOKEN", "").strip()
    ruri = config.get_config("WHOOP_REDIRECT_URI", WHOOP_DEFAULT_REDIRECT_URI).strip() or WHOOP_DEFAULT_REDIRECT_URI

    return {
        "client_id": cid,
        "client_secret": csecret,
        "access_token": token,
        "refresh_token": refresh_tok,
        "redirect_uri": ruri,
    }


def build_authorization_url(
    client_id: Optional[str] = None,
    redirect_uri: Optional[str] = None,
    state: Optional[str] = None,
    scope: str = WHOOP_DEFAULT_SCOPES,
) -> Tuple[str, str]:
    """Builds the WHOOP OAuth 2.0 authorization URL and returns (url, state)."""
    cfg = get_whoop_config()
    cid = (client_id or cfg.get("client_id") or "").strip()
    if not cid:
        raise WhoopAuthError("WHOOP_CLIENT_ID is required to build the OAuth2 authorization URL.")
    ruri = (redirect_uri or cfg.get("redirect_uri") or WHOOP_DEFAULT_REDIRECT_URI).strip()
    csrf_state = state or secrets.token_urlsafe(24)
    params = {
        "response_type": "code",
        "client_id": cid,
        "redirect_uri": ruri,
        "scope": scope,
        "state": csrf_state,
    }
    return f"{WHOOP_AUTH_URL}?{urllib.parse.urlencode(params)}", csrf_state


def _post_oauth_token(form_data: Dict[str, str], timeout: float = 20.0) -> Dict[str, Any]:
    """Executes POST to WHOOP OAuth2 token endpoint."""
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        WHOOP_TOKEN_URL,
        data=encoded,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "Cadence-Equilibrium/1.0 (macOS; Whoop-OAuth2)",
        },
        method="POST",
    )
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        err_body = ""
        try:
            err_body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        raise WhoopAuthError(f"WHOOP OAuth2 token endpoint HTTP {e.code}: {err_body}")
    except urllib.error.URLError as e:
        raise WhoopAuthError(f"Network error contacting WHOOP OAuth2 server: {e.reason}")


def _persist_oauth_tokens(
    token_data: Dict[str, Any],
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    redirect_uri: Optional[str] = None,
) -> None:
    """Atomically persists access_token and refresh_token to credentials.env."""
    access_token = (token_data.get("access_token") or "").strip()
    new_refresh_token = (token_data.get("refresh_token") or "").strip()
    if not access_token:
        raise WhoopAuthError(f"WHOOP OAuth2 response did not contain access_token: {token_data}")

    if client_id:
        config.set_env_variable("WHOOP_CLIENT_ID", client_id.strip())
    if client_secret:
        config.set_env_variable("WHOOP_CLIENT_SECRET", client_secret.strip())
    if redirect_uri:
        config.set_env_variable("WHOOP_REDIRECT_URI", redirect_uri.strip())

    config.set_env_variable("WHOOP_OAUTH_ACCESS_TOKEN", access_token)
    config.set_env_variable("WHOOP_ACCESS_TOKEN", access_token)
    config.set_env_variable("WHOOP_API_TOKEN", access_token)
    if new_refresh_token:
        config.set_env_variable("WHOOP_OAUTH_REFRESH_TOKEN", new_refresh_token)


def exchange_code_for_tokens(
    code: str,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    redirect_uri: Optional[str] = None,
) -> Dict[str, Any]:
    """Exchanges an authorization code for access_token + refresh_token."""
    cfg = get_whoop_config()
    cid = (client_id or cfg.get("client_id") or "").strip()
    csecret = (client_secret or cfg.get("client_secret") or "").strip()
    ruri = (redirect_uri or cfg.get("redirect_uri") or WHOOP_DEFAULT_REDIRECT_URI).strip()

    if not cid or not csecret:
        raise WhoopAuthError("WHOOP_CLIENT_ID and WHOOP_CLIENT_SECRET are required for code exchange.")

    payload = {
        "grant_type": "authorization_code",
        "code": code.strip(),
        "client_id": cid,
        "client_secret": csecret,
        "redirect_uri": ruri,
    }
    token_data = _post_oauth_token(payload)
    _persist_oauth_tokens(token_data, client_id=cid, client_secret=csecret, redirect_uri=ruri)
    return token_data


def refresh_oauth_tokens(
    refresh_token: Optional[str] = None,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
) -> Dict[str, Any]:
    """Refreshes an expired WHOOP OAuth2 access token using a refresh token."""
    cfg = get_whoop_config()
    rtok = (refresh_token or cfg.get("refresh_token") or "").strip()
    cid = (client_id or cfg.get("client_id") or "").strip()
    csecret = (client_secret or cfg.get("client_secret") or "").strip()

    if not rtok or not cid or not csecret:
        raise WhoopAuthError("Cannot refresh WHOOP token: missing refresh token, client ID, or client secret.")

    payload = {
        "grant_type": "refresh_token",
        "refresh_token": rtok,
        "client_id": cid,
        "client_secret": csecret,
        "scope": "offline",
    }
    token_data = _post_oauth_token(payload)
    _persist_oauth_tokens(token_data, client_id=cid, client_secret=csecret)
    return token_data


def start_local_oauth_server_and_login(
    host: str = "127.0.0.1",
    port: int = 8977,
    client_id: Optional[str] = None,
    client_secret: Optional[str] = None,
    redirect_uri: Optional[str] = None,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    """Starts local server, opens browser to auth URL, captures code, and exchanges tokens."""
    actual_ruri = redirect_uri or f"http://{host}:{port}/callback"
    auth_url, expected_state = build_authorization_url(client_id=client_id, redirect_uri=actual_ruri)
    captured = {"code": None, "state": None, "error": None}

    class _OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(parsed.query)
            captured["code"] = q.get("code", [None])[0]
            captured["state"] = q.get("state", [None])[0]
            captured["error"] = q.get("error", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = (
                "<html><body style='font-family:-apple-system,sans-serif;text-align:center;padding:50px;'>"
                "<h2>&#9989; WHOOP OAuth2 Connected!</h2><p>You can close this tab and return to Cadence.</p>"
                "</body></html>"
            ) if captured["code"] else (
                "<html><body style='font-family:-apple-system,sans-serif;text-align:center;padding:50px;'>"
                f"<h2>&#10060; Authorization Failed</h2><p>{captured['error'] or 'Missing code'}</p></body></html>"
            )
            self.wfile.write(msg.encode("utf-8"))

        def log_message(self, format, *args):
            pass

    server = http.server.HTTPServer((host, port), _OAuthCallbackHandler)
    server.timeout = timeout
    webbrowser.open(auth_url)

    while captured["code"] is None and captured["error"] is None:
        server.handle_request()
        if server.timeout <= 0:
            break

    server.server_close()
    if captured["error"]:
        raise WhoopAuthError(f"WHOOP OAuth2 error: {captured['error']}")
    if not captured["code"]:
        raise WhoopAuthError("Timed out waiting for WHOOP OAuth2 callback.")
    if captured["state"] != expected_state:
        raise WhoopAuthError("OAuth2 CSRF state mismatch.")

    return exchange_code_for_tokens(captured["code"], client_id=client_id, client_secret=client_secret, redirect_uri=actual_ruri)


class WhoopClient:
    """Standard-library WHOOP API v1 client with automatic 401 token refresh."""

    def __init__(
        self,
        token: Optional[str] = None,
        refresh_token: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
    ):
        cfg = get_whoop_config()
        self.token = (token or cfg.get("access_token") or "").strip()
        self.refresh_token = (refresh_token or cfg.get("refresh_token") or "").strip()
        self.client_id = (client_id or cfg.get("client_id") or "").strip()
        self.client_secret = (client_secret or cfg.get("client_secret") or "").strip()

    def _can_refresh_oauth(self) -> bool:
        return bool(self.refresh_token and self.client_id and self.client_secret)

    def is_configured(self) -> bool:
        return bool(self.token or self._can_refresh_oauth())

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
            "User-Agent": "Cadence-Equilibrium/1.0.0",
        }

    def request(self, endpoint: str, timeout: float = 4.0, retry_on_401: bool = True) -> Optional[Dict[str, Any]]:
        """Makes an authenticated GET request with automatic 401 token refresh."""
        if not self.token and self._can_refresh_oauth():
            try:
                ref = refresh_oauth_tokens(self.refresh_token, self.client_id, self.client_secret)
                self.token = ref.get("access_token", "")
                self.refresh_token = ref.get("refresh_token", self.refresh_token)
            except Exception:
                return None

        if not self.token:
            return None

        if endpoint.startswith("http://") or endpoint.startswith("https://"):
            full_url = endpoint
        elif endpoint.startswith("/developer/"):
            full_url = f"https://api.prod.whoop.com{endpoint}"
        else:
            full_url = f"{WHOOP_API_BASE}{endpoint}"

        req = urllib.request.Request(full_url, headers=self._headers(), method="GET")
        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                if resp.status == 200:
                    raw = resp.read()
                    return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as e:
            if e.code == 401 and retry_on_401 and self._can_refresh_oauth():
                try:
                    ref = refresh_oauth_tokens(self.refresh_token, self.client_id, self.client_secret)
                    self.token = ref.get("access_token", "")
                    self.refresh_token = ref.get("refresh_token", self.refresh_token)
                    return self.request(endpoint, timeout=timeout, retry_on_401=False)
                except Exception:
                    return None
            return None
        except Exception:
            return None
        return None

    def verify_credentials(self) -> Dict[str, Any]:
        """Probes /user/profile/basic to verify token validity and identity."""
        if not self.is_configured():
            return {"valid": False, "error": "WHOOP Client ID or tokens not configured."}
        data = self.request("/user/profile/basic", timeout=4.0)
        if data and ("user_id" in data or "email" in data):
            return {
                "valid": True,
                "user_id": str(data.get("user_id", "")),
                "email": str(data.get("email", "")),
                "first_name": str(data.get("first_name", "")),
                "last_name": str(data.get("last_name", "")),
            }
        return {"valid": False, "error": "Unable to verify WHOOP credentials."}

    def get_recovery(self, limit: int = 1) -> Optional[Dict[str, Any]]:
        return self.request(f"/developer/v2/recovery?limit={limit}")

    def get_cycle(self, limit: int = 1) -> Optional[Dict[str, Any]]:
        return self.request(f"/developer/v2/cycle?limit={limit}")

    def get_sleep(self, limit: int = 1) -> Optional[Dict[str, Any]]:
        return self.request(f"/developer/v2/activity/sleep?limit={limit}")

    def get_workout(self, limit: int = 1) -> Optional[Dict[str, Any]]:
        return self.request(f"/developer/v2/activity/workout?limit={limit}")

    def sync_to_disk(self, days: int = 14) -> Dict[str, Any]:
        """Pulls recovery, cycle, sleep, and profile; normalizes into whoop_telemetry.json."""
        if not self.is_configured():
            raise WhoopAuthError("WHOOP OAuth2 client is not configured.")

        profile = self.verify_credentials()
        rec_data = self.get_recovery(limit=days) or {}
        cycle_data = self.get_cycle(limit=days) or {}
        sleep_data = self.get_sleep(limit=days) or {}
        workout_data = self.get_workout(limit=days) or {}

        rec_records = rec_data.get("records", []) if isinstance(rec_data, dict) else []
        latest_rec = rec_records[0] if rec_records else {}
        rec_score = latest_rec.get("score", {}) or {}

        cycle_records = cycle_data.get("records", []) if isinstance(cycle_data, dict) else []
        latest_cycle = cycle_records[0] if cycle_records else {}
        cycle_score = latest_cycle.get("score", {}) or {}

        sleep_records = sleep_data.get("records", []) if isinstance(sleep_data, dict) else []
        latest_sleep = sleep_records[0] if sleep_records else {}
        sleep_score = latest_sleep.get("score", {}) or {}

        workout_records = workout_data.get("records", []) if isinstance(workout_data, dict) else []

        stage_summ = sleep_score.get("stage_summary", {}) or {}
        total_in_bed = stage_summ.get("total_in_bed_time_milli")
        total_awake = stage_summ.get("total_awake_time_milli", 0) or 0
        sleep_hours = None
        if total_in_bed is not None:
            sleep_hours = max(0.0, float(total_in_bed - total_awake) / 3600000.0)

        start_ts = latest_cycle.get("start") or latest_rec.get("created_at") or latest_sleep.get("start")
        day_val = start_ts.split("T")[0] if (start_ts and "T" in str(start_ts)) else date.today().isoformat()

        latest = {
            "day": day_val,
            "updated_at": latest_cycle.get("updated_at") or latest_rec.get("updated_at"),
            "recovery_score": rec_score.get("recovery_score"),
            "resting_heart_rate": rec_score.get("resting_heart_rate"),
            "hrv_rmssd_ms": round(float(rec_score["hrv_rmssd_milli"]), 1) if rec_score.get("hrv_rmssd_milli") is not None else None,
            "spo2_pct": round(float(rec_score["spo2_percentage"]), 1) if rec_score.get("spo2_percentage") is not None else None,
            "skin_temp_c": round(float(rec_score["skin_temp_celsius"]), 1) if rec_score.get("skin_temp_celsius") is not None else None,
            "day_strain": round(float(cycle_score["strain"]), 1) if cycle_score.get("strain") is not None else None,
            "average_heart_rate": cycle_score.get("average_heart_rate"),
            "max_heart_rate": cycle_score.get("max_heart_rate"),
            "kilojoules": round(float(cycle_score["kilojoule"]), 1) if cycle_score.get("kilojoule") is not None else None,
            "step_count": latest_cycle.get("step_count"),
            "sleep_performance_pct": sleep_score.get("sleep_performance_percentage"),
            "respiratory_rate": round(float(sleep_score["respiratory_rate"]), 2) if sleep_score.get("respiratory_rate") is not None else None,
            "total_sleep_hours": round(sleep_hours, 1) if sleep_hours is not None else None,
        }

        envelope = {
            "fetched_at": time.time(),
            "profile": profile,
            "latest": latest,
            "history": {
                "recovery": rec_records,
                "cycle": cycle_records,
                "sleep": sleep_records,
                "workout": workout_records,
            },
        }

        # Atomic write to target cache locations
        targets = [
            getattr(config, "WHOOP_TELEMETRY_FILE", None),
            getattr(config, "APP_SUPPORT_WHOOP_FILE", None),
            getattr(config, "CLOUD_WHOOP_FILE", None),
        ]
        for target in targets:
            if not target:
                continue
            try:
                parent_dir = os.path.dirname(target)
                os.makedirs(parent_dir, exist_ok=True)
                with tempfile.NamedTemporaryFile("w", dir=parent_dir, delete=False, encoding="utf-8") as tf:
                    json.dump(envelope, tf, indent=2)
                    temp_path = tf.name
                os.replace(temp_path, target)
            except Exception:
                pass

        return envelope
