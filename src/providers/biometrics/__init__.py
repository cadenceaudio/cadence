"""Biometrics provider package for Cadence and Equilibrium."""
from providers.biometrics.base import BaseBiometricProvider, StandardBiometrics
from providers.biometrics.apple_health_provider import AppleHealthBiometricProvider
from providers.biometrics.oura_provider import OuraBiometricProvider
try:
    from providers.biometrics.equilibrium_provider import EquilibriumBiometricProvider
except ImportError:
    EquilibriumBiometricProvider = None  # type: ignore[assignment,misc]
from providers.biometrics.whoop_provider import WhoopBiometricProvider
from providers.biometrics.registry import BiometricProviderRegistry, get_biometric_registry

__all__ = [
    "BaseBiometricProvider",
    "StandardBiometrics",
    "AppleHealthBiometricProvider",
    "OuraBiometricProvider",
    "EquilibriumBiometricProvider",
    "WhoopBiometricProvider",
    "BiometricProviderRegistry",
    "get_biometric_registry",
]
