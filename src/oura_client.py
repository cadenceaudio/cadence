#!/usr/bin/env python3
"""
Zero-Dependency Oura Cloud API v2 Client with Full OAuth2 Authorization Code Flow & Single-Use Refresh Token Rotation.
Interacts with Oura Cloud v2 endpoints using Python standard library (urllib.request, urllib.parse, http.server) only:
- OAuth2 Authorize: https://cloud.ouraring.com/oauth/authorize
- OAuth2 Token Exchange & Single-Use Refresh Rotation: POST https://api.ouraring.com/oauth/token
- GET /v2/usercollection/personal_info (Token verification)
- GET /v2/usercollection/daily_readiness
- GET /v2/usercollection/daily_sleep
- GET /v2/usercollection/sleep (Detailed nocturnal sleep periods & hypnogram staging)
- GET /v2/usercollection/daily_resilience
- GET /v2/usercollection/daily_stress (daytime stress/recovery minutes; optional)

Normalizes multi-endpoint metrics into a cohesive schema and caches to data/outputs/oura_telemetry.json.
Supports OAuth2 (Primary) and legacy Personal Access Tokens (PAT Fallback).
"""
from datetime import datetime, timezone, timedelta
import http.server
import json
import os
import secrets
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

import oura_activity

try:
    from config import (
        get_oura_token,
        get_oura_config,
        set_env_variable,
        OURA_DEFAULT_REDIRECT_URI,
        OURA_OAUTH_SCOPES,
        OURA_TELEMETRY_FILE,
        APP_SUPPORT_OURA_FILE,
        CLOUD_OURA_FILE,
        OUTPUTS_DIR,
        ENABLE_CLOUD_SYNC,
        log_app,
    )
except ImportError:
    from .config import (
        get_oura_token,
        get_oura_config,
        set_env_variable,
        OURA_DEFAULT_REDIRECT_URI,
        OURA_OAUTH_SCOPES,
        OURA_TELEMETRY_FILE,
        APP_SUPPORT_OURA_FILE,
        CLOUD_OURA_FILE,
        OUTPUTS_DIR,
        ENABLE_CLOUD_SYNC,
        log_app,
    )

try:
    from src.core.atomic_io import atomic_write_json, atomic_copy_to_icloud
except ImportError:
    try:
        from core.atomic_io import atomic_write_json, atomic_copy_to_icloud
    except ImportError:
        atomic_write_json = None
        atomic_copy_to_icloud = None

OURA_API_BASE = "https://api.ouraring.com/v2/usercollection"
OURA_AUTH_URL = "https://cloud.ouraring.com/oauth/authorize"
OURA_TOKEN_URL = "https://api.ouraring.com/oauth/token"


class OuraAuthError(RuntimeError):
    """Raised when Oura OAuth2 or PAT authentication fails."""


def build_authorization_url(
    client_id=None,
    redirect_uri=None,
    state=None,
    scope=OURA_OAUTH_SCOPES,
):
    """
    Builds the Oura OAuth2 authorization URL and returns (url, state).
    """
    cfg = get_oura_config()
    cid = (client_id or cfg.get("client_id") or "").strip()
    if not cid:
        raise OuraAuthError("OURA_CLIENT_ID is required to build the OAuth2 authorization URL.")
    ruri = (redirect_uri or cfg.get("redirect_uri") or OURA_DEFAULT_REDIRECT_URI).strip()
    csrf_state = state or secrets.token_urlsafe(24)
    params = {
        "response_type": "code",
        "client_id": cid,
        "redirect_uri": ruri,
        "scope": scope,
        "state": csrf_state,
    }
    return f"{OURA_AUTH_URL}?{urllib.parse.urlencode(params)}", csrf_state


