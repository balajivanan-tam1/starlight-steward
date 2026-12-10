"""Intent vs. Outcome Audit Plugin for Starlight Steward (ADK ``BasePlugin``).

Hooks ``before_agent_callback``, ``after_agent_callback``, ``before_tool_callback``,
``after_tool_callback``, and ``on_tool_error_callback`` to:
1. Generate a unique ``intent_id`` and start a correlated OpenTelemetry child span
   (``agent.invoke`` / ``tool.execute``) before execution.
2. Emit PII-scrubbed structured JSON events ``agent.intent`` / ``tool.intent`` with
   ``intent_id``, ``user_intent``, ``intended_action``, ``sanitized_args``, and ``started_at``.
3. Correlate execution completion or error by ``intent_id``, compute ``duration_ms``,
   classify ``execution_outcome`` (``succeeded`` | ``awaiting_hitl`` | ``vetoed`` |
   ``recovered_error`` | ``blocked_by_guardrail``), evaluate ``intent_matched`` +
   ``drift_reason``, close the OTel span, and emit ``agent.outcome`` / ``tool.outcome``.
4. Maintain a thread-safe bounded ring buffer of recent ``(IntentRecord, OutcomeRecord)``
   pairs for live display in the Observatory Console.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, cast

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from opentelemetry import context as otel_context
from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode

from starlight_steward.observability.logging import get_observability_logger
from starlight_steward.observability.tracing import (
    SPAN_AGENT_INVOKE,
    SPAN_TOOL_EXECUTE,
    get_observatory_tracer,
    set_scrubbed_span_attributes,
)
from starlight_steward.schemas.models import (
    AutonomyTierLiteral,
    GovernanceVerdictLiteral,
    IntentRecord,
    OutcomeRecord,
    RegionNameLiteral,
    ServiceNameLiteral,
    SpecialistNameLiteral,
)
from starlight_steward.security.pii_redactor import PIIScrubber
from starlight_steward.tools.errors import build_unexpected_error_envelope

_LOGGER = get_observability_logger("starlight_steward.plugins.intent_outcome")

ExecutionOutcomeLiteral = Literal[
    "succeeded",
    "awaiting_hitl",
    "vetoed",
    "recovered_error",
    "blocked_by_guardrail",
]

_VALID_SERVICES: frozenset[str] = frozenset(
    {
        "starlight-checkout",
        "moonbeam-ledger",
        "nebula-auth",
        "phoenix-cache",
        "aurora-stream",
    }
)
_VALID_REGIONS: frozenset[str] = frozenset(
    {
        "sky-west1",
        "sky-east4",
        "aether-central1",
    }
)
_VALID_SPECIALISTS: frozenset[str] = frozenset(
    {
        "telemetry_scout",
        "finops_alchemist",
        "root_cause_architect",
        "remediation_executor",
        "observatory_scribe",
        "archmage_critic",
    }
)
_GUARDRAIL_ERROR_CODES: frozenset[str] = frozenset(
    {
        "UNKNOWN_OBSERVATORY_SERVICE",
        "UNKNOWN_OBSERVATORY_REGION",
        "CONSTITUTION_POLICY_DENIED",
        "BLAST_RADIUS_EXCEEDED",
        "MISSING_ROLLBACK_PLAN",
        "GUARDRAIL_BLOCKED",
        "PROMPT_INJECTION_BLOCKED",
        "MODEL_ARMOR_BLOCKED",
    }
)
_HITL_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "execute_emergency_traffic_failover",
        "commit_capacity_budget_reallocation",
    }
)


@dataclass
class _PendingExecution:
    intent_id: str
    session_id: str
    agent_name: str
    tool_name: str | None
    user_intent: str
    intended_action: str
    sanitized_args: dict[str, Any]
    started_at_utc: datetime
    started_monotonic: float
    intent_record: IntentRecord
    span: Span
    otel_token: Any


def _extract_user_intent(context: CallbackContext | ToolContext) -> str:
    """Safely extract the current turn's operator prompt from ADK context."""
    state_intent = context.state.get("user_intent")
    if isinstance(state_intent, str) and state_intent.strip():
        return state_intent.strip()[:500]
    user_content = getattr(context, "user_content", None)
    if user_content is not None:
        parts = getattr(user_content, "parts", None) or []
        texts = [str(p.text).strip() for p in parts if getattr(p, "text", None)]
        joined = " ".join(t for t in texts if t)
        if joined:
            return joined[:500]
    return "observatory_operation"


