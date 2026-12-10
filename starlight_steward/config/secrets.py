"""Secure Secret Management for Starlight Steward.

Provides ``SecretManagerClient`` which resolves secrets from Google Cloud Secret
Manager (``projects/{project}/secrets/{name}/versions/latest``) with in-memory
TTL caching when ``ENABLE_CLOUD_SECRET_MANAGER=true``, gracefully falling back
to process environment variables locally.

All secret material is wrapped in ``pydantic.SecretStr`` and every class defines
a safe ``__repr__`` so secrets never appear in structured logs or tracebacks.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict, SecretStr

from starlight_steward.logging import get_logger

if TYPE_CHECKING:
    from starlight_steward.config.settings import Settings

_LOGGER = get_logger(__name__)

_SECRET_NAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_-]{1,127}$")
_PLACEHOLDER_PREFIXES: tuple[str, ...] = (
    "REPLACE_WITH_",
    "YOUR_",
    "YOUR-",
    "CHANGEME",
    "TODO_",
)


class SecretManagementError(RuntimeError):
    """Base error for Starlight Steward secret resolution failures."""


class InvalidSecretNameError(SecretManagementError):
    """Raised when a secret identifier fails strict format validation."""


class SecretNotFoundError(SecretManagementError):
    """Raised when a requested secret cannot be found or holds only a placeholder."""


class SecretBackendUnavailableError(SecretManagementError):
    """Raised when an optional secret backend dependency is not installed."""


class SecretMetadata(BaseModel):
    """Non-sensitive audit metadata for a resolved secret (never holds secret material)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    backend: str
    version: str
    fetched_at: datetime
    cached: bool


def validate_secret_name(name: str) -> str:
    """Validate secret names against strict safe-identifier rules."""
    cleaned = name.strip()
    if not _SECRET_NAME_PATTERN.match(cleaned):
        msg = (
            f"Invalid secret name {name!r}: must start with a letter and contain "
            "2-128 alphanumeric, underscore, or hyphen characters."
        )
        raise InvalidSecretNameError(msg)
    return cleaned


def is_placeholder_secret(raw: str) -> bool:
    """Return True if ``raw`` is blank or matches a known template placeholder."""
    upper = raw.strip().upper()
    if not upper:
        return True
    return any(upper.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES)


@dataclass(frozen=True)
class _CacheEntry:
    value: SecretStr
    metadata: SecretMetadata
    expires_at_monotonic: float

    def __repr__(self) -> str:
        return (
            f"_CacheEntry(name={self.metadata.name!r}, backend={self.metadata.backend!r}, "
            f"version={self.metadata.version!r}, value='[REDACTED]')"
        )


