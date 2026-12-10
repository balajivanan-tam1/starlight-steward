"""Specialist ADK ``LlmAgent`` builders for The Grand Cloudspire Observatory.

Defines the four domain-specialist agents wired into the orchestration topology:
- ``telemetry_scout`` (``FAST_TRIAGE``): golden-signal telemetry & latency anomaly diagnostics.
- ``finops_alchemist`` (``FAST_TRIAGE``): rightsizing & idle capacity crystal simulations.
- ``root_cause_architect`` (``FRONTIER_REASONING``): multi-signal synthesis & runbook lookup
  (plus optional ``VertexAiSearchTool`` when configured).
- ``remediation_executor`` (``BALANCED_EXECUTION``): dual Wax-Seal HITL failover & budget commit.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.tools.base_tool import BaseTool

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.memory.store import build_optional_vertex_search_tool
from starlight_steward.prompts.constitution import (
    build_finops_alchemist_instruction,
    build_remediation_executor_instruction,
    build_root_cause_architect_instruction,
    build_telemetry_scout_instruction,
)
from starlight_steward.routing.model_router import ModelTier, ResilientModelAdapter
from starlight_steward.tools.registry import (
    diagnose_service_latency_anomaly_tool,
    execute_emergency_traffic_failover_tool,
    inspect_constellation_service_telemetry_tool,
    retrieve_historical_incident_runbooks_tool,
    simulate_capacity_rightsizing_savings_tool,
)
from starlight_steward.tools.remediation import commit_capacity_budget_reallocation_tool


def build_telemetry_scout_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``telemetry_scout`` specialist (``FAST_TRIAGE``, read-only diagnostics)."""
    cfg = settings or get_settings()
    instruction = (
        build_telemetry_scout_instruction(settings=cfg)
        + "\n### Pipeline Output Contract\n"
        "Inspect the affected Cloudspire service telemetry and diagnose any latency anomaly "
        "using your read-only tools. Write a concise, grounded reliability summary with exact "
        "metrics, SLO burn rate, healthy failover candidates, and source citations.\n"
    )
    return LlmAgent(
        name="telemetry_scout",
        model=ResilientModelAdapter.for_tier(ModelTier.FAST_TRIAGE, settings=cfg),
        description=(
            "Watchtower reliability scout inspecting synthetic golden signals, SLO burn "
            "rates, and latency anomalies across Cloudspire services and regions."
        ),
        instruction=instruction,
        tools=[
            inspect_constellation_service_telemetry_tool,
            diagnose_service_latency_anomaly_tool,
        ],
        output_key="telemetry_report",
    )


def build_finops_alchemist_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``finops_alchemist`` specialist (``FAST_TRIAGE``, FinOps simulations)."""
    cfg = settings or get_settings()
    instruction = (
        build_finops_alchemist_instruction(settings=cfg)
        + "\n### Pipeline Output Contract\n"
        "Simulate rightsizing and idle-crystal capacity savings using "
        "`simulate_capacity_rightsizing_savings`. Report exact monthly savings in USD, "
        "utilization percentages, reliability risk tier, and Wax-Seal approval requirements.\n"
    )
    return LlmAgent(
        name="finops_alchemist",
        model=ResilientModelAdapter.for_tier(ModelTier.FAST_TRIAGE, settings=cfg),
        description=(
            "FinOps strategist identifying idle compute crystal clusters, simulating "
            "capacity rightsizing savings, and assessing reliability-cost trade-offs."
        ),
        instruction=instruction,
        tools=[
            simulate_capacity_rightsizing_savings_tool,
        ],
        output_key="finops_report",
    )


def build_root_cause_architect_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``root_cause_architect`` specialist (``FRONTIER_REASONING``)."""
    cfg = settings or get_settings()
    tools: list[BaseTool] = [retrieve_historical_incident_runbooks_tool]
    vertex_search = build_optional_vertex_search_tool(cfg)
    if vertex_search is not None:
        tools.append(vertex_search)

    instruction = (
        build_root_cause_architect_instruction(settings=cfg)
        + "\n### Upstream Parallel Diagnostics Context\n"
        "- **Telemetry Scout Report:**\n{telemetry_report?}\n\n"
        "- **FinOps Alchemist Report:**\n{finops_report?}\n\n"
        "### Synthesis Mandate\n"
        "Correlate the upstream telemetry and FinOps findings, query historical incident "
        "runbooks with `retrieve_historical_incident_runbooks`, and output a structured "
        "remediation blueprint detailing root cause, blast radius, exact safe traffic failover "
        "or budget reallocation parameters, and rollback steps.\n"
    )
    return LlmAgent(
        name="root_cause_architect",
        model=ResilientModelAdapter.for_tier(ModelTier.FRONTIER_REASONING, settings=cfg),
        description=(
            "Frontier reasoning architect correlating multi-signal telemetry, FinOps waste "
            "reports, and historical runbooks into an actionable remediation blueprint."
        ),
        instruction=instruction,
        tools=tools,
        output_key="remediation_blueprint",
    )


def build_remediation_executor_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``remediation_executor`` specialist (``BALANCED_EXECUTION``, dual HITL)."""
    cfg = settings or get_settings()
    instruction = (
        build_remediation_executor_instruction(settings=cfg)
        + "\n### Upstream Remediation Blueprint\n"
        "{remediation_blueprint?}\n\n"
        "### Wax-Seal Execution Mandate\n"
        "Only execute safe Tier 2 mitigations authorized by the blueprint using "
        "`execute_emergency_traffic_failover` (dynamic Wax-Seal HITL gate) and/or "
        "`commit_capacity_budget_reallocation` (static Wax-Seal HITL gate). If the operator "
        "has not yet requested an active mutation or a Wax-Seal gate pauses/vetoes execution, "
        "report the exact status (`awaiting_human_confirmation`, `vetoed_by_operator`, or "
        "`executed`) honestly without fabricating state changes.\n"
    )
    return LlmAgent(
        name="remediation_executor",
        model=ResilientModelAdapter.for_tier(ModelTier.BALANCED_EXECUTION, settings=cfg),
        description=(
            "Wax-Seal change guardian executing emergency regional traffic failovers and "
            "FinOps capacity budget reallocations behind dynamic and static HITL gates."
        ),
        instruction=instruction,
        tools=[
            execute_emergency_traffic_failover_tool,
            commit_capacity_budget_reallocation_tool,
        ],
        output_key="execution_status",
    )