def _post_oauth_token(form_data, timeout=20):
    """Executes POST https://api.ouraring.com/oauth/token with application/x-www-form-urlencoded."""
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        OURA_TOKEN_URL,
        data=encoded,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "Equilibrium/1.7 (macOS; Oura-OAuth2)",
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
        raise OuraAuthError(f"Oura OAuth2 token endpoint HTTP {e.code}: {err_body}")
    except urllib.error.URLError as e:
        raise OuraAuthError(f"Network error contacting Oura OAuth2 server: {e.reason}")


def _persist_oauth_tokens(token_data, client_id=None, client_secret=None, redirect_uri=None):
    """
    Atomically persists access_token and single-use refresh_token to credentials.env.
    """
    access_token = (token_data.get("access_token") or "").strip()
    new_refresh_token = (token_data.get("refresh_token") or "").strip()
    if not access_token:
        raise OuraAuthError(f"Oura OAuth2 response did not contain access_token: {token_data}")

    if client_id:
        set_env_variable("OURA_CLIENT_ID", client_id.strip())
    if client_secret:
        set_env_variable("OURA_CLIENT_SECRET", client_secret.strip())
    if redirect_uri:
        set_env_variable("OURA_REDIRECT_URI", redirect_uri.strip())

    set_env_variable("OURA_OAUTH_ACCESS_TOKEN", access_token)
    if new_refresh_token:
        set_env_variable("OURA_OAUTH_REFRESH_TOKEN", new_refresh_token)


def exchange_code_for_tokens(code, client_id=None, client_secret=None, redirect_uri=None):
    """
    Exchanges an OAuth2 authorization_code for access_token + refresh_token,
    and immediately persists both to credentials.env.
    """
    cfg = get_oura_config()
    cid = (client_id or cfg.get("client_id") or "").strip()
    csecret = (client_secret or cfg.get("client_secret") or "").strip()
    ruri = (redirect_uri or cfg.get("redirect_uri") or OURA_DEFAULT_REDIRECT_URI).strip()

    if not cid or not csecret:
        raise OuraAuthError("Missing OURA_CLIENT_ID or OURA_CLIENT_SECRET.")
    if not code or not code.strip():
        raise OuraAuthError("Authorization code is empty.")

    payload = {
        "grant_type": "authorization_code",
        "code": code.strip(),
        "redirect_uri": ruri,
        "client_id": cid,
        "client_secret": csecret,
    }
    token_data = _post_oauth_token(payload)
    _persist_oauth_tokens(token_data, client_id=cid, client_secret=csecret, redirect_uri=ruri)
    log_app("INFO", "Successfully exchanged OAuth2 authorization code for tokens", category="OURA")
    return token_data


def refresh_oauth_tokens(refresh_token=None, client_id=None, client_secret=None):
    """
    Exchanges a single-use Oura refresh_token for a new access_token and refresh_token,
    and persists both to credentials.env immediately.
    """
    cfg = get_oura_config()
    rtoken = (refresh_token or cfg.get("refresh_token") or "").strip()
    cid = (client_id or cfg.get("client_id") or "").strip()
    csecret = (client_secret or cfg.get("client_secret") or "").strip()

    if not rtoken or not cid or not csecret:
        raise OuraAuthError(
            "Cannot refresh Oura OAuth2 token: missing OURA_OAUTH_REFRESH_TOKEN, OURA_CLIENT_ID, or OURA_CLIENT_SECRET."
        )

    payload = {
        "grant_type": "refresh_token",
        "refresh_token": rtoken,
        "client_id": cid,
        "client_secret": csecret,
    }
    token_data = _post_oauth_token(payload)
    _persist_oauth_tokens(token_data, client_id=cid, client_secret=csecret)
    log_app("INFO", "Successfully refreshed single-use Oura OAuth2 tokens", category="OURA")
    return token_data


