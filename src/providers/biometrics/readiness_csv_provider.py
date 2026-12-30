#!/usr/bin/env python3
"""
Readiness CSV biometric provider for Cadence.
Reads `readiness.<source>.csv` files from the user's readiness folder (see readiness.py).
Standard library only: zero external dependencies.
"""
from typing import Any, Dict, Optional

import readiness
from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics


class ReadinessCsvProvider(BaseBiometricProvider):
    """Daily readiness written by Equilibrium, an Apple Shortcut, or any script that appends CSV rows."""

    @property
    def id(self) -> str:
        return "readiness_csv"

    @property
    def display_name(self) -> str:
        return "Readiness Files (CSV)"

    @property
    def icon_name(self) -> str:
        return "doc.text.fill"

    def is_configured(self) -> bool:
        return bool(readiness.discover_sources(readiness.readiness_folder()))

    def is_healthy(self) -> bool:
        return readiness.resolve() is not None

    def get_capabilities(self) -> Dict[str, Any]:
        caps = super().get_capabilities()
        ctx = readiness.resolve()
        caps.update({
            "has_hrv": False,
            "folder": readiness.readiness_folder(),
            "status": readiness.describe(ctx),
            "sources": (ctx or {}).get("sources_found")
            or readiness.ordered_sources(readiness.discover_sources(readiness.readiness_folder())),
        })
        return caps

    def get_latest_biometrics(self) -> Optional[StandardBiometrics]:
        ctx = readiness.resolve()
        if not ctx:
            return None
        return StandardBiometrics(
            recovery_score=ctx["readiness_score"],
            sleep_hours=ctx["sleep_hours"],
            provider=self.id,
            extra={k: ctx[k] for k in ("source_name", "source_age_days", "is_fallback", "trained_today", "days_since_trained", "last_trained_date", "sleep_start", "wake_time") if k in ctx},
        )
