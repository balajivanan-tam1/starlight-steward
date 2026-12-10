"""Unit tests for OpenTelemetry distributed tracing, JSONL/Cloud Trace export, and PII scrubbing."""

from __future__ import annotations

import io
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

from starlight_steward.observability import (
    SERVICE_NAME,
    SERVICE_VERSION,
    SPAN_AGENT_INVOKE,
    SPAN_GUARDRAIL_INSPECT,
    SPAN_MEMORY_CONSOLIDATE,
    SPAN_OBSERVATORY_TURN,
    SPAN_TOOL_EXECUTE,
    configure_observability_logging,
    configure_tracing,
    get_observability_logger,
    read_trace_spans,
    set_scrubbed_span_attributes,
    trace_agent_invoke,
    trace_guardrail_inspect,
    trace_memory_consolidate,
    trace_observatory_turn,
    trace_tool_execute,
)
from starlight_steward.security.pii_redactor import REDACTED_API_KEY, REDACTED_EMAIL, REDACTED_SSN


class _FakeCloudTraceExporter(SpanExporter):
    def __init__(self) -> None:
        self.exported_names: list[str] = []

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.exported_names.extend(span.name for span in spans)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


@pytest.mark.unit
def test_distributed_trace_hierarchy_jsonl_export_log_correlation_and_pii_scrubbing(
    tmp_path: Path,
) -> None:
    spans_file = tmp_path / "data" / "traces" / "spans.jsonl"
    log_stream = io.StringIO()
    fake_cloud_exporter = _FakeCloudTraceExporter()

    provider = configure_tracing(
        jsonl_path=spans_file,
        enable_cloud_trace=True,
        project_id="cloudspire-demo-sandbox",
        cloud_trace_exporter=fake_cloud_exporter,
    )
    configure_observability_logging(log_level="INFO", stream=log_stream)

    email = "steward.trace" + "@" + "acme-demo.org"
    ssn = "123" + "-" + "45" + "-" + "6789"
    api_key = ("AI" + "za") + "SyTraceAttributeSecretValue1234567890"

    with trace_observatory_turn(
        session_id="sess-trace-01",
        intent_id="int-trace-01",
        user_intent=f"Investigate checkout for {email}",
    ) as turn_span:
        with trace_agent_invoke(
            agent_name="telemetry_scout",
            model_name="gemini-3.8-flash",
            session_id="sess-trace-01",
        ):
            with trace_tool_execute(
                tool_name="inspect_constellation_service_telemetry",
                agent_name="telemetry_scout",
                tool_args={"service_name": "starlight-checkout", "leaked_key": api_key},
            ) as tool_span:
                set_scrubbed_span_attributes(tool_span, {"observatory.note": f"SSN {ssn}"})
                with trace_guardrail_inspect(
                    guardrail_name="pii_and_policy_guard",
                    stage="after_tool",
                    verdict="allow",
                ):
                    logger = get_observability_logger("starlight_steward.trace.test")
                    logger.info("guardrail_checked", execution_outcome="allow")

            with trace_memory_consolidate(
                backend="sqlite_local",
                session_id="sess-trace-01",
                entries_written=2,
            ):
                pass

        turn_trace_id = f"{turn_span.get_span_context().trace_id:032x}"

    provider.force_flush()

    exported_spans = read_trace_spans(spans_file)
    by_name = {s["name"]: s for s in exported_spans}
    assert set(by_name.keys()) == {
        SPAN_OBSERVATORY_TURN,
        SPAN_AGENT_INVOKE,
        SPAN_TOOL_EXECUTE,
        SPAN_GUARDRAIL_INSPECT,
        SPAN_MEMORY_CONSOLIDATE,
    }

    # Verify Resource attributes (service.name="starlight-steward", service.version="2.0.0")
    turn_record = by_name[SPAN_OBSERVATORY_TURN]
    assert turn_record["resource"]["service.name"] == SERVICE_NAME == "starlight-steward"
    assert turn_record["resource"]["service.version"] == SERVICE_VERSION == "2.0.0"

    # Verify exact parent -> child span hierarchy under one shared W3C trace_id
    assert turn_record["parent_span_id"] is None
    assert by_name[SPAN_AGENT_INVOKE]["parent_span_id"] == turn_record["span_id"]
    assert by_name[SPAN_TOOL_EXECUTE]["parent_span_id"] == by_name[SPAN_AGENT_INVOKE]["span_id"]
    assert by_name[SPAN_GUARDRAIL_INSPECT]["parent_span_id"] == by_name[SPAN_TOOL_EXECUTE]["span_id"]
    assert by_name[SPAN_MEMORY_CONSOLIDATE]["parent_span_id"] == by_name[SPAN_AGENT_INVOKE]["span_id"]

    for span_rec in exported_spans:
        assert span_rec["trace_id"] == turn_trace_id
        assert len(span_rec["trace_id"]) == 32
        assert len(span_rec["span_id"]) == 16

    # Verify CloudTraceSpanExporter path received all 5 spans
    assert len(fake_cloud_exporter.exported_names) == 5

    # Verify PII scrubbed from ALL span attributes before writing JSONL
    raw_jsonl = spans_file.read_text(encoding="utf-8")
    for raw_sensitive in (email, ssn, api_key):
        assert raw_sensitive not in raw_jsonl
    assert REDACTED_EMAIL in turn_record["attributes"]["observatory.user_intent"]
    assert REDACTED_SSN in by_name[SPAN_TOOL_EXECUTE]["attributes"]["observatory.note"]
    assert REDACTED_API_KEY in by_name[SPAN_TOOL_EXECUTE]["attributes"]["tool_args"]

    # Verify structured log inside guardrail.inspect shares the exact trace_id and guardrail span_id
    log_lines = [line for line in log_stream.getvalue().splitlines() if line.strip()]
    guardrail_logs = [json.loads(line) for line in log_lines if "guardrail_checked" in line]
    assert len(guardrail_logs) == 1
    assert guardrail_logs[0]["trace_id"] == turn_trace_id
    assert guardrail_logs[0]["span_id"] == by_name[SPAN_GUARDRAIL_INSPECT]["span_id"]


@pytest.mark.unit
def test_tracing_records_scrubbed_error_status_and_handles_missing_cloud_trace_pkg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spans_file = tmp_path / "error_spans.jsonl"

    # Simulate missing optional opentelemetry-exporter-gcp-trace package gracefully
    real_import = __import__

    def _block_cloud_trace(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "opentelemetry.exporter.cloud_trace":
            raise ImportError("missing optional gcp extra")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _block_cloud_trace)
    provider = configure_tracing(
        jsonl_path=spans_file,
        enable_cloud_trace=True,
        project_id="cloudspire-demo-sandbox",
    )

    secret_email = "leak.in.exc" + "@" + "acme-demo.org"
    with pytest.raises(RuntimeError), trace_tool_execute(tool_name="failing_probe"):
        raise RuntimeError(f"Probe failed for {secret_email}")

    provider.force_flush()
    spans = read_trace_spans(spans_file)
    assert len(spans) == 1
    assert spans[0]["status"] == "ERROR"
    assert secret_email not in spans_file.read_text(encoding="utf-8")
    assert REDACTED_EMAIL in (spans[0]["status_description"] or "")
    assert read_trace_spans(tmp_path / "nonexistent.jsonl") == []
