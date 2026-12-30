#!/usr/bin/env python3
"""
Base classes and contracts for pluggable biometric providers in Cadence / Equilibrium.
Standard library only: zero external dependencies.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, Dict, Any


@dataclass
class StandardBiometrics:
    """Standardized biometric snapshot for circadian scaling and playlist generation."""
    recovery_score: Optional[float] = None       # 0.0 - 100.0 (e.g. WHOOP recovery %, Apple Health readiness)
    sleep_hours: Optional[float] = None          # Total sleep duration in hours
    resting_hr: Optional[float] = None           # Resting heart rate in bpm
    hrv_rmssd: Optional[float] = None            # HRV in milliseconds
    day_strain: Optional[float] = None           # 0.0 - 21.0 (WHOOP strain scale)
    circadian_phase: str = "flow"                # "ignition", "flow", "momentum", "downtempo", "ambient"
    target_tempo_bpm: int = 120                  # Scaled target tempo
    provider: str = ""
    timestamp: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "recovery_score": self.recovery_score,
            "sleep_hours": self.sleep_hours,
            "resting_hr": self.resting_hr,
            "hrv_rmssd": self.hrv_rmssd,
            "day_strain": self.day_strain,
            "circadian_phase": self.circadian_phase,
            "target_tempo_bpm": self.target_tempo_bpm,
            "provider": self.provider,
            "timestamp": self.timestamp,
            "extra": self.extra,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "StandardBiometrics":
        return cls(
            recovery_score=float(data["recovery_score"]) if data.get("recovery_score") is not None else None,
            sleep_hours=float(data["sleep_hours"]) if data.get("sleep_hours") is not None else None,
            resting_hr=float(data["resting_hr"]) if data.get("resting_hr") is not None else None,
            hrv_rmssd=float(data["hrv_rmssd"]) if data.get("hrv_rmssd") is not None else None,
            day_strain=float(data["day_strain"]) if data.get("day_strain") is not None else None,
            circadian_phase=str(data.get("circadian_phase", "flow")),
            target_tempo_bpm=int(data.get("target_tempo_bpm", 120)),
            provider=str(data.get("provider", "")),
            timestamp=str(data.get("timestamp", "")),
            extra=data.get("extra") or {},
        )


class BaseBiometricProvider(ABC):
    """Abstract base class for pluggable health and biometric telemetry providers."""

    @property
    @abstractmethod
    def id(self) -> str:
        """Unique identifier (e.g. 'equilibrium', 'whoop', 'apple_health')."""
        pass

    @property
    @abstractmethod
    def display_name(self) -> str:
        """Human-readable display name."""
        pass

    @property
    def icon_name(self) -> str:
        return "heart.fill"

    @property
    def color_hex(self) -> str:
        return "#FF2D55"

    @abstractmethod
    def is_configured(self) -> bool:
        """Returns True if provider credentials or local bridge paths are configured."""
        pass

    @abstractmethod
    def is_healthy(self) -> bool:
        """Returns True if provider data is fresh and reachable."""
        pass

    def get_capabilities(self) -> Dict[str, Any]:
        """Delivers capability envelope for companion UI conditioning."""
        return {
            "id": self.id,
            "display_name": self.display_name,
            "configured": self.is_configured(),
            "healthy": self.is_healthy(),
            "has_recovery_score": True,
            "has_sleep_metrics": True,
            "has_hrv": True,
            "icon": self.icon_name,
            "color_hex": self.color_hex,
        }

    @abstractmethod
    def get_latest_biometrics(self) -> Optional[StandardBiometrics]:
        """Fetches latest biometric reading for pacing calculation."""
        pass
