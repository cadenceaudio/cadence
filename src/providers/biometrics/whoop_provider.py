#!/usr/bin/env python3
"""
WHOOP Biometric Provider for Cadence & Equilibrium (Phase 6 Ecosystem Extension).
Implements BaseBiometricProvider using WHOOP's Consumer Web API (OAuth 2.0 REST).
Standard library only: zero external dependencies.
"""
import time
from typing import Optional, Dict, Any, List
import config
from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics
import whoop_client


class WhoopBiometricProvider(BaseBiometricProvider):
    """
    Biometric provider implementation for WHOOP 4.0 / Consumer Web API v1.
    Provides recovery score, HRV RMSSD, resting heart rate, and day strain.
    """

    API_BASE = whoop_client.WHOOP_API_BASE
    AUTH_URL = whoop_client.WHOOP_AUTH_URL
    TOKEN_URL = whoop_client.WHOOP_TOKEN_URL

    def __init__(self, client: Optional[whoop_client.WhoopClient] = None):
        self._client = client or whoop_client.WhoopClient()

    @property
    def id(self) -> str:
        return "whoop"

    @property
    def display_name(self) -> str:
        return "WHOOP Strap (Web API)"

    @property
    def icon_name(self) -> str:
        return "figure.run.square.stack.fill"

    @property
    def color_hex(self) -> str:
        return "#FFDD00"

    def is_configured(self) -> bool:
        enabled = config.get_config("ENABLE_WHOOP", "false").lower() in ("true", "1", "yes")
        if not enabled:
            # Fall back to checking credentials directly if ENABLE_WHOOP is unset
            return bool(self._client.is_configured())
        return bool(self._client.is_configured())

    def _headers(self) -> Dict[str, str]:
        return self._client._headers()

    def _request(self, endpoint: str, timeout: float = 4.0) -> Optional[Dict[str, Any]]:
        return self._client.request(endpoint, timeout=timeout)

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        res = self._client.verify_credentials()
        return bool(res.get("valid"))

    def test_connection(self) -> Dict[str, Any]:
        """Probes WHOOP API to verify OAuth2 credentials and return connection metadata."""
        if not self._client.is_configured():
            return {
                "success": False,
                "valid": False,
                "error": "WHOOP Client ID and OAuth2 authorization required.",
            }
        t0 = time.monotonic()
        res = self._client.verify_credentials()
        latency_ms = int((time.monotonic() - t0) * 1000)

        if res.get("valid"):
            user_id = res.get("user_id") or ""
            email = res.get("email") or ""
            first_name = res.get("first_name") or ""
            ident = f"{first_name} ({email})" if first_name and email else (email or user_id or "Member")
            return {
                "success": True,
                "valid": True,
                "user_id": user_id,
                "email": email,
                "latency_ms": latency_ms,
                "message": f"Connected to WHOOP! {ident} ({latency_ms}ms)",
            }
        else:
            return {
                "success": False,
                "valid": False,
                "error": res.get("error") or "Invalid or expired WHOOP OAuth2 credentials.",
            }

    def get_latest_biometrics(self) -> Optional[StandardBiometrics]:
        """
        Fetches the latest recovery, cycle, and sleep records from WHOOP API
        and normalizes them into StandardBiometrics.
        """
        if not self.is_configured():
            return None

        # 1. Fetch latest recovery record: /developer/v2/recovery (fallback /recovery)
        rec_data = self._request("/developer/v2/recovery?limit=1") or self._request("/recovery?limit=1") or {}
        records = rec_data.get("records", []) if rec_data else []
        latest_rec = records[0] if records else {}
        score_obj = latest_rec.get("score", {})

        recovery_score = score_obj.get("recovery_score")  # 0.0 - 100.0 %
        resting_hr = score_obj.get("resting_heart_rate")
        hrv_rmssd = score_obj.get("hrv_rmssd_milli")

        # 2. Fetch latest cycle for day strain: /developer/v2/cycle (fallback /cycle)
        cycle_data = self._request("/developer/v2/cycle?limit=1") or self._request("/cycle?limit=1") or {}
        cycle_records = cycle_data.get("records", []) if cycle_data else []
        latest_cycle = cycle_records[0] if cycle_records else {}
        cycle_score = latest_cycle.get("score", {})
        day_strain = cycle_score.get("strain")  # 0.0 - 21.0

        # 3. Fetch latest sleep: /developer/v2/activity/sleep
        sleep_data = self._request("/developer/v2/activity/sleep?limit=1") or self._request("/activity/sleep?limit=1") or {}
        sleep_records = sleep_data.get("records", []) if sleep_data else []
        latest_sleep = sleep_records[0] if sleep_records else {}
        sleep_score = latest_sleep.get("score", {})
        stage_summ = sleep_score.get("stage_summary", {})
        sleep_hours = None
        if stage_summ.get("total_in_bed_time_milli") is not None:
            total_in_bed = stage_summ.get("total_in_bed_time_milli", 0)
            awake = stage_summ.get("total_awake_time_milli", 0)
            sleep_hours = max(0.0, float(total_in_bed - awake) / 3600000.0)

        # Heuristic target tempo based on recovery score
        tempo = 120
        circadian_phase = "flow"
        if recovery_score is not None:
            if recovery_score >= 67:
                tempo = 135
                circadian_phase = "momentum"
            elif recovery_score < 33:
                tempo = 105
                circadian_phase = "downtempo"

        return StandardBiometrics(
            recovery_score=float(recovery_score) if recovery_score is not None else None,
            sleep_hours=round(sleep_hours, 1) if sleep_hours is not None else None,
            resting_hr=float(resting_hr) if resting_hr is not None else None,
            hrv_rmssd=float(hrv_rmssd) if hrv_rmssd is not None else None,
            day_strain=float(day_strain) if day_strain is not None else None,
            circadian_phase=circadian_phase,
            target_tempo_bpm=tempo,
            provider="whoop",
            timestamp=str(latest_rec.get("created_at", "")),
            extra={
                "recovery": latest_rec,
                "cycle": latest_cycle,
                "sleep": latest_sleep,
            },
        )
