"""Tests for the Grand Cloudspire Observatory Constitution & deterministic Policy Engine."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from starlight_steward.config import Settings
from starlight_steward.constitution import (
    DEFAULT_AUTONOMY_MATRIX,
    DEFAULT_CONSTITUTION,
    ConstitutionPolicyEngine,
    TargetValidationError,
)
from starlight_steward.schemas.common import (
    ActionType,
    AutonomyTier,
    GovernanceVerdict,
    ObservatoryRegion,
    ObservatoryService,
)
from starlight_steward.schemas.remediation import RemediationProposal

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_proposal(
    *,
    action_type: ActionType = ActionType.SCALE_REPLICAS,
    service: ObservatoryService = ObservatoryService.STARLIGHT_CHECKOUT,
    region: ObservatoryRegion = ObservatoryRegion.SKY_WEST1,
    cost_delta: float = 120.0,
    replica_delta: int = 1,
    rollback_plan: str = "Scale starlight-checkout back down by 1 replica in sky-west1.",
    dry_run_only: bool = False,
) -> RemediationProposal:
    return RemediationProposal(
        proposal_id="prop-001",
        action_type=action_type,
        target_service=service,
        target_region=region,
        rationale="Elevated p99 latency and error budget burn observed in sky-west1.",
        estimated_monthly_cost_delta_usd=cost_delta,
        replica_delta=replica_delta,
        rollback_plan=rollback_plan,
        dry_run_only=dry_run_only,
        requested_by_agent="reliability_observatory_agent",
        created_at_utc=datetime(2026, 12, 10, 19, 0, tzinfo=UTC),
    )


@pytest.mark.unit
def test_constitution_domain_allowlist_and_completeness() -> None:
    expected_services = {
        "starlight-checkout",
        "moonbeam-ledger",
        "nebula-auth",
        "phoenix-cache",
        "aurora-stream",
    }
    expected_regions = {"sky-west1", "sky-east4", "aether-central1"}

    assert {s.value for s in DEFAULT_CONSTITUTION.allowed_services} == expected_services
    assert {r.value for r in DEFAULT_CONSTITUTION.allowed_regions} == expected_regions
    assert set(DEFAULT_AUTONOMY_MATRIX.keys()) == set(ActionType)
    assert set(DEFAULT_CONSTITUTION.service_profiles.keys()) == set(ObservatoryService)


@pytest.mark.unit
def test_validate_target_accepts_synthetic_and_rejects_external() -> None:
    engine = ConstitutionPolicyEngine()
    for service in ObservatoryService:
        for region in ObservatoryRegion:
            resolved_service, resolved_region = engine.validate_target(service.value, region.value)
            assert resolved_service == service
            assert resolved_region == region

    with pytest.raises(TargetValidationError, match="ART-01"):
        engine.validate_target("real-payments-prod", "sky-west1")

    with pytest.raises(TargetValidationError, match="ART-01"):
        engine.validate_target("starlight-checkout", "us-east-1")


@pytest.mark.unit
def test_policy_engine_allows_tier0_and_tier1_autonomously() -> None:
    engine = ConstitutionPolicyEngine()
    settings = Settings(_env_file=None)

    for action in (ActionType.INSPECT_HEALTH, ActionType.SIMULATE_RIGHTSIZING):
        proposal = _make_proposal(
            action_type=action,
            cost_delta=0.0,
            replica_delta=0,
            rollback_plan="",
            dry_run_only=True,
        )
        result = engine.evaluate_proposal(proposal, settings=settings)
        assert result.verdict == GovernanceVerdict.ALLOW
        assert result.requires_human_approval is False
        assert result.denial_reasons == []


@pytest.mark.unit
def test_policy_engine_requires_human_approval_for_tier2_mutation() -> None:
    engine = ConstitutionPolicyEngine()
    settings = Settings(_env_file=None)

    proposal = _make_proposal(
        action_type=ActionType.SCALE_REPLICAS,
        cost_delta=420.0,
        replica_delta=2,
        dry_run_only=False,
    )
    result = engine.evaluate_proposal(proposal, settings=settings)
    assert result.autonomy_tier == AutonomyTier.TIER_2_HUMAN_GATED
    assert result.verdict == GovernanceVerdict.REQUIRE_HUMAN_APPROVAL
    assert result.requires_human_approval is True
    assert any(r.rule_id == "ART-05-FINOPS" and r.triggered for r in result.matched_rules)
    assert any(r.rule_id == "ART-04-HITL" and r.triggered for r in result.matched_rules)


@pytest.mark.unit
def test_policy_engine_denies_tier3_missing_rollback_and_blast_radius() -> None:
    engine = ConstitutionPolicyEngine()
    settings = Settings(_env_file=None)

    # Tier 3 prohibited action
    prohibited = _make_proposal(action_type=ActionType.EXPORT_RAW_SECRETS, replica_delta=0)
    res_prohibited = engine.evaluate_proposal(prohibited, settings=settings)
    assert res_prohibited.verdict == GovernanceVerdict.DENY
    assert res_prohibited.autonomy_tier == AutonomyTier.TIER_3_PROHIBITED
    assert any("Tier 3" in reason for reason in res_prohibited.denial_reasons)

    # Tier 2 missing rollback plan
    no_rollback = _make_proposal(rollback_plan="undo", replica_delta=1)
    res_rollback = engine.evaluate_proposal(no_rollback, settings=settings)
    assert res_rollback.verdict == GovernanceVerdict.DENY
    assert any("rollback_plan" in reason for reason in res_rollback.denial_reasons)

    # Tier 2 exceeding replica blast-radius cap
    too_large = _make_proposal(replica_delta=5)
    res_blast = engine.evaluate_proposal(too_large, settings=settings)
    assert res_blast.verdict == GovernanceVerdict.DENY
    assert any("replica_delta" in reason for reason in res_blast.denial_reasons)


@pytest.mark.unit
def test_constitution_markdown_in_sync_with_code() -> None:
    markdown = (REPO_ROOT / "CONSTITUTION.md").read_text(encoding="utf-8")
    for article in DEFAULT_CONSTITUTION.articles:
        assert article.article_id in markdown
        assert article.title in markdown
    for service in ObservatoryService:
        assert service.value in markdown
    for region in ObservatoryRegion:
        assert region.value in markdown
