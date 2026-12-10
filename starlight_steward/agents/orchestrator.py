"""Multi-Agent ADK Orchestration Topology for The Grand Cloudspire Observatory.

Constructs the canonical multi-agent graph:

```text
starlight_steward_coordinator (LlmAgent, FAST_TRIAGE, read-only quick lookup tools)
  └── incident_remediation_pipeline (SequentialAgent)
        ├── astral_diagnostics_fanout (ParallelAgent)
        │     ├── telemetry_scout (LlmAgent, FAST_TRIAGE)
        │     └── finops_alchemist (LlmAgent, FAST_TRIAGE)
        ├── root_cause_architect (LlmAgent, FRONTIER_REASONING)
        ├── remediation_executor (LlmAgent, BALANCED_EXECUTION, Dual Wax-Seal HITL)
        └── briefing_refinement_loop (LoopAgent, max_iterations=3)
              ├── observatory_scribe (LlmAgent, BALANCED_EXECUTION)
              └── archmage_critic (LlmAgent, FAST_TRIAGE, escalate on score >= 0.90)
```
"""

from __future__ import annotations

from dataclasses import dataclass

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent

from starlight_steward.agents.self_eval_loop import (
    BRIEFING_LOOP_MAX_ITERATIONS,
    build_briefing_refinement_loop,
)
from starlight_steward.agents.specialists import (
    build_finops_alchemist_agent,
    build_remediation_executor_agent,
    build_root_cause_architect_agent,
    build_telemetry_scout_agent,
)
from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.prompts.constitution import build_root_steward_instruction
from starlight_steward.routing.model_router import ModelTier, ResilientModelAdapter
from starlight_steward.tools.registry import (
    diagnose_service_latency_anomaly_tool,
    inspect_constellation_service_telemetry_tool,
    retrieve_historical_incident_runbooks_tool,
    simulate_capacity_rightsizing_savings_tool,
)


@dataclass(frozen=True)
class ObservatoryTopology:
    """Complete connected ADK multi-agent hierarchy for Starlight Steward."""

    root_agent: LlmAgent
    incident_remediation_pipeline: SequentialAgent
    astral_diagnostics_fanout: ParallelAgent
    telemetry_scout_agent: LlmAgent
    finops_alchemist_agent: LlmAgent
    root_cause_architect_agent: LlmAgent
    remediation_executor_agent: LlmAgent
    briefing_refinement_loop: LoopAgent
    observatory_scribe_agent: LlmAgent
    archmage_critic_agent: LlmAgent


def build_observatory_topology(
    settings: Settings | None = None,
    *,
    briefing_max_iterations: int = BRIEFING_LOOP_MAX_ITERATIONS,
) -> ObservatoryTopology:
    """Build a freshly instantiated, fully connected Starlight Steward ADK agent graph."""
    cfg = settings or get_settings()

    telemetry_scout = build_telemetry_scout_agent(cfg)
    finops_alchemist = build_finops_alchemist_agent(cfg)
    root_cause_architect = build_root_cause_architect_agent(cfg)
    remediation_executor = build_remediation_executor_agent(cfg)
    briefing_loop, observatory_scribe, archmage_critic = build_briefing_refinement_loop(
        cfg,
        max_iterations=briefing_max_iterations,
    )

    astral_diagnostics_fanout = ParallelAgent(
        name="astral_diagnostics_fanout",
        description=(
            "Parallel fan-out running telemetry_scout and finops_alchemist concurrently "
            "to collect golden signals, latency diagnostics, and idle-capacity FinOps waste."
        ),
        sub_agents=[telemetry_scout, finops_alchemist],
    )

    incident_remediation_pipeline = SequentialAgent(
        name="incident_remediation_pipeline",
        description=(
            "End-to-end multi-signal incident investigation, root-cause synthesis, "
            "Wax-Seal gated remediation execution, and self-evaluated executive briefing."
        ),
        sub_agents=[
            astral_diagnostics_fanout,
            root_cause_architect,
            remediation_executor,
            briefing_loop,
        ],
    )

    coordinator_instruction = (
        build_root_steward_instruction(settings=cfg)
        + "\n### Coordinator Fast-Path vs Pipeline Delegation\n"
        "- For **quick single-turn read-only lookups** (e.g., inspecting one service's "
        "telemetry, diagnosing a single latency anomaly, simulating one rightsizing option, "
        "or searching historical runbooks), you may answer directly with your read-only "
        "Observatory tools.\n"
        "- For **multi-signal incident investigations, combined reliability + FinOps audits, "
        "remediation failovers/budget commitments, or executive Starlight Scroll briefings**, "
        "delegate to the `incident_remediation_pipeline` sub-agent so the full parallel "
        "fan-out, frontier root-cause synthesis, dual Wax-Seal HITL execution, and Archmage "
        "Critic self-evaluation loop run end to end.\n"
        "- You NEVER hold direct mutating tools: all failovers and financial commitments MUST "
        "flow through `remediation_executor` inside `incident_remediation_pipeline`.\n"
    )

    root_agent = LlmAgent(
        name="starlight_steward_coordinator",
        model=ResilientModelAdapter.for_tier(ModelTier.FAST_TRIAGE, settings=cfg),
        description=(
            "Starlight Steward chief coordinator for The Grand Cloudspire Observatory: "
            "handles fast read-only lookups directly and delegates multi-signal incident "
            "response, FinOps remediation, and executive briefings to incident_remediation_pipeline."
        ),
        instruction=coordinator_instruction,
        tools=[
            inspect_constellation_service_telemetry_tool,
            diagnose_service_latency_anomaly_tool,
            simulate_capacity_rightsizing_savings_tool,
            retrieve_historical_incident_runbooks_tool,
        ],
        sub_agents=[incident_remediation_pipeline],
    )

    return ObservatoryTopology(
        root_agent=root_agent,
        incident_remediation_pipeline=incident_remediation_pipeline,
        astral_diagnostics_fanout=astral_diagnostics_fanout,
        telemetry_scout_agent=telemetry_scout,
        finops_alchemist_agent=finops_alchemist,
        root_cause_architect_agent=root_cause_architect,
        remediation_executor_agent=remediation_executor,
        briefing_refinement_loop=briefing_loop,
        observatory_scribe_agent=observatory_scribe,
        archmage_critic_agent=archmage_critic,
    )
