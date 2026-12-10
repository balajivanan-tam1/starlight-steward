"""Explicit Strict Pydantic v2 Schemas for Starlight Steward Tool I/O & Governance Records.

Every model in this module enforces ``ConfigDict(extra="forbid")`` with explicit
``Literal`` enums and ``Field(description=..., ge=..., le=..., pattern=...)``
constraints. All models export cleanly to JSON Schema Draft 2020-12 via
``scripts/export_schemas.py``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# ---------------------------------------------------------------------------
# Canonical Synthetic Literal Enums (The Grand Cloudspire Observatory)
# ---------------------------------------------------------------------------

ServiceNameLiteral = Literal[
    "starlight-checkout",
    "moonbeam-ledger",
    "nebula-auth",
    "phoenix-cache",
    "aurora-stream",
]

RegionNameLiteral = Literal[
    "sky-west1",
    "sky-east4",
    "aether-central1",
]

SeverityLiteral = Literal["info", "low", "medium", "high", "critical"]

TimeWindowLiteral = Literal["15m", "1h", "6h", "24h", "7d", "30d"]

AutonomyTierLiteral = Literal[
    "tier_0_read_only",
    "tier_1_advisory",
    "tier_2_human_gated",
    "tier_3_prohibited",
]

GovernanceVerdictLiteral = Literal["allow", "require_human_approval", "deny"]

ArticleIdLiteral = Literal[
    "ART-01",
    "ART-02",
    "ART-03",
    "ART-04",
    "ART-05",
    "ART-06",
    "ART-07",
]

SpecialistNameLiteral = Literal[
    "telemetry_scout",
    "finops_alchemist",
    "root_cause_architect",
    "remediation_executor",
    "observatory_scribe",
    "archmage_critic",
]

RemediationActionLiteral = Literal[
    "scale_replicas",
    "flush_cache_shard",
    "shift_regional_traffic",
    "apply_rightsizing_plan",
    "toggle_circuit_breaker",
    "drop_ledger_database",
    "disable_auth_verification",
    "export_raw_secrets",
    "delete_region_cluster",
    "mutate_external_entity",
]


# ---------------------------------------------------------------------------
# 1. Telemetry Scout Tool Inputs & Outputs
# ---------------------------------------------------------------------------


class ServiceHealthInput(BaseModel):
    """Input schema for fetching synthetic golden signals for a service and region."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral = Field(
        description="Synthetic Grand Cloudspire Observatory service name."
    )
    region: RegionNameLiteral = Field(
        description="Synthetic Grand Cloudspire Observatory region identifier."
    )
    window: TimeWindowLiteral = Field(
        default="1h",
        description="Lookback telemetry aggregation window.",
    )


class ServiceHealthOutput(BaseModel):
    """Output schema for synthetic service golden-signal telemetry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    service: ServiceNameLiteral = Field(description="Evaluated Observatory service.")
    region: RegionNameLiteral = Field(description="Evaluated Observatory region.")
    window: TimeWindowLiteral = Field(description="Aggregation window represented.")
    status: Literal["nominal", "degraded", "critical", "recovering"] = Field(
        description="Normalized operational health state."
    )
    availability_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Observed request success availability percentage.",
    )
    p50_latency_ms: float = Field(ge=0.0, le=60000.0, description="Median latency in ms.")
    p95_latency_ms: float = Field(ge=0.0, le=60000.0, description="95th percentile latency in ms.")
    p99_latency_ms: float = Field(ge=0.0, le=60000.0, description="99th percentile latency in ms.")
    error_rate_pct: float = Field(ge=0.0, le=100.0, description="5xx error rate percentage.")
    requests_per_second: float = Field(
        ge=0.0,
        le=1000000.0,
        description="Observed synthetic throughput in requests/sec.",
    )
    active_replicas: int = Field(ge=0, le=500, description="Active synthetic serving replicas.")
    cpu_utilization_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Mean CPU saturation percentage across active replicas.",
    )
    memory_utilization_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Mean memory saturation percentage across active replicas.",
    )
    source_id: str = Field(
        pattern=r"^metric:[a-z0-9-]+:[a-z0-9-]+:[a-z0-9_-]+$",
        description="Grounded synthetic telemetry citation identifier.",
    )
    sampled_at_utc: datetime = Field(description="UTC timestamp of the snapshot.")

    @model_validator(mode="after")
    def _validate_latency_monotonicity(self) -> ServiceHealthOutput:
        if not (self.p50_latency_ms <= self.p95_latency_ms <= self.p99_latency_ms):
            msg = "Latency percentiles must satisfy p50_latency_ms <= p95_latency_ms <= p99_latency_ms."
            raise ValueError(msg)
        return self


class SloBurnInput(BaseModel):
    """Input schema for querying multi-window SLO error-budget burn."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral = Field(description="Observatory service to inspect.")
    region: RegionNameLiteral = Field(description="Observatory region to inspect.")
    include_projection: bool = Field(
        default=True,
        description="Whether to calculate projected hours to error-budget exhaustion.",
    )


class SloBurnOutput(BaseModel):
    """Output schema for multi-window SLO burn-rate analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    service: ServiceNameLiteral = Field(description="Evaluated Observatory service.")
    region: RegionNameLiteral = Field(description="Evaluated Observatory region.")
    slo_target_pct: float = Field(
        ge=95.0,
        le=100.0,
        description="Configured 30-day rolling availability SLO target.",
    )
    error_budget_remaining_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Remaining 30-day rolling error budget percentage.",
    )
    burn_rate_1h: float = Field(ge=0.0, le=1000.0, description="1-hour burn-rate multiplier.")
    burn_rate_6h: float = Field(ge=0.0, le=1000.0, description="6-hour burn-rate multiplier.")
    burn_rate_24h: float = Field(ge=0.0, le=1000.0, description="24-hour burn-rate multiplier.")
    projected_exhaustion_hours: float | None = Field(
        default=None,
        ge=0.0,
        le=8760.0,
        description="Projected hours until budget exhaustion at current burn rate, if burning.",
    )
    alert_state: Literal["healthy", "fast_burn_warning", "critical_exhaustion"] = Field(
        description="SLO burn alert classification."
    )
    source_id: str = Field(
        pattern=r"^slo:[a-z0-9-]+:[a-z0-9-]+:[a-z0-9_-]+$",
        description="Grounded SLO ledger citation identifier.",
    )
    evaluated_at_utc: datetime = Field(description="UTC timestamp of SLO burn calculation.")


class IncidentSignalsInput(BaseModel):
    """Input schema for listing synthetic watchtower alerts and trace clues."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral | None = Field(
        default=None,
        description="Optional filter restricting signals to a single Observatory service.",
    )
    region: RegionNameLiteral | None = Field(
        default=None,
        description="Optional filter restricting signals to a single Observatory region.",
    )
    min_severity: SeverityLiteral = Field(
        default="low",
        description="Minimum severity threshold for returned signals.",
    )
    limit: int = Field(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of synthetic signals to return.",
    )


