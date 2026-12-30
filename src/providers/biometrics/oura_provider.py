#!/usr/bin/env python3
"""
Oura Ring v2 Biometric Provider for Cadence.
Ingests Oura Readiness Score, nocturnal rMSSD HRV, sleep staging, and skin temperature deviation.
Uses the shared Oura Cloud API v2 OAuth2 & PAT client (src/oura_client.py).
Standard library only: zero external dependencies.
"""
import time
from typing import Any, Dict, Optional
from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics
import config
import oura_client
import oura_telemetry


class OuraBiometricProvider(BaseBiometricProvider):
    """Biometrics provider for Oura Ring v2 (Cloud REST API OAuth2 / PAT, local telemetry file)."""

    @property
    def id(self) -> str:
        return "oura"

    @property
    def display_name(self) -> str:
        return "Oura Ring v2"

    @property
    def icon_name(self) -> str:
        return "circle.circle.fill"

    @property
    def color_hex(self) -> str:
        return "#00C7BE"

    def is_configured(self) -> bool:
        enabled = config.get_config("ENABLE_OURA", "true").lower() in ("true", "1", "yes")
        if not enabled:
            return False
        client = oura_client.OuraClient()
        if client.is_configured():
            return True
        return bool(oura_telemetry.load_oura_telemetry())

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        if oura_telemetry.load_oura_telemetry():
            return True
        client = oura_client.OuraClient()
        return client.is_configured()

    def test_connection(self, token: Optional[str] = None) -> Dict[str, Any]:
        """Verify Oura OAuth2 or Personal Access Token against Oura Cloud API v2."""
        clean_token = token.strip() if token else None
        if clean_token:
            try:
                config.set_env_variable("OURA_PERSONAL_ACCESS_TOKEN", clean_token)
                config.set_env_variable("OURA_API_TOKEN", clean_token)
            except Exception:
                pass

        client = oura_client.OuraClient(token=clean_token if clean_token else None)
        if not client.is_configured():
            return {
                "success": False,
                "valid": False,
                "error": "Authorize with Oura OAuth2 or enter a Personal Access Token first.",
            }

        t0 = time.monotonic()
        res = client.verify_credentials()
        latency_ms = int((time.monotonic() - t0) * 1000)

        if res.get("valid"):
            email = (res.get("email") or "").strip()
            auth_mode = res.get("auth_mode", "oauth2")
            mode_label = "OAuth2" if auth_mode == "oauth2" else "PAT"
            ident = email if email else "Oura Member"
            # Sync telemetry immediately on successful verification
            try:
                client.sync_to_disk(days=14)
            except Exception:
                pass
            return {
                "success": True,
                "valid": True,
                "auth_mode": auth_mode,
                "email": email,
                "user_id": ident,
                "latency_ms": latency_ms,
                "message": f"Connected to Oura ({mode_label})! {ident} ({latency_ms}ms)",
            }
        else:
            return {
                "success": False,
                "valid": False,
                "error": res.get("error") or "Invalid or expired Oura credentials.",
            }

    def get_latest_biometrics(self) -> Optional[StandardBiometrics]:
        if not self.is_configured():
            return None
        oura = oura_telemetry.load_oura_telemetry() or {}
        score = oura.get("readiness_score")
        recovery_score = float(score) if score is not None else 75.0

        return StandardBiometrics(
            recovery_score=recovery_score,
            sleep_hours=oura.get("total_sleep_hours"),
            resting_hr=oura.get("lowest_heart_rate_bpm"),
            hrv_rmssd=oura.get("hrv_rmssd_ms"),
            day_strain=None,
            circadian_phase="flow",
            provider="oura",
            timestamp="",
            extra=oura,
        )
