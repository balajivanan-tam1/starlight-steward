"""Google Cloud Logging-compatible structured JSON logging with active PII & OTel wiring.

Configures ``structlog`` with a full production processor chain:
1. Contextvar merging (`session_id`, `agent_name`, `tool_name`, `intent_id`, etc.)
2. Active OpenTelemetry W3C hex `trace_id` (32-char) and `span_id` (16-char) injection
3. Google Cloud Logging uppercase `severity` mapping and canonical field normalization:
   ``timestamp``, ``severity``, ``event``, ``trace_id``, ``span_id``, ``session_id``,
   ``agent_name``, ``tool_name``, ``intent_id``, ``user_intent``, ``execution_outcome``,
   ``duration_ms``
4. Automatic active PII & secret scrubbing via ``PIIScrubber.scrub_payload`` + sensitive-key
   redaction BEFORE JSON serialization
5. Optional tee to a local JSONL file (e.g., ``data/logs/observatory_audit.jsonl``) for
   console replay and snapshot verification
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any, Final, TextIO, cast

import structlog
from opentelemetry import trace

from starlight_steward.config.settings import Settings
from starlight_steward.logging import redact_sensitive_data
from starlight_steward.security.pii_redactor import PIIScrubber

DEFAULT_AUDIT_JSONL_PATH: Final[Path] = Path("data/logs/observatory_audit.jsonl")

CANONICAL_LOG_FIELDS: Final[tuple[str, ...]] = (
    "timestamp",
    "severity",
    "event",
    "trace_id",
    "span_id",
    "session_id",
    "agent_name",
    "tool_name",
    "intent_id",
    "user_intent",
    "execution_outcome",
    "duration_ms",
)

_LEVEL_TO_CLOUD_SEVERITY: Final[dict[str, str]] = {
    "debug": "DEBUG",
    "info": "INFO",
    "warn": "WARNING",
    "warning": "WARNING",
    "error": "ERROR",
    "critical": "CRITICAL",
    "fatal": "CRITICAL",
    "notset": "DEFAULT",
}

_REENTRANCY_GUARD = threading.local()


def inject_otel_trace_context(
    _logger: Any,
    _method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Inject active OpenTelemetry ``trace_id`` (32-char W3C hex) and ``span_id`` (16-char hex)."""
    span = trace.get_current_span()
    span_ctx = span.get_span_context() if span is not None else None
    if span_ctx is not None and span_ctx.is_valid:
        event_dict["trace_id"] = f"{span_ctx.trace_id:032x}"
        event_dict["span_id"] = f"{span_ctx.span_id:016x}"
    else:
        event_dict.setdefault("trace_id", None)
        event_dict.setdefault("span_id", None)
    return event_dict


def format_cloud_logging_envelope(
    _logger: Any,
    method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    """Normalize log records into Google Cloud Logging-compatible structured JSON fields."""
    raw_level = str(event_dict.pop("level", method_name or "info")).lower()
    event_dict["severity"] = _LEVEL_TO_CLOUD_SEVERITY.get(raw_level, raw_level.upper())

    for field in CANONICAL_LOG_FIELDS:
        if field not in event_dict:
            event_dict[field] = None

    return event_dict


def _make_pii_scrub_processor(
    scrubber: PIIScrubber,
) -> structlog.types.Processor:
    """Create a structlog processor running ``PIIScrubber.scrub_payload`` on every event."""

    def _scrub_event(
        _logger: Any,
        _method_name: str,
        event_dict: MutableMapping[str, Any],
    ) -> MutableMapping[str, Any]:
        if getattr(_REENTRANCY_GUARD, "active", False):
            return event_dict
        _REENTRANCY_GUARD.active = True
        try:
            # First redact explicit sensitive keys (password/secret/token)
            key_redacted = redact_sensitive_data(_logger, _method_name, event_dict)
            # Then run active PIIScrubber across all nested strings/dicts/lists/SecretStr
            scrubbed, meta = scrubber.scrub_payload(dict(key_redacted), emit_audit_log=False)
            result = cast(MutableMapping[str, Any], scrubbed)
            if meta.redaction_count > 0:
                result["pii_redaction_count"] = meta.redaction_count
                result["pii_redacted_types"] = meta.redacted_types
            return result
        finally:
            _REENTRANCY_GUARD.active = False

    return _scrub_event


def _close_existing_handlers(root_logger: logging.Logger) -> None:
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        try:
            handler.flush()
            if isinstance(handler, logging.FileHandler):
                handler.close()
        except OSError:
            continue


def configure_observability_logging(
    *,
    log_level: str = "INFO",
    stream: TextIO | None = None,
    jsonl_path: Path | str | None = None,
    scrubber: PIIScrubber | None = None,
    settings: Settings | None = None,
) -> Path | None:
    """Configure structlog + stdlib logging for Cloud Logging JSON, active PII scrubbing,
    W3C OpenTelemetry trace/span injection, and optional local JSONL tee.

    Returns the resolved JSONL file path when file teeing is enabled, else ``None``.
    """
    active_scrubber = scrubber or (
        PIIScrubber.from_settings(settings) if settings is not None else PIIScrubber()
    )
    resolved_level = (
        settings.log_level.value if settings is not None else log_level
    ).upper()
    numeric_level = getattr(logging, resolved_level, logging.INFO)
    target_stream = stream if stream is not None else sys.stderr

    effective_jsonl: Path | None = None
    if jsonl_path is not None:
        effective_jsonl = Path(jsonl_path)
    elif settings is not None and settings.audit_log_path:
        effective_jsonl = Path(settings.audit_log_path)

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        inject_otel_trace_context,
        format_cloud_logging_envelope,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        _make_pii_scrub_processor(active_scrubber),
    ]

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(sort_keys=True),
        ],
    )

    root_logger = logging.getLogger()
    _close_existing_handlers(root_logger)

    stream_handler = logging.StreamHandler(target_stream)
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    if effective_jsonl is not None:
        effective_jsonl.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(effective_jsonl, mode="a", encoding="utf-8")
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)

    root_logger.setLevel(numeric_level)

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    return effective_jsonl


def get_observability_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Return a structured Cloud Logging-compatible logger."""
    return cast(structlog.stdlib.BoundLogger, structlog.get_logger(name))


def bind_observability_context(
    *,
    session_id: str | None = None,
    agent_name: str | None = None,
    tool_name: str | None = None,
    intent_id: str | None = None,
    user_intent: str | None = None,
    execution_outcome: str | None = None,
    **extra: Any,
) -> None:
    """Bind request/turn correlation fields into structlog contextvars."""
    payload: dict[str, Any] = dict(extra)
    if session_id is not None:
        payload["session_id"] = session_id
    if agent_name is not None:
        payload["agent_name"] = agent_name
    if tool_name is not None:
        payload["tool_name"] = tool_name
    if intent_id is not None:
        payload["intent_id"] = intent_id
    if user_intent is not None:
        payload["user_intent"] = user_intent
    if execution_outcome is not None:
        payload["execution_outcome"] = execution_outcome
    if payload:
        structlog.contextvars.bind_contextvars(**payload)


def clear_observability_context() -> None:
    """Clear all request/turn observability contextvars."""
    structlog.contextvars.clear_contextvars()


def read_audit_jsonl(
    jsonl_path: Path | str = DEFAULT_AUDIT_JSONL_PATH,
    *,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Load parsed JSON log records from a local JSONL audit file for replay/verification."""
    path = Path(jsonl_path)
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        cleaned = raw_line.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            records.append(parsed)
    if limit is not None and limit > 0:
        return records[-limit:]
    return records