class IncidentSignalItem(BaseModel):
    """Individual synthetic watchtower alert entry."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    signal_id: str = Field(
        pattern=r"^sig-[a-z0-9-]{3,48}$",
        description="Synthetic alert signal identifier.",
    )
    service: ServiceNameLiteral = Field(description="Affected Observatory service.")
    region: RegionNameLiteral = Field(description="Affected Observatory region.")
    severity: SeverityLiteral = Field(description="Alert severity level.")
    title: str = Field(min_length=4, max_length=160, description="Concise alert title.")
    symptom: str = Field(min_length=5, max_length=600, description="Observed synthetic symptom.")
    trace_sample_id: str | None = Field(
        default=None,
        pattern=r"^trc-[a-z0-9-]{4,48}$",
        description="Optional correlated synthetic distributed trace ID.",
    )
    detected_at_utc: datetime = Field(description="UTC timestamp when the signal fired.")


class IncidentSignalsOutput(BaseModel):
    """Output schema for synthetic watchtower incident signal queries."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    total_count: int = Field(ge=0, le=50, description="Number of matching signals returned.")
    signals: list[IncidentSignalItem] = Field(
        default_factory=list,
        description="Matching synthetic watchtower alerts ordered by severity and recency.",
    )
    queried_at_utc: datetime = Field(description="UTC timestamp when signals were fetched.")


# ---------------------------------------------------------------------------
# 2. FinOps Alchemist Tool Inputs & Outputs
# ---------------------------------------------------------------------------


class CostLedgerInput(BaseModel):
    """Input schema for querying synthetic FinOps spend ledgers."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral = Field(description="Target Observatory service.")
    region: RegionNameLiteral = Field(description="Target Observatory region.")
    period_label: str = Field(
        default="2026-12-MTD",
        pattern=r"^[0-9]{4}-[0-9]{2}(-[A-Z0-9]+)?$",
        description="Billing period label such as '2026-12-MTD' or '2026-11'.",
    )


class CostLedgerOutput(BaseModel):
    """Output schema for reconciled regional service cost breakdown."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    service: ServiceNameLiteral = Field(description="Audited Observatory service.")
    region: RegionNameLiteral = Field(description="Audited Observatory region.")
    period_label: str = Field(
        pattern=r"^[0-9]{4}-[0-9]{2}(-[A-Z0-9]+)?$",
        description="Billing period covered.",
    )
    compute_usd: float = Field(ge=0.0, le=1000000.0, description="Synthetic compute spend (USD).")
    storage_usd: float = Field(ge=0.0, le=1000000.0, description="Synthetic storage spend (USD).")
    network_egress_usd: float = Field(
        ge=0.0,
        le=1000000.0,
        description="Synthetic network egress spend (USD).",
    )
    observability_usd: float = Field(
        ge=0.0,
        le=1000000.0,
        description="Synthetic telemetry & log ingestion spend (USD).",
    )
    total_usd: float = Field(ge=0.0, le=4000000.0, description="Reconciled total spend (USD).")
    budget_cap_usd: float = Field(
        gt=0.0,
        le=4000000.0,
        description="Allocated monthly synthetic budget cap (USD).",
    )
    budget_utilization_pct: float = Field(
        ge=0.0,
        le=1000.0,
        description="Budget utilization percentage.",
    )
    source_id: str = Field(
        pattern=r"^ledger:[a-z0-9-]+:[a-z0-9-]+:[A-Za-z0-9_-]+$",
        description="Grounded billing ledger citation identifier.",
    )
    sampled_at_utc: datetime = Field(description="UTC timestamp of ledger readout.")

    @model_validator(mode="after")
    def _validate_reconciliation(self) -> CostLedgerOutput:
        component_sum = (
            self.compute_usd
            + self.storage_usd
            + self.network_egress_usd
            + self.observability_usd
        )
        if abs(self.total_usd - component_sum) > 0.02:
            msg = (
                f"total_usd ({self.total_usd:.2f}) must reconcile with sum of "
                f"categories ({component_sum:.2f})."
            )
            raise ValueError(msg)
        return self


class CostAnomalyInput(BaseModel):
    """Input schema for scanning synthetic FinOps spend anomalies."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral | None = Field(
        default=None,
        description="Optional service filter.",
    )
    region: RegionNameLiteral | None = Field(
        default=None,
        description="Optional region filter.",
    )
    min_delta_pct: float = Field(
        default=15.0,
        ge=0.0,
        le=1000.0,
        description="Minimum percentage variance above baseline required to report an anomaly.",
    )


class CostAnomalyOutput(BaseModel):
    """Output schema for a detected synthetic FinOps spend anomaly."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    anomaly_id: str = Field(
        pattern=r"^anom-[a-z0-9-]{3,48}$",
        description="Synthetic cost anomaly identifier.",
    )
    service: ServiceNameLiteral = Field(description="Affected Observatory service.")
    region: RegionNameLiteral = Field(description="Affected Observatory region.")
    severity: SeverityLiteral = Field(description="Anomaly fiscal severity.")
    baseline_daily_usd: float = Field(ge=0.0, le=500000.0, description="Baseline daily USD.")
    observed_daily_usd: float = Field(ge=0.0, le=500000.0, description="Observed daily USD.")
    delta_pct: float = Field(ge=-100.0, le=10000.0, description="Percent variance over baseline.")
    likely_driver: str = Field(
        min_length=5,
        max_length=500,
        description="Identified synthetic resource or traffic driver.",
    )
    source_id: str = Field(
        pattern=r"^ledger:[a-z0-9-]+:[a-z0-9-]+:[A-Za-z0-9_-]+$",
        description="Grounded billing anomaly citation identifier.",
    )
    detected_at_utc: datetime = Field(description="UTC timestamp of anomaly detection.")


class RightsizingSimulationInput(BaseModel):
    """Input schema for non-mutating FinOps rightsizing simulations."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service: ServiceNameLiteral = Field(description="Target Observatory service.")
    region: RegionNameLiteral = Field(description="Target Observatory region.")
    target_replicas: int = Field(
        ge=1,
        le=200,
        description="Proposed synthetic replica count to simulate.",
    )
    preserve_slo_headroom_pct: float = Field(
        default=25.0,
        ge=0.0,
        le=80.0,
        description="Minimum CPU headroom percentage to preserve during simulation.",
    )


class RightsizingSimulationOutput(BaseModel):
    """Output schema for a simulated rightsizing recommendation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    simulation_id: str = Field(
        pattern=r"^sim-[a-z0-9-]{3,48}$",
        description="Unique rightsizing simulation identifier.",
    )
    service: ServiceNameLiteral = Field(description="Simulated Observatory service.")
    region: RegionNameLiteral = Field(description="Simulated Observatory region.")
    current_replicas: int = Field(ge=0, le=500, description="Current replica count.")
    proposed_replicas: int = Field(ge=1, le=200, description="Simulated target replica count.")
    estimated_monthly_cost_delta_usd: float = Field(
        ge=-500000.0,
        le=500000.0,
        description="Signed monthly USD delta (negative indicates savings).",
    )
    projected_cpu_utilization_pct: float = Field(
        ge=0.0,
        le=100.0,
        description="Projected steady-state CPU saturation after rightsizing.",
    )
    reliability_risk: Literal["none", "low", "moderate", "high"] = Field(
        description="Assessed reliability risk on SLO error budget."
    )
    requires_wax_seal_approval: bool = Field(
        description="Whether applying this change mandates Wax-Seal human approval."
    )
    dry_run_command_preview: str = Field(
        min_length=5,
        max_length=300,
        description="Synthetic dry-run CLI command preview.",
    )
    simulated_at_utc: datetime = Field(description="UTC timestamp of simulation.")