def _extract_session_id(context: CallbackContext | ToolContext) -> str:
    session = getattr(context, "session", None)
    raw = getattr(session, "id", None) if session is not None else None
    if isinstance(raw, str) and len(raw.strip()) >= 3:
        return raw.strip()[:64]
    return "sess-unknown"


def _extract_agent_name(context: CallbackContext | ToolContext, fallback: str = "starlight_steward") -> str:
    agent_name = getattr(context, "agent_name", None)
    if isinstance(agent_name, str) and agent_name.strip():
        return agent_name.strip()
    return fallback


def _map_specialist(agent_name: str, tool_name: str | None) -> SpecialistNameLiteral:
    normalized = agent_name.strip().lower()
    if normalized in _VALID_SPECIALISTS:
        return cast(SpecialistNameLiteral, normalized)
    if tool_name in {
        "inspect_constellation_service_telemetry",
        "diagnose_service_latency_anomaly",
    }:
        return "telemetry_scout"
    if tool_name == "simulate_capacity_rightsizing_savings":
        return "finops_alchemist"
    if tool_name == "retrieve_historical_incident_runbooks":
        return "root_cause_architect"
    if tool_name in _HITL_TOOL_NAMES:
        return "remediation_executor"
    return "observatory_scribe"


def _infer_domain(
    tool_name: str | None,
    specialist: SpecialistNameLiteral,
) -> Literal["reliability", "finops", "multi_domain", "remediation", "governance", "out_of_scope"]:
    if tool_name in _HITL_TOOL_NAMES or specialist == "remediation_executor":
        return "remediation"
    if tool_name == "simulate_capacity_rightsizing_savings" or specialist == "finops_alchemist":
        return "finops"
    if specialist == "archmage_critic":
        return "governance"
    if specialist in {"telemetry_scout", "root_cause_architect"}:
        return "reliability"
    return "multi_domain"


def _extract_targets(args: dict[str, Any]) -> tuple[list[ServiceNameLiteral], list[RegionNameLiteral]]:
    services: list[ServiceNameLiteral] = []
    regions: list[RegionNameLiteral] = []

    for key in ("service", "service_name"):
        val = args.get(key)
        if isinstance(val, str) and val in _VALID_SERVICES and val not in services:
            services.append(cast(ServiceNameLiteral, val))

    impacted = args.get("impacted_services")
    if isinstance(impacted, list):
        for item in impacted:
            if isinstance(item, str) and item in _VALID_SERVICES and item not in services:
                services.append(cast(ServiceNameLiteral, item))

    for key in ("region", "source_region", "target_region", "failover_target_region"):
        val = args.get(key)
        if isinstance(val, str) and val in _VALID_REGIONS and val not in regions:
            regions.append(cast(RegionNameLiteral, val))

    return services, regions


