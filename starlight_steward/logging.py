"""Structured JSON logging for Starlight Steward.

Enforces structured JSON diagnostics across the entire ``starlight_steward``
package (zero bare ``print()`` statements) and automatically redacts secret or
credential-bearing fields before serialization.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping, MutableMapping
from typing import Any, TextIO, cast

import structlog
from pydantic import SecretStr

REDACTED_VALUE = "[REDACTED]"

SENSITIVE_KEY_MARKERS: frozenset[str] = frozenset(
    {
        "api_key",
        "apikey",
        "authorization",
        "cookie",
        "credential",
        "credentials",
        "passwd",
        "password",
        "private_key",
        "secret",
        "secret_value",
        "token",
    }
)

# Non-sensitive operational metadata keys that name a secret or backend without
# carrying secret material. Values wrapped in SecretStr are still redacted.
SAFE_METADATA_KEYS: frozenset[str] = frozenset(
    {
        "secret_backend",
        "secret_cache_ttl_seconds",
        "secret_name",
        "secret_version",
        "enable_cloud_secret_manager",
        "gcp_secret_project_configured",
        "google_api_key_configured",
        "google_api_key_ready",
        "gemini_api_key_configured",
        "gemini_api_key_ready",
    }
)


def _is_sensitive_key(key: str) -> bool:
    normalized = key.strip().lower().replace("-", "_")
    if normalized in SAFE_METADATA_KEYS:
        return False
    return any(marker in normalized for marker in SENSITIVE_KEY_MARKERS)


def _sanitize_value(value: Any, *, key: str | None = None) -> Any:
    if key is not None and _is_sensitive_key(key):
        return REDACTED_VALUE
    if isinstance(value, SecretStr):
        return REDACTED_VALUE
    if isinstance(value, Mapping):
        return {
            str(k): _sanitize_value(v, key=str(k))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_sanitize_value(item) for item in value)
    return value


def redact_sensitive_data(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Structlog processor that redacts secrets and credential fields."""
    sanitized: dict[str, Any] = {}
    for key, value in event_dict.items():
        sanitized[key] = _sanitize_value(value, key=str(key))
    return sanitized


def configure_logging(
    *,
    log_level: str = "INFO",
    stream: TextIO | None = None,
    force: bool = False,
) -> None:
    """Configure stdlib logging and structlog for single-line JSON output.

    Logs default to ``sys.stderr`` so structured diagnostics never corrupt
    interactive terminal output or machine-readable stdout pipelines.
    """
    level_name = log_level.upper()
    numeric_level = getattr(logging, level_name, logging.INFO)
    target_stream = stream if stream is not None else sys.stderr

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        redact_sensitive_data,
    ]

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(sort_keys=True),
        ],
    )

    handler = logging.StreamHandler(target_stream)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    if force or not root_logger.handlers:
        root_logger.handlers.clear()
        root_logger.addHandler(handler)
    else:
        for existing_handler in root_logger.handlers:
            existing_handler.setFormatter(formatter)
    root_logger.setLevel(numeric_level)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structured JSON logger bound to ``name``.

    Automatically configures structured JSON output on first use if neither
    ``configure_logging()`` nor ``configure_observability_logging()`` has been
    called yet, guaranteeing zero plain-text console logs even on cold imports.
    """
    if not structlog.is_configured():
        configure_logging()
    return cast(structlog.stdlib.BoundLogger, structlog.get_logger(name))


def bind_observatory_context(**kwargs: Any) -> None:
    """Bind request-scoped structured context fields (e.g., trace_id, service)."""
    sanitized = {k: _sanitize_value(v, key=k) for k, v in kwargs.items()}
    structlog.contextvars.bind_contextvars(**sanitized)


def clear_observatory_context() -> None:
    """Clear request-scoped structured context variables."""
    structlog.contextvars.clear_contextvars()