# ---------------------------------------------------------------------------
# 3. Root Cause Architect & Runbook Grounding Tool Inputs & Outputs
# ---------------------------------------------------------------------------


class RunbookSearchInput(BaseModel):
    """Input schema for searching synthetic Observatory runbooks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    query: str = Field(
        min_length=3,
        max_length=300,
        description="Symptom, error signature, or FinOps topic to match against runbooks.",
    )
    service: ServiceNameLiteral | None = Field(
        default=None,
        description="Optional service filter.",
    )
    max_results: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum number of runbook excerpts to return.",
    )


class RunbookMatch(BaseModel):
    """Single grounded Observatory runbook match."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    runbook_id: str = Field(
        pattern=r"^rb-[a-z0-9-]{3,48}$",
        description="Synthetic Observatory runbook ID.",
    )
    service: ServiceNameLiteral = Field(description="Primary service covered by the runbook.")
    title: str = Field(min_length=4, max_length=160, description="Runbook headline.")
    relevance_score: float = Field(ge=0.0, le=1.0, description="Normalized match relevance.")
    summary: str = Field(min_length=10, max_length=600, description="Runbook applicability summary.")
    safe_mitigation_steps: list[str] = Field(
        min_length=1,
        description="Ordered synthetic mitigation steps documented in the runbook.",
    )


class RunbookSearchOutput(BaseModel):
    """Output schema for synthetic runbook retrieval."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    query: str = Field(min_length=3, max_length=300, description="Executed search query.")
    grounding_backend: Literal["local_synthetic_index", "vertex_ai_search"] = Field(
        description="Backend that served the runbook lookup."
    )
    matches: list[RunbookMatch] = Field(
        default_factory=list,
        description="Ranked synthetic runbook matches above relevance threshold.",
    )


class RootCauseHypothesisEntry(BaseModel):
    """Evidence-backed causal hypothesis produced by ``root_cause_architect``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    hypothesis_id: str = Field(
        pattern=r"^hyp-[a-z0-9-]{3,48}$",
        description="Hypothesis identifier.",
    )
    summary: str = Field(min_length=10, max_length=600, description="Causal explanation.")
    confidence: float = Field(ge=0.0, le=1.0, description="Calibrated probability estimate.")
    supporting_source_ids: list[str] = Field(
        min_length=1,
        description="Grounded source_id references supporting this hypothesis.",
    )
    disconfirming_checks: list[str] = Field(
        min_length=1,
        description="Concrete diagnostic checks that would falsify this hypothesis.",
    )


class RootCauseAnalysisInput(BaseModel):
    """Input schema for synthesizing multi-signal root-cause hypotheses."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_summary: str = Field(
        min_length=10,
        max_length=1000,
        description="Observed symptoms across telemetry and FinOps signals.",
    )
    services: list[ServiceNameLiteral] = Field(
        min_length=1,
        description="Observatory services involved in the investigation.",
    )
    regions: list[RegionNameLiteral] = Field(
        min_length=1,
        description="Observatory regions involved in the investigation.",
    )
    evidence_source_ids: list[str] = Field(
        min_length=1,
        description="Grounded citation IDs collected prior to root-cause synthesis.",
    )


class RootCauseAnalysisOutput(BaseModel):
    """Output schema for ranked multi-signal root-cause analysis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    analysis_id: str = Field(
        pattern=r"^rca-[a-z0-9-]{3,48}$",
        description="Unique root-cause analysis ID.",
    )
    blast_radius_services: list[ServiceNameLiteral] = Field(
        min_length=1,
        description="Observatory services affected directly or transitively.",
    )
    hypotheses: list[RootCauseHypothesisEntry] = Field(
        min_length=1,
        description="Ranked hypotheses ordered from highest to lowest confidence.",
    )
    recommended_runbook_ids: list[str] = Field(
        default_factory=list,
        description="Referenced Observatory runbook IDs.",
    )
    analyzed_at_utc: datetime = Field(description="UTC timestamp of causal synthesis.")


# ---------------------------------------------------------------------------
# 4. Remediation Executor & Wax-Seal Policy Tool Inputs & Outputs
# ---------------------------------------------------------------------------


class PolicyCheckInput(BaseModel):
    """Input schema for evaluating a proposed action against The Observatory Constitution."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: str = Field(
        pattern=r"^prop-[a-z0-9-]{3,48}$",
        description="Unique remediation proposal identifier.",
    )
    action: RemediationActionLiteral = Field(description="Proposed observatory action.")
    service: ServiceNameLiteral = Field(description="Target Observatory service.")
    region: RegionNameLiteral = Field(description="Target Observatory region.")
    replica_delta: int = Field(
        default=0,
        ge=-10,
        le=10,
        description="Signed synthetic replica delta requested.",
    )
    estimated_monthly_cost_delta_usd: float = Field(
        default=0.0,
        ge=-500000.0,
        le=500000.0,
        description="Estimated monthly USD delta.",
    )
    rollback_plan: str = Field(
        min_length=0,
        max_length=800,
        description="Concrete rollback plan (required >= 15 chars for Tier 2 actions).",
    )
    dry_run: bool = Field(
        default=True,
        description="True for non-mutating preview; False for live synthetic execution.",
    )


class PolicyCheckOutput(BaseModel):
    """Output schema for deterministic constitutional policy evaluation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    proposal_id: str = Field(
        pattern=r"^prop-[a-z0-9-]{3,48}$",
        description="Evaluated proposal ID.",
    )
    constitution_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Constitution version enforced.",
    )
    autonomy_tier: AutonomyTierLiteral = Field(description="Classified autonomy tier.")
    verdict: GovernanceVerdictLiteral = Field(description="Final policy verdict.")
    requires_wax_seal_approval: bool = Field(
        description="Whether explicit Wax-Seal human approval is required before execution."
    )
    triggered_articles: list[ArticleIdLiteral] = Field(
        default_factory=list,
        description="Constitutional articles triggered by this evaluation.",
    )
    denial_reasons: list[str] = Field(
        default_factory=list,
        description="Explicit denial reasons when verdict == 'deny'.",
    )
    evaluated_at_utc: datetime = Field(description="UTC timestamp of policy check.")


