#!/usr/bin/env python3
"""
Biometric Provider Registry for Cadence.
Delivers unified biometric provider capability envelopes and health status.
Standard library only: zero external dependencies.
"""
from typing import Dict, List, Optional, Any
from core import edition
from providers.biometrics.base import BaseBiometricProvider
from providers.biometrics.apple_health_provider import AppleHealthBiometricProvider
from providers.biometrics.oura_provider import OuraBiometricProvider
from providers.biometrics.whoop_provider import WhoopBiometricProvider
try:
    from providers.biometrics.equilibrium_provider import EquilibriumBiometricProvider
except ImportError:
    EquilibriumBiometricProvider = None  # type: ignore[assignment,misc]
from providers.biometrics.readiness_csv_provider import ReadinessCsvProvider


class BiometricProviderRegistry:
    """Central registry and dispatch coordinator for all biometric providers."""

    def __init__(self):
        self._providers: Dict[str, BaseBiometricProvider] = {}
        # Register decoupled biometric providers (Apple Health, Oura Ring, WHOOP)
        self.register(AppleHealthBiometricProvider())
        self.register(OuraBiometricProvider())
        self.register(WhoopBiometricProvider())
        if EquilibriumBiometricProvider is not None and not edition.is_public_edition():
            self.register(EquilibriumBiometricProvider())
        self.register(ReadinessCsvProvider())

    def register(self, provider: BaseBiometricProvider):
        """Registers a provider instance."""
        self._providers[provider.id] = provider

    def get(self, provider_id: str) -> Optional[BaseBiometricProvider]:
        """Retrieves a provider by id."""
        return self._providers.get(provider_id)

    def all_providers(self) -> List[BaseBiometricProvider]:
        """Returns all registered providers."""
        return list(self._providers.values())

    def configured_providers(self) -> List[BaseBiometricProvider]:
        """Returns providers whose credentials/configurations are present."""
        return [p for p in self._providers.values() if p.is_configured()]

    def active_providers(self) -> List[BaseBiometricProvider]:
        """Returns providers that are configured AND healthy/reachable."""
        return [p for p in self.configured_providers() if p.is_healthy()]

    def get_capabilities(self) -> Dict[str, Any]:
        """
        Delivers the comprehensive capabilities envelope consumed by the macOS companion
        and CLI --status for dynamic UI conditioning.
        """
        providers_status = {}
        for pid, p in self._providers.items():
            providers_status[pid] = p.get_capabilities()

        configured = [pid for pid, status in providers_status.items() if status.get("configured")]
        active = [pid for pid, status in providers_status.items() if status.get("healthy")]

        return {
            "providers": providers_status,
            "configured_provider_ids": configured,
            "active_provider_ids": active,
            "total_registered": len(self._providers),
            "total_configured": len(configured),
            "total_active": len(active),
            "has_biometrics": len(active) > 0,
        }


_GLOBAL_REGISTRY: Optional[BiometricProviderRegistry] = None


def get_biometric_registry() -> BiometricProviderRegistry:
    """Returns singleton BiometricProviderRegistry instance."""
    global _GLOBAL_REGISTRY
    if _GLOBAL_REGISTRY is None:
        _GLOBAL_REGISTRY = BiometricProviderRegistry()
    return _GLOBAL_REGISTRY
