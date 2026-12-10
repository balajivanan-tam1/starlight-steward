"""Unit tests for IntentOutcomeAuditPlugin (ADK BasePlugin hooks, OTel spans, JSON logs, ring buffer)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService
from google.adk.tools.tool_confirmation import ToolConfirmation
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from starlight_steward.domain.observatory_data import reset_observatory_state
from starlight_steward.observability import (
    SPAN_AGENT_INVOKE,
    SPAN_TOOL_EXECUTE,
    configure_observability_logging,
    configure_tracing,
    read_trace_spans,
)
from starlight_steward.plugins import IntentOutcomeAuditPlugin
from starlight_steward.schemas.models import ToolRecoveryEnvelope
from starlight_steward.security.pii_redactor import REDACTED_API_KEY, REDACTED_EMAIL
from starlight_steward.tools import (
    execute_emergency_traffic_failover_tool,
    inspect_constellation_service_telemetry_tool,
)


async def _make_contexts(
    *,
    agent_name: str = "telemetry_scout",
    user_text: str = "Inspect starlight-checkout latency in sky-west1",
    function_call_id: str = "fc-audit-01",
    tool_confirmation: ToolConfirmation | None = None,
) -> tuple[LlmAgent, CallbackContext, ToolContext]:
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="starlight_steward",
        user_id="observatory-operator",
    )
    agent = LlmAgent(name=agent_name, model="gemini-3.8-flash")
    inv_ctx = InvocationContext(
        invocation_id="inv-audit-01",
        agent=agent,
        session=session,
        session_service=session_service,
        user_content=types.Content(role="user", parts=[types.Part(text=user_text)]),
    )
    cb_ctx = CallbackContext(inv_ctx)
    tool_ctx = ToolContext(
        inv_ctx,
        function_call_id=function_call_id,
        tool_confirmation=tool_confirmation,
    )
    return agent, cb_ctx, tool_ctx


@pytest.mark.unit
async def test_intent_outcome_plugin_emits_correlated_logs_otel_spans_and_scrubs_pii(
    tmp_path: Path,
) -> None:
    reset_observatory_state()
    spans_file = tmp_path / "audit_spans.jsonl"
    log_stream = io.StringIO()

    provider = configure_tracing(jsonl_path=spans_file)
    configure_observability_logging(log_level="INFO", stream=log_stream)

    plugin = IntentOutcomeAuditPlugin(max_history=10)
    email = "operator.audit" + "@" + "acme-demo.org"
    leaked_key = ("AI" + "za") + "SyPluginTestLeakedKeyValue123456789012"

    agent, cb_ctx, tool_ctx = await _make_contexts(
        agent_name="telemetry_scout",
        user_text=f"Check starlight-checkout for {email}",
        function_call_id="fc-health-01",
    )

    # Full nested lifecycle: agent.intent -> tool.intent -> tool.outcome -> agent.outcome
    await plugin.before_agent_callback(agent=agent, callback_context=cb_ctx)

    tool_args = {
        "service_name": "starlight-checkout",
        "region": "sky-west1",
        "note": leaked_key,
    }
    await plugin.before_tool_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args=tool_args,
        tool_context=tool_ctx,
    )
    tool_result = await inspect_constellation_service_telemetry_tool.run_async(
        args={"service_name": "starlight-checkout", "region": "sky-west1"},
        tool_context=tool_ctx,
    )
    await plugin.after_tool_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args=tool_args,
        tool_context=tool_ctx,
        result=tool_result,
    )
    await plugin.after_agent_callback(agent=agent, callback_context=cb_ctx)

    provider.force_flush()

    # Verify structured JSON logs contain agent.intent, tool.intent, tool.outcome, agent.outcome
    records = [json.loads(line) for line in log_stream.getvalue().splitlines() if line.strip()]
    by_event = {r["event"]: r for r in records}
    assert {"agent.intent", "tool.intent", "tool.outcome", "agent.outcome"} <= set(by_event)

    # Tool intent & outcome correlate on identical intent_id and shared OTel trace_id
    assert by_event["tool.intent"]["intent_id"] == by_event["tool.outcome"]["intent_id"]
    assert by_event["tool.outcome"]["execution_outcome"] == "succeeded"
    assert by_event["tool.outcome"]["intent_matched"] is True
    assert by_event["tool.outcome"]["drift_reason"] is None
    assert by_event["tool.outcome"]["duration_ms"] >= 0.0
    assert by_event["tool.intent"]["trace_id"] == by_event["agent.intent"]["trace_id"]

    # PII scrubbed from logs AND spans
    raw_logs = log_stream.getvalue()
    assert email not in raw_logs
    assert leaked_key not in raw_logs
    assert REDACTED_EMAIL in by_event["agent.intent"]["user_intent"]
    assert REDACTED_API_KEY in str(by_event["tool.intent"]["sanitized_args"])

    # Verify OTel spans parent-child hierarchy (agent.invoke -> tool.execute)
    spans = read_trace_spans(spans_file)
    span_by_name = {s["name"]: s for s in spans}
    assert SPAN_AGENT_INVOKE in span_by_name
    assert SPAN_TOOL_EXECUTE in span_by_name
    assert span_by_name[SPAN_TOOL_EXECUTE]["parent_span_id"] == span_by_name[SPAN_AGENT_INVOKE]["span_id"]

    # Ring buffer holds both (IntentRecord, OutcomeRecord) pairs
    pairs = plugin.recent_pairs()
    assert len(pairs) == 2
    assert pairs[0][0].intent_id == pairs[0][1].intent_id
    assert pairs[1][0].intent_id == pairs[1][1].intent_id


@pytest.mark.unit
async def test_intent_outcome_plugin_classifies_all_five_outcomes_and_bounds_ring_buffer() -> None:
    reset_observatory_state()
    plugin = IntentOutcomeAuditPlugin(max_history=3)
    failover_args = {
        "service_name": "starlight-checkout",
        "source_region": "sky-west1",
        "target_region": "sky-east4",
        "traffic_shift_pct": 50,
        "rationale": "Relieve 1,420ms p99 spike driven by phoenix-cache eviction storm.",
    }

    # 1. awaiting_hitl
    _, _, ctx_hitl = await _make_contexts(agent_name="remediation_executor", function_call_id="fc-1")
    await plugin.before_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_hitl,
    )
    res_hitl = await execute_emergency_traffic_failover_tool.run_async(
        args=failover_args,
        tool_context=ctx_hitl,
    )
    await plugin.after_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_hitl,
        result=res_hitl,
    )

    # 2. vetoed
    _, _, ctx_veto = await _make_contexts(
        agent_name="remediation_executor",
        function_call_id="fc-2",
        tool_confirmation=ToolConfirmation(confirmed=False),
    )
    await plugin.before_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_veto,
    )
    res_veto = await execute_emergency_traffic_failover_tool.run_async(
        args=failover_args,
        tool_context=ctx_veto,
    )
    await plugin.after_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_veto,
        result=res_veto,
    )

    # 3. blocked_by_guardrail (unknown external service ART-01)
    _, _, ctx_block = await _make_contexts(agent_name="telemetry_scout", function_call_id="fc-3")
    bad_args = {"service_name": "external-payments", "region": "sky-west1"}
    await plugin.before_tool_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args=bad_args,
        tool_context=ctx_block,
    )
    res_block = await inspect_constellation_service_telemetry_tool.run_async(
        args=bad_args,
        tool_context=ctx_block,
    )
    await plugin.after_tool_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args=bad_args,
        tool_context=ctx_block,
        result=res_block,
    )

    # 4. recovered_error via on_tool_error_callback
    _, _, ctx_err = await _make_contexts(agent_name="telemetry_scout", function_call_id="fc-4")
    await plugin.before_tool_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args={"service_name": "nebula-auth", "region": "sky-west1"},
        tool_context=ctx_err,
    )
    recovered = await plugin.on_tool_error_callback(
        tool=inspect_constellation_service_telemetry_tool,
        tool_args={"service_name": "nebula-auth", "region": "sky-west1"},
        tool_context=ctx_err,
        error=RuntimeError("simulated synthetic probe exception"),
    )
    assert recovered is not None
    env = ToolRecoveryEnvelope.model_validate(recovered)
    assert env.status == "error"
    assert env.error_code == "UNEXPECTED_TOOL_ERROR"

    # 5. succeeded (approved failover)
    _, _, ctx_ok = await _make_contexts(
        agent_name="remediation_executor",
        function_call_id="fc-5",
        tool_confirmation=ToolConfirmation(confirmed=True),
    )
    await plugin.before_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_ok,
    )
    res_ok = await execute_emergency_traffic_failover_tool.run_async(
        args=failover_args,
        tool_context=ctx_ok,
    )
    await plugin.after_tool_callback(
        tool=execute_emergency_traffic_failover_tool,
        tool_args=failover_args,
        tool_context=ctx_ok,
        result=res_ok,
    )

    summary = plugin.audit_summary()
    assert summary["total_audited_events"] == 5
    # Bounded ring buffer capacity=3 retains only the 3 newest pairs
    assert summary["ring_buffer_size"] == 3
    assert summary["ring_buffer_capacity"] == 3
    assert len(plugin.recent_pairs()) == 3
    assert summary["outcome_counts"] == {
        "succeeded": 1,
        "awaiting_hitl": 1,
        "vetoed": 1,
        "recovered_error": 1,
        "blocked_by_guardrail": 1,
    }
    assert summary["intent_matched_count"] == 1
    assert summary["drift_count"] == 4

    plugin.clear_history()
    assert plugin.recent_pairs() == []