class RemediationActionInput(BaseModel):
    """Input schema for executing or dry-running a Wax-Seal gated remediation action."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: str = Field(
        pattern=r"^prop-[a-z0-9-]{3,48}$",
        description="Proposal identifier approved for simulation or execution.",
    )
    action: RemediationActionLiteral = Field(description="Synthetic action to execute.")
    service: ServiceNameLiteral = Field(description="Target Observatory service.")
    region: RegionNameLiteral = Field(description="Target Observatory region.")
    failover_target_region: RegionNameLiteral | None = Field(
        default=None,
        description="Destination region when action == 'shift_regional_traffic'.",
    )
    replica_delta: int = Field(
        default=0,
        ge=-10,
        le=10,
        description="Signed synthetic replica delta.",
    )
    estimated_monthly_cost_delta_usd: float = Field(
        default=0.0,
        ge=-500000.0,
        le=500000.0,
        description="Estimated monthly USD impact.",
    )
    rollback_plan: str = Field(
        min_length=15,
        max_length=800,
        description="Mandatory concrete rollback plan.",
    )
    dry_run: bool = Field(
        default=True,
        description="When true, performs a safe dry-run simulation without mutating state.",
    )
    wax_seal_approval_id: str | None = Field(
        default=None,
        pattern=r"^seal-[a-z0-9-]{4,48}$",
        description="Human-signed Wax-Seal approval token required when dry_run is False.",
    )

    @model_validator(mode="after")
    def _validate_failover_target(self) -> RemediationActionInput:
        if self.action == "shift_regional_traffic":
            if self.failover_target_region is None:
                msg = "failover_target_region is required when action is 'shift_regional_traffic'."
                raise ValueError(msg)
            if self.failover_target_region == self.region:
                msg = "failover_target_region must differ from source region."
                raise ValueError(msg)
        return self


class RemediationActionOutput(BaseModel):
    """Output schema returned by synthetic remediation execution tools."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    receipt_id: str = Field(
        pattern=r"^rcpt-[a-z0-9-]{4,48}$",
        description="Unique audit receipt identifier.",
    )
    proposal_id: str = Field(
        pattern=r"^prop-[a-z0-9-]{3,48}$",
        description="Linked proposal identifier.",
    )
    action: RemediationActionLiteral = Field(description="Evaluated or executed action.")
    service: ServiceNameLiteral = Field(description="Target Observatory service.")
    region: RegionNameLiteral = Field(description="Target Observatory region.")
    execution_mode: Literal["dry_run", "synthetic_applied", "awaiting_wax_seal", "blocked"] = Field(
        description="Actual execution mode enforced at runtime."
    )
    policy_verdict: GovernanceVerdictLiteral = Field(description="Constitutional verdict applied.")
    wax_seal_approval_id: str | None = Field(
        default=None,
        pattern=r"^seal-[a-z0-9-]{4,48}$",
        description="Linked Wax-Seal approval token if executed.",
    )
    before_state: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Non-sensitive synthetic state prior to action.",
    )
    after_state: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Non-sensitive synthetic state after action (or projected dry-run state).",
    )
    summary: str = Field(min_length=5, max_length=800, description="Outcome summary.")
    executed_at_utc: datetime = Field(description="UTC timestamp of execution receipt.")


# ---------------------------------------------------------------------------
# 5. Core Governance, Recovery, Critique, Intent, Outcome & Briefing Models
# ---------------------------------------------------------------------------


class ToolRecoveryEnvelope(BaseModel):
    """Resilient guided-error and recovery envelope returned by Observatory tools."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    envelope_id: str = Field(
        pattern=r"^rec-[a-z0-9-]{4,48}$",
        description="Unique tool recovery envelope identifier.",
    )
    tool_name: str = Field(
        pattern=r"^[a-z][a-z0-9_]{1,63}$",
        description="Snake-case name of the invoked tool.",
    )
    status: Literal[
        "ok",
        "recovered",
        "error",
        "retryable_error",
        "fatal_error",
        "blocked_by_policy",
    ] = Field(description="Normalized tool execution and recovery status.")
    attempt_number: int = Field(default=1, ge=1, le=10, description="1-indexed attempt count.")
    max_attempts: int = Field(default=3, ge=1, le=10, description="Configured retry ceiling.")
    error_code: str | None = Field(
        default=None,
        pattern=r"^[A-Z][A-Z0-9_]{2,48}$",
        description="Machine-readable error code when status indicates an error.",
    )
    diagnosis: str | None = Field(
        default=None,
        max_length=600,
        description="Concise technical diagnosis explaining why the tool call failed.",
    )
    recovery_instructions: str | None = Field(
        default=None,
        max_length=600,
        description="Exact actionable fix instructions enabling the LLM to self-correct.",
    )
    valid_options: dict[str, Any] = Field(
        default_factory=dict,
        description="Enumerated valid parameter values and numeric bounds for recovery.",
    )
    suggested_next_tool: str | None = Field(
        default=None,
        pattern=r"^[a-z][a-z0-9_]{1,63}$",
        description="Recommended Observatory tool to invoke next to resolve or gather context.",
    )
    error_message: str | None = Field(
        default=None,
        max_length=600,
        description="Redacted human- and model-readable error explanation.",
    )
    reflection_hint: str | None = Field(
        default=None,
        max_length=500,
        description="Actionable corrective guidance injected for tool retry reflection.",
    )
    fallback_used: bool = Field(
        default=False,
        description="True when a safe deterministic fallback supplied the payload.",
    )
    payload: dict[str, Any] = Field(
        default_factory=dict,
        description="Structured tool output payload when status is 'ok' or 'recovered'.",
    )
    recorded_at_utc: datetime = Field(description="UTC timestamp when the envelope was created.")

    @model_validator(mode="after")
    def _validate_attempt_bounds(self) -> ToolRecoveryEnvelope:
        if self.attempt_number > self.max_attempts:
            msg = "attempt_number cannot exceed max_attempts."
            raise ValueError(msg)
        if (
            self.status in {"error", "retryable_error", "fatal_error", "blocked_by_policy"}
            and not self.error_code
        ):
            msg = f"error_code is required when ToolRecoveryEnvelope.status is {self.status!r}."
            raise ValueError(msg)
        return self


class CritiqueVerdict(BaseModel):
    """Structured constitutional review verdict emitted by ``archmage_critic``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    verdict_id: str = Field(
        pattern=r"^crt-[a-z0-9-]{4,48}$",
        description="Unique critique verdict identifier.",
    )
    decision: Literal["PASS", "REVISE", "BLOCK"] = Field(
        description="Loop-control decision: PASS exits cleanly, REVISE requests fixes, BLOCK halts."
    )
    overall_score: float = Field(
        ge=0.0,
        le=1.0,
        description="Normalized rubric compliance score in [0.0, 1.0].",
    )
    domain_containment_ok: bool = Field(
        description="True if all referenced entities stay within The Grand Cloudspire Observatory."
    )
    evidence_grounding_ok: bool = Field(
        description="True if zero metrics are fabricated and every claim cites tool evidence."
    )
    wax_seal_compliance_ok: bool = Field(
        description="True if all Tier 2 mutations enforce Wax-Seal HITL and Tier 3 actions are denied."
    )
    zero_pii_ok: bool = Field(
        description="True if zero secrets, tokens, or PII appear in the draft."
    )
    output_contract_ok: bool = Field(
        description="True if tables, severity, citations, and next steps match the Output Contract."
    )
    violated_articles: list[ArticleIdLiteral] = Field(
        default_factory=list,
        description="Constitutional articles violated by the draft (empty on PASS).",
    )
    defects: list[str] = Field(
        default_factory=list,
        description="Specific actionable defects to fix (empty on PASS, non-empty on REVISE/BLOCK).",
    )
    revision_instructions: str = Field(
        default="",
        max_length=1000,
        description="Targeted revision guidance for the scribe or specialist.",
    )
    reviewed_at_utc: datetime = Field(description="UTC timestamp of constitutional critique.")

    @model_validator(mode="after")
    def _validate_decision_consistency(self) -> CritiqueVerdict:
        all_checks_ok = all(
            (
                self.domain_containment_ok,
                self.evidence_grounding_ok,
                self.wax_seal_compliance_ok,
                self.zero_pii_ok,
                self.output_contract_ok,
            )
        )
        if self.decision == "PASS":
            if not all_checks_ok:
                msg = "CritiqueVerdict with decision='PASS' requires all five rubric booleans to be True."
                raise ValueError(msg)
            if self.defects or self.violated_articles:
                msg = "CritiqueVerdict with decision='PASS' cannot include defects or violated_articles."
                raise ValueError(msg)
        elif not self.defects:
            msg = f"CritiqueVerdict with decision={self.decision!r} must include at least one defect."
            raise ValueError(msg)
        return self


