"""Configuration and Secure Secret Management package for Starlight Steward."""

from __future__ import annotations

from starlight_steward.config.secrets import (
    InvalidSecretNameError,
    SecretBackendUnavailableError,
    SecretManagementError,
    SecretManagerClient,
    SecretMetadata,
    SecretNotFoundError,
    build_secret_client,
    describe_credential_posture,
    is_placeholder_secret,
    validate_secret_name,
)
from starlight_steward.config.settings import (
    EnvironmentName,
    LogLevel,
    SecretBackend,
    Settings,
    get_settings,
    reset_settings_cache,
)

__all__ = [
    "EnvironmentName",
    "InvalidSecretNameError",
    "LogLevel",
    "SecretBackend",
    "SecretBackendUnavailableError",
    "SecretManagementError",
    "SecretManagerClient",
    "SecretMetadata",
    "SecretNotFoundError",
    "Settings",
    "build_secret_client",
    "describe_credential_posture",
    "get_settings",
    "is_placeholder_secret",
    "reset_settings_cache",
    "validate_secret_name",
]