class SecretManagerClient:
    """Resolving client for Google Cloud Secret Manager with local env fallback and TTL cache.

    When ``enable_cloud_secret_manager=True`` and ``project_id`` is set, secrets are
    fetched from ``projects/{project}/secrets/{name}/versions/{version}`` (defaulting
    to ``latest``). If GCP Secret Manager is disabled, unavailable, or missing the
    requested secret (and ``allow_env_fallback=True``), resolution gracefully falls
    back to process environment variables.
    """

    def __init__(
        self,
        *,
        project_id: str | None = None,
        enable_cloud_secret_manager: bool = False,
        ttl_seconds: int = 300,
        allow_env_fallback: bool = True,
        reject_placeholders: bool = True,
        environ: Mapping[str, str] | None = None,
        gcp_client: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._project_id = (project_id or "").strip() or None
        self._enable_cloud_secret_manager = enable_cloud_secret_manager
        self._ttl_seconds = max(0, ttl_seconds)
        self._allow_env_fallback = allow_env_fallback
        self._reject_placeholders = reject_placeholders
        self._environ: Mapping[str, str] = os.environ if environ is None else environ
        self._gcp_client = gcp_client
        self._clock = clock
        self._cache: dict[tuple[str, str], _CacheEntry] = {}

    def __repr__(self) -> str:
        return (
            f"SecretManagerClient(backend={self.primary_backend!r}, "
            f"project_configured={self._project_id is not None}, "
            f"ttl_seconds={self._ttl_seconds}, "
            f"allow_env_fallback={self._allow_env_fallback}, "
            f"cached_entries={len(self._cache)})"
        )

    def __str__(self) -> str:
        return repr(self)

    @property
    def primary_backend(self) -> str:
        """Name of the active primary backend."""
        if self._enable_cloud_secret_manager and self._project_id is not None:
            return "gcp_secret_manager"
        return "env"

    @property
    def cached_secret_names(self) -> tuple[str, ...]:
        """Return sorted names currently held in cache (never returns values)."""
        return tuple(sorted({name for name, _ in self._cache}))

    def clear_cache(self) -> None:
        """Evict all cached secrets from memory."""
        self._cache.clear()
        _LOGGER.info("secret_cache_cleared", secret_backend=self.primary_backend)

    def invalidate(self, name: str, *, version: str = "latest") -> None:
        """Evict a single secret entry from the TTL cache."""
        validated = validate_secret_name(name)
        safe_version = version.strip() or "latest"
        self._cache.pop((validated, safe_version), None)

    def _build_resource_name(self, secret_name: str, version: str = "latest") -> str:
        if self._project_id is None:
            raise SecretManagementError(
                "GCP Secret Manager requires a configured GOOGLE_CLOUD_PROJECT."
            )
        safe_version = version.strip() or "latest"
        return f"projects/{self._project_id}/secrets/{secret_name}/versions/{safe_version}"

    def _get_gcp_client(self) -> Any:
        if self._gcp_client is not None:
            return self._gcp_client
        try:
            from google.cloud import secretmanager
        except ImportError as exc:
            raise SecretBackendUnavailableError(
                "google-cloud-secret-manager is not installed. "
                "Install optional GCP dependencies with: uv sync --extra gcp"
            ) from exc
        self._gcp_client = secretmanager.SecretManagerServiceClient()
        return self._gcp_client

    def _fetch_from_gcp(self, secret_name: str, version: str) -> SecretStr:
        resource_name = self._build_resource_name(secret_name, version)
        client = self._get_gcp_client()
        try:
            response = client.access_secret_version(request={"name": resource_name})
            payload_bytes: bytes = response.payload.data
            decoded = payload_bytes.decode("utf-8")
        except SecretManagementError:
            raise
        except Exception as exc:
            exc_name = type(exc).__name__
            if exc_name == "NotFound":
                raise SecretNotFoundError(
                    f"Secret {secret_name!r} (version {version!r}) not found in GCP Secret Manager."
                ) from exc
            raise SecretManagementError(
                f"Failed to access secret {secret_name!r} from GCP Secret Manager: {exc_name}"
            ) from exc

        if not decoded.strip():
            raise SecretNotFoundError(
                f"Secret {secret_name!r} in GCP Secret Manager resolved to an empty payload."
            )
        if self._reject_placeholders and is_placeholder_secret(decoded):
            raise SecretNotFoundError(
                f"Secret {secret_name!r} in GCP Secret Manager holds a template placeholder."
            )
        return SecretStr(decoded)

    def _fetch_from_env(self, secret_name: str) -> SecretStr:
        normalized_key = secret_name.upper().replace("-", "_")
        raw_value = self._environ.get(normalized_key)
        if raw_value is None and secret_name != normalized_key:
            raw_value = self._environ.get(secret_name)
        if raw_value is None:
            raise SecretNotFoundError(
                f"Secret {secret_name!r} not found in environment variable {normalized_key!r}."
            )
        if self._reject_placeholders and is_placeholder_secret(raw_value):
            raise SecretNotFoundError(
                f"Environment variable {normalized_key!r} contains an empty or template placeholder value."
            )
        return SecretStr(raw_value)

    def get_secret_with_metadata(
        self,
        name: str,
        *,
        version: str = "latest",
    ) -> tuple[SecretStr, SecretMetadata]:
        """Resolve a secret into ``(SecretStr, SecretMetadata)`` with TTL caching."""
        validated = validate_secret_name(name)
        safe_version = version.strip() or "latest"
        cache_key = (validated, safe_version)
        now_monotonic = self._clock()

        if self._ttl_seconds > 0:
            cached_entry = self._cache.get(cache_key)
            if cached_entry is not None and cached_entry.expires_at_monotonic > now_monotonic:
                hit_meta = cached_entry.metadata.model_copy(update={"cached": True})
                _LOGGER.debug(
                    "secret_cache_hit",
                    secret_name=validated,
                    secret_backend=hit_meta.backend,
                    secret_version=safe_version,
                )
                return cached_entry.value, hit_meta

        secret_value: SecretStr | None = None
        resolved_backend = "env"

        if self._enable_cloud_secret_manager and self._project_id is not None:
            try:
                secret_value = self._fetch_from_gcp(validated, safe_version)
                resolved_backend = "gcp_secret_manager"
            except (SecretBackendUnavailableError, SecretNotFoundError, SecretManagementError) as exc:
                if not self._allow_env_fallback:
                    raise
                _LOGGER.warning(
                    "secret_manager_fallback_to_env",
                    secret_name=validated,
                    secret_version=safe_version,
                    error_type=type(exc).__name__,
                )

        if secret_value is None:
            secret_value = self._fetch_from_env(validated)
            resolved_backend = "env"

        metadata = SecretMetadata(
            name=validated,
            backend=resolved_backend,
            version=safe_version,
            fetched_at=datetime.now(UTC),
            cached=False,
        )
        if self._ttl_seconds > 0:
            self._cache[cache_key] = _CacheEntry(
                value=secret_value,
                metadata=metadata,
                expires_at_monotonic=now_monotonic + self._ttl_seconds,
            )

        _LOGGER.info(
            "secret_resolved",
            secret_name=validated,
            secret_backend=resolved_backend,
            secret_version=safe_version,
            cached=False,
        )
        return secret_value, metadata

    def get_secret(self, name: str, *, version: str = "latest") -> SecretStr:
        """Resolve a secret wrapped in ``pydantic.SecretStr``."""
        value, _ = self.get_secret_with_metadata(name, version=version)
        return value

    def get_optional_secret(self, name: str, *, version: str = "latest") -> SecretStr | None:
        """Resolve a secret or return ``None`` if not configured."""
        try:
            return self.get_secret(name, version=version)
        except SecretNotFoundError:
            _LOGGER.warning(
                "secret_lookup_missed",
                secret_name=name,
                secret_backend=self.primary_backend,
                secret_version=version,
            )
            return None


def build_secret_client(
    settings: Settings | None = None,
    *,
    allow_env_fallback: bool = True,
    environ: Mapping[str, str] | None = None,
    gcp_client: Any | None = None,
) -> SecretManagerClient:
    """Construct a ``SecretManagerClient`` from runtime ``Settings``."""
    from starlight_steward.config.settings import get_settings

    cfg = settings or get_settings()
    return SecretManagerClient(
        project_id=cfg.effective_secret_project,
        enable_cloud_secret_manager=cfg.enable_cloud_secret_manager,
        ttl_seconds=cfg.secret_cache_ttl_seconds,
        allow_env_fallback=allow_env_fallback,
        environ=environ,
        gcp_client=gcp_client,
    )


def describe_credential_posture(
    settings: Settings | None = None,
    secret_client: SecretManagerClient | None = None,
) -> dict[str, Any]:
    """Return a non-sensitive diagnostic posture of model & secret credentials."""
    from starlight_steward.config.settings import get_settings

    cfg = settings or get_settings()
    active_client = secret_client or build_secret_client(cfg)

    google_key_present = active_client.get_optional_secret("GOOGLE_API_KEY") is not None
    vertex_project_ready = bool(cfg.google_cloud_project.strip())
    if cfg.google_genai_use_vertexai:
        auth_mode = "vertex_ai"
        ready = vertex_project_ready
    else:
        auth_mode = "google_api_key"
        ready = google_key_present

    return {
        "auth_mode": auth_mode,
        "secret_backend": active_client.primary_backend,
        "google_api_key_ready": google_key_present,
        "vertex_project_ready": vertex_project_ready,
        "credentials_ready_for_live_llm": ready,
    }
