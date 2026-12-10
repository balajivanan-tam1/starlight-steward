"""Typed runtime settings for Starlight Steward.

Backed by ``pydantic-settings`` with ``SecretStr`` credential fields, safe
``__repr__``/``__str__`` redaction (so secrets never leak into logs or
tracebacks), and integration with ``SecretManagerClient``.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Any

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from starlight_steward.config.secrets import (
    SecretManagerClient,
    is_placeholder_secret,
)


class EnvironmentName(StrEnum):
    """Deployment environment tier for The Grand Cloudspire Observatory."""

    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LogLevel(StrEnum):
    """Supported structured logging verbosity levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class SecretBackend(StrEnum):
    """Secret provider backend selector."""

    ENV = "env"
    GCP_SECRET_MANAGER = "gcp_secret_manager"  # noqa: S105


class Settings(BaseSettings):
    """Runtime settings for Starlight Steward."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # --- Google GenAI / Cloud Project ---
    google_api_key: SecretStr | None = Field(
        default=None,
        alias="GOOGLE_API_KEY",
        description="Google GenAI API key (placeholder in .env.example; never commit real keys).",
    )
    google_genai_use_vertexai: bool = Field(
        default=False,
        alias="GOOGLE_GENAI_USE_VERTEXAI",
        description="Use Vertex AI endpoint instead of API key auth.",
    )
    google_cloud_project: str = Field(
        default="",
        alias="GOOGLE_CLOUD_PROJECT",
        description="Optional GCP project ID for Vertex AI or GCP optional extras.",
    )
    google_cloud_location: str = Field(
        default="us-central1",
        alias="GOOGLE_CLOUD_LOCATION",
        description="Google Cloud region (defaults to 'us-central1').",
    )

    # --- Optional GCP Feature Toggles ---
    enable_cloud_secret_manager: bool = Field(
        default=False,
        alias="ENABLE_CLOUD_SECRET_MANAGER",
        description="Enable Google Cloud Secret Manager resolution (requires [gcp] extra).",
    )
    enable_cloud_dlp: bool = Field(
        default=False,
        alias="ENABLE_CLOUD_DLP",
        description="Enable Cloud DLP PII/secret inspection (requires [gcp] extra).",
    )
    enable_cloud_trace: bool = Field(
        default=False,
        alias="ENABLE_CLOUD_TRACE",
        description="Enable OpenTelemetry Cloud Trace export (requires [gcp] extra).",
    )
    enable_model_armor: bool = Field(
        default=False,
        alias="ENABLE_MODEL_ARMOR",
        description="Enable Google Cloud Model Armor prompt/response screening (requires [gcp] extra).",
    )

    # --- Optional Vertex AI Memory Bank & Search Grounding ---
    use_vertex_memory_bank: bool = Field(
        default=False,
        alias="USE_VERTEX_MEMORY_BANK",
        description="Use VertexAiMemoryBankService instead of local synthetic memory.",
    )
    vertex_agent_engine_id: str = Field(
        default="",
        alias="VERTEX_AGENT_ENGINE_ID",
        description="Optional Vertex AI Agent Engine ID for Memory Bank.",
    )
    vertex_search_datastore_id: str = Field(
        default="",
        alias="VERTEX_SEARCH_DATASTORE_ID",
        description="Optional Vertex AI Search datastore ID for runbook grounding.",
    )

    # --- Tiered Gemini Model Configuration ---
    fast_model: str = Field(
        default="gemini-3.8-flash",
        alias="FAST_MODEL",
        description="Fast low-latency Gemini model for routing, triage, and event compaction.",
    )
    execution_model: str = Field(
        default="gemini-4-hydrogen",
        alias="EXECUTION_MODEL",
        description="Balanced Gemini model for specialist tool-execution agents.",
    )
    reasoning_model: str = Field(
        default="gemini-4-carbon",
        alias="REASONING_MODEL",
        description="High-reasoning Gemini model for synthesis, critique, and root-cause analysis.",
    )

    # --- Session Persistence & Memory / Compaction ---
    session_db_url: str = Field(
        default="sqlite+aiosqlite:///./data/observatory_sessions.db",
        alias="SESSION_DB_URL",
        description="SQLAlchemy async database URL for DatabaseSessionService.",
    )
    memory_db_path: str = Field(
        default="./data/observatory_memory.db",
        alias="MEMORY_DB_PATH",
        description="Local SQLite database file path for PersistentCrystalMemoryService.",
    )
    enable_gemini_embeddings: bool = Field(
        default=False,
        alias="ENABLE_GEMINI_EMBEDDINGS",
        description="Upgrade PersistentCrystalMemoryService vectors to Gemini embeddings when GOOGLE_API_KEY is set.",
    )
    compaction_interval: int = Field(
        default=6,
        ge=2,
        le=50,
        alias="COMPACTION_INTERVAL",
        description="Number of turns between ADK EventsCompactionConfig summarization passes.",
    )
    compaction_overlap: int = Field(
        default=2,
        ge=0,
        le=10,
        alias="COMPACTION_OVERLAP",
        description="Number of recent events retained as overlap during history compaction.",
    )
    max_context_tokens: int = Field(
        default=8000,
        ge=512,
        le=128000,
        alias="MAX_CONTEXT_TOKENS",
        description="Deterministic sliding-window context token budget enforced by ContextBudgetGuard.",
    )

    # --- Starlight Steward Runtime & Governance Defaults ---
    environment: EnvironmentName = Field(
        default=EnvironmentName.LOCAL,
        alias="STARLIGHT_ENV",
        description="Active execution environment.",
    )
    log_level: LogLevel = Field(
        default=LogLevel.INFO,
        alias="STARLIGHT_LOG_LEVEL",
        description="Structured JSON log verbosity level.",
    )
    observatory_name: str = Field(
        default="The Grand Cloudspire Observatory",
        alias="STARLIGHT_OBSERVATORY_NAME",
        description="Synthetic observatory domain name.",
    )
    secret_cache_ttl_seconds: int = Field(
        default=300,
        ge=0,
        le=86400,
        alias="STARLIGHT_SECRET_CACHE_TTL_SECONDS",
        description="In-memory secret cache TTL in seconds (0 disables caching).",
    )
    otel_service_name: str = Field(
        default="starlight-steward",
        alias="STARLIGHT_OTEL_SERVICE_NAME",
        description="OpenTelemetry service.name resource attribute.",
    )
    otel_exporter_otlp_endpoint: str | None = Field(
        default=None,
        alias="STARLIGHT_OTEL_EXPORTER_OTLP_ENDPOINT",
        description="Optional OTLP endpoint URL for traces.",
    )
    audit_log_path: str | None = Field(
        default=None,
        alias="STARLIGHT_AUDIT_LOG_PATH",
        description="Optional local JSONL audit log file path (e.g. data/logs/observatory_audit.jsonl).",
    )
    require_human_approval_above_usd: float = Field(
        default=250.0,
        ge=0.0,
        alias="STARLIGHT_REQUIRE_HUMAN_APPROVAL_ABOVE_USD",
        description="Monthly USD delta above which FinOps changes require explicit human approval.",
    )
    max_auto_scale_replicas: int = Field(
        default=2,
        ge=0,
        le=10,
        alias="STARLIGHT_MAX_AUTO_SCALE_REPLICAS",
        description="Maximum synthetic replica delta permitted per single remediation proposal.",
    )
    enable_synthetic_mutations: bool = Field(
        default=False,
        alias="STARLIGHT_ENABLE_SYNTHETIC_MUTATIONS",
        description="When false, all synthetic remediation actions run strictly in dry-run simulation mode.",
    )

    @model_validator(mode="after")
    def _validate_gcp_feature_prerequisites(self) -> Settings:
        project = self.google_cloud_project.strip()
        if self.enable_cloud_secret_manager and not project:
            msg = (
                "ENABLE_CLOUD_SECRET_MANAGER=true requires GOOGLE_CLOUD_PROJECT to be set."
            )
            raise ValueError(msg)
        if self.use_vertex_memory_bank and (
            not project or not self.vertex_agent_engine_id.strip()
        ):
            msg = (
                "USE_VERTEX_MEMORY_BANK=true requires both GOOGLE_CLOUD_PROJECT and "
                "VERTEX_AGENT_ENGINE_ID to be set."
            )
            raise ValueError(msg)
        return self

    def __repr__(self) -> str:
        """Safe repr that never exposes raw secret values in logs or tracebacks."""
        summary = self.redacted_summary()
        rendered = ", ".join(f"{key}={value!r}" for key, value in summary.items())
        return f"Settings({rendered})"

    def __str__(self) -> str:
        return repr(self)

    @property
    def secret_backend(self) -> SecretBackend:
        """Return active secret backend derived from ``ENABLE_CLOUD_SECRET_MANAGER``."""
        return (
            SecretBackend.GCP_SECRET_MANAGER
            if self.enable_cloud_secret_manager
            else SecretBackend.ENV
        )

    @property
    def effective_secret_project(self) -> str | None:
        """Return the configured GCP project ID for Secret Manager, if non-empty."""
        cleaned = self.google_cloud_project.strip()
        return cleaned or None

    def build_secret_client(
        self,
        *,
        allow_env_fallback: bool = True,
        gcp_client: Any | None = None,
    ) -> SecretManagerClient:
        """Build a TTL-cached ``SecretManagerClient`` configured from these settings."""
        return SecretManagerClient(
            project_id=self.effective_secret_project,
            enable_cloud_secret_manager=self.enable_cloud_secret_manager,
            ttl_seconds=self.secret_cache_ttl_seconds,
            allow_env_fallback=allow_env_fallback,
            gcp_client=gcp_client,
        )

    def resolve_google_api_key(
        self,
        secret_client: SecretManagerClient | None = None,
    ) -> SecretStr | None:
        """Resolve ``GOOGLE_API_KEY`` via SecretManagerClient or settings, rejecting placeholders."""
        if self.enable_cloud_secret_manager:
            client = secret_client or self.build_secret_client()
            resolved = client.get_optional_secret("GOOGLE_API_KEY")
            if resolved is not None:
                return resolved

        if self.google_api_key is not None:
            raw = self.google_api_key.get_secret_value()
            if not is_placeholder_secret(raw):
                return self.google_api_key

        if secret_client is not None:
            return secret_client.get_optional_secret("GOOGLE_API_KEY")
        return None

    def redacted_summary(self) -> dict[str, Any]:
        """Return a safe diagnostic snapshot that never leaks secret values."""
        raw_key = (
            self.google_api_key.get_secret_value().strip()
            if self.google_api_key is not None
            else ""
        )
        has_real_key = bool(raw_key) and not is_placeholder_secret(raw_key)
        return {
            "observatory_name": self.observatory_name,
            "environment": self.environment.value,
            "log_level": self.log_level.value,
            "fast_model": self.fast_model,
            "execution_model": self.execution_model,
            "reasoning_model": self.reasoning_model,
            "session_db_url": self.session_db_url,
            "secret_backend": self.secret_backend.value,
            "google_api_key": "[REDACTED]" if has_real_key else None,
            "google_api_key_configured": has_real_key,
            "google_cloud_project_configured": self.effective_secret_project is not None,
            "google_cloud_location": self.google_cloud_location,
            "enable_cloud_secret_manager": self.enable_cloud_secret_manager,
            "enable_cloud_dlp": self.enable_cloud_dlp,
            "enable_cloud_trace": self.enable_cloud_trace,
            "enable_model_armor": self.enable_model_armor,
            "use_vertex_memory_bank": self.use_vertex_memory_bank,
            "vertex_search_configured": bool(self.vertex_search_datastore_id.strip()),
            "enable_synthetic_mutations": self.enable_synthetic_mutations,
            "require_human_approval_above_usd": self.require_human_approval_above_usd,
            "max_auto_scale_replicas": self.max_auto_scale_replicas,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached runtime ``Settings`` instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the cached ``Settings`` singleton (primarily for tests)."""
    get_settings.cache_clear()
