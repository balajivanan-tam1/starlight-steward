"""Top-level concierge request, briefing, and audit envelope JSON Schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from starlight_steward.schemas.common import (
    EvidenceCitation,
    GovernanceVerdict,
    ObservatoryRegion,
    ObservatoryService,
    SeverityLevel,
)
from starlight_steward.schemas.finops import FinOpsAuditReport
from starlight_steward.schemas.reliability import ReliabilityTriageReport
from starlight_steward.schemas.remediation import PolicyEvaluationResult, RemediationProposal


class StewardRequest(BaseModel):
    """Normalized request envelope entering the Starlight Steward coordinator."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    request_id: str = Field(min_length=3, max_length=64, description="Unique request identifier.")
    session_id: str = Field(min_length=3, max_length=64, description="ADK session identifier.")
    user_prompt: str = Field(
        min_length=1,
        max_length=8000,
        description="Raw operator inquiry for The Grand Cloudspire Observatory.",
    )
    focus_services: list[ObservatoryService] = Field(
        default_factory=list,
        description="Optional explicit subset of Observatory services.",
    )
    focus_regions: list[ObservatoryRegion] = Field(
        default_factory=list,
        description="Optional explicit subset of Observatory regions.",
    )
    dry_run_preferred: bool = Field(
        default=True,
        description="Defaults to safe read-only / simulation posture.",
    )
    submitted_at_utc: datetime = Field(description="UTC timestamp when the request arrived.")


class StewardBriefing(BaseModel):
    """Unified structured response contract emitted by Starlight Steward."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    briefing_id: str = Field(min_length=3, max_length=64, description="Unique briefing identifier.")
    observatory: Literal["The Grand Cloudspire Observatory"] = Field(
        default="The Grand Cloudspire Observatory",
        description="Synthetic domain anchor.",
    )
    concierge_greeting: str = Field(
        min_length=5,
        max_length=300,
        description="Whimsical, concise opening greeting from the Cloudspire Steward.",
    )
    summary: str = Field(
        min_length=10,
        max_length=1500,
        description="Direct, factual engineering synthesis across reliability and FinOps.",
    )
    severity: SeverityLevel = Field(description="Highest severity observed across the briefing.")
    reliability_report: ReliabilityTriageReport | None = Field(
        default=None,
        description="Optional attached Reliability Observatory triage report.",
    )
    finops_report: FinOpsAuditReport | None = Field(
        default=None,
        description="Optional attached FinOps Treasury audit report.",
    )
    proposals: list[RemediationProposal] = Field(
        default_factory=list,
        description="Proposed synthetic remediation or FinOps actions.",
    )
    policy_evaluations: list[PolicyEvaluationResult] = Field(
        default_factory=list,
        description="Constitutional policy evaluation results paired with proposals.",
    )
    citations: list[EvidenceCitation] = Field(
        default_factory=list,
        description="Grounded synthetic citations backing the briefing.",
    )
    next_steps: list[str] = Field(
        default_factory=list,
        description="Ordered operator next steps.",
    )
    generated_at_utc: datetime = Field(description="UTC timestamp when briefing was finalized.")


class AuditLogEnvelope(BaseModel):
    """Structured governance audit record for OpenTelemetry and SQLite event trails."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    event_id: str = Field(min_length=3, max_length=64, description="Unique audit event ID.")
    trace_id: str = Field(min_length=3, max_length=128, description="Correlated trace identifier.")
    agent_name: str = Field(min_length=2, max_length=64, description="Acting agent identifier.")
    action: str = Field(min_length=2, max_length=128, description="Evaluated tool or policy action.")
    verdict: GovernanceVerdict = Field(description="Governance verdict applied.")
    target_service: ObservatoryService | None = Field(
        default=None,
        description="Synthetic service targeted, if applicable.",
    )
    target_region: ObservatoryRegion | None = Field(
        default=None,
        description="Synthetic region targeted, if applicable.",
    )
    timestamp_utc: datetime = Field(description="UTC timestamp of the audit event.")
    metadata: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Non-sensitive primitive audit metadata.",
    )
