"""Explicit JSON Schemas for Reliability & SRE Observatory workflows."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from starlight_steward.schemas.common import (
    EvidenceCitation,
    ObservatoryRegion,
    ObservatoryService,
    SeverityLevel,
)


class ServiceHealthSnapshot(BaseModel):
    """Point-in-time synthetic golden signals for a single Cloudspire service and region."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    service: ObservatoryService = Field(description="Target Grand Cloudspire Observatory service.")
    region: ObservatoryRegion = Field(description="Target Observatory cloud region.")
    availability_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Observed synthetic availability percentage over the sampling window.",
    )
    p95_latency_ms: float = Field(
        ge=0.0,
        description="95th percentile request latency in milliseconds.",
    )
    p99_latency_ms: float = Field(
        ge=0.0,
        description="99th percentile request latency in milliseconds.",
    )
    error_rate_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="HTTP/RPC 5xx synthetic error rate percentage.",
    )
    active_replicas: int = Field(
        ge=0,
        description="Currently running synthetic replica count.",
    )
    saturation_cpu_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Average CPU saturation percentage across active replicas.",
    )
    status: Literal["nominal", "degraded", "critical", "recovering"] = Field(
        description="Normalized service health state."
    )
    sampled_at_utc: datetime = Field(description="UTC timestamp of this synthetic snapshot.")

    @model_validator(mode="after")
    def _validate_latency_order(self) -> ServiceHealthSnapshot:
        if self.p99_latency_ms < self.p95_latency_ms:
            msg = "p99_latency_ms must be greater than or equal to p95_latency_ms."
            raise ValueError(msg)
        return self


class SLOBurnReport(BaseModel):
    """Multi-window SLO error budget and burn-rate assessment."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    service: ObservatoryService = Field(description="Evaluated Observatory service.")
    region: ObservatoryRegion = Field(description="Evaluated Observatory region.")
    slo_target_pct: float = Field(
        gt=90.0,
        le=100.0,
        description="Target availability SLO percentage (e.g., 99.95).",
    )
    error_budget_remaining_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Remaining 30-day rolling error budget percentage.",
    )
    burn_rate_1h: float = Field(ge=0.0, description="1-hour multi-window burn rate multiplier.")
    burn_rate_6h: float = Field(ge=0.0, description="6-hour multi-window burn rate multiplier.")
    burn_rate_24h: float = Field(ge=0.0, description="24-hour multi-window burn rate multiplier.")
    projected_exhaustion_hours: float | None = Field(
        default=None,
        ge=0.0,
        description="Estimated hours until error budget exhaustion at current burn rate, if burning.",
    )
    budget_alert_state: Literal["healthy", "fast_burn_warning", "critical_exhaustion"] = Field(
        description="Alert classification based on constitutional burn thresholds."
    )


class IncidentSignal(BaseModel):
    """Synthetic alert or anomaly signal emitted by the Observatory watchtower."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    signal_id: str = Field(min_length=3, max_length=64, description="Synthetic alert identifier.")
    service: ObservatoryService = Field(description="Affected Observatory service.")
    region: ObservatoryRegion = Field(description="Affected Observatory region.")
    severity: SeverityLevel = Field(description="Normalized alert severity.")
    title: str = Field(min_length=3, max_length=160, description="Short incident signal headline.")
    symptom: str = Field(min_length=5, max_length=600, description="Observed synthetic symptom.")
    detected_at_utc: datetime = Field(description="UTC timestamp when the signal fired.")


class RootCauseHypothesis(BaseModel):
    """Ranked root-cause hypothesis grounded in cited synthetic observations."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hypothesis_id: str = Field(min_length=3, max_length=64, description="Hypothesis identifier.")
    summary: str = Field(min_length=5, max_length=600, description="Proposed failure mechanism.")
    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="Calibrated confidence score in [0.0, 1.0].",
    )
    supporting_citations: list[EvidenceCitation] = Field(
        min_length=1,
        description="Evidence citations substantiating this hypothesis.",
    )
    disconfirming_checks: list[str] = Field(
        default_factory=list,
        description="Concrete diagnostic checks that would falsify this hypothesis.",
    )


class ReliabilityTriageReport(BaseModel):
    """Structured output contract produced by the Reliability Observatory specialist."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Semantic version of this JSON Schema contract.",
    )
    report_id: str = Field(min_length=3, max_length=64, description="Unique triage report ID.")
    generated_at_utc: datetime = Field(description="UTC timestamp when triage completed.")
    affected_services: list[ObservatoryService] = Field(
        min_length=1,
        description="Observatory services evaluated in this report.",
    )
    affected_regions: list[ObservatoryRegion] = Field(
        min_length=1,
        description="Observatory regions evaluated in this report.",
    )
    overall_severity: SeverityLevel = Field(description="Aggregate severity across all findings.")
    executive_summary: str = Field(
        min_length=10,
        max_length=1200,
        description="Concise engineering summary suitable for incident responders.",
    )
    health_snapshots: list[ServiceHealthSnapshot] = Field(
        default_factory=list,
        description="Golden-signal snapshots backing the triage.",
    )
    slo_burn_reports: list[SLOBurnReport] = Field(
        default_factory=list,
        description="SLO burn-rate analyses backing the triage.",
    )
    active_signals: list[IncidentSignal] = Field(
        default_factory=list,
        description="Correlated synthetic incident alerts.",
    )
    hypotheses: list[RootCauseHypothesis] = Field(
        default_factory=list,
        description="Ranked evidence-backed root cause hypotheses.",
    )
    recommended_runbook_ids: list[str] = Field(
        default_factory=list,
        description="Synthetic runbook identifiers relevant to this incident.",
    )
