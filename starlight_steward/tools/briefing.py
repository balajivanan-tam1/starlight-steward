"""Executive Observatory Briefing drafting tool (Tier 1 Advisory).

Implements:
- ``draft_executive_observatory_briefing(incident_title, impacted_services, root_cause_summary, recommended_actions, estimated_savings_usd, audience)``
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starlight_steward.domain.observatory_data import get_observatory_state
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import (
    DraftExecutiveBriefingInput,
    DraftExecutiveBriefingOutput,
    ExecutiveBriefing,
    RegionNameLiteral,
    SeverityLiteral,
)
from starlight_steward.tools.errors import (
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)

_LOGGER = get_logger(__name__)

_AUDIENCE_GREETINGS: dict[Literal["executive", "sre_oncall", "finops_board"], str] = {
    "executive": (
        "Starlit greetings from The Grand Cloudspire Observatory — here is your concise "
        "constellation reliability and FinOps executive briefing."
    ),
    "sre_oncall": (
        "Watchtower dispatch from The Grand Cloudspire Observatory — golden signals, "
        "SLO burn posture, and verified remediation steps follow."
    ),
    "finops_board": (
        "Celestial Treasury dispatch from The Grand Cloudspire Observatory — reconciled "
        "spend, idle capacity recovery, and reliability-scored savings follow."
    ),
}


def draft_executive_observatory_briefing(
    incident_title: str,
    impacted_services: list[str],
    root_cause_summary: str,
    recommended_actions: list[str],
    estimated_savings_usd: float = 0.0,
    audience: str = "executive",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Draft a grounded ExecutiveBriefing JSON record and formatted Markdown dispatch for stakeholders.

    Purpose:
        Synthesize verified reliability telemetry, SLO burn rates, FinOps spend anomalies,
        root-cause summaries, and ordered next steps into a schema-validated ``ExecutiveBriefing``
        and scannable Markdown report tailored to ``executive``, ``sre_oncall``, or
        ``finops_board`` audiences.

    When to use:
        - As the final synthesis step after collecting telemetry, anomaly diagnosis, runbooks,
          and/or FinOps savings simulations.
        - When preparing a formal incident postmortem summary, executive update, or FinOps
          board briefing with grounded citations.

    When NOT to use:
        - Do NOT call before gathering actual telemetry or FinOps observations (ART-03 forbids
          fabricating root causes or savings figures).
        - Do NOT use to execute failovers or commit budget reallocations (use
          ``execute_emergency_traffic_failover`` or ``commit_capacity_budget_reallocation``).

    Args:
        incident_title (str): Concise briefing headline.
            Length: ``5`` to ``180`` characters.
            Example: ``"starlight-checkout 1,420ms p99 surge & aurora-stream $14.8k/mo waste"``.
        impacted_services (list[str]): Non-empty list of authorized Observatory services.
            Valid elements: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``.
            Example: ``["starlight-checkout", "phoenix-cache", "aurora-stream"]``.
        root_cause_summary (str): Evidence-grounded root-cause and FinOps synthesis.
            Length: ``10`` to ``1500`` characters.
            Example: ``"phoenix-cache shard eviction storm in sky-west1 drove checkout p99 to 1,420ms."``.
        recommended_actions (list[str]): Ordered list of concrete operator next steps (>= 1 item).
            Example: ``["Approve Wax-Seal failover shifting 50% traffic to sky-east4."]``.
        estimated_savings_usd (float): Verified monthly FinOps savings opportunity.
            Units: USD/month. Valid range: ``0.0`` to ``500000.0``. Defaults to ``0.0``.
            Example: ``14800.0``.
        audience (str): Target stakeholder audience determining greeting and framing.
            Valid values: ``"executive"``, ``"sre_oncall"``, ``"finops_board"``.
            Defaults to ``"executive"``. Example: ``"executive"``.

    Returns:
        dict[str, Any]: JSON-serialized ``DraftExecutiveBriefingOutput`` containing:
            - ``schema_version`` (str), ``status`` (str: ``"ok"``).
            - ``audience`` (str), ``estimated_savings_usd`` (float).
            - ``briefing`` (dict): Full validated ``ExecutiveBriefing`` object (with
              ``briefing_id``, ``severity``, ``reliability_highlights``, ``slo_highlights``,
              ``finops_highlights``, ``anomalies``, ``citations``, ``next_steps``).
            - ``markdown_report`` (str): Formatted Markdown dispatch with metrics table and citations.

    Error/Recovery:
        Never raises unhandled exceptions. Empty ``impacted_services``/``recommended_actions``,
        unrecognized external service names (ART-01), negative ``estimated_savings_usd``, or
        unsupported ``audience`` values return a ``ToolRecoveryEnvelope`` with ``status="error"``,
        ``error_code``, ``diagnosis``, ``recovery_instructions``, ``valid_options``, and
        ``suggested_next_tool``.
    """
    tool_name = "draft_executive_observatory_briefing"
    try:
        args = DraftExecutiveBriefingInput.model_validate(
            {
                "incident_title": incident_title,
                "impacted_services": impacted_services,
                "root_cause_summary": root_cause_summary,
                "recommended_actions": recommended_actions,
                "estimated_savings_usd": estimated_savings_usd,
                "audience": audience,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={
                "valid_audiences": ["executive", "sre_oncall", "finops_board"],
                "estimated_savings_usd_range": "0.0..500000.0",
            },
            suggested_next_tool="inspect_constellation_service_telemetry",
        )

    try:
        store = get_observatory_state()
        regions: tuple[RegionNameLiteral, ...] = ("sky-west1", "sky-east4", "aether-central1")
        reliability_highlights = []
        slo_highlights = []
        finops_highlights = []
        anomalies = []
        citations: list[str] = []
        affected_regions: list[RegionNameLiteral] = []
        highest_severity: SeverityLiteral = "info"
        severity_rank = {"info": 0, "low": 1, "medium": 2, "high": 3, "critical": 4}

        for svc in args.impacted_services:
            region_snaps = [store.get_service_health(svc, reg) for reg in regions]
            region_snaps.sort(
                key=lambda h: (
                    0 if h.status == "critical" else (1 if h.status == "degraded" else 2),
                    -h.p99_latency_ms,
                )
            )
            primary_snap = region_snaps[0]
            primary_slo = store.get_slo_burn(svc, primary_snap.region)
            primary_ledger = store.get_cost_ledger(svc, primary_snap.region)

            reliability_highlights.append(primary_snap)
            slo_highlights.append(primary_slo)
            finops_highlights.append(primary_ledger)
            if primary_snap.region not in affected_regions:
                affected_regions.append(primary_snap.region)

            citations.extend(
                [primary_snap.source_id, primary_slo.source_id, primary_ledger.source_id]
            )

            svc_anomalies = store.list_cost_anomalies(service=svc)
            for anom in svc_anomalies:
                anomalies.append(anom)
                if anom.region not in affected_regions:
                    affected_regions.append(anom.region)
                citations.append(anom.source_id)
                if severity_rank[anom.severity] > severity_rank[highest_severity]:
                    highest_severity = anom.severity

            if primary_snap.status == "critical":
                highest_severity = "critical"
            elif (
                primary_snap.status == "degraded"
                and severity_rank["high"] > severity_rank[highest_severity]
            ):
                highest_severity = "high"

        if tool_context is not None:
            for prior_citation in tool_context.state.get("observed_citations", []):
                if isinstance(prior_citation, str) and prior_citation not in citations:
                    citations.append(prior_citation)

        unique_citations = list(dict.fromkeys(citations))
        briefing_id = store.next_receipt_id("brf")

        briefing = ExecutiveBriefing(
            briefing_id=briefing_id,
            greeting=_AUDIENCE_GREETINGS[args.audience],
            headline=args.incident_title,
            severity=highest_severity,
            affected_services=list(dict.fromkeys(args.impacted_services)),
            affected_regions=affected_regions or ["sky-west1"],
            executive_summary=args.root_cause_summary,
            reliability_highlights=reliability_highlights,
            slo_highlights=slo_highlights,
            finops_highlights=finops_highlights,
            anomalies=anomalies,
            citations=unique_citations,
            next_steps=args.recommended_actions,
            generated_at_utc=datetime.now(UTC),
        )

        table_rows = [
            "| Service | Primary Region | Status | p99 Latency | 1h SLO Burn | Monthly Spend vs Cap |",
            "|---|---|---|---:|---:|---:|",
        ]
        for h, s, f in zip(reliability_highlights, slo_highlights, finops_highlights, strict=True):
            table_rows.append(
                f"| `{h.service}` | `{h.region}` | `{h.status}` | {h.p99_latency_ms:,.1f}ms | "
                f"{s.burn_rate_1h:.1f}x | ${f.total_usd:,.2f} / ${f.budget_cap_usd:,.2f} |"
            )

        steps_md = "\n".join(
            f"{idx}. {step}" for idx, step in enumerate(args.recommended_actions, start=1)
        )
        citations_md = ", ".join(f"`{c}`" for c in unique_citations)
        markdown_report = (
            f"### {briefing.headline}\n\n"
            f"{briefing.greeting}\n\n"
            f"- **Audience:** `{args.audience}` | **Severity:** `{briefing.severity}` | "
            f"**Estimated Monthly Savings:** `${args.estimated_savings_usd:,.2f}/mo`\n\n"
            f"#### Executive Summary\n{briefing.executive_summary}\n\n"
            f"#### Grounded Observatory Telemetry & FinOps Snapshot\n"
            + "\n".join(table_rows)
            + f"\n\n#### Recommended Next Steps\n{steps_md}\n\n"
            f"#### Grounded Citations\n{citations_md}\n"
        )

        output = DraftExecutiveBriefingOutput(
            audience=args.audience,
            estimated_savings_usd=round(args.estimated_savings_usd, 2),
            briefing=briefing,
            markdown_report=markdown_report,
        )
        if tool_context is not None:
            tool_context.state["latest_executive_briefing"] = briefing.model_dump(mode="json")

        _LOGGER.info(
            "tool_draft_executive_observatory_briefing",
            briefing_id=briefing_id,
            audience=args.audience,
            severity=briefing.severity,
            impacted_count=len(briefing.affected_services),
            estimated_savings_usd=args.estimated_savings_usd,
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(tool_name, exc)
