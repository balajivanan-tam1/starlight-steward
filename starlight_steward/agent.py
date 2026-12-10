"""Canonical ADK Discovery Entrypoint for Starlight Steward.

Exposes ``root_agent`` and ``app`` at ``starlight_steward/agent.py`` so both
``adk web .`` and ``adk eval starlight_steward eval/golden_dataset.evalset.json``
discover the multi-agent topology, plugins, compaction config, and HITL resumability
directly from the repository root.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.apps.app import App

from starlight_steward.runtime import ObservatoryAppBundle, build_observatory_app

observatory_bundle: ObservatoryAppBundle = build_observatory_app()

app: App = observatory_bundle.app
root_agent: LlmAgent = observatory_bundle.topology.root_agent

# Convenience topology exports for programmatic inspection & console dashboards
incident_remediation_pipeline: SequentialAgent = (
    observatory_bundle.topology.incident_remediation_pipeline
)
astral_diagnostics_fanout: ParallelAgent = observatory_bundle.topology.astral_diagnostics_fanout
briefing_refinement_loop: LoopAgent = observatory_bundle.topology.briefing_refinement_loop

__all__ = [
    "app",
    "astral_diagnostics_fanout",
    "briefing_refinement_loop",
    "incident_remediation_pipeline",
    "observatory_bundle",
    "root_agent",
]