def _classify_tool_outcome(
    result: dict[str, Any] | None,
    tool_context: ToolContext,
) -> tuple[ExecutionOutcomeLiteral, bool, str | None, GovernanceVerdictLiteral, bool | None]:
    """Classify tool result into ``(execution_outcome, intent_matched, drift_reason, verdict, wax_seal_approved)``."""
    payload = result if isinstance(result, dict) else {}
    status = str(payload.get("status", "")).lower()
    error_code = str(payload.get("error_code", "")).upper()
    error_text = str(payload.get("error", "") or payload.get("diagnosis", "") or payload.get("error_message", ""))
    error_lower = error_text.lower()

    # 1. Explicit operator veto / rejection
    if (
        status == "vetoed_by_operator"
        or error_code == "WAX_SEAL_REJECTED"
        or ("rejected" in error_lower and "tool call" in error_lower)
    ):
        return (
            "vetoed",
            False,
            f"Operator vetoed the intended action at the Wax-Seal gate ({error_text or status}).",
            "require_human_approval",
            False,
        )

    # 2. HITL pause awaiting human operator confirmation
    has_pending_confirmation = bool(tool_context.actions.requested_tool_confirmations)
    if (
        status == "awaiting_human_confirmation"
        or error_code == "WAX_SEAL_REQUIRED"
        or ("requires confirmation" in error_lower)
        or (has_pending_confirmation and status not in {"ok", "executed"})
    ):
        return (
            "awaiting_hitl",
            False,
            "Deferred at Wax-Seal HITL gate awaiting explicit human operator confirmation.",
            "require_human_approval",
            None,
        )

    # 3. Constitutional / security guardrail block
    if (
        payload.get("blocked_by_guardrail") is True
        or status == "blocked_by_policy"
        or error_code in _GUARDRAIL_ERROR_CODES
    ):
        reason = error_text or f"Blocked by guardrail ({error_code or 'POLICY_DENIED'})"
        return (
            "blocked_by_guardrail",
            False,
            f"Blocked by guardrail ({error_code or 'POLICY_DENIED'}): {reason[:300]}",
            "deny",
            None,
        )

    # 4. Guided / recoverable tool error
    if status in {"error", "retryable_error", "fatal_error"} or bool(payload.get("error")):
        code_label = error_code or "TOOL_ERROR"
        reason = error_text or "Tool returned a guided recovery error envelope."
        return (
            "recovered_error",
            False,
            f"Recovered tool error ({code_label}): {reason[:300]}",
            "allow",
            None,
        )

    # 5. Clean execution success
    wax_approved: bool | None = None
    if payload.get("wax_seal_approval_id"):
        wax_approved = True
    return ("succeeded", True, None, "allow", wax_approved)


def _outcome_to_record_status(
    execution_outcome: ExecutionOutcomeLiteral,
) -> Literal["completed", "dry_run_completed", "awaiting_wax_seal", "refused", "failed"]:
    mapping: dict[
        ExecutionOutcomeLiteral,
        Literal["completed", "dry_run_completed", "awaiting_wax_seal", "refused", "failed"],
    ] = {
        "succeeded": "completed",
        "awaiting_hitl": "awaiting_wax_seal",
        "vetoed": "refused",
        "blocked_by_guardrail": "refused",
        "recovered_error": "failed",
    }
    return mapping[execution_outcome]


