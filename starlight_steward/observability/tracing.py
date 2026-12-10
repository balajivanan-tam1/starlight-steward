"""Distributed OpenTelemetry Tracing for Starlight Steward.

Configures an OpenTelemetry ``TracerProvider`` with canonical Observatory
``Resource`` attributes (``service.name="starlight-steward"``,
``service.version="2.0.0"``), wiring:

- ``CloudTraceSpanExporter`` when ``ENABLE_CLOUD_TRACE=true`` (requires ``[gcp]`` extra)
- Custom ``JsonlFileSpanExporter`` writing PII-scrubbed spans to
  ``data/traces/spans.jsonl`` for offline inspection and CI verification

Provides nested span helpers linking:
``observatory.turn`` -> ``agent.invoke`` -> ``tool.execute`` ->
``guardrail.inspect`` -> ``memory.consolidate``
with automatic ``PIIScrubber`` attribute scrubbing before span recording.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, Final, cast

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Span, SpanKind, Status, StatusCode, Tracer

from starlight_steward.config.settings import Settings
from starlight_steward.logging import get_logger
from starlight_steward.security.pii_redactor import PIIScrubber

_LOGGER = get_logger(__name__)

SERVICE_NAME: Final[str] = "starlight-steward"
SERVICE_VERSION: Final[str] = "2.0.0"
DEFAULT_TRACE_JSONL_PATH: Final[Path] = Path("data/traces/spans.jsonl")

SPAN_OBSERVATORY_TURN: Final[str] = "observatory.turn"
SPAN_AGENT_INVOKE: Final[str] = "agent.invoke"
SPAN_TOOL_EXECUTE: Final[str] = "tool.execute"
SPAN_GUARDRAIL_INSPECT: Final[str] = "guardrail.inspect"
SPAN_MEMORY_CONSOLIDATE: Final[str] = "memory.consolidate"

_TRACING_LOCK = threading.RLock()
_ACTIVE_PROVIDER: TracerProvider | None = None
_ACTIVE_SCRUBBER: PIIScrubber = PIIScrubber()
_GLOBAL_PROVIDER_REGISTERED: bool = False


def _coerce_otel_attribute_value(
    value: Any,
) -> str | bool | int | float | list[str] | list[bool] | list[int] | list[float] | None:
    """Coerce arbitrary Python values into OTel-valid primitive or homogeneous sequence attributes."""
    if value is None:
        return None
    if isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        if not value:
            return []
        if all(isinstance(x, bool) for x in value):
            return [bool(x) for x in value]
        if all(isinstance(x, int) and not isinstance(x, bool) for x in value):
            return [int(x) for x in value]
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in value):
            return [float(x) for x in value]
        return [str(x) for x in value]
    return json.dumps(value, sort_keys=True, default=str)


def _scrub_span_attributes(
    attributes: Mapping[str, Any] | None,
    scrubber: PIIScrubber,
) -> dict[str, Any]:
    """Scrub all span attribute values via ``PIIScrubber`` before recording."""
    if not attributes:
        return {}
    scrubbed_raw, meta = scrubber.scrub_payload(dict(attributes), emit_audit_log=False)
    cleaned: dict[str, Any] = {}
    if isinstance(scrubbed_raw, Mapping):
        for key, raw_val in scrubbed_raw.items():
            coerced = _coerce_otel_attribute_value(raw_val)
            if coerced is not None:
                cleaned[str(key)] = coerced
    if meta.redaction_count > 0:
        cleaned["observatory.pii_redaction_count"] = meta.redaction_count
        cleaned["observatory.pii_redacted_types"] = meta.redacted_types
    return cleaned


class JsonlFileSpanExporter(SpanExporter):
    """OpenTelemetry ``SpanExporter`` persisting PII-scrubbed spans as JSONL for offline/CI inspection."""

    def __init__(
        self,
        output_path: Path | str = DEFAULT_TRACE_JSONL_PATH,
        *,
        scrubber: PIIScrubber | None = None,
    ) -> None:
        self._output_path = Path(output_path)
        self._scrubber = scrubber or PIIScrubber()
        self._write_lock = threading.Lock()
        self._shutdown = False

    @property
    def output_path(self) -> Path:
        return self._output_path

    def _serialize_span(self, span: ReadableSpan) -> dict[str, Any]:
        ctx = span.get_span_context()
        trace_id = f"{ctx.trace_id:032x}" if ctx is not None and ctx.is_valid else None
        span_id = f"{ctx.span_id:016x}" if ctx is not None and ctx.is_valid else None
        parent_ctx = span.parent
        parent_span_id = (
            f"{parent_ctx.span_id:016x}"
            if parent_ctx is not None and parent_ctx.is_valid
            else None
        )

        start_ns = span.start_time or 0
        end_ns = span.end_time or start_ns
        duration_ms = round(max(0, end_ns - start_ns) / 1_000_000.0, 3)

        raw_attrs = dict(span.attributes) if span.attributes else {}
        scrubbed_attrs, _ = self._scrubber.scrub_payload(raw_attrs, emit_audit_log=False)

        raw_resource = dict(span.resource.attributes) if span.resource else {}
        scrubbed_resource, _ = self._scrubber.scrub_payload(raw_resource, emit_audit_log=False)

        serialized_events: list[dict[str, Any]] = []
        for evt in span.events or ():
            evt_attrs = dict(evt.attributes) if evt.attributes else {}
            clean_evt_attrs, _ = self._scrubber.scrub_payload(evt_attrs, emit_audit_log=False)
            clean_name, _ = self._scrubber.scrub_text(evt.name, emit_audit_log=False)
            serialized_events.append(
                {
                    "name": clean_name,
                    "timestamp_ns": evt.timestamp,
                    "attributes": clean_evt_attrs,
                }
            )

        status_code_name = span.status.status_code.name if span.status else "UNSET"
        status_desc = span.status.description if span.status else None
        if status_desc:
            status_desc, _ = self._scrubber.scrub_text(status_desc, emit_audit_log=False)

        return {
            "name": span.name,
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent_span_id,
            "kind": span.kind.name if span.kind else "INTERNAL",
            "status": status_code_name,
            "status_description": status_desc,
            "start_time_ns": start_ns,
            "end_time_ns": end_ns,
            "duration_ms": duration_ms,
            "attributes": scrubbed_attrs,
            "resource": scrubbed_resource,
            "events": serialized_events,
        }

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        if self._shutdown:
            return SpanExportResult.FAILURE
        try:
            self._output_path.parent.mkdir(parents=True, exist_ok=True)
            lines = [
                json.dumps(self._serialize_span(span), sort_keys=True, default=str)
                for span in spans
            ]
            with self._write_lock, self._output_path.open("a", encoding="utf-8") as handle:
                for line in lines:
                    handle.write(line + "\n")
            return SpanExportResult.SUCCESS
        except Exception as exc:
            _LOGGER.warning(
                "jsonl_span_export_failed",
                output_path=str(self._output_path),
                error_type=type(exc).__name__,
            )
            return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        self._shutdown = True

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        _ = timeout_millis
        return True


def _build_cloud_trace_exporter(
    project_id: str | None,
    *,
    exporter_override: SpanExporter | None = None,
) -> SpanExporter | None:
    if exporter_override is not None:
        return exporter_override
    try:
        from opentelemetry.exporter.cloud_trace import CloudTraceSpanExporter
    except ImportError:
        _LOGGER.warning(
            "cloud_trace_exporter_unavailable",
            hint="Install optional GCP dependencies with: uv sync --extra gcp",
        )
        return None
    if project_id:
        return cast(SpanExporter, CloudTraceSpanExporter(project_id=project_id))
    return cast(SpanExporter, CloudTraceSpanExporter())


def build_observatory_resource(
    *,
    service_name: str = SERVICE_NAME,
    service_version: str = SERVICE_VERSION,
    environment: str = "local",
) -> Resource:
    """Create the OpenTelemetry ``Resource`` identifying Starlight Steward."""
    return Resource.create(
        {
            "service.name": service_name,
            "service.version": service_version,
            "service.namespace": "grand-cloudspire-observatory",
            "deployment.environment": environment,
        }
    )


def configure_tracing(
    *,
    settings: Settings | None = None,
    jsonl_path: Path | str | None = DEFAULT_TRACE_JSONL_PATH,
    enable_cloud_trace: bool | None = None,
    project_id: str | None = None,
    scrubber: PIIScrubber | None = None,
    cloud_trace_exporter: SpanExporter | None = None,
    extra_exporters: Sequence[SpanExporter] = (),
) -> TracerProvider:
    """Configure and activate the Starlight Steward OpenTelemetry ``TracerProvider``."""
    global _ACTIVE_PROVIDER, _ACTIVE_SCRUBBER, _GLOBAL_PROVIDER_REGISTERED

    active_scrubber = scrubber or (
        PIIScrubber.from_settings(settings) if settings is not None else PIIScrubber()
    )
    resolved_env = settings.environment.value if settings is not None else "local"
    resolved_service_name = (
        settings.otel_service_name if settings is not None else SERVICE_NAME
    )
    resolved_project = (
        project_id
        if project_id is not None
        else (settings.google_cloud_project.strip() if settings is not None else "")
    ) or None
    use_cloud_trace = (
        enable_cloud_trace
        if enable_cloud_trace is not None
        else (settings.enable_cloud_trace if settings is not None else False)
    )

    resource = build_observatory_resource(
        service_name=resolved_service_name,
        service_version=SERVICE_VERSION,
        environment=resolved_env,
    )
    provider = TracerProvider(resource=resource)

    if jsonl_path is not None:
        jsonl_exporter = JsonlFileSpanExporter(
            output_path=jsonl_path,
            scrubber=active_scrubber,
        )
        provider.add_span_processor(SimpleSpanProcessor(jsonl_exporter))

    if use_cloud_trace:
        gcp_exporter = _build_cloud_trace_exporter(
            resolved_project,
            exporter_override=cloud_trace_exporter,
        )
        if gcp_exporter is not None:
            provider.add_span_processor(BatchSpanProcessor(gcp_exporter))

    for exporter in extra_exporters:
        provider.add_span_processor(SimpleSpanProcessor(exporter))

    with _TRACING_LOCK:
        previous = _ACTIVE_PROVIDER
        _ACTIVE_PROVIDER = provider
        _ACTIVE_SCRUBBER = active_scrubber
        if not _GLOBAL_PROVIDER_REGISTERED:
            trace.set_tracer_provider(provider)
            _GLOBAL_PROVIDER_REGISTERED = True

    if previous is not None and previous is not provider:
        with suppress(Exception):
            previous.force_flush()

    _LOGGER.info(
        "observatory_tracing_configured",
        service_name=resolved_service_name,
        service_version=SERVICE_VERSION,
        jsonl_path=str(jsonl_path) if jsonl_path is not None else None,
        cloud_trace_enabled=use_cloud_trace,
    )
    return provider


def get_tracer_provider() -> TracerProvider:
    """Return the active Starlight Steward ``TracerProvider``, initializing lazily if needed."""
    with _TRACING_LOCK:
        if _ACTIVE_PROVIDER is None:
            return configure_tracing()
        return _ACTIVE_PROVIDER


def get_observatory_tracer(name: str = "starlight_steward") -> Tracer:
    """Return an OpenTelemetry ``Tracer`` backed by the active Observatory provider."""
    return get_tracer_provider().get_tracer(name, SERVICE_VERSION)


def set_scrubbed_span_attributes(
    span: Span,
    attributes: Mapping[str, Any],
    *,
    scrubber: PIIScrubber | None = None,
) -> None:
    """Scrub and attach attributes to an active OpenTelemetry span."""
    active_scrubber = scrubber or _ACTIVE_SCRUBBER
    cleaned = _scrub_span_attributes(attributes, active_scrubber)
    for key, val in cleaned.items():
        span.set_attribute(key, val)


@contextmanager
def observatory_span(
    span_name: str,
    *,
    attributes: Mapping[str, Any] | None = None,
    kind: SpanKind = SpanKind.INTERNAL,
    scrubber: PIIScrubber | None = None,
) -> Iterator[Span]:
    """Start a PII-scrubbed OpenTelemetry span linked cleanly into the active trace hierarchy."""
    active_scrubber = scrubber or _ACTIVE_SCRUBBER
    cleaned_attrs = _scrub_span_attributes(attributes, active_scrubber)
    tracer = get_observatory_tracer()
    with tracer.start_as_current_span(span_name, kind=kind, attributes=cleaned_attrs) as span:
        try:
            yield span
        except Exception as exc:
            clean_msg, _ = active_scrubber.scrub_text(str(exc), emit_audit_log=False)
            span.set_status(Status(StatusCode.ERROR, f"{type(exc).__name__}: {clean_msg}"))
            span.add_event(
                "exception",
                attributes={
                    "exception.type": type(exc).__name__,
                    "exception.message": clean_msg,
                },
            )
            raise


@contextmanager
def trace_observatory_turn(
    *,
    session_id: str,
    intent_id: str | None = None,
    user_intent: str | None = None,
    **extra_attrs: Any,
) -> Iterator[Span]:
    """Root span helper for ``observatory.turn``."""
    attrs: dict[str, Any] = {
        "observatory.session_id": session_id,
        "observatory.intent_id": intent_id,
        "observatory.user_intent": user_intent,
        **extra_attrs,
    }
    with observatory_span(SPAN_OBSERVATORY_TURN, attributes=attrs, kind=SpanKind.SERVER) as span:
        yield span


@contextmanager
def trace_agent_invoke(
    *,
    agent_name: str,
    model_name: str | None = None,
    session_id: str | None = None,
    **extra_attrs: Any,
) -> Iterator[Span]:
    """Child span helper for ``agent.invoke``."""
    attrs: dict[str, Any] = {
        "gen_ai.agent.name": agent_name,
        "gen_ai.request.model": model_name,
        "observatory.session_id": session_id,
        **extra_attrs,
    }
    with observatory_span(SPAN_AGENT_INVOKE, attributes=attrs) as span:
        yield span


@contextmanager
def trace_tool_execute(
    *,
    tool_name: str,
    agent_name: str | None = None,
    **extra_attrs: Any,
) -> Iterator[Span]:
    """Child span helper for ``tool.execute``."""
    attrs: dict[str, Any] = {
        "gen_ai.tool.name": tool_name,
        "gen_ai.agent.name": agent_name,
        **extra_attrs,
    }
    with observatory_span(SPAN_TOOL_EXECUTE, attributes=attrs) as span:
        yield span


@contextmanager
def trace_guardrail_inspect(
    *,
    guardrail_name: str,
    stage: str,
    verdict: str | None = None,
    **extra_attrs: Any,
) -> Iterator[Span]:
    """Child span helper for ``guardrail.inspect``."""
    attrs: dict[str, Any] = {
        "observatory.guardrail.name": guardrail_name,
        "observatory.guardrail.stage": stage,
        "observatory.guardrail.verdict": verdict,
        **extra_attrs,
    }
    with observatory_span(SPAN_GUARDRAIL_INSPECT, attributes=attrs) as span:
        yield span


@contextmanager
def trace_memory_consolidate(
    *,
    backend: str,
    session_id: str | None = None,
    **extra_attrs: Any,
) -> Iterator[Span]:
    """Child span helper for ``memory.consolidate``."""
    attrs: dict[str, Any] = {
        "observatory.memory.backend": backend,
        "observatory.session_id": session_id,
        **extra_attrs,
    }
    with observatory_span(SPAN_MEMORY_CONSOLIDATE, attributes=attrs) as span:
        yield span


def read_trace_spans(
    jsonl_path: Path | str = DEFAULT_TRACE_JSONL_PATH,
) -> list[dict[str, Any]]:
    """Read exported spans from a local JSONL trace file for offline/CI inspection."""
    path = Path(jsonl_path)
    if not path.exists():
        return []
    spans: list[dict[str, Any]] = []
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        cleaned = raw_line.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            spans.append(parsed)
    return spans
