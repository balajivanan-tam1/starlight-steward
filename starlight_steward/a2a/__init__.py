"""Agent2Agent (A2A) Protocol Card & Discovery Server for Starlight Steward."""

from __future__ import annotations

from starlight_steward.a2a.server import (
    A2A_PROTOCOL_VERSION,
    AgentCapabilities,
    AgentCard,
    AgentProvider,
    AgentSkill,
    HealthStatus,
    ObservatoryGovernanceExtension,
    app,
    build_agent_card,
    create_a2a_app,
)

__all__ = [
    "A2A_PROTOCOL_VERSION",
    "AgentCapabilities",
    "AgentCard",
    "AgentProvider",
    "AgentSkill",
    "HealthStatus",
    "ObservatoryGovernanceExtension",
    "app",
    "build_agent_card",
    "create_a2a_app",
]