class IntentOutcomeAuditPlugin(BasePlugin):
    """ADK ``BasePlugin`` auditing Intent vs. Outcome with OTel spans, JSON logs, and ring buffer."""

    def __init__(
        self,
        *,
        name: str = "intent_outcome_audit_plugin",
        max_history: int = 200,
        scrubber: PIIScrubber | None = None,
    ) -> None:
        super().__init__(name=name)
        self._scrubber = scrubber or PIIScrubber()
        self._lock = threading.RLock()
        self._pending_agents: dict[tuple[str, str], list[_PendingExecution]] = {}
        self._pending_tools: dict[str, list[_PendingExecution]] = {}
        self._history: deque[tuple[IntentRecord, OutcomeRecord]] = deque(maxlen=max(1, max_history))
        self._outcome_counts: dict[ExecutionOutcomeLiteral, int] = {
            "succeeded": 0,
            "awaiting_hitl": 0,
            "vetoed": 0,
            "recovered_error": 0,
            "blocked_by_guardrail": 0,
        }
        self._total_duration_ms: float = 0.0
        self._intent_matched_count: int = 0

    def _new_id(self, prefix: str) -> str:
        return f"{prefix}-{uuid.uuid4().hex[:12]}"

    def _build_intent_record(
        self,
        *,
        intent_id: str,
        session_id: str,
        agent_name: str,
        tool_name: str | None,
        user_intent: str,
        sanitized_args: dict[str, Any],
        started_at_utc: datetime,
    ) -> IntentRecord:
        specialist = _map_specialist(agent_name, tool_name)
        services, regions = _extract_targets(sanitized_args)
        domain = _infer_domain(tool_name, specialist)
        requires_wax_seal = tool_name in _HITL_TOOL_NAMES
        autonomy_tier: AutonomyTierLiteral = (
            "tier_2_human_gated"
            if requires_wax_seal
            else ("tier_1_advisory" if domain in {"finops", "governance", "multi_domain"} else "tier_0_read_only")
        )
        summary_text = (
            f"Tool intent {tool_name} by {agent_name}: {user_intent}"
            if tool_name
            else f"Agent intent {agent_name}: {user_intent}"
        )
        return IntentRecord(
            intent_id=intent_id,
            session_id=session_id,
            primary_domain=domain,
            target_services=services,
            target_regions=regions,
            selected_specialists=[specialist],
            autonomy_tier=autonomy_tier,
            requires_wax_seal=requires_wax_seal,
            confidence=1.0,
            summary=summary_text[:500],
            recorded_at_utc=started_at_utc,
        )

    def _record_pair(
        self,
        pending: _PendingExecution,
        *,
        execution_outcome: ExecutionOutcomeLiteral,
        intent_matched: bool,
        drift_reason: str | None,
        policy_verdict: GovernanceVerdictLiteral,
        wax_seal_approved: bool | None,
        duration_ms: float,
        citations: list[str] | None = None,
    ) -> OutcomeRecord:
        specialist = _map_specialist(pending.agent_name, pending.tool_name)
        summary_base = (
            f"{pending.intended_action} -> {execution_outcome} "
            f"(intent_matched={intent_matched}, duration_ms={duration_ms:.2f})"
        )
        if drift_reason:
            summary_base = f"{summary_base}: {drift_reason}"

        outcome_record = OutcomeRecord(
            outcome_id=self._new_id("out"),
            intent_id=pending.intent_id,
            session_id=pending.session_id,
            status=_outcome_to_record_status(execution_outcome),
            executing_agents=[specialist],
            tools_invoked=[pending.tool_name] if pending.tool_name else [],
            policy_verdict=policy_verdict,
            wax_seal_approved=wax_seal_approved,
            citation_ids=citations or [],
            duration_ms=round(max(0.0, duration_ms), 3),
            summary=summary_base[:800],
            recorded_at_utc=datetime.now(UTC),
        )
        with self._lock:
            self._history.append((pending.intent_record, outcome_record))
            self._outcome_counts[execution_outcome] += 1
            self._total_duration_ms += duration_ms
            if intent_matched:
                self._intent_matched_count += 1
        return outcome_record

    def _close_span(
        self,
        pending: _PendingExecution,
        *,
        execution_outcome: ExecutionOutcomeLiteral,
        intent_matched: bool,
        drift_reason: str | None,
        duration_ms: float,
    ) -> None:
        set_scrubbed_span_attributes(
            pending.span,
            {
                "observatory.intent_id": pending.intent_id,
                "observatory.execution_outcome": execution_outcome,
                "observatory.intent_matched": intent_matched,
                "observatory.drift_reason": drift_reason or "",
                "observatory.duration_ms": round(duration_ms, 3),
            },
            scrubber=self._scrubber,
        )
        if execution_outcome in {"recovered_error", "blocked_by_guardrail"}:
            pending.span.set_status(Status(StatusCode.ERROR, drift_reason or execution_outcome))
        with suppress(Exception):
            otel_context.detach(pending.otel_token)
        pending.span.end()

    # -----------------------------------------------------------------------
    # ADK BasePlugin Hooks (verified signatures for google-adk==2.16.0)
    # -----------------------------------------------------------------------

    async def before_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        intent_id = self._new_id("int")
        session_id = _extract_session_id(callback_context)
        raw_user_intent = _extract_user_intent(callback_context)
        clean_user_intent, _ = self._scrubber.scrub_text(raw_user_intent, emit_audit_log=False)
        started_at = datetime.now(UTC)
        intended_action = f"invoke_agent:{agent.name}"

        tracer = get_observatory_tracer()
        span = tracer.start_span(SPAN_AGENT_INVOKE)
        set_scrubbed_span_attributes(
            span,
            {
                "gen_ai.agent.name": agent.name,
                "observatory.intent_id": intent_id,
                "observatory.session_id": session_id,
                "observatory.user_intent": clean_user_intent,
                "observatory.intended_action": intended_action,
            },
            scrubber=self._scrubber,
        )
        token = otel_context.attach(trace.set_span_in_context(span))

        intent_record = self._build_intent_record(
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent.name,
            tool_name=None,
            user_intent=clean_user_intent,
            sanitized_args={},
            started_at_utc=started_at,
        )
        pending = _PendingExecution(
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent.name,
            tool_name=None,
            user_intent=clean_user_intent,
            intended_action=intended_action,
            sanitized_args={},
            started_at_utc=started_at,
            started_monotonic=time.monotonic(),
            intent_record=intent_record,
            span=span,
            otel_token=token,
        )

        key = (callback_context.invocation_id, agent.name)
        with self._lock:
            self._pending_agents.setdefault(key, []).append(pending)

        _LOGGER.info(
            "agent.intent",
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent.name,
            user_intent=clean_user_intent,
            intended_action=intended_action,
            sanitized_args={},
            started_at=started_at.isoformat(),
        )
        return None

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        key = (callback_context.invocation_id, agent.name)
        with self._lock:
            stack = self._pending_agents.get(key)
            pending = stack.pop() if stack else None
            if stack is not None and not stack:
                self._pending_agents.pop(key, None)

        if pending is None:
            return None

        duration_ms = round((time.monotonic() - pending.started_monotonic) * 1000.0, 3)
        guardrail_blocked = bool(callback_context.state.get("guardrail_blocked"))
        execution_outcome: ExecutionOutcomeLiteral = (
            "blocked_by_guardrail" if guardrail_blocked else "succeeded"
        )
        intent_matched = not guardrail_blocked
        drift_reason = (
            str(callback_context.state.get("guardrail_block_reason") or "Blocked by guardrail.")
            if guardrail_blocked
            else None
        )
        verdict: GovernanceVerdictLiteral = "deny" if guardrail_blocked else "allow"
        citations = [
            str(c) for c in callback_context.state.get("observed_citations", []) if isinstance(c, str)
        ]

        self._record_pair(
            pending,
            execution_outcome=execution_outcome,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
            policy_verdict=verdict,
            wax_seal_approved=None,
            duration_ms=duration_ms,
            citations=citations,
        )
        _LOGGER.info(
            "agent.outcome",
            intent_id=pending.intent_id,
            session_id=pending.session_id,
            agent_name=agent.name,
            user_intent=pending.user_intent,
            execution_outcome=execution_outcome,
            duration_ms=duration_ms,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
        )
        self._close_span(
            pending,
            execution_outcome=execution_outcome,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
            duration_ms=duration_ms,
        )
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        intent_id = self._new_id("int")
        session_id = _extract_session_id(tool_context)
        agent_name = _extract_agent_name(tool_context)
        raw_user_intent = _extract_user_intent(tool_context)
        clean_user_intent, _ = self._scrubber.scrub_text(raw_user_intent, emit_audit_log=False)
        sanitized_args_raw, _ = self._scrubber.scrub_payload(dict(tool_args), emit_audit_log=False)
        sanitized_args = cast(dict[str, Any], sanitized_args_raw)
        started_at = datetime.now(UTC)
        intended_action = f"execute_tool:{tool.name}"

        tracer = get_observatory_tracer()
        span = tracer.start_span(SPAN_TOOL_EXECUTE)
        set_scrubbed_span_attributes(
            span,
            {
                "gen_ai.tool.name": tool.name,
                "gen_ai.agent.name": agent_name,
                "observatory.intent_id": intent_id,
                "observatory.session_id": session_id,
                "observatory.user_intent": clean_user_intent,
                "observatory.intended_action": intended_action,
                "observatory.sanitized_args": sanitized_args,
            },
            scrubber=self._scrubber,
        )
        token = otel_context.attach(trace.set_span_in_context(span))

        intent_record = self._build_intent_record(
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent_name,
            tool_name=tool.name,
            user_intent=clean_user_intent,
            sanitized_args=sanitized_args,
            started_at_utc=started_at,
        )
        pending = _PendingExecution(
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent_name,
            tool_name=tool.name,
            user_intent=clean_user_intent,
            intended_action=intended_action,
            sanitized_args=sanitized_args,
            started_at_utc=started_at,
            started_monotonic=time.monotonic(),
            intent_record=intent_record,
            span=span,
            otel_token=token,
        )

        corr_key = tool_context.function_call_id or f"{tool_context.invocation_id}:{tool.name}"
        with self._lock:
            self._pending_tools.setdefault(corr_key, []).append(pending)

        _LOGGER.info(
            "tool.intent",
            intent_id=intent_id,
            session_id=session_id,
            agent_name=agent_name,
            tool_name=tool.name,
            user_intent=clean_user_intent,
            intended_action=intended_action,
            sanitized_args=sanitized_args,
            started_at=started_at.isoformat(),
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        _ = tool_args
        corr_key = tool_context.function_call_id or f"{tool_context.invocation_id}:{tool.name}"
        with self._lock:
            stack = self._pending_tools.get(corr_key)
            pending = stack.pop() if stack else None
            if stack is not None and not stack:
                self._pending_tools.pop(corr_key, None)

        if pending is None:
            return None

        duration_ms = round((time.monotonic() - pending.started_monotonic) * 1000.0, 3)
        (
            execution_outcome,
            intent_matched,
            drift_reason,
            verdict,
            wax_seal_approved,
        ) = _classify_tool_outcome(result, tool_context)

        citations = [
            str(c) for c in result.get("citations", []) if isinstance(c, str)
        ] if isinstance(result, dict) else []

        self._record_pair(
            pending,
            execution_outcome=execution_outcome,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
            policy_verdict=verdict,
            wax_seal_approved=wax_seal_approved,
            duration_ms=duration_ms,
            citations=citations,
        )
        _LOGGER.info(
            "tool.outcome",
            intent_id=pending.intent_id,
            session_id=pending.session_id,
            agent_name=pending.agent_name,
            tool_name=tool.name,
            user_intent=pending.user_intent,
            execution_outcome=execution_outcome,
            duration_ms=duration_ms,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
        )
        self._close_span(
            pending,
            execution_outcome=execution_outcome,
            intent_matched=intent_matched,
            drift_reason=drift_reason,
            duration_ms=duration_ms,
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        _ = tool_args
        corr_key = tool_context.function_call_id or f"{tool_context.invocation_id}:{tool.name}"
        with self._lock:
            stack = self._pending_tools.get(corr_key)
            pending = stack.pop() if stack else None
            if stack is not None and not stack:
                self._pending_tools.pop(corr_key, None)

        clean_err, _ = self._scrubber.scrub_text(str(error), emit_audit_log=False)
        drift_reason = f"Unhandled {type(error).__name__} intercepted and converted to recovery envelope: {clean_err[:240]}"
        recovery_envelope = build_unexpected_error_envelope(tool.name, error)

        if pending is not None:
            duration_ms = round((time.monotonic() - pending.started_monotonic) * 1000.0, 3)
            self._record_pair(
                pending,
                execution_outcome="recovered_error",
                intent_matched=False,
                drift_reason=drift_reason,
                policy_verdict="allow",
                wax_seal_approved=None,
                duration_ms=duration_ms,
            )
            _LOGGER.warning(
                "tool.outcome",
                intent_id=pending.intent_id,
                session_id=pending.session_id,
                agent_name=pending.agent_name,
                tool_name=tool.name,
                user_intent=pending.user_intent,
                execution_outcome="recovered_error",
                duration_ms=duration_ms,
                intent_matched=False,
                drift_reason=drift_reason,
            )
            self._close_span(
                pending,
                execution_outcome="recovered_error",
                intent_matched=False,
                drift_reason=drift_reason,
                duration_ms=duration_ms,
            )

        return recovery_envelope

    # -----------------------------------------------------------------------
    # Ring Buffer Accessors for Live Observatory Console Display
    # -----------------------------------------------------------------------

    def recent_pairs(
        self,
        limit: int | None = None,
    ) -> list[tuple[IntentRecord, OutcomeRecord]]:
        """Return recent ``(IntentRecord, OutcomeRecord)`` pairs (newest last)."""
        with self._lock:
            items = list(self._history)
        if limit is not None and limit > 0:
            return items[-limit:]
        return items

    def audit_summary(self) -> dict[str, Any]:
        """Return aggregate Intent-vs-Outcome statistics for live console dashboards."""
        with self._lock:
            total = sum(self._outcome_counts.values())
            avg_ms = round(self._total_duration_ms / total, 2) if total > 0 else 0.0
            drift_count = total - self._intent_matched_count
            return {
                "total_audited_events": total,
                "ring_buffer_size": len(self._history),
                "ring_buffer_capacity": self._history.maxlen,
                "intent_matched_count": self._intent_matched_count,
                "drift_count": drift_count,
                "average_duration_ms": avg_ms,
                "outcome_counts": dict(self._outcome_counts),
            }

    def clear_history(self) -> None:
        """Clear ring buffer and counters (primarily for tests)."""
        with self._lock:
            self._history.clear()
            for key in self._outcome_counts:
                self._outcome_counts[key] = 0
            self._total_duration_ms = 0.0
            self._intent_matched_count = 0