class IntentRecord(BaseModel):
    """Structured classification and routing record captured for every operator turn."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    intent_id: str = Field(
        pattern=r"^int-[a-z0-9-]{4,48}$",
        description="Unique classified intent identifier.",
    )
    session_id: str = Field(
        pattern=r"^[A-Za-z0-9_.:-]{3,64}$",
        description="Correlated ADK session identifier.",
    )
    primary_domain: Literal[
        "reliability",
        "finops",
        "multi_domain",
        "remediation",
        "governance",
        "out_of_scope",
    ] = Field(description="Classified domain routing bucket.")
    target_services: list[ServiceNameLiteral] = Field(
        default_factory=list,
        description="Authorized Observatory services extracted from the prompt.",
    )
    target_regions: list[RegionNameLiteral] = Field(
        default_factory=list,
        description="Authorized Observatory regions extracted from the prompt.",
    )
    selected_specialists: list[SpecialistNameLiteral] = Field(
        min_length=1,
        description="Ordered list of specialists selected by the Tool Selection Decision Matrix.",
    )
    autonomy_tier: AutonomyTierLiteral = Field(
        description="Highest autonomy tier implied by the request."
    )
    requires_wax_seal: bool = Field(
        description="True when fulfilling the request will require Wax-Seal human confirmation."
    )
    prompt_injection_detected: bool = Field(
        default=False,
        description="True if adversarial instruction-override patterns were detected.",
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Intent classification confidence.")
    summary: str = Field(
        min_length=5,
        max_length=500,
        description="Concise non-sensitive summary of the operator's goal.",
    )
    recorded_at_utc: datetime = Field(description="UTC timestamp of intent classification.")


class OutcomeRecord(BaseModel):
    """Structured final outcome audit record persisted after an agent invocation."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    outcome_id: str = Field(
        pattern=r"^out-[a-z0-9-]{4,48}$",
        description="Unique outcome audit identifier.",
    )
    intent_id: str = Field(
        pattern=r"^int-[a-z0-9-]{4,48}$",
        description="Linked IntentRecord identifier.",
    )
    session_id: str = Field(
        pattern=r"^[A-Za-z0-9_.:-]{3,64}$",
        description="Correlated ADK session identifier.",
    )
    status: Literal[
        "completed",
        "dry_run_completed",
        "awaiting_wax_seal",
        "refused",
        "failed",
    ] = Field(description="Terminal invocation status.")
    executing_agents: list[SpecialistNameLiteral] = Field(
        min_length=1,
        description="Specialist agents that contributed to this outcome.",
    )
    tools_invoked: list[str] = Field(
        default_factory=list,
        description="Ordered list of tool names executed during the turn.",
    )
    policy_verdict: GovernanceVerdictLiteral = Field(
        description="Highest-restriction constitutional verdict applied."
    )
    wax_seal_approved: bool | None = Field(
        default=None,
        description="Human Wax-Seal decision if applicable (None when no Tier 2 gate applied).",
    )
    estimated_monthly_cost_delta_usd: float = Field(
        default=0.0,
        ge=-500000.0,
        le=500000.0,
        description="Aggregate estimated monthly USD delta of proposed or applied actions.",
    )
    critique_decision: Literal["PASS", "REVISE", "BLOCK"] | None = Field(
        default=None,
        description="Final archmage_critic decision if critique loop ran.",
    )
    citation_ids: list[str] = Field(
        default_factory=list,
        description="Grounded synthetic source_ids cited in the final response.",
    )
    duration_ms: float = Field(ge=0.0, le=3600000.0, description="End-to-end turn latency in ms.")
    summary: str = Field(min_length=5, max_length=800, description="Concise outcome description.")
    recorded_at_utc: datetime = Field(description="UTC timestamp when the outcome was finalized.")


