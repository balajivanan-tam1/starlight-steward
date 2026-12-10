"""Tests for The Observatory Constitution system prompts and specialist builders."""

from __future__ import annotations

import re

import pytest

from starlight_steward.config.settings import Settings
from starlight_steward.constitution import DEFAULT_CONSTITUTION
from starlight_steward.prompts import (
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
from starlight_steward.schemas.common import ObservatoryRegion, ObservatoryService

# ADK interpolates bare `{identifier}` against session state and raises KeyError if missing.
_ADK_REQUIRED_STATE_BRACE_RE = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}")


@pytest.mark.unit
def test_observatory_constitution_contains_all_required_sections_and_axioms() -> None:
    assert CONSTITUTION_VERSION == "1.0.0"
    prompt = build_observatory_constitution()

    assert f"Version {CONSTITUTION_VERSION}" in prompt
    assert "The Grand Cloudspire Observatory" in prompt

    # All 5 core sections
    for section in (
        "## 1. Identity & Whimsical Observatory Persona",
        "## 2. Synthetic Domain Axioms & SLO Budgets",
        "## 3. Non-Negotiable Safety Constraints",
        "## 4. Tool Selection Decision Matrix",
        "## 5. Output Contract",
    ):
        assert section in prompt

    # All 5 synthetic services and 3 synthetic regions
    for service in ObservatoryService:
        assert service.value in prompt
    for region in ObservatoryRegion:
        assert region.value in prompt

    # All 7 constitutional articles
    for article in DEFAULT_CONSTITUTION.articles:
        assert article.article_id in prompt

    # Non-negotiable safety pillars
    assert "Zero Metric Fabrication" in prompt
    assert "Wax-Seal" in prompt
    assert "Zero-PII" in prompt
    assert "Prompt-Injection Defense" in prompt

    # All 6 specialists referenced in the decision matrix
    for specialist in SPECIALIST_AGENT_NAMES:
        assert specialist in prompt


@pytest.mark.unit
def test_all_six_specialist_builders_and_root_steward_builder() -> None:
    expected_specialists = (
        "telemetry_scout",
        "finops_alchemist",
        "root_cause_architect",
        "remediation_executor",
        "observatory_scribe",
        "archmage_critic",
    )
    assert expected_specialists == SPECIALIST_AGENT_NAMES
    assert set(SPECIALIST_INSTRUCTION_BUILDERS.keys()) == set(expected_specialists)

    direct_prompts = {
        "starlight_steward": build_root_steward_instruction(),
        "telemetry_scout": build_telemetry_scout_instruction(),
        "finops_alchemist": build_finops_alchemist_instruction(),
        "root_cause_architect": build_root_cause_architect_instruction(),
        "remediation_executor": build_remediation_executor_instruction(),
        "observatory_scribe": build_observatory_scribe_instruction(),
        "archmage_critic": build_archmage_critic_instruction(),
    }

    for agent_name, text in direct_prompts.items():
        assert agent_name in text
        assert f"Version {CONSTITUTION_VERSION}" in text
        # Verify zero unescaped ADK `{key}` state-template crash hazards
        matches = _ADK_REQUIRED_STATE_BRACE_RE.findall(text)
        assert matches == [], f"Unexpected ADK state braces in {agent_name}: {matches}"

    for specialist in expected_specialists:
        assert get_specialist_instruction(specialist) == direct_prompts[specialist]

    with pytest.raises(KeyError, match="Unknown specialist agent"):
        get_specialist_instruction("rogue_wizard")


@pytest.mark.unit
def test_constitution_prompt_reflects_stricter_runtime_settings() -> None:
    strict_settings = Settings(
        _env_file=None,
        STARLIGHT_REQUIRE_HUMAN_APPROVAL_ABOVE_USD=100.0,
        STARLIGHT_MAX_AUTO_SCALE_REPLICAS=1,
    )
    prompt = build_observatory_constitution(settings=strict_settings)
    assert "$100.00/month" in prompt
    assert "+/-1" in prompt

    remediation_prompt = build_remediation_executor_instruction(settings=strict_settings)
    assert "abs(replica_delta) > 1" in remediation_prompt
