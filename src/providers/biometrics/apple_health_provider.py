#!/usr/bin/env python3
"""
Apple HealthKit Biometric Provider for Cadence.
Exposes the Apple Health / Shortcuts readiness CSV source (readiness.shortcut.csv).
Standard library only: zero external dependencies.
"""
from typing import Optional
from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics
import config
import readiness


class AppleHealthBiometricProvider(BaseBiometricProvider):
    """Biometrics provider for Apple HealthKit (iOS Shortcuts & Health Auto Export)."""

    @property
    def id(self) -> str:
        return "apple_health"

    @property
    def display_name(self) -> str:
        return "Apple HealthKit"

    @property
    def icon_name(self) -> str:
        return "heart.fill"

    @property
    def color_hex(self) -> str:
        return "#FF2D55"

    def is_configured(self) -> bool:
        enabled = config.get_config("ENABLE_APPLE_HEALTH", "true").lower() in ("true", "1", "yes")
        return enabled and readiness.has_apple_health_data()

    def is_healthy(self) -> bool:
        if not self.is_configured():
            return False
        ctx = readiness.resolve(order=["shortcut"])
        return bool(ctx and ctx.get("source_name") == "shortcut")

    def get_latest_biometrics(self) -> Optional[StandardBiometrics]:
        if not self.is_configured():
            return None
        ctx = readiness.resolve(order=["shortcut"])
        if not ctx or ctx.get("source_name") != "shortcut":
            return None

        tier = ctx.get("readiness", "normal")
        recovery_score = 88.0 if tier == "high" else (48.0 if tier == "recovery" else 72.0)

        return StandardBiometrics(
            recovery_score=recovery_score,
            sleep_hours=ctx.get("sleep_hours"),
            resting_hr=ctx.get("resting_hr"),
            hrv_rmssd=ctx.get("hrv"),
            day_strain=None,
            circadian_phase=ctx.get("circadian_phase", "flow"),
            provider="apple_health",
            timestamp="",
            extra=ctx,
        )