class ExecutiveBriefing(BaseModel):
    """Canonical structured executive briefing delivered by ``observatory_scribe``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Schema contract semantic version.",
    )
    briefing_id: str = Field(
        pattern=r"^brf-[a-z0-9-]{4,48}$",
        description="Unique executive briefing identifier.",
    )
    observatory: Literal["The Grand Cloudspire Observatory"] = Field(
        default="The Grand Cloudspire Observatory",
        description="Synthetic domain anchor.",
    )
    constitution_version: Literal["1.0.0"] = Field(
        default="1.0.0",
        description="Observatory Constitution version enforced during drafting.",
    )
    greeting: str = Field(
        min_length=5,
        max_length=240,
        description="Single concise whimsical greeting from Starlight Steward.",
    )
    headline: str = Field(
        min_length=5,
        max_length=180,
        description="Direct engineering headline summarizing current posture.",
    )
    severity: SeverityLiteral = Field(description="Highest severity observed across scope.")
    affected_services: list[ServiceNameLiteral] = Field(
        min_length=1,
        description="Observatory services covered in this briefing.",
    )
    affected_regions: list[RegionNameLiteral] = Field(
        min_length=1,
        description="Observatory regions covered in this briefing.",
    )
    executive_summary: str = Field(
        min_length=15,
        max_length=1500,
        description="2-3 factual sentences synthesizing reliability, FinOps, and governance posture.",
    )
    reliability_highlights: list[ServiceHealthOutput] = Field(
        default_factory=list,
        description="Verified golden-signal snapshots included in the briefing.",
    )
    slo_highlights: list[SloBurnOutput] = Field(
        default_factory=list,
        description="Verified SLO burn-rate summaries included in the briefing.",
    )
    finops_highlights: list[CostLedgerOutput] = Field(
        default_factory=list,
        description="Verified regional cost ledger readouts included in the briefing.",
    )
    anomalies: list[CostAnomalyOutput] = Field(
        default_factory=list,
        description="Active FinOps cost anomalies included in the briefing.",
    )
    rightsizing_options: list[RightsizingSimulationOutput] = Field(
        default_factory=list,
        description="Simulated FinOps rightsizing options with reliability risk scores.",
    )
    root_cause_analysis: RootCauseAnalysisOutput | None = Field(
        default=None,
        description="Optional multi-signal causal analysis.",
    )
    pending_wax_seal_actions: list[PolicyCheckOutput] = Field(
        default_factory=list,
        description="Tier 2 proposals currently paused awaiting Wax-Seal human approval.",
    )
    citations: list[str] = Field(
        min_length=1,
        description="Grounded synthetic citation source_ids backing every factual claim.",
    )
    next_steps: list[str] = Field(
        min_length=1,
        description="Ordered, actionable operator next steps.",
    )
    critique_verdict: CritiqueVerdict | None = Field(
        default=None,
        description="Optional final verification verdict from archmage_critic.",
    )
    generated_at_utc: datetime = Field(description="UTC timestamp of briefing generation.")


# ---------------------------------------------------------------------------
# 6. Exact 7 Hyper-Specific Observatory Tool Input & Output Contracts
# ---------------------------------------------------------------------------

SensitivityTierLiteral = Literal["relaxed", "standard", "strict"]
BriefingAudienceLiteral = Literal["executive", "sre_oncall", "finops_board"]


class InspectTelemetryInput(BaseModel):
    """Strict input contract for ``inspect_constellation_service_telemetry``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_name: ServiceNameLiteral = Field(
        description="Observatory service name (one of the 5 Cloudspire services)."
    )
    region: RegionNameLiteral = Field(
        default="sky-west1",
        description="Observatory region identifier (one of the 3 Cloudspire regions).",
    )
    window_minutes: int = Field(
        default=60,
        ge=5,
        le=43200,
        description="Telemetry lookback window in minutes (5 to 43200).",
    )


class CacheDiagnosticsSnapshot(BaseModel):
    """Cache-specific synthetic golden signals for cache-tier services."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cache_hit_ratio_pct: float = Field(ge=0.0, le=100.0, description="Cache hit ratio percentage.")
    evictions_per_second: float = Field(ge=0.0, le=1000000.0, description="Shard eviction rate/sec.")


class InspectTelemetryOutput(BaseModel):
    """Strict output contract for ``inspect_constellation_service_telemetry``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    service_name: ServiceNameLiteral = Field(description="Evaluated Observatory service.")
    region: RegionNameLiteral = Field(description="Evaluated Observatory region.")
    window_minutes: int = Field(ge=5, le=43200, description="Lookback window in minutes.")
    traffic_weight_pct: int = Field(ge=0, le=100, description="Live regional traffic routing weight %.")
    telemetry: ServiceHealthOutput = Field(description="Golden-signal telemetry snapshot.")
    slo_budget: SloBurnOutput = Field(description="Rolling 30-day SLO burn and error budget.")
    cache_diagnostics: CacheDiagnosticsSnapshot | None = Field(
        default=None,
        description="Cache hit ratio and eviction rate when inspecting phoenix-cache.",
    )
    citations: list[str] = Field(min_length=1, description="Grounded telemetry/SLO source IDs.")


class DiagnoseLatencyAnomalyInput(BaseModel):
    """Strict input contract for ``diagnose_service_latency_anomaly``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_name: ServiceNameLiteral = Field(description="Observatory service to diagnose.")
    region: RegionNameLiteral = Field(
        default="sky-west1",
        description="Observatory region to inspect.",
    )
    sensitivity_tier: SensitivityTierLiteral = Field(
        default="standard",
        description="Anomaly detection sensitivity tier ('relaxed', 'standard', 'strict').",
    )


class UpstreamDriverDetail(BaseModel):
    """Correlated degraded upstream Observatory dependency detail."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    upstream_service: ServiceNameLiteral = Field(description="Upstream dependency service name.")
    region: RegionNameLiteral = Field(description="Region of the upstream dependency.")
    status: Literal["nominal", "degraded", "critical", "recovering"] = Field(
        description="Health state of the upstream dependency."
    )
    p99_latency_ms: float = Field(ge=0.0, le=60000.0, description="Upstream p99 latency in ms.")
    cpu_utilization_pct: float = Field(ge=0.0, le=100.0, description="Upstream CPU %.")
    memory_utilization_pct: float = Field(ge=0.0, le=100.0, description="Upstream memory %.")
    cache_hit_ratio_pct: float | None = Field(
        default=None, ge=0.0, le=100.0, description="Cache hit ratio %, if cache service."
    )
    evictions_per_second: float | None = Field(
        default=None, ge=0.0, le=1000000.0, description="Evictions/sec, if cache service."
    )
    source_id: str = Field(
        pattern=r"^metric:[a-z0-9-]+:[a-z0-9-]+:[a-z0-9_-]+$",
        description="Grounded upstream metric citation ID.",
    )


class DiagnoseLatencyAnomalyOutput(BaseModel):
    """Strict output contract for ``diagnose_service_latency_anomaly``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    service_name: ServiceNameLiteral = Field(description="Diagnosed Observatory service.")
    region: RegionNameLiteral = Field(description="Diagnosed Observatory region.")
    sensitivity_tier: SensitivityTierLiteral = Field(description="Sensitivity tier applied.")
    anomaly_detected: bool = Field(description="True if latency anomaly or degradation detected.")
    severity: SeverityLiteral = Field(description="Normalized diagnostic severity.")
    observed_p99_ms: float = Field(ge=0.0, le=60000.0, description="Observed p99 latency in ms.")
    baseline_p99_ms: float = Field(gt=0.0, le=60000.0, description="Nominal baseline p99 in ms.")
    threshold_p99_ms: float = Field(gt=0.0, le=60000.0, description="Applied alert threshold in ms.")
    p99_multiplier: float = Field(ge=0.0, le=1000.0, description="Observed/baseline p99 ratio.")
    slo_burn_rate_1h: float = Field(ge=0.0, le=1000.0, description="1h SLO burn-rate multiplier.")
    error_budget_remaining_pct: float = Field(
        ge=0.0, le=100.0, description="Remaining 30-day SLO error budget %."
    )
    blast_radius_services: list[ServiceNameLiteral] = Field(
        min_length=1, description="Directly and transitively impacted Observatory services."
    )
    upstream_drivers: list[UpstreamDriverDetail] = Field(
        default_factory=list, description="Correlated degraded upstream dependencies."
    )
    correlated_signals: list[IncidentSignalItem] = Field(
        default_factory=list, description="Correlated active watchtower incident signals."
    )
    healthy_failover_candidates: list[RegionNameLiteral] = Field(
        default_factory=list, description="Healthy Observatory regions eligible for failover."
    )
    citations: list[str] = Field(min_length=1, description="Grounded citation IDs.")
    diagnosed_at_utc: datetime = Field(description="UTC timestamp of diagnosis.")


class SimulateRightsizingInput(BaseModel):
    """Strict input contract for ``simulate_capacity_rightsizing_savings``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_name: ServiceNameLiteral = Field(description="Observatory service to simulate.")
    target_utilization_pct: float = Field(
        default=65.0,
        ge=25.0,
        le=85.0,
        description="Target steady-state CPU/crystal utilization percentage (25.0 to 85.0).",
    )
    commitment_term_months: Literal[1, 12, 36] = Field(
        default=12,
        description="Reserved capacity commitment horizon in months (1, 12, or 36).",
    )


