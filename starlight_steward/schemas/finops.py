"""Explicit JSON Schemas for FinOps Treasury cost audits and rightsizing."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from starlight_steward.schemas.common import (
    ObservatoryRegion,
    ObservatoryService,
    SeverityLevel,
    TelemetryWindow,
)


class RegionalCostBreakdown(BaseModel):
    """Synthetic cost breakdown for a single Cloudspire service and region."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    service: ObservatoryService = Field(description="Target Observatory service.")
    region: ObservatoryRegion = Field(description="Target Observatory region.")
    period_label: str = Field(
        min_length=1,
        max_length=64,
        description="Billing period label (e.g., '2026-12-MTD').",
    )
    compute_usd: float = Field(ge=0.0, description="Synthetic compute spend in USD.")
    storage_usd: float = Field(ge=0.0, description="Synthetic storage spend in USD.")
    network_egress_usd: float = Field(ge=0.0, description="Synthetic network egress spend in USD.")
    observability_usd: float = Field(
        ge=0.0,
        description="Synthetic telemetry & tracing storage spend in USD.",
    )
    total_usd: float = Field(ge=0.0, description="Sum of all cost categories in USD.")
    budget_cap_usd: float = Field(gt=0.0, description="Allocated synthetic budget cap in USD.")
    utilization_pct: float = Field(
        ge=0.0,
        description="Percentage of budget cap consumed ((total_usd / budget_cap_usd) * 100).",
    )

    @model_validator(mode="after")
    def _validate_total_reconciles(self) -> RegionalCostBreakdown:
        component_sum = (
            self.compute_usd
            + self.storage_usd
            + self.network_egress_usd
            + self.observability_usd
        )
        if abs(self.total_usd - component_sum) > 0.02:
            msg = (
                f"total_usd ({self.total_usd:.2f}) does not reconcile with sum of "
                f"cost components ({component_sum:.2f})."
            )
            raise ValueError(msg)
        return self


class CostAnomalyFinding(BaseModel):
    """Detected synthetic FinOps spend anomaly against historical baseline."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    anomaly_id: str = Field(min_length=3, max_length=64, description="Synthetic anomaly ID.")
    service: ObservatoryService = Field(description="Affected Observatory service.")
    region: ObservatoryRegion = Field(description="Affected Observatory region.")
    severity: SeverityLevel = Field(description="Anomaly impact severity.")
    baseline_daily_usd: float = Field(ge=0.0, description="Expected baseline daily spend in USD.")
    observed_daily_usd: float = Field(ge=0.0, description="Observed daily spend in USD.")
    delta_pct: float = Field(description="Percentage variance versus baseline daily spend.")
    likely_driver: str = Field(
        min_length=5,
        max_length=500,
        description="Identified synthetic resource or traffic driver behind the spend spike.",
    )
    detected_at_utc: datetime = Field(description="UTC timestamp when the anomaly was flagged.")


class RightsizingRecommendation(BaseModel):
    """Actionable, risk-scored FinOps optimization recommendation."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    recommendation_id: str = Field(
        min_length=3,
        max_length=64,
        description="Unique rightsizing recommendation identifier.",
    )
    service: ObservatoryService = Field(description="Target Observatory service.")
    region: ObservatoryRegion = Field(description="Target Observatory region.")
    action_summary: str = Field(
        min_length=5,
        max_length=500,
        description="Concrete rightsizing or tiering adjustment.",
    )
    estimated_monthly_savings_usd: float = Field(
        ge=0.0,
        description="Estimated monthly synthetic cost reduction in USD.",
    )
    reliability_risk: Literal["none", "low", "moderate", "high"] = Field(
        description="Assessed impact on service latency or error budget."
    )
    requires_human_approval: bool = Field(
        description="Whether applying this change requires explicit human approval."
    )
    dry_run_command_preview: str = Field(
        min_length=3,
        max_length=300,
        description="Synthetic dry-run command preview for operator inspection.",
    )


class FinOpsAuditReport(BaseModel):
    """Structured output contract produced by the FinOps Treasury specialist."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    report_id: str = Field(min_length=3, max_length=64, description="Unique FinOps report ID.")
    generated_at_utc: datetime = Field(description="UTC timestamp when the audit completed.")
    observatory_window: TelemetryWindow = Field(description="Audited synthetic billing window.")
    total_spend_usd: float = Field(ge=0.0, description="Aggregate spend across audited scope.")
    total_budget_usd: float = Field(gt=0.0, description="Aggregate budget across audited scope.")
    cost_breakdowns: list[RegionalCostBreakdown] = Field(
        default_factory=list,
        description="Per-service, per-region cost breakdowns.",
    )
    anomalies: list[CostAnomalyFinding] = Field(
        default_factory=list,
        description="Active synthetic spend anomalies.",
    )
    recommendations: list[RightsizingRecommendation] = Field(
        default_factory=list,
        description="Prioritized FinOps optimization proposals.",
    )
    executive_summary: str = Field(
        min_length=10,
        max_length=1200,
        description="Concise FinOps summary with cost and reliability trade-offs.",
    )
