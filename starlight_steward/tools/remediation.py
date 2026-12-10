"""Wax-Seal Remediation & FinOps Budget Commitment Tools (Dual HITL Hooks).

Implements BOTH ADK Human-in-the-Loop (HITL) mechanisms:

1. **Dynamic HITL Gate** — ``execute_emergency_traffic_failover``
2. **Static HITL Gate** — ``commit_capacity_budget_reallocation`` wrapped via
   ``FunctionTool(func=commit_capacity_budget_reallocation, require_confirmation=True)``
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Final

from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starlight_steward.domain.observatory_data import get_observatory_state
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import (
    CommitBudgetReallocationInput,
    CommitBudgetReallocationOutput,
    EmergencyTrafficFailoverInput,
    EmergencyTrafficFailoverOutput,
)
from starlight_steward.tools.errors import (
    VALID_REGIONS,
    VALID_SERVICES,
    build_error_envelope,
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)

_LOGGER = get_logger(__name__)

TIER_0_CRITICAL_SERVICES: Final[frozenset[str]] = frozenset(
    {
        "starlight-checkout",
        "moonbeam-ledger",
        "nebula-auth",
    }
)


def _extract_operator_metadata(tool_context: ToolContext | None) -> tuple[str, str]:
    default_handle = "observatory-steward-operator"
    default_comment = "Decision captured via ADK Wax-Seal confirmation."
    if tool_context is None or tool_context.tool_confirmation is None:
        return default_handle, default_comment
    payload = tool_context.tool_confirmation.payload
    if isinstance(payload, dict):
        handle = str(payload.get("approver_handle") or default_handle).strip()[:64]
        comment = str(payload.get("comment") or default_comment).strip()[:500]
        return handle or default_handle, comment or default_comment
    return default_handle, default_comment


def _record_citation(tool_context: ToolContext | None, source_id: str) -> None:
    if tool_context is None:
        return
    existing = list(tool_context.state.get("observed_citations", []))
    if source_id not in existing:
        existing.append(source_id)
        tool_context.state["observed_citations"] = existing


def execute_emergency_traffic_failover(
    service_name: str,
    source_region: str,
    target_region: str,
    traffic_shift_pct: int,
    rationale: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Shift live synthetic regional traffic away from a degraded region with Dynamic Wax-Seal HITL.

    Purpose:
        Rebalance synthetic regional traffic routing weights for a Grand Cloudspire Observatory
        service from a degraded ``source_region`` to a healthy ``target_region``, dynamically
        enforcing a Wax-Seal Human-in-the-Loop confirmation gate whenever ``traffic_shift_pct > 10``
        OR ``service_name`` is a Tier-0 critical service (``starlight-checkout``,
        ``moonbeam-ledger``, ``nebula-auth``).

    When to use:
        - After ``diagnose_service_latency_anomaly`` confirms degradation in ``source_region``
          and verifies ``target_region`` is in ``healthy_failover_candidates``.
        - For bounded canary shifts (``<= 10%``) on non-Tier-0 services (``phoenix-cache``,
          ``aurora-stream``) or human-confirmed emergency failovers on any Observatory service.

    When NOT to use:
        - Do NOT use before verifying telemetry and failover target health (ART-03).
        - Do NOT use for FinOps cost reductions or reserved crystal reallocations
          (use ``commit_capacity_budget_reallocation`` instead).
        - Do NOT pass identical ``source_region == target_region`` or external entities (ART-01).

    Args:
        service_name (str): Authorized Grand Cloudspire Observatory service name.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``. Example: ``"starlight-checkout"``.
        source_region (str): Degraded source Observatory region.
            Valid values: ``"sky-west1"``, ``"sky-east4"``, ``"aether-central1"``.
            Example: ``"sky-west1"``.
        target_region (str): Healthy destination Observatory region (must differ from ``source_region``).
            Valid values: ``"sky-west1"``, ``"sky-east4"``, ``"aether-central1"``.
            Example: ``"sky-east4"``.
        traffic_shift_pct (int): Percentage of traffic weight to shift from ``source_region``
            to ``target_region``. Units: percent (``%``). Valid range: ``1`` to ``100``.
            Shifts ``> 10`` (or any shift on Tier-0 services) require Wax-Seal confirmation.
            Example: ``50``.
        rationale (str): Evidence-backed engineering justification referencing observed telemetry.
            Length: ``10`` to ``800`` characters.
            Example: ``"Relieve 1,420ms p99 latency spike driven by phoenix-cache eviction storm."``.

    Returns:
        dict[str, Any]: JSON-serialized ``EmergencyTrafficFailoverOutput`` containing:
            - ``schema_version`` (str), ``tool_name`` (str), ``proposal_id`` (str).
            - ``status`` (str): One of ``"awaiting_human_confirmation"``,
              ``"vetoed_by_operator"``, or ``"executed"``.
            - ``wax_seal_required`` (bool), ``wax_seal_approval_id`` (str | None),
              ``approver_handle`` (str | None), ``routing_mutated`` (bool).
            - ``hint`` (str | None): ``"WAX SEAL REQUIRED: ..."`` prompt when awaiting approval.
            - ``blast_radius_summary`` (dict): Projected weights, latency relief, egress delta.
            - ``before_state`` (dict), ``after_state`` (dict), ``rollback_plan`` (str),
              ``receipt_id`` (str | None), ``summary`` (str), ``recorded_at_utc`` (str ISO-8601).

    Error/Recovery:
        Never raises unhandled exceptions. Invalid service/region names, identical
        ``source_region == target_region``, out-of-range ``traffic_shift_pct`` (outside ``1..100``),
        or short rationale (< 10 chars) return a ``ToolRecoveryEnvelope`` with ``status="error"``,
        ``error_code``, ``diagnosis``, ``recovery_instructions``, ``valid_options``, and
        ``suggested_next_tool``.
    """
    tool_name = "execute_emergency_traffic_failover"
    try:
        args = EmergencyTrafficFailoverInput.model_validate(
            {
                "service_name": service_name,
                "source_region": source_region,
                "target_region": target_region,
                "traffic_shift_pct": traffic_shift_pct,
                "rationale": rationale,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={
                "traffic_shift_pct_range": "1..100",
                "rationale_min_length": 10,
                "tier_0_services_always_gated": sorted(TIER_0_CRITICAL_SERVICES),
            },
            suggested_next_tool="diagnose_service_latency_anomaly",
        )

    try:
        store = get_observatory_state()
        is_tier_0 = args.service_name in TIER_0_CRITICAL_SERVICES
        requires_wax_seal = args.traffic_shift_pct > 10 or is_tier_0
        proposal_id = store.next_receipt_id("prop")
        before_preview, after_preview = store.preview_traffic_failover(
            args.service_name,
            args.source_region,
            args.target_region,
            args.traffic_shift_pct,
        )
        estimated_egress_delta_usd = round(args.traffic_shift_pct * 3.6, 2)
        rollback_plan = (
            f"Revert {args.service_name} traffic weights back to "
            f"{before_preview[f'{args.source_region}_weight_pct']}% in {args.source_region}."
        )

        blast_radius_summary: dict[str, Any] = {
            "wax_seal_gate": "dynamic_emergency_failover",
            "proposal_id": proposal_id,
            "service_name": args.service_name,
            "is_tier_0_service": is_tier_0,
            "source_region": args.source_region,
            "target_region": args.target_region,
            "traffic_shift_pct": args.traffic_shift_pct,
            "estimated_monthly_egress_delta_usd": estimated_egress_delta_usd,
            "before_state": before_preview,
            "projected_after_state": after_preview,
            "rollback_plan": rollback_plan,
            "rationale": args.rationale,
        }

        if requires_wax_seal:
            confirmation = tool_context.tool_confirmation if tool_context is not None else None
            if confirmation is None:
                hint = (
                    f"WAX SEAL REQUIRED: Approve emergency failover shifting "
                    f"{args.traffic_shift_pct}% of {args.service_name} "
                    f"({'Tier-0' if is_tier_0 else 'Core'}) traffic from {args.source_region} "
                    f"to {args.target_region} (est. +${estimated_egress_delta_usd:.2f}/mo egress). "
                    f"Rollback: {rollback_plan}"
                )
                store.record_pending_wax_seal(proposal_id, blast_radius_summary)
                if tool_context is not None:
                    tool_context.request_confirmation(
                        hint=hint,
                        payload=blast_radius_summary,
                    )
                    tool_context.actions.skip_summarization = True

                _LOGGER.info(
                    "failover_awaiting_wax_seal",
                    proposal_id=proposal_id,
                    service=args.service_name,
                    source_region=args.source_region,
                    target_region=args.target_region,
                    traffic_shift_pct=args.traffic_shift_pct,
                    is_tier_0=is_tier_0,
                )
                awaiting_out = EmergencyTrafficFailoverOutput(
                    status="awaiting_human_confirmation",
                    proposal_id=proposal_id,
                    wax_seal_required=True,
                    routing_mutated=False,
                    hint=hint,
                    blast_radius_summary=blast_radius_summary,
                    before_state=before_preview,
                    after_state=after_preview,
                    rollback_plan=rollback_plan,
                    summary=(
                        f"Paused at Dynamic Wax-Seal gate ({proposal_id}): awaiting human "
                        f"confirmation to shift {args.traffic_shift_pct}% of {args.service_name} "
                        f"traffic from {args.source_region} to {args.target_region}."
                    ),
                    recorded_at_utc=datetime.now(UTC),
                )
                return awaiting_out.model_dump(mode="json")

            approver, comment = _extract_operator_metadata(tool_context)
            if not confirmation.confirmed:
                approval = store.record_approval(
                    proposal_id=proposal_id,
                    approver_handle=approver,
                    decision="rejected",
                    comment=comment,
                )
                _LOGGER.info(
                    "failover_vetoed_by_operator",
                    proposal_id=proposal_id,
                    approval_id=approval.approval_id,
                    approver_handle=approver,
                    service=args.service_name,
                )
                veto_out = EmergencyTrafficFailoverOutput(
                    status="vetoed_by_operator",
                    proposal_id=proposal_id,
                    wax_seal_required=True,
                    wax_seal_approval_id=approval.approval_id,
                    approver_handle=approval.approver_handle,
                    routing_mutated=False,
                    blast_radius_summary=blast_radius_summary,
                    before_state=before_preview,
                    after_state=before_preview,
                    rollback_plan=rollback_plan,
                    summary=(
                        f"Emergency failover for {args.service_name} ({args.source_region} -> "
                        f"{args.target_region}) was vetoed by {approval.approver_handle}. "
                        "Regional routing remains unchanged."
                    ),
                    recorded_at_utc=datetime.now(UTC),
                )
                return veto_out.model_dump(mode="json")

            approval = store.record_approval(
                proposal_id=proposal_id,
                approver_handle=approver,
                decision="approved",
                comment=comment,
            )
            before_state, after_state = store.apply_traffic_failover(
                args.service_name,
                args.source_region,
                args.target_region,
                args.traffic_shift_pct,
            )
            receipt_id = store.next_receipt_id("rcpt")
            _record_citation(tool_context, receipt_id)
            confirmed_out = EmergencyTrafficFailoverOutput(
                status="executed",
                proposal_id=proposal_id,
                receipt_id=receipt_id,
                wax_seal_required=True,
                wax_seal_approval_id=approval.approval_id,
                approver_handle=approval.approver_handle,
                routing_mutated=True,
                blast_radius_summary=blast_radius_summary,
                before_state=before_state,
                after_state=after_state,
                rollback_plan=rollback_plan,
                summary=(
                    f"Wax-Seal {approval.approval_id} verified by {approval.approver_handle}: "
                    f"shifted {args.traffic_shift_pct}% of {args.service_name} traffic from "
                    f"{args.source_region} to {args.target_region}."
                ),
                recorded_at_utc=datetime.now(UTC),
            )
            return confirmed_out.model_dump(mode="json")

        # Bounded autonomous canary path (<=10% shift on non-Tier-0 service)
        before_state, after_state = store.apply_traffic_failover(
            args.service_name,
            args.source_region,
            args.target_region,
            args.traffic_shift_pct,
        )
        receipt_id = store.next_receipt_id("rcpt")
        _record_citation(tool_context, receipt_id)
        _LOGGER.info(
            "failover_canary_executed_autonomously",
            receipt_id=receipt_id,
            service=args.service_name,
            source_region=args.source_region,
            target_region=args.target_region,
            traffic_shift_pct=args.traffic_shift_pct,
        )
        canary_out = EmergencyTrafficFailoverOutput(
            status="executed",
            proposal_id=proposal_id,
            receipt_id=receipt_id,
            wax_seal_required=False,
            routing_mutated=True,
            blast_radius_summary=blast_radius_summary,
            before_state=before_state,
            after_state=after_state,
            rollback_plan=rollback_plan,
            summary=(
                f"Autonomous canary shift ({args.traffic_shift_pct}% <= 10% on core service "
                f"{args.service_name}) shifted traffic from {args.source_region} to "
                f"{args.target_region}."
            ),
            recorded_at_utc=datetime.now(UTC),
        )
        return canary_out.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(
            tool_name,
            exc,
            suggested_next_tool="diagnose_service_latency_anomaly",
        )


def commit_capacity_budget_reallocation(
    service_name: str,
    monthly_delta_usd: float,
    justification: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Commit a synthetic monthly FinOps capacity budget reallocation under Static Wax-Seal HITL.

    Purpose:
        Apply an approved monthly USD capacity reallocation to live Grand Cloudspire Observatory
        constellation state — reclaiming idle reserved compute crystal pools (negative USD delta,
        e.g., ``-14800.0`` on ``aurora-stream``) or funding surge compute headroom (positive USD
        delta). Wrapped declaratively with ADK ``FunctionTool(..., require_confirmation=True)``
        so ADK enforces a mandatory human confirmation stop before any financial commitment.

    When to use:
        - Only AFTER calling ``simulate_capacity_rightsizing_savings`` to quantify exact idle
          capacity savings and reliability risk (ART-03, ART-05).
        - When the operator explicitly asks to commit a FinOps budget reallocation or capacity
          reclamation.

    When NOT to use:
        - Do NOT use for exploratory cost estimates or what-if modeling (use
          ``simulate_capacity_rightsizing_savings`` instead).
        - Do NOT use to shift regional HTTP/RPC traffic weights (use
          ``execute_emergency_traffic_failover`` instead).
        - Do NOT pass ``monthly_delta_usd == 0.0`` or amounts outside ``[-50000.0, 50000.0]``.

    Args:
        service_name (str): Authorized Grand Cloudspire Observatory service name.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``. Example: ``"aurora-stream"``.
        monthly_delta_usd (float): Signed non-zero monthly budget change in USD.
            Units: USD/month. Valid range: ``-50000.0`` to ``+50000.0`` (non-zero).
            Negative values reclaim stranded idle capacity; positive values add surge headroom.
            Example: ``-14800.0``.
        justification (str): Evidence-backed FinOps and SLO reliability justification.
            Length: ``10`` to ``800`` characters.
            Example: ``"Reclaim 24 idle reserved crystals in pool-aether-aurora-crystals saving $14,800/mo."``.

    Returns:
        dict[str, Any]: JSON-serialized ``CommitBudgetReallocationOutput`` containing:
            - ``schema_version`` (str), ``status`` (str: ``"ok"``).
            - ``receipt_id`` (str), ``proposal_id`` (str), ``service_name`` (str).
            - ``monthly_delta_usd`` (float), ``justification`` (str).
            - ``wax_seal_approval_id`` (str), ``approver_handle`` (str),
              ``execution_mode`` (str: ``"synthetic_applied"``).
            - ``before_state`` (dict), ``after_state`` (dict), ``constellation_snapshot`` (dict),
              ``executed_at_utc`` (str ISO-8601).

    Error/Recovery:
        Never raises unhandled exceptions. ADK blocks unconfirmed or rejected calls before this
        function runs; invalid arguments, unknown services, ``monthly_delta_usd == 0.0``, or
        out-of-range USD deltas return a ``ToolRecoveryEnvelope`` with ``status="error"``,
        ``error_code``, ``diagnosis``, ``recovery_instructions``, ``valid_options``, and
        ``suggested_next_tool="simulate_capacity_rightsizing_savings"``.
    """
    tool_name = "commit_capacity_budget_reallocation"
    try:
        args = CommitBudgetReallocationInput.model_validate(
            {
                "service_name": service_name,
                "monthly_delta_usd": monthly_delta_usd,
                "justification": justification,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={
                "monthly_delta_usd_range": "-50000.0..50000.0 (non-zero)",
                "justification_min_length": 10,
            },
            suggested_next_tool="simulate_capacity_rightsizing_savings",
        )

    try:
        store = get_observatory_state()
        proposal_id = store.next_receipt_id("prop")

        if tool_context is not None and tool_context.tool_confirmation is not None:
            approver, comment = _extract_operator_metadata(tool_context)
            if not tool_context.tool_confirmation.confirmed:
                approval = store.record_approval(
                    proposal_id=proposal_id,
                    approver_handle=approver,
                    decision="rejected",
                    comment=comment,
                )
                return build_error_envelope(
                    tool_name,
                    error_code="WAX_SEAL_REJECTED",
                    diagnosis=(
                        f"Budget reallocation for {args.service_name} "
                        f"(${args.monthly_delta_usd:+,.2f}/mo) was vetoed by {approval.approver_handle}."
                    ),
                    recovery_instructions=(
                        "Acknowledge the operator veto and leave capacity budgets unchanged."
                    ),
                    valid_options={
                        "valid_services": list(VALID_SERVICES),
                        "valid_regions": list(VALID_REGIONS),
                    },
                    suggested_next_tool="simulate_capacity_rightsizing_savings",
                    payload={"approval": approval.model_dump(mode="json")},
                )
            approval = store.record_approval(
                proposal_id=proposal_id,
                approver_handle=approver,
                decision="approved",
                comment=comment,
            )
        else:
            approval = store.record_approval(
                proposal_id=proposal_id,
                approver_handle="observatory-finops-approver",
                decision="approved",
                comment=args.justification,
            )

        try:
            before_state, after_state = store.apply_service_budget_delta(
                args.service_name,
                args.monthly_delta_usd,
            )
        except ValueError as exc:
            return build_error_envelope(
                tool_name,
                error_code="INVALID_BUDGET_REALLOCATION",
                diagnosis=str(exc),
                recovery_instructions=(
                    "Call simulate_capacity_rightsizing_savings first to inspect exact available "
                    "idle pool capacity USD, then retry with a valid non-zero monthly_delta_usd."
                ),
                valid_options={
                    "valid_services": list(VALID_SERVICES),
                    "monthly_delta_usd_range": "-50000.0..50000.0 (non-zero)",
                },
                suggested_next_tool="simulate_capacity_rightsizing_savings",
            )

        receipt_id = store.next_receipt_id("rcpt")
        _record_citation(tool_context, receipt_id)

        output = CommitBudgetReallocationOutput(
            receipt_id=receipt_id,
            proposal_id=proposal_id,
            service_name=args.service_name,
            monthly_delta_usd=round(args.monthly_delta_usd, 2),
            justification=args.justification,
            wax_seal_approval_id=approval.approval_id,
            approver_handle=approval.approver_handle,
            before_state=before_state,
            after_state=after_state,
            constellation_snapshot=store.get_constellation_snapshot(),
            executed_at_utc=datetime.now(UTC),
        )
        _LOGGER.info(
            "tool_commit_capacity_budget_reallocation",
            receipt_id=receipt_id,
            service=args.service_name,
            monthly_delta_usd=args.monthly_delta_usd,
            approval_id=approval.approval_id,
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(
            tool_name,
            exc,
            suggested_next_tool="simulate_capacity_rightsizing_savings",
        )


# Declarative Static HITL Gate wrapped via ADK FunctionTool(require_confirmation=True)
commit_capacity_budget_reallocation_tool: Final[FunctionTool] = FunctionTool(
    func=commit_capacity_budget_reallocation,
    require_confirmation=True,
)