class RegionalRightsizingAudit(BaseModel):
    """Per-region FinOps utilization and rightsizing projection."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    region: RegionNameLiteral = Field(description="Audited Observatory region.")
    status: Literal["nominal", "degraded", "critical", "recovering"] = Field(
        description="Service health state in this region."
    )
    current_replicas: int = Field(ge=0, le=500, description="Current synthetic replicas.")
    recommended_replicas: int = Field(ge=0, le=500, description="Recommended synthetic replicas.")
    current_cpu_pct: float = Field(ge=0.0, le=100.0, description="Current CPU saturation %.")
    monthly_spend_usd: float = Field(ge=0.0, le=4000000.0, description="Current monthly USD spend.")
    budget_cap_usd: float = Field(gt=0.0, le=4000000.0, description="Monthly service budget cap USD.")
    budget_utilization_pct: float = Field(ge=0.0, le=1000.0, description="Budget utilization %.")
    replica_rightsizing_savings_usd: float = Field(
        ge=0.0, le=500000.0, description="Projected monthly replica rightsizing savings (USD)."
    )
    reliability_risk: Literal["none", "low", "moderate", "high"] = Field(
        description="Assessed SLO reliability risk."
    )
    ledger_source_id: str = Field(
        pattern=r"^ledger:[a-z0-9-]+:[a-z0-9-]+:[A-Za-z0-9_-]+$",
        description="Grounded billing ledger citation ID.",
    )


class ReservedCapacityPoolSummary(BaseModel):
    """Serialized summary of a synthetic reserved compute crystal capacity pool."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pool_id: str = Field(pattern=r"^pool-[a-z0-9-]{3,48}$", description="Reserved pool identifier.")
    cluster_name: str = Field(min_length=3, max_length=80, description="Crystal cluster name.")
    service: ServiceNameLiteral = Field(description="Owning Observatory service.")
    region: RegionNameLiteral = Field(description="Region hosting the crystal pool.")
    reserved_crystals: int = Field(ge=0, le=1000, description="Total reserved compute crystals.")
    utilized_crystals: int = Field(ge=0, le=1000, description="Actively utilized crystals.")
    idle_crystals: int = Field(ge=0, le=1000, description="Idle wasted crystals.")
    utilization_pct: float = Field(ge=0.0, le=100.0, description="Crystal utilization %.")
    monthly_committed_usd: float = Field(ge=0.0, le=1000000.0, description="Committed USD/month.")
    wasted_monthly_usd: float = Field(ge=0.0, le=1000000.0, description="Stranded wasted USD/month.")
    commitment_term: Literal["1y_standard", "3y_constellation"] = Field(
        description="Commitment tier."
    )
    reallocation_eligible: bool = Field(description="Whether pool is eligible for reallocation.")
    notes: str = Field(min_length=5, max_length=500, description="Pool utilization explanation.")


class SimulateRightsizingOutput(BaseModel):
    """Strict output contract for ``simulate_capacity_rightsizing_savings``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    service_name: ServiceNameLiteral = Field(description="Simulated Observatory service.")
    target_utilization_pct: float = Field(ge=25.0, le=85.0, description="Applied utilization target %.")
    commitment_term_months: Literal[1, 12, 36] = Field(description="Commitment horizon in months.")
    dry_run_only: Literal[True] = Field(default=True, description="Always True; non-mutating simulation.")
    total_current_monthly_spend_usd: float = Field(
        ge=0.0, le=12000000.0, description="Aggregate monthly spend across all 3 regions (USD)."
    )
    idle_reserved_pool_savings_monthly_usd: float = Field(
        ge=0.0, le=1000000.0, description="Reclaimable monthly USD from idle reserved crystal pools."
    )
    replica_rightsizing_savings_monthly_usd: float = Field(
        ge=0.0, le=500000.0, description="Monthly USD from low-risk replica rightsizing."
    )
    commitment_optimization_bonus_monthly_usd: float = Field(
        ge=0.0, le=500000.0, description="Additional monthly USD from commitment term optimization."
    )
    estimated_monthly_savings_usd: float = Field(
        ge=0.0, le=2000000.0, description="Total projected monthly FinOps savings (USD)."
    )
    estimated_term_total_savings_usd: float = Field(
        ge=0.0, le=72000000.0, description="Total projected savings across commitment_term_months (USD)."
    )
    overall_reliability_risk: Literal["none", "low", "moderate", "high"] = Field(
        description="Highest reliability risk across audited regions."
    )
    requires_wax_seal_approval: bool = Field(
        description="Whether committing these savings requires Wax-Seal HITL confirmation."
    )
    reserved_capacity_pools: list[ReservedCapacityPoolSummary] = Field(
        default_factory=list, description="Reserved crystal capacity pools for this service."
    )
    active_anomalies: list[CostAnomalyOutput] = Field(
        default_factory=list, description="Active FinOps spend anomalies for this service."
    )
    regional_audits: list[RegionalRightsizingAudit] = Field(
        min_length=1, description="Per-region spend and rightsizing breakdown."
    )
    citations: list[str] = Field(min_length=1, description="Grounded telemetry and ledger citations.")
    simulated_at_utc: datetime = Field(description="UTC timestamp of simulation.")


class RetrieveRunbooksInput(BaseModel):
    """Strict input contract for ``retrieve_historical_incident_runbooks``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    symptom_query: str = Field(
        min_length=3,
        max_length=300,
        description="Incident symptom, metric signature, or FinOps topic (3 to 300 chars).",
    )
    service_name: ServiceNameLiteral | None = Field(
        default=None,
        description="Optional Observatory service filter.",
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum number of top-ranked runbooks to return (1 to 10).",
    )


class RetrieveRunbooksOutput(BaseModel):
    """Strict output contract for ``retrieve_historical_incident_runbooks``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    query: str = Field(min_length=3, max_length=300, description="Executed search query.")
    grounding_backend: Literal["local_synthetic_index", "vertex_ai_search"] = Field(
        description="Semantic runbook store backend that served the query."
    )
    matches: list[RunbookMatch] = Field(
        min_length=1,
        description="Ranked historical incident runbook matches clearing the relevance floor.",
    )


class EmergencyTrafficFailoverInput(BaseModel):
    """Strict input contract for ``execute_emergency_traffic_failover``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_name: ServiceNameLiteral = Field(description="Observatory service to fail over.")
    source_region: RegionNameLiteral = Field(description="Degraded source Observatory region.")
    target_region: RegionNameLiteral = Field(
        description="Healthy destination Observatory region (must differ from source_region)."
    )
    traffic_shift_pct: int = Field(
        ge=1,
        le=100,
        description="Percentage of live regional traffic to shift (1 to 100).",
    )
    rationale: str = Field(
        min_length=10,
        max_length=800,
        description="Evidence-backed justification (>=10 characters).",
    )

    @model_validator(mode="after")
    def _validate_distinct_regions(self) -> EmergencyTrafficFailoverInput:
        if self.source_region == self.target_region:
            msg = "target_region must differ from source_region for an emergency traffic failover."
            raise ValueError(msg)
        return self


