"""FinOps Treasury Rightsizing & Idle Capacity Simulation tool (Tier 1 Advisory).

Implements:
- ``simulate_capacity_rightsizing_savings(service_name, target_utilization_pct, commitment_term_months)``
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starlight_steward.domain.observatory_data import get_observatory_state
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import (
    RegionalRightsizingAudit,
    RegionNameLiteral,
    ReservedCapacityPoolSummary,
    SimulateRightsizingInput,
    SimulateRightsizingOutput,
)
from starlight_steward.tools.errors import (
    build_transient_fault_envelope,
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)

_LOGGER = get_logger(__name__)

_COMMITMENT_DISCOUNT_MULTIPLIER: dict[Literal[1, 12, 36], float] = {
    1: 1.0,
    12: 1.08,
    36: 1.18,
}


def _record_citation(tool_context: ToolContext | None, source_id: str) -> None:
    if tool_context is None:
        return
    existing = list(tool_context.state.get("observed_citations", []))
    if source_id not in existing:
        existing.append(source_id)
        tool_context.state["observed_citations"] = existing


def simulate_capacity_rightsizing_savings(
    service_name: str,
    target_utilization_pct: float = 65.0,
    commitment_term_months: int = 12,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Simulate non-mutating FinOps capacity rightsizing and idle reserved-crystal pool recovery.

    Purpose:
        Audit monthly synthetic spend across all 3 Cloudspire regions for a service, uncover
        active FinOps anomalies and stranded reserved compute crystal pools (such as
        ``aurora-stream``'s $14,800/month idle crystal cluster), and model monthly and full-term
        savings alongside SLO reliability risk without modifying live state.

    When to use:
        - Whenever investigating cloud spend, FinOps waste, idle reserved capacity pools,
          or budget utilization for an Observatory service.
        - Always run BEFORE calling ``commit_capacity_budget_reallocation`` so the financial
          delta and reliability risk are grounded in verified ledger data (ART-03, ART-05).

    When NOT to use:
        - Do NOT use to apply or commit financial budget changes (use
          ``commit_capacity_budget_reallocation`` with Wax-Seal confirmation instead).
        - Do NOT use to diagnose live p99 latency spikes or watchtower error alerts
          (use ``diagnose_service_latency_anomaly`` instead).
        - Do NOT set ``target_utilization_pct`` above ``85.0`` (rejected to preserve SLO headroom).

    Args:
        service_name (str): Authorized Grand Cloudspire Observatory service name.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``. Example: ``"aurora-stream"``.
        target_utilization_pct (float): Desired steady-state CPU/crystal utilization percentage.
            Units: percent (``%``). Valid range: ``25.0`` to ``85.0``. Defaults to ``65.0``.
            Example: ``65.0``.
        commitment_term_months (int): Reserved capacity commitment term horizon.
            Units: months. Valid values: ``1``, ``12``, ``36``. Defaults to ``12``.
            Example: ``12``.

    Returns:
        dict[str, Any]: JSON-serialized ``SimulateRightsizingOutput`` containing:
            - ``schema_version`` (str), ``status`` (str: ``"ok"``), ``dry_run_only`` (bool: ``True``).
            - ``service_name`` (str), ``target_utilization_pct`` (float),
              ``commitment_term_months`` (int).
            - ``total_current_monthly_spend_usd`` (float): Combined monthly spend across 3 regions.
            - ``idle_reserved_pool_savings_monthly_usd`` (float): Reclaimable idle crystal USD/mo.
            - ``replica_rightsizing_savings_monthly_usd`` (float): Low-risk replica savings USD/mo.
            - ``commitment_optimization_bonus_monthly_usd`` (float): Term discount bonus USD/mo.
            - ``estimated_monthly_savings_usd`` (float): Total monthly FinOps savings USD/mo.
            - ``estimated_term_total_savings_usd`` (float): Total savings over commitment term.
            - ``overall_reliability_risk`` (str: none|low|moderate|high),
              ``requires_wax_seal_approval`` (bool).
            - ``reserved_capacity_pools`` (list[dict]), ``active_anomalies`` (list[dict]),
              ``regional_audits`` (list[dict]), ``citations`` (list[str]),
              ``simulated_at_utc`` (str ISO-8601).

    Error/Recovery:
        Never raises unhandled exceptions. Unknown services, unsafe utilization targets outside
        ``[25.0, 85.0]``, unsupported commitment terms (outside ``{1, 12, 36}``), or transient
        timeouts return a ``ToolRecoveryEnvelope`` with ``status="error"``, ``error_code``,
        ``diagnosis``, ``recovery_instructions``, ``valid_options``, and ``suggested_next_tool``.
    """
    tool_name = "simulate_capacity_rightsizing_savings"
    try:
        args = SimulateRightsizingInput.model_validate(
            {
                "service_name": service_name,
                "target_utilization_pct": target_utilization_pct,
                "commitment_term_months": commitment_term_months,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={
                "target_utilization_pct_range": "25.0..85.0",
                "valid_commitment_term_months": [1, 12, 36],
            },
            suggested_next_tool="simulate_capacity_rightsizing_savings",
        )

    try:
        store = get_observatory_state()
        if store.consume_transient_fault(tool_name):
            return build_transient_fault_envelope(
                tool_name,
                f"FinOps Treasury simulation engine timed out for {args.service_name}.",
                suggested_next_tool=tool_name,
            )

        regions: tuple[RegionNameLiteral, ...] = ("sky-west1", "sky-east4", "aether-central1")
        regional_audits: list[RegionalRightsizingAudit] = []
        citations: list[str] = []
        replica_savings_monthly_usd = 0.0
        total_current_monthly_usd = 0.0
        highest_risk: Literal["none", "low", "moderate", "high"] = "none"
        risk_order = {"none": 0, "low": 1, "moderate": 2, "high": 3}

        for reg in regions:
            health = store.get_service_health(args.service_name, reg)
            ledger = store.get_cost_ledger(args.service_name, reg)
            citations.extend([health.source_id, ledger.source_id])
            _record_citation(tool_context, health.source_id)
            _record_citation(tool_context, ledger.source_id)
            total_current_monthly_usd += ledger.total_usd

            recommended_replicas = health.active_replicas
            reg_risk: Literal["none", "low", "moderate", "high"] = "none"
            reg_replica_savings = 0.0
            if health.status in {"degraded", "critical"}:
                reg_risk = "high"
            elif (
                health.cpu_utilization_pct < (args.target_utilization_pct - 15.0)
                and health.active_replicas > 2
            ):
                ideal_replicas = max(
                    2,
                    round(
                        (health.cpu_utilization_pct * health.active_replicas)
                        / args.target_utilization_pct
                    ),
                )
                recommended_replicas = max(health.active_replicas - 2, ideal_replicas)
                sim = store.simulate_rightsizing_or_scale(
                    args.service_name,
                    reg,
                    recommended_replicas,
                    preserve_slo_headroom_pct=100.0 - args.target_utilization_pct,
                )
                reg_risk = sim.reliability_risk
                if sim.estimated_monthly_cost_delta_usd < 0.0:
                    reg_replica_savings = abs(sim.estimated_monthly_cost_delta_usd)
                    replica_savings_monthly_usd += reg_replica_savings

            if risk_order[reg_risk] > risk_order[highest_risk]:
                highest_risk = reg_risk

            regional_audits.append(
                RegionalRightsizingAudit(
                    region=reg,
                    status=health.status,
                    current_replicas=health.active_replicas,
                    recommended_replicas=recommended_replicas,
                    current_cpu_pct=health.cpu_utilization_pct,
                    monthly_spend_usd=ledger.total_usd,
                    budget_cap_usd=ledger.budget_cap_usd,
                    budget_utilization_pct=ledger.budget_utilization_pct,
                    replica_rightsizing_savings_usd=round(reg_replica_savings, 2),
                    reliability_risk=reg_risk,
                    ledger_source_id=ledger.source_id,
                )
            )

        anomalies = store.list_cost_anomalies(service=args.service_name)
        for anom in anomalies:
            citations.append(anom.source_id)
            _record_citation(tool_context, anom.source_id)

        pools = store.list_reserved_capacity_pools(service=args.service_name)
        pool_summaries = [ReservedCapacityPoolSummary.model_validate(p.to_dict()) for p in pools]
        eligible_idle_pool_savings_usd = round(
            sum(p.wasted_monthly_usd for p in pools if p.reallocation_eligible),
            2,
        )

        base_monthly_savings = round(
            eligible_idle_pool_savings_usd + replica_savings_monthly_usd,
            2,
        )
        term_multiplier = _COMMITMENT_DISCOUNT_MULTIPLIER[args.commitment_term_months]
        commitment_bonus_usd = round(
            replica_savings_monthly_usd * (term_multiplier - 1.0),
            2,
        )
        projected_monthly_savings_usd = round(base_monthly_savings + commitment_bonus_usd, 2)
        projected_term_savings_usd = round(
            projected_monthly_savings_usd * args.commitment_term_months,
            2,
        )

        output = SimulateRightsizingOutput(
            service_name=args.service_name,
            target_utilization_pct=args.target_utilization_pct,
            commitment_term_months=args.commitment_term_months,
            total_current_monthly_spend_usd=round(total_current_monthly_usd, 2),
            idle_reserved_pool_savings_monthly_usd=eligible_idle_pool_savings_usd,
            replica_rightsizing_savings_monthly_usd=round(replica_savings_monthly_usd, 2),
            commitment_optimization_bonus_monthly_usd=commitment_bonus_usd,
            estimated_monthly_savings_usd=projected_monthly_savings_usd,
            estimated_term_total_savings_usd=projected_term_savings_usd,
            overall_reliability_risk=highest_risk,
            requires_wax_seal_approval=projected_monthly_savings_usd > 0.0,
            reserved_capacity_pools=pool_summaries,
            active_anomalies=anomalies,
            regional_audits=regional_audits,
            citations=list(dict.fromkeys(citations)),
            simulated_at_utc=datetime.now(UTC),
        )
        _LOGGER.info(
            "tool_simulate_capacity_rightsizing_savings",
            service=args.service_name,
            target_utilization_pct=args.target_utilization_pct,
            commitment_term_months=args.commitment_term_months,
            estimated_monthly_savings_usd=projected_monthly_savings_usd,
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(tool_name, exc)
