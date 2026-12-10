"""Versioned system instructions ("The Observatory Constitution") for Starlight Steward."""

from __future__ import annotations

from starlight_steward.prompts.constitution import (
    CONSTITUTION_VERSION,
    SPECIALIST_AGENT_NAMES,
    SPECIALIST_INSTRUCTION_BUILDERS,
    build_archmage_critic_instruction,
    build_finops_alchemist_instruction,
    build_observatory_constitution,
    build_observatory_scribe_instruction,
    build_remediation_executor_instruction,
    build_root_cause_architect_instruction,
    build_root_steward_instruction,
    build_telemetry_scout_instruction,
    get_specialist_instruction,
)

__all__ = [
    "CONSTITUTION_VERSION",
    "SPECIALIST_AGENT_NAMES",
    "SPECIALIST_INSTRUCTION_BUILDERS",
    "build_archmage_critic_instruction",
    "build_finops_alchemist_instruction",
    "build_observatory_constitution",
    "build_observatory_scribe_instruction",
    "build_remediation_executor_instruction",
    "build_root_cause_architect_instruction",
    "build_root_steward_instruction",
    "build_telemetry_scout_instruction",
    "get_specialist_instruction",
]