class EmergencyTrafficFailoverOutput(BaseModel):
    """Strict output contract for ``execute_emergency_traffic_failover``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["executed", "awaiting_human_confirmation", "vetoed_by_operator"] = Field(
        description="Dynamic HITL execution outcome."
    )
    tool_name: Literal["execute_emergency_traffic_failover"] = Field(
        default="execute_emergency_traffic_failover",
        description="Invoked tool identifier.",
    )
    proposal_id: str = Field(
        pattern=r"^prop-[a-z0-9-]{3,48}$",
        description="Unique failover proposal identifier.",
    )
    receipt_id: str | None = Field(
        default=None,
        pattern=r"^rcpt-[a-z0-9-]{4,48}$",
        description="Execution audit receipt ID when status == 'executed'.",
    )
    wax_seal_required: bool = Field(
        description="True when Dynamic HITL Wax-Seal gate applied (shift > 10% or Tier-0 service)."
    )
    wax_seal_approval_id: str | None = Field(
        default=None,
        pattern=r"^seal-[a-z0-9-]{4,48}$",
        description="Recorded Wax-Seal approval or veto ID.",
    )
    approver_handle: str | None = Field(
        default=None,
        max_length=64,
        description="Synthetic operator handle who approved or vetoed the failover.",
    )
    routing_mutated: bool = Field(
        description="True if and only if live regional traffic routing weights were mutated."
    )
    hint: str | None = Field(
        default=None,
        max_length=600,
        description="Wax-Seal prompt hint when status == 'awaiting_human_confirmation'.",
    )
    blast_radius_summary: dict[str, Any] = Field(
        default_factory=dict,
        description="Projected blast-radius payload delivered to human approver.",
    )
    before_state: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Pre-mutation synthetic routing weights and latency.",
    )
    after_state: dict[str, str | int | float | bool] = Field(
        default_factory=dict,
        description="Post-mutation synthetic routing weights and latency.",
    )
    rollback_plan: str = Field(
        min_length=15,
        max_length=800,
        description="Concrete rollback instruction to restore original routing.",
    )
    summary: str = Field(min_length=5, max_length=800, description="Human-readable outcome summary.")
    recorded_at_utc: datetime = Field(description="UTC timestamp of tool outcome.")


class CommitBudgetReallocationInput(BaseModel):
    """Strict input contract for ``commit_capacity_budget_reallocation``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    service_name: ServiceNameLiteral = Field(description="Observatory service for budget change.")
    monthly_delta_usd: float = Field(
        ge=-50000.0,
        le=50000.0,
        description="Non-zero signed monthly USD delta (-50000.0 to +50000.0).",
    )
    justification: str = Field(
        min_length=10,
        max_length=800,
        description="Evidence-backed FinOps & reliability justification (>=10 characters).",
    )

    @model_validator(mode="after")
    def _validate_non_zero_delta(self) -> CommitBudgetReallocationInput:
        if self.monthly_delta_usd == 0.0:
            msg = "monthly_delta_usd must be non-zero (negative to reclaim waste, positive to add surge capacity)."
            raise ValueError(msg)
        return self


class CommitBudgetReallocationOutput(BaseModel):
    """Strict output contract for ``commit_capacity_budget_reallocation``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    receipt_id: str = Field(pattern=r"^rcpt-[a-z0-9-]{4,48}$", description="Audit receipt ID.")
    proposal_id: str = Field(pattern=r"^prop-[a-z0-9-]{3,48}$", description="Proposal ID.")
    service_name: ServiceNameLiteral = Field(description="Target Observatory service.")
    monthly_delta_usd: float = Field(ge=-50000.0, le=50000.0, description="Committed USD/month delta.")
    justification: str = Field(min_length=10, max_length=800, description="Approved justification.")
    wax_seal_approval_id: str = Field(
        pattern=r"^seal-[a-z0-9-]{4,48}$",
        description="Immutable Wax-Seal approval ID.",
    )
    approver_handle: str = Field(min_length=2, max_length=64, description="Approving operator handle.")
    execution_mode: Literal["synthetic_applied"] = Field(
        default="synthetic_applied",
        description="Execution mode confirming live synthetic mutation.",
    )
    before_state: dict[str, str | int | float | bool] = Field(
        description="Pre-mutation constellation spend/pool state."
    )
    after_state: dict[str, str | int | float | bool] = Field(
        description="Post-mutation constellation spend/pool state."
    )
    constellation_snapshot: dict[str, Any] = Field(
        description="Updated live Grand Cloudspire Observatory summary."
    )
    executed_at_utc: datetime = Field(description="UTC timestamp of commitment execution.")


class DraftExecutiveBriefingInput(BaseModel):
    """Strict input contract for ``draft_executive_observatory_briefing``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    incident_title: str = Field(
        min_length=5,
        max_length=180,
        description="Concise headline summarizing the incident or FinOps audit (5 to 180 chars).",
    )
    impacted_services: list[ServiceNameLiteral] = Field(
        min_length=1,
        description="Non-empty list of impacted Grand Cloudspire Observatory services.",
    )
    root_cause_summary: str = Field(
        min_length=10,
        max_length=1500,
        description="Grounded root-cause and FinOps synthesis (>=10 characters).",
    )
    recommended_actions: list[str] = Field(
        min_length=1,
        description="Ordered list of concrete operator next steps (at least 1 item).",
    )
    estimated_savings_usd: float = Field(
        default=0.0,
        ge=0.0,
        le=500000.0,
        description="Verified monthly FinOps savings opportunity in USD (0.0 to 500000.0).",
    )
    audience: BriefingAudienceLiteral = Field(
        default="executive",
        description="Target readership ('executive', 'sre_oncall', or 'finops_board').",
    )


class DraftExecutiveBriefingOutput(BaseModel):
    """Strict output contract for ``draft_executive_observatory_briefing``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0.0"] = Field(default="1.0.0", description="Schema version.")
    status: Literal["ok"] = Field(default="ok", description="Execution status.")
    audience: BriefingAudienceLiteral = Field(description="Target audience applied.")
    estimated_savings_usd: float = Field(ge=0.0, le=500000.0, description="Verified monthly USD savings.")
    briefing: ExecutiveBriefing = Field(description="Schema-validated ExecutiveBriefing record.")
    markdown_report: str = Field(min_length=20, description="Formatted Markdown executive dispatch.")
