"""Phase 6 tests for the Interactive Observatory Console (--demo-offline, Wax-Seal HITL, PII scrub, OTel, Memory Crystals)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from rich.console import Console

from starlight_steward.cli.console import main
from starlight_steward.config.settings import reset_settings_cache
from starlight_steward.domain.observatory_data import reset_observatory_state
from starlight_steward.security.pii_redactor import REDACTED_EMAIL, REDACTED_SSN


def _load_jsonl(path: Path) -> list[dict[str, object]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


@pytest.mark.unit
def test_console_demo_offline_auto_seal_scrubs_pii_captures_audit_traces_and_crystals(
    tmp_path: Path,
) -> None:
    examples_dir = tmp_path / "examples"
    work_dir = tmp_path / "work"
    console = Console(record=True, width=140)

    try:
        exit_code = main(
            [
                "--demo-offline",
                "--auto-seal",
                "--export-examples",
                "--examples-dir",
                str(examples_dir),
                "--work-dir",
                str(work_dir),
            ],
            console=console,
        )
        assert exit_code == 0

        rendered = console.export_text()
        # 1. Constellation Health Banner & model routing tiers
        for expected in (
            "THE GRAND CLOUDSPIRE OBSERVATORY",
            "starlight-checkout",
            "moonbeam-ledger",
            "nebula-auth",
            "phoenix-cache",
            "aurora-stream",
            "gemini-3.8-flash",
            "gemini-4-hydrogen",
            "gemini-4-carbon",
            "Nominal",
            "Degraded",
            "Anomaly",
        ):
            assert expected in rendered

        # 2. All showcase pillars visibly executed
        for stage_marker in (
            "Parallel Telemetry & FinOps Scan",
            "Prompt-Injection Defense",
            "INTERCEPTED",
            "Active PII Redaction",
            REDACTED_EMAIL,
            REDACTED_SSN,
            "Guided Error Recovery",
            "UNKNOWN_OBSERVATORY_REGION",
            "WAX-SEAL GATE",
            "WAX SEAL APPLIED",
            "MEMORY CRYSTAL FORGED ASYNCHRONOUSLY",
            "Live Intent vs. Outcome Audit Trail",
            "OpenTelemetry Span Waterfall",
        ):
            assert stage_marker in rendered

        # 3. Verify exported JSONL telemetry proof artifact
        telemetry_path = examples_dir / "sample_telemetry_output.jsonl"
        traces_path = examples_dir / "sample_otel_trace.jsonl"
        assert telemetry_path.exists()
        assert traces_path.exists()

        demo_email = "pilot.aria" + "@" + "example.com"
        demo_ssn = "-".join(("123", "45", "6789"))

        raw_telemetry = telemetry_path.read_text(encoding="utf-8")
        raw_traces = traces_path.read_text(encoding="utf-8")
        assert demo_email not in raw_telemetry
        assert demo_ssn not in raw_telemetry
        assert demo_email not in raw_traces
        assert demo_ssn not in raw_traces
        assert REDACTED_EMAIL in raw_telemetry
        assert REDACTED_SSN in raw_telemetry

        events = _load_jsonl(telemetry_path)
        intent_ids = {
            str(e["intent_id"])
            for e in events
            if e.get("event") in {"tool.intent", "agent.intent"} and e.get("intent_id")
        }
        outcome_ids = {
            str(e["intent_id"])
            for e in events
            if e.get("event") in {"tool.outcome", "agent.outcome"} and e.get("intent_id")
        }
        assert len(intent_ids) >= 8
        assert intent_ids == outcome_ids

        outcomes = {str(e.get("execution_outcome")) for e in events if e.get("execution_outcome")}
        assert {"succeeded", "awaiting_hitl", "blocked_by_guardrail"}.issubset(outcomes)
        assert any(e.get("event") == "memory.crystal_forged" for e in events)
        assert any(e.get("event") == "model.routed" for e in events)
        assert any(e.get("event") == "guardrail.blocked" for e in events)

        # 4. Verify exported OpenTelemetry spans share a coherent trace hierarchy
        spans = _load_jsonl(traces_path)
        assert len(spans) >= 12
        trace_ids = {str(s["trace_id"]) for s in spans if s.get("trace_id")}
        assert len(trace_ids) == 1
        span_names = {str(s["name"]) for s in spans}
        assert {
            "observatory.turn",
            "agent.invoke",
            "tool.execute",
            "guardrail.inspect",
            "memory.async_consolidate",
        }.issubset(span_names)

        # 5. Verify forged SQLite Memory Crystals contain zero raw PII
        memory_db = work_dir / "observatory_demo_memory.db"
        assert memory_db.exists()
        with sqlite3.connect(str(memory_db)) as conn:
            rows = conn.execute(
                "SELECT content_text, metadata_json FROM memory_crystals WHERE category = 'session_memory'"
            ).fetchall()
        assert len(rows) >= 2
        blob = "\n".join(f"{r[0]}\n{r[1]}" for r in rows)
        assert demo_email not in blob
        assert demo_ssn not in blob
        assert REDACTED_EMAIL in blob
        assert REDACTED_SSN in blob
    finally:
        reset_observatory_state()


@pytest.mark.unit
def test_console_demo_offline_interactive_veto_honors_operator_abort(tmp_path: Path) -> None:
    console = Console(record=True, width=140)
    try:
        exit_code = main(
            ["--demo-offline", "--work-dir", str(tmp_path)],
            console=console,
            input_fn=lambda _prompt: "VETO",
        )
        assert exit_code == 0
        rendered = console.export_text()
        assert "WAX SEAL VETOED" in rendered
        assert "vetoed_by_operator" in rendered
    finally:
        reset_observatory_state()


@pytest.mark.unit
def test_committed_example_proof_artifacts_are_valid_and_scrubbed() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    telemetry_path = repo_root / "examples" / "sample_telemetry_output.jsonl"
    traces_path = repo_root / "examples" / "sample_otel_trace.jsonl"
    assert telemetry_path.exists()
    assert traces_path.exists()

    demo_email = "pilot.aria" + "@" + "example.com"
    demo_ssn = "-".join(("123", "45", "6789"))

    raw_tel = telemetry_path.read_text(encoding="utf-8")
    raw_trc = traces_path.read_text(encoding="utf-8")
    assert demo_email not in raw_tel
    assert demo_ssn not in raw_tel
    assert demo_email not in raw_trc
    assert demo_ssn not in raw_trc
    assert REDACTED_EMAIL in raw_tel
    assert REDACTED_SSN in raw_tel

    tel_events = _load_jsonl(telemetry_path)
    trace_spans = _load_jsonl(traces_path)
    assert len(tel_events) >= 20
    assert len(trace_spans) >= 10
    span_trace_ids = {str(s["trace_id"]) for s in trace_spans if s.get("trace_id")}
    log_trace_ids = {str(e["trace_id"]) for e in tel_events if e.get("trace_id")}
    assert span_trace_ids == log_trace_ids


@pytest.mark.unit
def test_console_live_mode_gracefully_reports_missing_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    reset_settings_cache()
    console = Console(record=True, width=120)
    try:
        exit_code = main(["--live"], console=console)
        assert exit_code == 1
        rendered = console.export_text()
        assert "Live LLM credentials not detected" in rendered
        assert "--demo-offline" in rendered
    finally:
        reset_settings_cache()
