"""Unit tests for Cloud Logging-compatible structured JSON logging, OTel injection, PII scrubbing, and JSONL tee."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.trace import INVALID_SPAN, use_span

from starlight_steward.observability.logging import (
    CANONICAL_LOG_FIELDS,
    bind_observability_context,
    clear_observability_context,
    configure_observability_logging,
    get_observability_logger,
    read_audit_jsonl,
)
from starlight_steward.security.pii_redactor import (
    REDACTED_API_KEY,
    REDACTED_EMAIL,
    REDACTED_IP,
    REDACTED_SSN,
)


@pytest.mark.unit
def test_observability_logging_emits_cloud_logging_json_otel_hex_pii_scrub_and_jsonl_tee(
    tmp_path: Path,
) -> None:
    stream = io.StringIO()
    jsonl_file = tmp_path / "data" / "logs" / "observatory_audit.jsonl"

    configured_path = configure_observability_logging(
        log_level="INFO",
        stream=stream,
        jsonl_path=jsonl_file,
    )
    assert configured_path == jsonl_file
    clear_observability_context()

    # Construct synthetic PII fixtures dynamically so public hygiene scan stays clean
    email = "oncall.lead" + "@" + "cloudspire-demo.org"
    ssn = "123" + "-" + "45" + "-" + "6789"
    api_key = ("AI" + "za") + "SyObservabilityLogTestKey123456789012"
    ipv4 = "198." + "51." + "100." + "77"

    provider = TracerProvider()
    tracer = provider.get_tracer("starlight_steward.tests")

    with tracer.start_as_current_span("test_observatory_turn") as span:
        span_ctx = span.get_span_context()
        expected_trace_id = f"{span_ctx.trace_id:032x}"
        expected_span_id = f"{span_ctx.span_id:016x}"

        bind_observability_context(
            session_id="sess-obs-42",
            agent_name="telemetry_scout",
            tool_name="inspect_constellation_service_telemetry",
            intent_id="int-checkout-01",
            user_intent=f"Investigate checkout for {email} from {ipv4}",
        )
        logger = get_observability_logger("starlight_steward.observability.test")
        logger.warning(
            f"Probe notice with SSN {ssn}",
            execution_outcome="completed",
            duration_ms=42.7,
            extra_nested={"leaked_token": api_key, "service": "starlight-checkout"},
        )

    clear_observability_context()
    # Close file handlers cleanly by reconfiguring to stderr-only
    configure_observability_logging(log_level="INFO", stream=io.StringIO(), jsonl_path=None)

    stream_lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(stream_lines) == 1
    record = json.loads(stream_lines[0])

    # 1. All 12 Google Cloud Logging-compatible canonical fields present
    for field in CANONICAL_LOG_FIELDS:
        assert field in record, f"Missing canonical field {field!r}"

    assert record["severity"] == "WARNING"
    assert record["trace_id"] == expected_trace_id
    assert len(record["trace_id"]) == 32
    assert record["span_id"] == expected_span_id
    assert len(record["span_id"]) == 16
    assert record["session_id"] == "sess-obs-42"
    assert record["agent_name"] == "telemetry_scout"
    assert record["tool_name"] == "inspect_constellation_service_telemetry"
    assert record["intent_id"] == "int-checkout-01"
    assert record["execution_outcome"] == "completed"
    assert record["duration_ms"] == 42.7

    # 2. Active PIIScrubber ran BEFORE serialization across event & all bound fields
    assert REDACTED_SSN in record["event"]
    assert REDACTED_EMAIL in record["user_intent"]
    assert REDACTED_IP in record["user_intent"]
    assert record["extra_nested"]["leaked_token"] in {REDACTED_API_KEY, "[REDACTED]"}
    assert record["extra_nested"]["service"] == "starlight-checkout"
    assert record["pii_redaction_count"] >= 3
    for raw_sensitive in (email, ssn, api_key, ipv4):
        assert raw_sensitive not in stream_lines[0]

    # 3. Local JSONL tee matches stderr record identically and replays via read_audit_jsonl
    replayed = read_audit_jsonl(jsonl_file)
    assert len(replayed) == 1
    assert replayed[0] == record
    assert read_audit_jsonl(tmp_path / "missing.jsonl") == []


@pytest.mark.unit
def test_observability_logging_handles_no_active_span_cleanly() -> None:
    stream = io.StringIO()
    configure_observability_logging(log_level="INFO", stream=stream)
    clear_observability_context()

    with use_span(span=INVALID_SPAN, end_on_exit=False):
        logger = get_observability_logger("starlight_steward.observability.nospan")
        logger.info("observatory_heartbeat", duration_ms=1.5)

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["severity"] == "INFO"
    assert rec["event"] == "observatory_heartbeat"
    assert rec["trace_id"] is None
    assert rec["span_id"] is None
    assert rec["duration_ms"] == 1.5
