"""Explicit JSON Schema models for the Starlight Steward Constitution."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from starlight_steward.schemas.common import (
    ActionType,
    AutonomyTier,
    ObservatoryRegion,
    ObservatoryService,
)

CONSTITUTION_VERSION: Literal["1.0.0"] = "1.0.0"


class ConstitutionalArticle(BaseModel):
    """Single enforceable article of the Starlight Steward Constitution."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    article_id: str = Field(
        pattern=r"^ART-\d{2}$",
        description="Canonical constitutional article code (e.g., ART-01).",
    )
    title: str = Field(min_length=3, max_length=120, description="Short article title.")
    principle: str = Field(min_length=10, max_length=800, description="Binding operational rule.")
    enforcement_layer: Literal["code", "plugin", "instruction", "code+plugin+instruction"] = Field(
        description="Where this invariant is enforced at runtime."
    )
    autonomy_scope: list[AutonomyTier] = Field(
        min_length=1,
        description="Autonomy tiers governed by this article.",
    )


class ServicePolicyProfile(BaseModel):
    """Per-service reliability and FinOps governance envelope."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    service: ObservatoryService = Field(description="Grand Cloudspire Observatory service.")
    criticality: Literal["tier_1_critical", "tier_2_core"] = Field(
        description="Operational criticality classification."
    )
    slo_availability_target_pct: float = Field(
        gt=95.0,
        le=100.0,
        description="Rolling 30-day availability SLO target.",
    )
    monthly_budget_cap_usd: float = Field(
        gt=0.0,
        description="Synthetic monthly budget cap in USD.",
    )
    allowed_regions: tuple[ObservatoryRegion, ...] = Field(
        min_length=1,
        description="Regions where this synthetic service operates.",
    )
    always_require_human_approval_for_mutations: bool = Field(
        description="When true, every mutating action on this service mandates human approval."
    )


class StewardConstitution(BaseModel):
    """Immutable constitutional charter for The Grand Cloudspire Observatory."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    constitution_version: Literal["1.0.0"] = Field(
        default=CONSTITUTION_VERSION,
        description="Version of the Starlight Steward Constitution.",
    )
    observatory_name: Literal["The Grand Cloudspire Observatory"] = Field(
        default="The Grand Cloudspire Observatory",
        description="Exclusive fictional domain boundary.",
    )
    allowed_services: tuple[ObservatoryService, ...] = Field(
        description="Complete allowlist of synthetic Observatory services."
    )
    allowed_regions: tuple[ObservatoryRegion, ...] = Field(
        description="Complete allowlist of synthetic Observatory regions."
    )
    autonomy_matrix: dict[ActionType, AutonomyTier] = Field(
        description="Explicit mapping from every ActionType to its AutonomyTier."
    )
    max_autonomous_monthly_spend_delta_usd: float = Field(
        gt=0.0,
        description="Default USD delta ceiling above which FinOps changes require human approval.",
    )
    max_single_proposal_replica_delta: int = Field(
        ge=1,
        le=10,
        description="Hard upper bound on abs(replica_delta) per single remediation proposal.",
    )
    fast_burn_slo_threshold_1h: float = Field(
        gt=1.0,
        description="1-hour error-budget burn rate multiplier triggering fast-burn alerts.",
    )
    critical_error_budget_floor_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Remaining error budget percentage below which changes face heightened scrutiny.",
    )
    service_profiles: dict[ObservatoryService, ServicePolicyProfile] = Field(
        description="Per-service SLO, budget, and criticality envelopes."
    )
    articles: tuple[ConstitutionalArticle, ...] = Field(
        min_length=1,
        description="Binding constitutional articles.",
    )
