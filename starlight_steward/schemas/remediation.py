"""Explicit JSON Schemas for Remediation Proposals, Policy Decisions, and Approvals."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from starlight_steward.schemas.common import (
    ActionType,
    AutonomyTier,
    GovernanceVerdict,
    ObservatoryRegion,
    ObservatoryService,
)


class RemediationProposal(BaseModel):
    """Proposed synthetic remediation or FinOps mutation submitted for policy evaluation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    proposal_id: str = Field(min_length=3, max_length=64, description="Unique proposal identifier.")
    action_type: ActionType = Field(description="Categorized observatory action to evaluate.")
    target_service: ObservatoryService = Field(description="Target Observatory service.")
    target_region: ObservatoryRegion = Field(description="Target Observatory region.")
    rationale: str = Field(
        min_length=10,
        max_length=1000,
        description="Evidence-backed justification for the proposed action.",
    )
    estimated_monthly_cost_delta_usd: float = Field(
        description="Estimated monthly USD change (positive = cost increase, negative = savings).",
    )
    replica_delta: int = Field(
        default=0,
        ge=-10,
        le=10,
        description="Signed synthetic replica count change requested by this proposal.",
    )
    rollback_plan: str = Field(
        min_length=0,
        max_length=800,
        description="Concrete step-by-step rollback procedure (mandatory for Tier 2 mutations).",
    )
    dry_run_only: bool = Field(
        default=True,
        description="When true, requests simulation only without mutating synthetic state.",
    )
    requested_by_agent: str = Field(
        min_length=2,
        max_length=64,
        description="Name of the Starlight Steward agent originating the proposal.",
    )
    created_at_utc: datetime = Field(description="UTC timestamp when the proposal was authored.")


class PolicyRuleMatch(BaseModel):
    """Individual constitutional rule evaluation trace entry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str = Field(min_length=3, max_length=32, description="Constitutional rule code.")
    title: str = Field(min_length=3, max_length=160, description="Rule title.")
    triggered: bool = Field(description="Whether this rule fired on the proposal.")
    verdict: GovernanceVerdict = Field(description="Rule-level governance verdict.")
    explanation: str = Field(
        min_length=3,
        max_length=500,
        description="Deterministic explanation of the rule decision.",
    )


class PolicyEvaluationResult(BaseModel):
    """Deterministic verdict emitted by the Constitution Policy Engine."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    proposal_id: str = Field(min_length=3, max_length=64, description="Evaluated proposal ID.")
    constitution_version: str = Field(
        min_length=1,
        max_length=32,
        description="Version of the Starlight Steward Constitution enforced.",
    )
    autonomy_tier: AutonomyTier = Field(description="Assigned autonomy tier for the action.")
    verdict: GovernanceVerdict = Field(description="Final aggregate governance verdict.")
    requires_human_approval: bool = Field(
        description="True whenever explicit human operator approval is mandatory before execution."
    )
    matched_rules: list[PolicyRuleMatch] = Field(
        min_length=1,
        description="Ordered trace of constitutional rules evaluated.",
    )
    denial_reasons: list[str] = Field(
        default_factory=list,
        description="Explicit refusal reasons when verdict is 'deny'.",
    )
    evaluated_at_utc: datetime = Field(description="UTC timestamp of policy evaluation.")


class HumanApprovalRecord(BaseModel):
    """Immutable audit record of a human operator's approval or rejection."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    approval_id: str = Field(min_length=3, max_length=64, description="Unique approval ID.")
    proposal_id: str = Field(min_length=3, max_length=64, description="Linked proposal ID.")
    approver_handle: str = Field(
        min_length=2,
        max_length=64,
        description="Synthetic Observatory operator handle (e.g., 'steward-oncall-lead').",
    )
    decision: Literal["approved", "rejected"] = Field(description="Human operator decision.")
    comment: str = Field(
        min_length=3,
        max_length=500,
        description="Operator rationale or guard conditions.",
    )
    decided_at_utc: datetime = Field(description="UTC timestamp of human decision.")


class RemediationExecutionReceipt(BaseModel):
    """Audit receipt returned after simulating, applying, or blocking a proposal."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    receipt_id: str = Field(min_length=3, max_length=64, description="Unique receipt ID.")
    proposal_id: str = Field(min_length=3, max_length=64, description="Executed proposal ID.")
    action_type: ActionType = Field(description="Action evaluated or executed.")
    target_service: ObservatoryService = Field(description="Target Observatory service.")
    target_region: ObservatoryRegion = Field(description="Target Observatory region.")
    execution_mode: Literal["dry_run", "synthetic_applied", "blocked"] = Field(
        description="Actual execution mode enforced by runtime guardrails."
    )
    policy_verdict: GovernanceVerdict = Field(description="Verdict under which execution ran.")
    approval_id: str | None = Field(
        default=None,
        description="Linked HumanApprovalRecord ID when synthetic_applied.",
    )
    outcome_summary: str = Field(
        min_length=5,
        max_length=800,
        description="Clear description of the synthetic state transition or block reason.",
    )
    executed_at_utc: datetime = Field(description="UTC timestamp of execution receipt.")