def start_local_oauth_server_and_login(
    client_id=None,
    client_secret=None,
    redirect_uri=OURA_DEFAULT_REDIRECT_URI,
    timeout_sec=180,
):
    """
    Starts a temporary localhost HTTP server on port 8976, opens the browser to Oura's
    OAuth2 authorize URL, captures ?code=..., and exchanges it for access + refresh tokens.
    """
    cfg = get_oura_config()
    cid = (client_id or cfg.get("client_id") or "").strip()
    csecret = (client_secret or cfg.get("client_secret") or "").strip()
    ruri = (redirect_uri or cfg.get("redirect_uri") or OURA_DEFAULT_REDIRECT_URI).strip()

    parsed_uri = urllib.parse.urlparse(ruri)
    host = parsed_uri.hostname or "localhost"
    port = parsed_uri.port or 8976

    auth_url, expected_state = build_authorization_url(client_id=cid, redirect_uri=ruri)
    captured = {"code": None, "error": None, "state": None}

    class _OAuthCallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/" or parsed.path == "":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = (
                    "<html><body style='font-family:-apple-system,sans-serif;text-align:center;padding:50px;'>"
                    "<h2>&#9889; Equilibrium Local Oura Bridge</h2>"
                    "<p>Status: Ready and waiting for Oura authorization callback.</p>"
                    "</body></html>"
                )
                self.wfile.write(html.encode("utf-8"))
                return

            qs = parsed.query
            params = urllib.parse.parse_qs(qs)
            captured["code"] = (params.get("code") or [None])[0]
            captured["error"] = (params.get("error") or [None])[0]
            captured["state"] = (params.get("state") or [None])[0]

            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            if captured["code"]:
                html = (
                    "<html><body style='font-family:-apple-system,sans-serif;text-align:center;padding:40px;'>"
                    "<h2>&#9989; Oura OAuth2 Connected!</h2>"
                    "<p>You may close this tab and return to Equilibrium.</p></body></html>"
                )
            else:
                html = (
                    "<html><body style='font-family:-apple-system,sans-serif;text-align:center;padding:40px;'>"
                    f"<h2>&#10060; Oura Authorization Failed</h2><p>{captured['error']}</p></body></html>"
                )
            self.wfile.write(html.encode("utf-8"))

        def log_message(self, format, *args):
            return

    server = http.server.HTTPServer((host, port), _OAuthCallbackHandler)
    server.timeout = timeout_sec
    webbrowser.open(auth_url)
    try:
        server.handle_request()
    finally:
        server.server_close()

    if captured["error"]:
        raise OuraAuthError(f"Oura authorization denied: {captured['error']}")
    if not captured["code"]:
        raise OuraAuthError("Timed out waiting for Oura OAuth2 callback.")
    if captured["state"] and captured["state"] != expected_state:
        raise OuraAuthError("OAuth2 CSRF state mismatch.")

    return exchange_code_for_tokens(
        code=captured["code"],
        client_id=cid,
        client_secret=csecret,
        redirect_uri=ruri,
    )


class OuraClient:
    def __init__(self, token=None, timeout=15, client_id=None, client_secret=None, refresh_token=None):
        cfg = get_oura_config()
        self.explicit_token = token
        self.token = token if token is not None else get_oura_token()
        self.client_id = (client_id or cfg.get("client_id") or "").strip()
        self.client_secret = (client_secret or cfg.get("client_secret") or "").strip()
        self.refresh_token = (refresh_token or cfg.get("refresh_token") or "").strip()
        self.timeout = timeout

    def _can_refresh_oauth(self):
        return bool(self.explicit_token is None and self.refresh_token and self.client_id and self.client_secret)

    def is_configured(self):
        """Returns True if an access token, PAT, or refreshable OAuth2 setup is present."""
        return bool((self.token and self.token.strip()) or self._can_refresh_oauth())

    def _request(self, endpoint, params=None, retry_on_401=True):
        """Makes an authenticated GET request to the Oura API using urllib.request with automatic 401 OAuth2 refresh."""
        if not (self.token and self.token.strip()) and self._can_refresh_oauth():
            refreshed = refresh_oauth_tokens(
                refresh_token=self.refresh_token,
                client_id=self.client_id,
                client_secret=self.client_secret,
            )
            self.token = refreshed.get("access_token", "")
            self.refresh_token = refreshed.get("refresh_token", self.refresh_token)

        if not (self.token and self.token.strip()):
            raise ValueError("Oura OAuth2 Token or Personal Access Token is not configured.")

        url = f"{OURA_API_BASE}/{endpoint.lstrip('/')}"
        if params:
            query = urllib.parse.urlencode(params)
            url = f"{url}?{query}"

        headers = {
            "Authorization": f"Bearer {self.token.strip()}",
            "User-Agent": "Equilibrium/1.7 (macOS; HealthKit-Oura-Fusion)",
            "Accept": "application/json",
        }

        req = urllib.request.Request(url, headers=headers, method="GET")
        ctx = ssl.create_default_context()

        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=ctx) as resp:
                data = resp.read()
                return json.loads(data.decode("utf-8"))
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")
            except Exception:
                pass
            if e.code == 401:
                if retry_on_401 and self._can_refresh_oauth():
                    try:
                        log_app("WARN", "Oura API returned 401 Unauthorized; attempting OAuth2 token refresh...", category="OURA")
                        refreshed = refresh_oauth_tokens(
                            refresh_token=self.refresh_token,
                            client_id=self.client_id,
                            client_secret=self.client_secret,
                        )
                        self.token = refreshed.get("access_token", "")
                        self.refresh_token = refreshed.get("refresh_token", self.refresh_token)
                        return self._request(endpoint, params=params, retry_on_401=False)
                    except Exception as refresh_err:
                        log_app("ERROR", f"Oura OAuth2 refresh failed: {refresh_err}", category="OURA")
                        raise PermissionError(f"Oura API 401 Unauthorized & OAuth2 refresh failed: {refresh_err}")
                log_app("ERROR", f"Oura API 401 Unauthorized: Invalid or expired token. {err_body}", category="OURA")
                raise PermissionError(f"Oura API 401 Unauthorized: Invalid or expired token. {err_body}")
            elif e.code == 429:
                raise RuntimeError(f"Oura API 429 Rate Limit Exceeded. {err_body}")
            else:
                raise RuntimeError(f"Oura API HTTP Error {e.code}: {e.reason}. {err_body}")
        except urllib.error.URLError as e:
            raise ConnectionError(f"Oura API Connection Error: {e.reason}")

    def get_personal_info(self):
        """
        Queries GET /v2/usercollection/personal_info.
        Returns a dict: {"age": 50, "weight_kg": 71.2, "weight_lbs": 157.0, "height_m": 1.78, "biological_sex": "male", "email": "..."}
        """
        if not self.is_configured():
            return {}
        try:
            info = self._request("personal_info")
            if not isinstance(info, dict):
                return {}
            w_kg = info.get("weight")
            w_lbs = round(float(w_kg) * 2.20462, 1) if w_kg and isinstance(w_kg, (int, float)) and w_kg > 0 else None
            return {
                "age": info.get("age"),
                "weight_kg": w_kg,
                "weight_lbs": w_lbs,
                "height_m": info.get("height"),
                "biological_sex": info.get("biological_sex"),
                "email": info.get("email"),
            }
        except Exception as e:
            sys.stderr.write(f"Warning: Failed querying Oura personal_info: {e}\n")
            return {}

    def verify_credentials(self):
        """
        Validates the configured token by querying /personal_info.
        Returns a dict: {"valid": True/False, "email": "...", "age": ..., "error": "..."}
        """
        if not self.is_configured():
            return {"valid": False, "error": "No Oura OAuth2 token or Personal Access Token configured"}
        try:
            info = self._request("personal_info")
            cfg = get_oura_config()
            auth_mode = "oauth2" if cfg.get("access_token") else "pat"
            log_app("INFO", f"Verified Oura credentials for {info.get('email')} (mode: {auth_mode})", category="OURA")
            return {
                "valid": True,
                "auth_mode": auth_mode,
                "email": info.get("email"),
                "age": info.get("age"),
                "biological_sex": info.get("biological_sex"),
            }
        except Exception as e:
            log_app("WARN", f"Oura credentials verification failed: {e}", category="OURA")
            return {"valid": False, "error": str(e)}

    def fetch_recent_telemetry(self, days=14):
        """
        Queries daily_readiness, daily_sleep, sleep (periods), daily_resilience,
        and personal_info for the given lookback window (default 14 days).
        Note: Oura v2 `/v2/usercollection/sleep` treats `end_date` exclusively,
        so we query through tomorrow (`now + 1 day`) to ensure today's wake-up
        sleep period (Night HRV, Lowest RHR, Sleep Architecture) is included.
        Returns normalized dictionary.
        """
        log_app("INFO", f"Fetching recent Oura telemetry ({days}-day window)...", category="OURA")
        now_utc = datetime.now(timezone.utc)
        end_date = (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")
        start_date = (now_utc - timedelta(days=days)).strftime("%Y-%m-%d")
        params = {"start_date": start_date, "end_date": end_date}

        readiness_resp = self._request("daily_readiness", params).get("data", [])
        sleep_scores_resp = self._request("daily_sleep", params).get("data", [])
        sleep_periods_resp = self._request("sleep", params).get("data", [])

        # daily_resilience is optional (Gen 3/4 rings with active membership)
        resilience_resp = []
        try:
            resilience_resp = self._request("daily_resilience", params).get("data", [])
        except Exception:
            pass

        # daily_spo2 is optional (Gen 3/4 rings with red/infrared pulse oximeter)
        spo2_resp = []
        try:
            spo2_resp = self._request("daily_spo2", params).get("data", [])
        except Exception:
            pass

        # daily_stress is optional (Gen 3/4 rings; daytime stress/recovery seconds + day_summary)
        stress_resp = []
        try:
            stress_resp = self._request("daily_stress", params).get("data", [])
        except Exception:
            pass

        act_resp, w_resp = oura_activity.fetch_activity_data(self, params)

        personal_info = {}
        try:
            personal_info = self.get_personal_info()
        except Exception:
            pass

        return self.normalize_telemetry(
            readiness_resp=readiness_resp,
            sleep_scores_resp=sleep_scores_resp,
            sleep_periods_resp=sleep_periods_resp,
            resilience_resp=resilience_resp,
            spo2_resp=spo2_resp,
            personal_info=personal_info,
            stress_resp=stress_resp,
            activity_resp=act_resp,
            workout_resp=w_resp,
        )

    def normalize_telemetry(self, readiness_resp, sleep_scores_resp, sleep_periods_resp, resilience_resp, spo2_resp=None, personal_info=None, stress_resp=None, activity_resp=None, workout_resp=None):
        """
        Normalizes and joins Oura v2 endpoint responses by date.
        Gracefully handles multi-ring accounts by deduplicating records per day,
        prioritizing scored sessions and complete hypnograms over empty/charger records.
        """
        days_map = {}

        # 1. Map Readiness (multi-ring safe)
        for r in readiness_resp:
            day = r.get("day")
            if not day:
                continue
            if day not in days_map:
                days_map[day] = {"day": day}
            existing_score = days_map[day].get("readiness_score")
            new_score = r.get("score")
            # If we already have a scored record and the new one has no score, keep existing
            if existing_score is not None and new_score is None:
                continue
            # If both have scores, pick the record with more contributors
            if existing_score is not None and new_score is not None:
                existing_contribs = len([v for v in (days_map[day].get("readiness_contributors") or {}).values() if v is not None])
                new_contribs = len([v for v in (r.get("contributors") or {}).values() if v is not None])
                if existing_contribs > new_contribs:
                    continue

            days_map[day]["readiness_score"] = new_score
            days_map[day]["temperature_deviation_c"] = r.get("temperature_deviation")
            days_map[day]["temperature_trend_deviation_c"] = r.get("temperature_trend_deviation")
            days_map[day]["readiness_contributors"] = r.get("contributors", {})

        # 2. Map Sleep Scores (multi-ring safe)
        for s in sleep_scores_resp:
            day = s.get("day")
            if not day:
                continue
            if day not in days_map:
                days_map[day] = {"day": day}
            existing_score = days_map[day].get("sleep_score")
            new_score = s.get("score")
            if existing_score is not None and new_score is None:
                continue
            if existing_score is not None and new_score is not None:
                existing_contribs = len([v for v in (days_map[day].get("sleep_contributors") or {}).values() if v is not None])
                new_contribs = len([v for v in (s.get("contributors") or {}).values() if v is not None])
                if existing_contribs > new_contribs:
                    continue

            days_map[day]["sleep_score"] = new_score
            days_map[day]["sleep_contributors"] = s.get("contributors", {})

        # 3. Map Detailed Sleep Periods (Hypnograms / Vitals)
        # Multi-ring priority: long_sleep > valid nocturnal HRV > total sleep duration
        sorted_sleep = sorted(
            sleep_periods_resp,
            key=lambda x: (
                1 if x.get("type") == "long_sleep" else 0,
                1 if x.get("average_hrv") is not None else 0,
                x.get("total_sleep_duration", 0) or 0
            )
        )
        for sp in sorted_sleep:
            day = sp.get("day")
            if not day:
                continue
            if day not in days_map:
                days_map[day] = {"day": day}

            tot_sec = sp.get("total_sleep_duration") or 0
            deep_sec = sp.get("deep_sleep_duration") or 0
            rem_sec = sp.get("rem_sleep_duration") or 0
            light_sec = sp.get("light_sleep_duration") or 0
            awake_sec = sp.get("awake_time") or 0
            latency_sec = sp.get("latency") or 0
            b_start = str(sp.get("bedtime_start") or "")
            b_end = str(sp.get("bedtime_end") or "")
            sleep_start = b_start[11:16] if len(b_start) >= 16 and "T" in b_start else None
            wake_time = b_end[11:16] if len(b_end) >= 16 and "T" in b_end else None

            days_map[day]["sleep_architecture"] = {
                "total_sleep_hours": round(tot_sec / 3600.0, 2) if tot_sec else 0.0,
                "deep_sleep_hours": round(deep_sec / 3600.0, 2) if deep_sec else 0.0,
                "rem_sleep_hours": round(rem_sec / 3600.0, 2) if rem_sec else 0.0,
                "light_sleep_hours": round(light_sec / 3600.0, 2) if light_sec else 0.0,
                "awake_minutes": round(awake_sec / 60.0, 1) if awake_sec else 0.0,
                "latency_minutes": round(latency_sec / 60.0, 1) if latency_sec else 0.0,
                "efficiency_pct": sp.get("efficiency"),
                "restless_periods": sp.get("restless_periods"),
                "sleep_start": sleep_start,
                "wake_time": wake_time,
            }
            days_map[day]["hrv_rmssd_ms"] = sp.get("average_hrv")
            days_map[day]["lowest_heart_rate_bpm"] = sp.get("lowest_heart_rate")
            days_map[day]["average_heart_rate_bpm"] = sp.get("average_heart_rate")
            days_map[day]["respiratory_rate_brpm"] = sp.get("average_breath")

        # 4. Map Daily Resilience (multi-ring safe)
        for res in resilience_resp:
            day = res.get("day")
            if not day or day not in days_map:
                continue
            existing_lvl = days_map[day].get("resilience_level")
            new_lvl = res.get("level")
            if existing_lvl and not new_lvl:
                continue
            days_map[day]["resilience_level"] = new_lvl
            days_map[day]["resilience_contributors"] = res.get("contributors", {})

        # 4b. Map Daily Stress (daytime; seconds -> minutes, nullable)
        for st in (stress_resp or []):
            day = st.get("day")
            if not day:
                continue
            high, rec = st.get("stress_high"), st.get("recovery_high")
            if not st.get("day_summary") and not high and not rec:
                continue  # 0/0 with no summary = not worn / not yet scored: leave unrecorded
            if day not in days_map:
                days_map[day] = {"day": day}
            days_map[day]["stress_high_min"] = round(high / 60) if isinstance(high, (int, float)) else None
            days_map[day]["recovery_high_min"] = round(rec / 60) if isinstance(rec, (int, float)) else None
            days_map[day]["stress_summary"] = st.get("day_summary")

        # 5. Map Daily SpO2 (nocturnal average)
        for sp in (spo2_resp or []):
            day = sp.get("day")
            if not day:
                continue
            if day not in days_map:
                days_map[day] = {"day": day}
            spo2_dict = sp.get("spo2_percentage") or {}
            avg_spo2 = spo2_dict.get("average") if isinstance(spo2_dict, dict) else None
            if avg_spo2 is not None:
                days_map[day]["spo2_pct"] = round(float(avg_spo2), 1)

        # 6. Map Activity & Workouts (exercise minutes & sessions)
        oura_activity.merge_activity_into_days(days_map, activity_resp, workout_resp)

        # Convert to chronological list
        sorted_days = sorted(days_map.keys())
        history = [days_map[d] for d in sorted_days]

        latest = dict(history[-1]) if history else {}

        # If the latest day entry has partial data (e.g. readiness/sleep score synced
        # or new UTC day started, but detailed overnight sleep period fields are still missing),
        # fall back to the most recent history entry that has valid overnight sleep vitals.
        if latest:
            overnight_keys = ("hrv_rmssd_ms", "lowest_heart_rate_bpm", "average_heart_rate_bpm", "respiratory_rate_brpm", "sleep_architecture", "spo2_pct")
            if any(latest.get(k) is None for k in ("hrv_rmssd_ms", "lowest_heart_rate_bpm", "sleep_architecture")):
                for prev in reversed(history[:-1]):
                    if prev.get("hrv_rmssd_ms") is not None or prev.get("sleep_architecture") is not None:
                        for k in overnight_keys:
                            if latest.get(k) is None and prev.get(k) is not None:
                                latest[k] = prev[k]
                        latest["overnight_source_date"] = prev.get("day")
                        break

        # Stress is a daily total: today's may not exist yet, so fall back to the newest day that
        # has one and record which day it is for ("stress_day").
        if latest:
            for entry in reversed(history):
                if entry.get("stress_summary") or entry.get("stress_high_min") is not None:
                    for k in ("stress_summary", "stress_high_min", "recovery_high_min"):
                        latest[k] = entry.get(k)
                    latest["stress_day"] = entry.get("day")
                    break

        # Compute 7-day rolling baselines
        history_7d = history[-7:] if len(history) >= 7 else history
        averages_7d = oura_activity.compute_7d_baselines(history_7d)

        return {
            "source": "oura_v2",
            "last_updated": datetime.now(timezone.utc).isoformat(),
            "personal_info": personal_info or {},
            "latest": latest,
            "averages_7d": averages_7d,
            "history": history,
        }

    def sync_to_disk(self, days=14):
        """Fetches recent telemetry and saves to local Application Support, outputs, and cloud sync directory atomically."""
        payload = self.fetch_recent_telemetry(days=days)

        # 1. Primary write: Local Application Support
        try:
            if atomic_write_json:
                atomic_write_json(APP_SUPPORT_OURA_FILE, payload)
            else:
                os.makedirs(os.path.dirname(APP_SUPPORT_OURA_FILE), exist_ok=True)
                with open(APP_SUPPORT_OURA_FILE, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
        except Exception as e:
            sys.stderr.write(f"Warning: Failed writing to primary Application Support {APP_SUPPORT_OURA_FILE}: {e}\n")

        # 2. Local workspace mirror
        try:
            if atomic_write_json:
                atomic_write_json(OURA_TELEMETRY_FILE, payload)
            else:
                os.makedirs(os.path.dirname(OURA_TELEMETRY_FILE), exist_ok=True)
                with open(OURA_TELEMETRY_FILE, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=2)
        except Exception:
            pass

        # 3. Opportunistic iCloud mirror (for Plex Pulse & mobile shortcuts)
        if ENABLE_CLOUD_SYNC and CLOUD_OURA_FILE:
            try:
                if atomic_copy_to_icloud and os.path.exists(OURA_TELEMETRY_FILE):
                    atomic_copy_to_icloud(OURA_TELEMETRY_FILE, CLOUD_OURA_FILE)
                elif atomic_write_json:
                    atomic_write_json(CLOUD_OURA_FILE, payload)
                else:
                    os.makedirs(os.path.dirname(CLOUD_OURA_FILE), exist_ok=True)
                    with open(CLOUD_OURA_FILE, "w", encoding="utf-8") as f:
                        json.dump(payload, f, indent=2)
            except Exception as e:
                sys.stderr.write(f"Warning: Cloud sync for oura_telemetry.json failed: {e}\n")

        readiness_score = payload.get("readiness", {}).get("score", "--")
        sleep_score = payload.get("sleep", {}).get("score", "--")
        log_app("INFO", f"Oura telemetry synced to disk (Readiness: {readiness_score}, Sleep: {sleep_score})", category="OURA")

        return payload


def load_oura_telemetry():
    """Loads oura_telemetry.json from Application Support first, then workspace, then iCloud."""
    candidates = [APP_SUPPORT_OURA_FILE, OURA_TELEMETRY_FILE, CLOUD_OURA_FILE]
    best_file = None
    best_mtime = -1.0
    for p in candidates:
        if p and os.path.exists(p):
            try:
                mt = os.path.getmtime(p)
                if mt > best_mtime:
                    best_mtime = mt
                    best_file = p
            except Exception:
                pass

    if best_file:
        try:
            with open(best_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                latest = data.get("latest")
                history = data.get("history")
                if isinstance(latest, dict) and isinstance(history, list) and history:
                    overnight_keys = ("hrv_rmssd_ms", "lowest_heart_rate_bpm", "average_heart_rate_bpm", "respiratory_rate_brpm", "sleep_architecture", "spo2_pct")
                    if any(latest.get(k) is None for k in ("hrv_rmssd_ms", "lowest_heart_rate_bpm", "sleep_architecture")):
                        for prev in reversed(history):
                            if prev.get("hrv_rmssd_ms") is not None or prev.get("sleep_architecture") is not None:
                                for k in overnight_keys:
                                    if latest.get(k) is None and prev.get(k) is not None:
                                        latest[k] = prev[k]
                                if not latest.get("overnight_source_date"):
                                    latest["overnight_source_date"] = prev.get("day")
                                break
            return data
        except Exception:
            pass
    return None


if __name__ == "__main__":
    client = OuraClient()
    if len(sys.argv) > 1 and sys.argv[1] == "--verify":
        res = client.verify_credentials()
        print(json.dumps(res, indent=2))
        sys.exit(0 if res.get("valid") else 1)

    if not client.is_configured():
        print("Error: Oura OAuth2 or Personal Access Token is not configured in credentials.env")
        sys.exit(1)

    print("Syncing Oura Cloud v2 telemetry...")
    result = client.sync_to_disk(days=14)
    latest = result.get("latest", {})
    print(f"Success! Latest day: {latest.get('day')}")
    print(f"Readiness Score: {latest.get('readiness_score')}/100")
    print(f"Sleep Score:     {latest.get('sleep_score')}/100")
    print(f"Nocturnal HRV:   {latest.get('hrv_rmssd_ms')} ms (rMSSD)")
    print(f"Lowest HR:       {latest.get('lowest_heart_rate_bpm')} bpm")
    print(f"Temp Deviation:  {latest.get('temperature_deviation_c')} °C")
