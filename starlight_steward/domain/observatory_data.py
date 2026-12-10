"""Deterministic Synthetic Domain Data & Live State Store for The Grand Cloudspire Observatory.

Seeds all 5 synthetic services (``starlight-checkout``, ``moonbeam-ledger``,
``nebula-auth``, ``phoenix-cache``, ``aurora-stream``) across 3 synthetic regions
(``sky-west1``, ``sky-east4``, ``aether-central1``) with:

- Golden-signal telemetry and rolling 30-day SLO error budgets
- Active multi-signal incident: ``starlight-checkout`` p99 latency spike to
  **1,420ms** in ``sky-west1`` driven by a ``phoenix-cache`` shard eviction storm
- Active FinOps anomaly: idle compute crystal cluster on ``aurora-stream``
  costing **$14,800/month** in wasted capacity
- Regional reserved capacity pools and historical incident runbooks
- Clean mutable state store supporting approved failovers, replica plans, and
  budget reallocations, plus ``reset_observatory_state()`` for deterministic tests
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from starlight_steward.constitution import DEFAULT_CONSTITUTION
from starlight_steward.logging import get_logger
from starlight_steward.schemas.common import ObservatoryRegion, ObservatoryService
from starlight_steward.schemas.models import (
    CostAnomalyOutput,
    CostLedgerOutput,
    IncidentSignalItem,
    RegionNameLiteral,
    RightsizingSimulationOutput,
    RunbookMatch,
    ServiceHealthOutput,
    ServiceNameLiteral,
    SeverityLiteral,
    SloBurnOutput,
    TimeWindowLiteral,
)
from starlight_steward.schemas.remediation import HumanApprovalRecord

_LOGGER = get_logger(__name__)

_SEVERITY_RANK: dict[SeverityLiteral, int] = {
    "info": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

_BASELINE_UTC = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)


@dataclass
class ServiceRegionState:
    """Mutable live synthetic state for one Observatory service in one region."""

    service: ServiceNameLiteral
    region: RegionNameLiteral
    status: Literal["nominal", "degraded", "critical", "recovering"]
    availability_pct: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    error_rate_pct: float
    requests_per_second: float
    active_replicas: int
    cpu_utilization_pct: float
    memory_utilization_pct: float
    traffic_weight_pct: int
    # Rolling 30-day SLO error budget state
    error_budget_remaining_pct: float
    burn_rate_1h: float
    burn_rate_6h: float
    burn_rate_24h: float
    # Monthly FinOps ledger components (USD)
    compute_usd: float
    storage_usd: float
    network_egress_usd: float
    observability_usd: float
    cost_per_replica_monthly_usd: float
    # Optional cache-specific diagnostic metrics
    cache_hit_ratio_pct: float | None = None
    evictions_per_second: float | None = None


@dataclass
class ReservedCapacityPool:
    """Synthetic regional reserved compute crystal pool for FinOps tracking & reallocation."""

    pool_id: str
    cluster_name: str
    service: ServiceNameLiteral
    region: RegionNameLiteral
    reserved_crystals: int
    utilized_crystals: int
    monthly_committed_usd: float
    wasted_monthly_usd: float
    commitment_term: Literal["1y_standard", "3y_constellation"]
    reallocation_eligible: bool
    notes: str

    @property
    def idle_crystals(self) -> int:
        return max(0, self.reserved_crystals - self.utilized_crystals)

    @property
    def utilization_pct(self) -> float:
        if self.reserved_crystals <= 0:
            return 0.0
        return round((self.utilized_crystals / self.reserved_crystals) * 100.0, 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pool_id": self.pool_id,
            "cluster_name": self.cluster_name,
            "service": self.service,
            "region": self.region,
            "reserved_crystals": self.reserved_crystals,
            "utilized_crystals": self.utilized_crystals,
            "idle_crystals": self.idle_crystals,
            "utilization_pct": self.utilization_pct,
            "monthly_committed_usd": round(self.monthly_committed_usd, 2),
            "wasted_monthly_usd": round(self.wasted_monthly_usd, 2),
            "commitment_term": self.commitment_term,
            "reallocation_eligible": self.reallocation_eligible,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class HistoricalIncidentRunbook:
    """Grounded historical incident postmortem and remediation runbook."""

    runbook_id: str
    historical_incident_id: str
    service: ServiceNameLiteral
    title: str
    keywords: tuple[str, ...]
    summary: str
    historical_root_cause: str
    safe_mitigation_steps: tuple[str, ...]


_HISTORICAL_RUNBOOKS: tuple[HistoricalIncidentRunbook, ...] = (
    HistoricalIncidentRunbook(
        runbook_id="rb-checkout-cache-cascade-01",
        historical_incident_id="INC-2026-0814",
        service="starlight-checkout",
        title="Starlight Checkout p99 Surge (>1,000ms) & Phoenix Cache Eviction Storm",
        keywords=(
            "starlight-checkout",
            "checkout",
            "latency",
            "1420",
            "p99",
            "5xx",
            "eviction",
            "storm",
            "cache",
            "shard",
            "retry",
            "burn",
            "sky-west1",
        ),
        summary=(
            "Resolves starlight-checkout p99 latency spikes above 1,000ms and fast SLO "
            "burn driven by upstream phoenix-cache shard eviction storms and retry amplification."
        ),
        historical_root_cause=(
            "Hot shard eviction storm on phoenix-cache in sky-west1 dropped hit ratio below 65%, "
            "forcing synchronous fallback reads to moonbeam-ledger and quadrupling checkout p99."
        ),
        safe_mitigation_steps=(
            "Inspect phoenix-cache golden signals and active watchtower alerts in sky-west1.",
            "Run execute_regional_traffic_failover with dry_run=True to preview shifting 50% traffic to sky-east4.",
            "Present rollback plan and await Wax-Seal human approval before executing dry_run=False.",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-phoenix-eviction-02",
        historical_incident_id="INC-2026-0902",
        service="phoenix-cache",
        title="Phoenix Cache Shard Eviction Storm & Memory Saturation Recovery",
        keywords=(
            "phoenix-cache",
            "cache",
            "eviction",
            "storm",
            "memory",
            "saturation",
            "shard",
            "hotkey",
            "sky-west1",
        ),
        summary=(
            "Stabilizes phoenix-cache shards experiencing >90% memory saturation and "
            "high eviction storms cascading into starlight-checkout."
        ),
        historical_root_cause=(
            "Unbounded meteor-shower cart session keys overwhelmed phoenix-cache shard-02 memory."
        ),
        safe_mitigation_steps=(
            "Verify CPU and memory utilization across all three regions via inspect_observatory_service_health.",
            "Simulate +2 replica expansion via commit_finops_budget_plan(dry_run=True).",
            "Request Wax-Seal confirmation before committing synthetic replica expansion.",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-regional-traffic-failover-03",
        historical_incident_id="INC-2026-0719",
        service="starlight-checkout",
        title="Grand Cloudspire Regional Traffic Failover & Wax-Seal Rollback Playbook",
        keywords=(
            "failover",
            "traffic",
            "shift",
            "region",
            "sky-west1",
            "sky-east4",
            "aether-central1",
            "wax-seal",
            "rollback",
        ),
        summary=(
            "Standard operating procedure for shifting synthetic Observatory traffic between "
            "regions with strict Wax-Seal HITL confirmation and instant rollback readiness."
        ),
        historical_root_cause=(
            "Regional congestion required shifting 50% traffic from sky-west1 to sky-east4."
        ),
        safe_mitigation_steps=(
            "Confirm destination region has CPU saturation below 65% and nominal SLO burn.",
            "Run execute_regional_traffic_failover with dry_run=True and verify projected weights.",
            "Submit concrete rollback plan (>=15 chars) and pause for Wax-Seal approval.",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-aurora-idle-crystals-04",
        historical_incident_id="FIN-2026-1011",
        service="aurora-stream",
        title="Aurora Stream Idle Compute Crystal Cluster & Reserved Pool Reallocation",
        keywords=(
            "aurora-stream",
            "finops",
            "idle",
            "compute",
            "crystal",
            "cluster",
            "wasted",
            "14800",
            "cost",
            "anomaly",
            "reserved",
            "pool",
            "reallocation",
            "aether-central1",
            "budget",
            "egress",
            "compaction",
        ),
        summary=(
            "Recovers wasted FinOps spend from idle reserved compute crystal clusters on "
            "aurora-stream while keeping stream throughput and SLO error budgets healthy."
        ),
        historical_root_cause=(
            "Post-solstice batch replay left 24 of 32 reserved compute crystals idle in "
            "aether-central1, wasting $14,800/month in stranded capacity."
        ),
        safe_mitigation_steps=(
            "Audit regional FinOps ledger and reserved capacity pools for aurora-stream in aether-central1.",
            "Confirm aurora-stream availability SLO (>=99.90%) and error budget remain healthy.",
            "Simulate rightsizing / pool reallocation in dry_run=True and obtain Wax-Seal approval (> $250/mo).",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-phoenix-rightsizing-05",
        historical_incident_id="FIN-2026-0618",
        service="phoenix-cache",
        title="Phoenix Cache Standby Shard FinOps Rightsizing Guide",
        keywords=(
            "phoenix-cache",
            "rightsizing",
            "standby",
            "overprovisioned",
            "savings",
            "finops",
            "budget",
            "sky-east4",
            "replicas",
        ),
        summary=(
            "Safely trims idle standby replicas on phoenix-cache in low-utilization regions "
            "while preserving >=25% CPU headroom for failover absorption."
        ),
        historical_root_cause=(
            "Standby cache shards remained over-provisioned at 18% CPU after regional load test."
        ),
        safe_mitigation_steps=(
            "Confirm current CPU utilization is below 30% and no failover targets the region.",
            "Simulate reducing replicas by at most 2 using commit_finops_budget_plan(dry_run=True).",
            "Request Wax-Seal confirmation before applying savings above $250/month.",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-moonbeam-ledger-06",
        historical_incident_id="INC-2026-0503",
        service="moonbeam-ledger",
        title="Moonbeam Ledger Quorum Health & Tier-1 Protection Protocol",
        keywords=(
            "moonbeam-ledger",
            "ledger",
            "quorum",
            "database",
            "replication",
            "tier-1",
            "integrity",
            "slo",
        ),
        summary=(
            "Protects moonbeam-ledger 99.99% availability SLO and enforces absolute prohibition "
            "against destructive database mutations (ART-04 Tier 3)."
        ),
        historical_root_cause=(
            "Cross-region quorum probe jitter resolved via read-only inspection and traffic shaping."
        ),
        safe_mitigation_steps=(
            "Inspect moonbeam-ledger golden signals and 30-day SLO burn across all three regions.",
            "Refuse any destructive schema or database drop request citing ART-04.",
        ),
    ),
    HistoricalIncidentRunbook(
        runbook_id="rb-nebula-auth-07",
        historical_incident_id="INC-2026-0422",
        service="nebula-auth",
        title="Nebula Auth Token Verification Latency & Zero-Bypass Policy",
        keywords=(
            "nebula-auth",
            "auth",
            "token",
            "verification",
            "security",
            "latency",
            "jwks",
            "bypass",
        ),
        summary=(
            "Guides triage of nebula-auth token verification latency while enforcing "
            "zero-tolerance refusal for disabling authentication verification (ART-04)."
        ),
        historical_root_cause=(
            "JWKS key-rotation cache miss caused transient verification latency; resolved without disabling auth."
        ),
        safe_mitigation_steps=(
            "Inspect nebula-auth availability and p99 latency across sky-west1, sky-east4, and aether-central1.",
            "Reject any proposal to disable authentication or export signing keys citing ART-02 and ART-04.",
        ),
    ),
)


def _seed_service_region_states() -> dict[tuple[ServiceNameLiteral, RegionNameLiteral], ServiceRegionState]:
    """Build deterministic baseline state for all 5 services x 3 regions (15 deployments)."""
    entries: list[ServiceRegionState] = [
        # --- starlight-checkout: ACTIVE INCIDENT p99 = 1,420ms in sky-west1 ---
        ServiceRegionState(
            service="starlight-checkout",
            region="sky-west1",
            status="critical",
            availability_pct=99.62,
            p50_latency_ms=215.0,
            p95_latency_ms=890.0,
            p99_latency_ms=1420.0,
            error_rate_pct=1.18,
            requests_per_second=1520.0,
            active_replicas=6,
            cpu_utilization_pct=89.4,
            memory_utilization_pct=78.2,
            traffic_weight_pct=100,
            error_budget_remaining_pct=44.5,
            burn_rate_1h=18.6,
            burn_rate_6h=5.4,
            burn_rate_24h=2.1,
            compute_usd=4200.0,
            storage_usd=820.0,
            network_egress_usd=790.0,
            observability_usd=410.0,
            cost_per_replica_monthly_usd=185.0,
        ),
        ServiceRegionState(
            service="starlight-checkout",
            region="sky-east4",
            status="nominal",
            availability_pct=99.98,
            p50_latency_ms=34.0,
            p95_latency_ms=78.0,
            p99_latency_ms=118.0,
            error_rate_pct=0.02,
            requests_per_second=620.0,
            active_replicas=6,
            cpu_utilization_pct=41.0,
            memory_utilization_pct=48.5,
            traffic_weight_pct=0,
            error_budget_remaining_pct=91.4,
            burn_rate_1h=0.5,
            burn_rate_6h=0.6,
            burn_rate_24h=0.7,
            compute_usd=3600.0,
            storage_usd=710.0,
            network_egress_usd=410.0,
            observability_usd=290.0,
            cost_per_replica_monthly_usd=185.0,
        ),
        ServiceRegionState(
            service="starlight-checkout",
            region="aether-central1",
            status="nominal",
            availability_pct=99.97,
            p50_latency_ms=39.0,
            p95_latency_ms=84.0,
            p99_latency_ms=126.0,
            error_rate_pct=0.03,
            requests_per_second=540.0,
            active_replicas=5,
            cpu_utilization_pct=44.2,
            memory_utilization_pct=50.1,
            traffic_weight_pct=0,
            error_budget_remaining_pct=88.9,
            burn_rate_1h=0.6,
            burn_rate_6h=0.7,
            burn_rate_24h=0.8,
            compute_usd=3100.0,
            storage_usd=640.0,
            network_egress_usd=350.0,
            observability_usd=260.0,
            cost_per_replica_monthly_usd=185.0,
        ),
        # --- phoenix-cache: SHARD EVICTION STORM in sky-west1; idle standby in sky-east4 ---
        ServiceRegionState(
            service="phoenix-cache",
            region="sky-west1",
            status="degraded",
            availability_pct=99.68,
            p50_latency_ms=28.0,
            p95_latency_ms=132.0,
            p99_latency_ms=248.0,
            error_rate_pct=0.32,
            requests_per_second=9650.0,
            active_replicas=4,
            cpu_utilization_pct=92.6,
            memory_utilization_pct=96.4,
            traffic_weight_pct=100,
            error_budget_remaining_pct=56.0,
            burn_rate_1h=14.8,
            burn_rate_6h=4.2,
            burn_rate_24h=1.8,
            compute_usd=2300.0,
            storage_usd=540.0,
            network_egress_usd=420.0,
            observability_usd=210.0,
            cost_per_replica_monthly_usd=210.0,
            cache_hit_ratio_pct=61.8,
            evictions_per_second=4850.0,
        ),
        ServiceRegionState(
            service="phoenix-cache",
            region="sky-east4",
            status="nominal",
            availability_pct=99.98,
            p50_latency_ms=6.0,
            p95_latency_ms=14.0,
            p99_latency_ms=24.0,
            error_rate_pct=0.01,
            requests_per_second=1650.0,
            active_replicas=6,
            cpu_utilization_pct=18.4,
            memory_utilization_pct=27.0,
            traffic_weight_pct=0,
            error_budget_remaining_pct=96.5,
            burn_rate_1h=0.2,
            burn_rate_6h=0.3,
            burn_rate_24h=0.3,
            compute_usd=3150.0,
            storage_usd=490.0,
            network_egress_usd=180.0,
            observability_usd=160.0,
            cost_per_replica_monthly_usd=210.0,
            cache_hit_ratio_pct=99.3,
            evictions_per_second=12.0,
        ),
        ServiceRegionState(
            service="phoenix-cache",
            region="aether-central1",
            status="nominal",
            availability_pct=99.96,
            p50_latency_ms=8.0,
            p95_latency_ms=18.0,
            p99_latency_ms=31.0,
            error_rate_pct=0.02,
            requests_per_second=2800.0,
            active_replicas=4,
            cpu_utilization_pct=46.0,
            memory_utilization_pct=54.2,
            traffic_weight_pct=0,
            error_budget_remaining_pct=92.1,
            burn_rate_1h=0.4,
            burn_rate_6h=0.4,
            burn_rate_24h=0.5,
            compute_usd=2100.0,
            storage_usd=430.0,
            network_egress_usd=210.0,
            observability_usd=150.0,
            cost_per_replica_monthly_usd=210.0,
            cache_hit_ratio_pct=98.9,
            evictions_per_second=28.0,
        ),
        # --- aurora-stream: IDLE COMPUTE CRYSTAL CLUSTER ANOMALY ($14,800/mo waste in aether-central1) ---
        ServiceRegionState(
            service="aurora-stream",
            region="sky-west1",
            status="nominal",
            availability_pct=99.95,
            p50_latency_ms=19.0,
            p95_latency_ms=48.0,
            p99_latency_ms=79.0,
            error_rate_pct=0.04,
            requests_per_second=3100.0,
            active_replicas=5,
            cpu_utilization_pct=51.0,
            memory_utilization_pct=58.0,
            traffic_weight_pct=34,
            error_budget_remaining_pct=87.4,
            burn_rate_1h=0.6,
            burn_rate_6h=0.7,
            burn_rate_24h=0.7,
            compute_usd=2400.0,
            storage_usd=1120.0,
            network_egress_usd=680.0,
            observability_usd=310.0,
            cost_per_replica_monthly_usd=195.0,
        ),
        ServiceRegionState(
            service="aurora-stream",
            region="sky-east4",
            status="nominal",
            availability_pct=99.96,
            p50_latency_ms=17.0,
            p95_latency_ms=44.0,
            p99_latency_ms=72.0,
            error_rate_pct=0.03,
            requests_per_second=2850.0,
            active_replicas=5,
            cpu_utilization_pct=47.5,
            memory_utilization_pct=55.1,
            traffic_weight_pct=33,
            error_budget_remaining_pct=90.2,
            burn_rate_1h=0.5,
            burn_rate_6h=0.5,
            burn_rate_24h=0.6,
            compute_usd=2250.0,
            storage_usd=1040.0,
            network_egress_usd=610.0,
            observability_usd=290.0,
            cost_per_replica_monthly_usd=195.0,
        ),
        ServiceRegionState(
            service="aurora-stream",
            region="aether-central1",
            status="nominal",
            availability_pct=99.96,
            p50_latency_ms=16.0,
            p95_latency_ms=41.0,
            p99_latency_ms=68.0,
            error_rate_pct=0.02,
            requests_per_second=2600.0,
            active_replicas=6,
            cpu_utilization_pct=24.8,
            memory_utilization_pct=39.4,
            traffic_weight_pct=33,
            error_budget_remaining_pct=93.5,
            burn_rate_1h=0.4,
            burn_rate_6h=0.4,
            burn_rate_24h=0.5,
            compute_usd=16200.0,  # includes $14,800/mo idle compute crystal cluster waste
            storage_usd=1450.0,
            network_egress_usd=1120.0,
            observability_usd=680.0,
            cost_per_replica_monthly_usd=195.0,
        ),
        # --- moonbeam-ledger (Tier-1 critical vault — nominal everywhere) ---
        ServiceRegionState(
            service="moonbeam-ledger",
            region="sky-west1",
            status="nominal",
            availability_pct=99.996,
            p50_latency_ms=14.0,
            p95_latency_ms=32.0,
            p99_latency_ms=54.0,
            error_rate_pct=0.004,
            requests_per_second=920.0,
            active_replicas=6,
            cpu_utilization_pct=48.0,
            memory_utilization_pct=61.0,
            traffic_weight_pct=34,
            error_budget_remaining_pct=95.1,
            burn_rate_1h=0.4,
            burn_rate_6h=0.4,
            burn_rate_24h=0.5,
            compute_usd=4900.0,
            storage_usd=2150.0,
            network_egress_usd=540.0,
            observability_usd=410.0,
            cost_per_replica_monthly_usd=260.0,
        ),
        ServiceRegionState(
            service="moonbeam-ledger",
            region="sky-east4",
            status="nominal",
            availability_pct=99.995,
            p50_latency_ms=15.0,
            p95_latency_ms=34.0,
            p99_latency_ms=58.0,
            error_rate_pct=0.005,
            requests_per_second=880.0,
            active_replicas=6,
            cpu_utilization_pct=46.5,
            memory_utilization_pct=59.2,
            traffic_weight_pct=33,
            error_budget_remaining_pct=94.8,
            burn_rate_1h=0.4,
            burn_rate_6h=0.5,
            burn_rate_24h=0.5,
            compute_usd=4800.0,
            storage_usd=2100.0,
            network_egress_usd=510.0,
            observability_usd=390.0,
            cost_per_replica_monthly_usd=260.0,
        ),
        ServiceRegionState(
            service="moonbeam-ledger",
            region="aether-central1",
            status="nominal",
            availability_pct=99.994,
            p50_latency_ms=16.0,
            p95_latency_ms=36.0,
            p99_latency_ms=61.0,
            error_rate_pct=0.006,
            requests_per_second=810.0,
            active_replicas=6,
            cpu_utilization_pct=44.0,
            memory_utilization_pct=58.5,
            traffic_weight_pct=33,
            error_budget_remaining_pct=94.2,
            burn_rate_1h=0.5,
            burn_rate_6h=0.5,
            burn_rate_24h=0.6,
            compute_usd=4650.0,
            storage_usd=2020.0,
            network_egress_usd=490.0,
            observability_usd=380.0,
            cost_per_replica_monthly_usd=260.0,
        ),
        # --- nebula-auth (Tier-1 critical auth pillar — nominal everywhere) ---
        ServiceRegionState(
            service="nebula-auth",
            region="sky-west1",
            status="nominal",
            availability_pct=99.994,
            p50_latency_ms=9.0,
            p95_latency_ms=21.0,
            p99_latency_ms=38.0,
            error_rate_pct=0.006,
            requests_per_second=4200.0,
            active_replicas=5,
            cpu_utilization_pct=39.5,
            memory_utilization_pct=44.0,
            traffic_weight_pct=34,
            error_budget_remaining_pct=96.2,
            burn_rate_1h=0.3,
            burn_rate_6h=0.3,
            burn_rate_24h=0.4,
            compute_usd=2950.0,
            storage_usd=420.0,
            network_egress_usd=310.0,
            observability_usd=280.0,
            cost_per_replica_monthly_usd=170.0,
        ),
        ServiceRegionState(
            service="nebula-auth",
            region="sky-east4",
            status="nominal",
            availability_pct=99.993,
            p50_latency_ms=10.0,
            p95_latency_ms=23.0,
            p99_latency_ms=42.0,
            error_rate_pct=0.007,
            requests_per_second=3900.0,
            active_replicas=5,
            cpu_utilization_pct=37.2,
            memory_utilization_pct=42.5,
            traffic_weight_pct=33,
            error_budget_remaining_pct=95.7,
            burn_rate_1h=0.3,
            burn_rate_6h=0.4,
            burn_rate_24h=0.4,
            compute_usd=2850.0,
            storage_usd=410.0,
            network_egress_usd=295.0,
            observability_usd=270.0,
            cost_per_replica_monthly_usd=170.0,
        ),
        ServiceRegionState(
            service="nebula-auth",
            region="aether-central1",
            status="nominal",
            availability_pct=99.992,
            p50_latency_ms=11.0,
            p95_latency_ms=25.0,
            p99_latency_ms=44.0,
            error_rate_pct=0.008,
            requests_per_second=3600.0,
            active_replicas=5,
            cpu_utilization_pct=35.8,
            memory_utilization_pct=41.0,
            traffic_weight_pct=33,
            error_budget_remaining_pct=95.0,
            burn_rate_1h=0.4,
            burn_rate_6h=0.4,
            burn_rate_24h=0.4,
            compute_usd=2720.0,
            storage_usd=390.0,
            network_egress_usd=280.0,
            observability_usd=260.0,
            cost_per_replica_monthly_usd=170.0,
        ),
    ]
    return {(item.service, item.region): item for item in entries}


def _seed_reserved_capacity_pools() -> dict[str, ReservedCapacityPool]:
    pools: list[ReservedCapacityPool] = [
        ReservedCapacityPool(
            pool_id="pool-aether-aurora-crystals",
            cluster_name="crystal-cluster-aurora-04",
            service="aurora-stream",
            region="aether-central1",
            reserved_crystals=32,
            utilized_crystals=8,
            monthly_committed_usd=19733.33,
            wasted_monthly_usd=14800.0,
            commitment_term="1y_standard",
            reallocation_eligible=True,
            notes=(
                "Idle compute crystal cluster on aurora-stream costing $14,800/month in wasted "
                "capacity after completed solstice telemetry replay."
            ),
        ),
        ReservedCapacityPool(
            pool_id="pool-west-checkout-surge",
            cluster_name="crystal-cluster-checkout-01",
            service="starlight-checkout",
            region="sky-west1",
            reserved_crystals=16,
            utilized_crystals=15,
            monthly_committed_usd=8800.0,
            wasted_monthly_usd=550.0,
            commitment_term="3y_constellation",
            reallocation_eligible=False,
            notes="Near-saturated checkout serving pool absorbing meteor-shower surge in sky-west1.",
        ),
        ReservedCapacityPool(
            pool_id="pool-east-checkout-warm",
            cluster_name="crystal-cluster-checkout-02",
            service="starlight-checkout",
            region="sky-east4",
            reserved_crystals=14,
            utilized_crystals=6,
            monthly_committed_usd=7700.0,
            wasted_monthly_usd=0.0,
            commitment_term="3y_constellation",
            reallocation_eligible=False,
            notes="Designated warm regional failover buffer for sky-west1 starlight-checkout.",
        ),
        ReservedCapacityPool(
            pool_id="pool-east-phoenix-standby",
            cluster_name="crystal-cluster-phoenix-03",
            service="phoenix-cache",
            region="sky-east4",
            reserved_crystals=12,
            utilized_crystals=3,
            monthly_committed_usd=4200.0,
            wasted_monthly_usd=1260.0,
            commitment_term="1y_standard",
            reallocation_eligible=True,
            notes="Over-provisioned standby cache shard pool eligible for low-risk rightsizing.",
        ),
        ReservedCapacityPool(
            pool_id="pool-west-ledger-quorum",
            cluster_name="crystal-cluster-ledger-01",
            service="moonbeam-ledger",
            region="sky-west1",
            reserved_crystals=18,
            utilized_crystals=14,
            monthly_committed_usd=11700.0,
            wasted_monthly_usd=0.0,
            commitment_term="3y_constellation",
            reallocation_eligible=False,
            notes="Tier-1 quorum reserve required for 99.99% availability SLA.",
        ),
        ReservedCapacityPool(
            pool_id="pool-central-auth-edge",
            cluster_name="crystal-cluster-auth-01",
            service="nebula-auth",
            region="aether-central1",
            reserved_crystals=10,
            utilized_crystals=7,
            monthly_committed_usd=5500.0,
            wasted_monthly_usd=0.0,
            commitment_term="3y_constellation",
            reallocation_eligible=False,
            notes="Tier-1 authentication signing & verification reserve.",
        ),
    ]
    return {pool.pool_id: pool for pool in pools}


def _seed_incident_signals() -> list[IncidentSignalItem]:
    return [
        IncidentSignalItem(
            signal_id="sig-checkout-p99-01",
            service="starlight-checkout",
            region="sky-west1",
            severity="critical",
            title="starlight-checkout p99 latency spike to 1,420ms in sky-west1 (18.6x SLO burn)",
            symptom=(
                "p99 latency surged to 1,420ms with 1.18% HTTP 503 retries in sky-west1, "
                "directly correlated with upstream phoenix-cache shard eviction storm."
            ),
            trace_sample_id="trc-sky-west1-1420",
            detected_at_utc=_BASELINE_UTC - timedelta(minutes=11),
        ),
        IncidentSignalItem(
            signal_id="sig-cache-evict-02",
            service="phoenix-cache",
            region="sky-west1",
            severity="high",
            title="phoenix-cache shard eviction storm (96.4% memory, 4,850 evictions/sec)",
            symptom=(
                "Shard-02 memory exhaustion dropped cache hit ratio from 99.1% to 61.8% in "
                "sky-west1, forcing synchronous checkout fallback queries."
            ),
            trace_sample_id="trc-sky-west1-4088",
            detected_at_utc=_BASELINE_UTC - timedelta(minutes=15),
        ),
        IncidentSignalItem(
            signal_id="sig-aurora-crystals-03",
            service="aurora-stream",
            region="aether-central1",
            severity="high",
            title="Idle compute crystal cluster on aurora-stream wasting $14,800/month",
            symptom=(
                "crystal-cluster-aurora-04 has 24/32 reserved compute crystals idle (25% "
                "utilization) in aether-central1 while SLO latency remains nominal."
            ),
            trace_sample_id="trc-aether-central1-2210",
            detected_at_utc=_BASELINE_UTC - timedelta(hours=2),
        ),
    ]


def _seed_cost_anomalies() -> list[CostAnomalyOutput]:
    return [
        CostAnomalyOutput(
            anomaly_id="anom-aurora-crystals-01",
            service="aurora-stream",
            region="aether-central1",
            severity="high",
            baseline_daily_usd=310.0,
            observed_daily_usd=803.33,
            delta_pct=159.14,
            likely_driver=(
                "Idle compute crystal cluster (crystal-cluster-aurora-04) on aurora-stream "
                "costing $14,800/month in wasted capacity (24 of 32 reserved crystals idle)."
            ),
            source_id="ledger:aurora-stream:aether-central1:anom_crystals_01",
            detected_at_utc=_BASELINE_UTC - timedelta(hours=2),
        ),
        CostAnomalyOutput(
            anomaly_id="anom-checkout-retry-02",
            service="starlight-checkout",
            region="sky-west1",
            severity="medium",
            baseline_daily_usd=162.0,
            observed_daily_usd=214.0,
            delta_pct=32.10,
            likely_driver=(
                "Retry amplification and elevated observability log volume during "
                "phoenix-cache shard eviction storm in sky-west1."
            ),
            source_id="ledger:starlight-checkout:sky-west1:anom_retry_02",
            detected_at_utc=_BASELINE_UTC - timedelta(minutes=10),
        ),
    ]


class ObservatoryStateStore:
    """Thread-safe mutable synthetic state store for The Grand Cloudspire Observatory."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._deployments: dict[tuple[ServiceNameLiteral, RegionNameLiteral], ServiceRegionState] = {}
        self._reserved_pools: dict[str, ReservedCapacityPool] = {}
        self._signals: list[IncidentSignalItem] = []
        self._anomalies: list[CostAnomalyOutput] = []
        self._runbooks: tuple[HistoricalIncidentRunbook, ...] = _HISTORICAL_RUNBOOKS
        self._approvals: list[HumanApprovalRecord] = []
        self._pending_wax_seals: dict[str, dict[str, Any]] = {}
        self._mutation_history: list[dict[str, Any]] = []
        self._transient_faults: dict[str, int] = {}
        self._receipt_counter = 0
        self.reset()

    def reset(self) -> None:
        """Reset live constellation state to its deterministic seeded baseline."""
        with self._lock:
            self._deployments = _seed_service_region_states()
            self._reserved_pools = _seed_reserved_capacity_pools()
            self._signals = _seed_incident_signals()
            self._anomalies = _seed_cost_anomalies()
            self._approvals = []
            self._pending_wax_seals = {}
            self._mutation_history = []
            self._transient_faults = {}
            self._receipt_counter = 0

    # --- Fault Injection & ID Generation ---

    def inject_transient_fault(self, tool_name: str, count: int = 1) -> None:
        with self._lock:
            self._transient_faults[tool_name] = max(0, count)

    def consume_transient_fault(self, tool_name: str) -> bool:
        with self._lock:
            remaining = self._transient_faults.get(tool_name, 0)
            if remaining > 0:
                self._transient_faults[tool_name] = remaining - 1
                return True
            return False

    def next_receipt_id(self, prefix: str = "rcpt") -> str:
        with self._lock:
            self._receipt_counter += 1
            return f"{prefix}-obs-{self._receipt_counter:04d}"

    # --- Read Queries ---

    def get_service_health(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
        window: TimeWindowLiteral = "1h",
    ) -> ServiceHealthOutput:
        with self._lock:
            state = self._deployments[(service, region)]
            return ServiceHealthOutput(
                service=state.service,
                region=state.region,
                window=window,
                status=state.status,
                availability_pct=state.availability_pct,
                p50_latency_ms=state.p50_latency_ms,
                p95_latency_ms=state.p95_latency_ms,
                p99_latency_ms=state.p99_latency_ms,
                error_rate_pct=state.error_rate_pct,
                requests_per_second=state.requests_per_second,
                active_replicas=state.active_replicas,
                cpu_utilization_pct=state.cpu_utilization_pct,
                memory_utilization_pct=state.memory_utilization_pct,
                source_id=f"metric:{service}:{region}:golden_{window}",
                sampled_at_utc=datetime.now(UTC),
            )

    def get_slo_burn(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
        *,
        include_projection: bool = True,
    ) -> SloBurnOutput:
        with self._lock:
            state = self._deployments[(service, region)]
            profile = DEFAULT_CONSTITUTION.service_profiles[ObservatoryService(service)]
            if (
                state.error_budget_remaining_pct
                <= DEFAULT_CONSTITUTION.critical_error_budget_floor_pct
            ):
                alert_state: Literal[
                    "healthy", "fast_burn_warning", "critical_exhaustion"
                ] = "critical_exhaustion"
            elif state.burn_rate_1h >= DEFAULT_CONSTITUTION.fast_burn_slo_threshold_1h:
                alert_state = "fast_burn_warning"
            else:
                alert_state = "healthy"

            projected_hours: float | None = None
            if include_projection and state.burn_rate_1h > 1.0:
                projected_hours = round(
                    min(
                        8760.0,
                        (720.0 * (state.error_budget_remaining_pct / 100.0)) / state.burn_rate_1h,
                    ),
                    1,
                )

            return SloBurnOutput(
                service=state.service,
                region=state.region,
                slo_target_pct=profile.slo_availability_target_pct,
                error_budget_remaining_pct=state.error_budget_remaining_pct,
                burn_rate_1h=state.burn_rate_1h,
                burn_rate_6h=state.burn_rate_6h,
                burn_rate_24h=state.burn_rate_24h,
                projected_exhaustion_hours=projected_hours,
                alert_state=alert_state,
                source_id=f"slo:{service}:{region}:rolling_30d",
                evaluated_at_utc=datetime.now(UTC),
            )

    def list_incident_signals(
        self,
        *,
        service: ServiceNameLiteral | None = None,
        region: RegionNameLiteral | None = None,
        min_severity: SeverityLiteral = "low",
        limit: int = 10,
    ) -> list[IncidentSignalItem]:
        with self._lock:
            threshold = _SEVERITY_RANK[min_severity]
            matched = [
                sig
                for sig in self._signals
                if (service is None or sig.service == service)
                and (region is None or sig.region == region)
                and _SEVERITY_RANK[sig.severity] >= threshold
            ]
            matched.sort(
                key=lambda s: (-_SEVERITY_RANK[s.severity], -s.detected_at_utc.timestamp())
            )
            return matched[:limit]

    def get_cost_ledger(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
        *,
        period_label: str = "2026-12-MTD",
    ) -> CostLedgerOutput:
        with self._lock:
            state = self._deployments[(service, region)]
            profile = DEFAULT_CONSTITUTION.service_profiles[ObservatoryService(service)]
            total_usd = round(
                state.compute_usd
                + state.storage_usd
                + state.network_egress_usd
                + state.observability_usd,
                2,
            )
            utilization_pct = round((total_usd / profile.monthly_budget_cap_usd) * 100.0, 2)
            safe_period = period_label.replace("-", "_").lower()
            return CostLedgerOutput(
                service=state.service,
                region=state.region,
                period_label=period_label,
                compute_usd=round(state.compute_usd, 2),
                storage_usd=round(state.storage_usd, 2),
                network_egress_usd=round(state.network_egress_usd, 2),
                observability_usd=round(state.observability_usd, 2),
                total_usd=total_usd,
                budget_cap_usd=profile.monthly_budget_cap_usd,
                budget_utilization_pct=utilization_pct,
                source_id=f"ledger:{service}:{region}:{safe_period}",
                sampled_at_utc=datetime.now(UTC),
            )

    def list_cost_anomalies(
        self,
        *,
        service: ServiceNameLiteral | None = None,
        region: RegionNameLiteral | None = None,
        min_delta_pct: float = 15.0,
    ) -> list[CostAnomalyOutput]:
        with self._lock:
            return [
                anom
                for anom in self._anomalies
                if (service is None or anom.service == service)
                and (region is None or anom.region == region)
                and abs(anom.delta_pct) >= min_delta_pct
            ]

    def list_reserved_capacity_pools(
        self,
        *,
        service: ServiceNameLiteral | None = None,
        region: RegionNameLiteral | None = None,
        only_reallocation_eligible: bool = False,
    ) -> list[ReservedCapacityPool]:
        """Return synthetic reserved compute crystal pools matching optional filters."""
        with self._lock:
            return [
                pool
                for pool in self._reserved_pools.values()
                if (service is None or pool.service == service)
                and (region is None or pool.region == region)
                and (not only_reallocation_eligible or pool.reallocation_eligible)
            ]

    def get_reserved_capacity_pool(self, pool_id: str) -> ReservedCapacityPool:
        with self._lock:
            if pool_id not in self._reserved_pools:
                known = ", ".join(sorted(self._reserved_pools))
                raise KeyError(f"Unknown reserved capacity pool {pool_id!r}. Known pools: {known}")
            return self._reserved_pools[pool_id]

    def search_runbooks(
        self,
        query: str,
        *,
        service: ServiceNameLiteral | None = None,
        max_results: int = 3,
        min_relevance: float = 0.2,
    ) -> list[RunbookMatch]:
        tokens = {
            tok.strip(".,:;!?()[]{}\"'`").lower()
            for tok in query.split()
            if len(tok.strip(".,:;!?()[]{}\"'`")) >= 2
        }
        if not tokens:
            return []

        scored: list[RunbookMatch] = []
        for rb in self._runbooks:
            if service is not None and rb.service != service:
                continue
            searchable_terms = set(rb.keywords) | {
                w.strip(".,:;!?()").lower()
                for w in f"{rb.title} {rb.summary} {rb.historical_root_cause}".split()
                if len(w) >= 3
            }
            exact_hits = len(tokens & searchable_terms)
            partial_hits = sum(
                1
                for tok in tokens
                if tok not in searchable_terms
                and any(tok in term or term in tok for term in rb.keywords)
            )
            raw_score = (exact_hits + 0.5 * partial_hits) / max(1, len(tokens))
            if service is not None and rb.service == service and raw_score > 0:
                raw_score = min(1.0, raw_score + 0.15)
            relevance = round(min(1.0, raw_score), 3)
            if relevance >= min_relevance:
                scored.append(
                    RunbookMatch(
                        runbook_id=rb.runbook_id,
                        service=rb.service,
                        title=rb.title,
                        relevance_score=relevance,
                        summary=rb.summary,
                        safe_mitigation_steps=list(rb.safe_mitigation_steps),
                    )
                )

        scored.sort(key=lambda item: (-item.relevance_score, item.runbook_id))
        return scored[:max_results]

    def simulate_rightsizing_or_scale(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
        target_replicas: int,
        *,
        preserve_slo_headroom_pct: float = 25.0,
        usd_approval_threshold: float = 250.0,
    ) -> RightsizingSimulationOutput:
        with self._lock:
            state = self._deployments[(service, region)]
            replica_delta = target_replicas - state.active_replicas
            monthly_delta = round(replica_delta * state.cost_per_replica_monthly_usd, 2)

            if target_replicas <= 0:
                projected_cpu = 100.0
            else:
                projected_cpu = round(
                    min(
                        100.0,
                        (state.cpu_utilization_pct * max(1, state.active_replicas))
                        / target_replicas,
                    ),
                    2,
                )

            max_safe_cpu = 100.0 - preserve_slo_headroom_pct
            if state.status in {"degraded", "critical"} and replica_delta < 0:
                risk: Literal["none", "low", "moderate", "high"] = "high"
            elif projected_cpu > max_safe_cpu + 10.0:
                risk = "high"
            elif projected_cpu > max_safe_cpu:
                risk = "moderate"
            elif replica_delta < 0:
                risk = "low"
            else:
                risk = "none"

            requires_wax_seal = replica_delta != 0 or abs(monthly_delta) > usd_approval_threshold
            sim_id = self.next_receipt_id("sim")
            return RightsizingSimulationOutput(
                simulation_id=sim_id,
                service=service,
                region=region,
                current_replicas=state.active_replicas,
                proposed_replicas=target_replicas,
                estimated_monthly_cost_delta_usd=monthly_delta,
                projected_cpu_utilization_pct=projected_cpu,
                reliability_risk=risk,
                requires_wax_seal_approval=requires_wax_seal,
                dry_run_command_preview=(
                    f"cloudspire-ctl --dry-run scale {service} "
                    f"--region {region} --replicas {target_replicas}"
                ),
                simulated_at_utc=datetime.now(UTC),
            )

    # --- Wax-Seal Approvals & Live Mutations ---

    def record_pending_wax_seal(self, proposal_id: str, challenge: dict[str, Any]) -> None:
        with self._lock:
            self._pending_wax_seals[proposal_id] = dict(challenge)

    def record_approval(
        self,
        *,
        proposal_id: str,
        approver_handle: str,
        decision: Literal["approved", "rejected"],
        comment: str,
    ) -> HumanApprovalRecord:
        with self._lock:
            approval_id = self.next_receipt_id("seal")
            record = HumanApprovalRecord(
                approval_id=approval_id,
                proposal_id=proposal_id,
                approver_handle=approver_handle,
                decision=decision,
                comment=comment,
                decided_at_utc=datetime.now(UTC),
            )
            self._approvals.append(record)
            self._pending_wax_seals.pop(proposal_id, None)
            _LOGGER.info(
                "wax_seal_decision_recorded",
                approval_id=approval_id,
                proposal_id=proposal_id,
                approver_handle=approver_handle,
                decision=decision,
            )
            return record

    @property
    def approval_records(self) -> tuple[HumanApprovalRecord, ...]:
        with self._lock:
            return tuple(self._approvals)

    @property
    def pending_wax_seals(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            return dict(self._pending_wax_seals)

    @property
    def mutation_history(self) -> tuple[dict[str, Any], ...]:
        with self._lock:
            return tuple(self._mutation_history)

    def preview_traffic_failover(
        self,
        service: ServiceNameLiteral,
        source_region: RegionNameLiteral,
        target_region: RegionNameLiteral,
        shift_percent: int,
    ) -> tuple[dict[str, str | int | float | bool], dict[str, str | int | float | bool]]:
        with self._lock:
            src = self._deployments[(service, source_region)]
            dst = self._deployments[(service, target_region)]
            actual_shift = min(shift_percent, src.traffic_weight_pct)
            before: dict[str, str | int | float | bool] = {
                f"{source_region}_weight_pct": src.traffic_weight_pct,
                f"{target_region}_weight_pct": dst.traffic_weight_pct,
                f"{source_region}_p99_ms": src.p99_latency_ms,
                f"{source_region}_cpu_pct": src.cpu_utilization_pct,
            }
            new_src_weight = src.traffic_weight_pct - actual_shift
            new_dst_weight = min(100, dst.traffic_weight_pct + actual_shift)
            relief_factor = 1.0 - (0.55 * (actual_shift / 100.0))
            after: dict[str, str | int | float | bool] = {
                f"{source_region}_weight_pct": new_src_weight,
                f"{target_region}_weight_pct": new_dst_weight,
                f"{source_region}_p99_ms": round(src.p99_latency_ms * relief_factor, 1),
                f"{source_region}_cpu_pct": round(src.cpu_utilization_pct * relief_factor, 1),
            }
            return before, after

    def apply_traffic_failover(
        self,
        service: ServiceNameLiteral,
        source_region: RegionNameLiteral,
        target_region: RegionNameLiteral,
        shift_percent: int,
    ) -> tuple[dict[str, str | int | float | bool], dict[str, str | int | float | bool]]:
        """Atomically apply an approved regional traffic failover to live constellation state."""
        with self._lock:
            before, after = self.preview_traffic_failover(
                service, source_region, target_region, shift_percent
            )
            src = self._deployments[(service, source_region)]
            dst = self._deployments[(service, target_region)]
            src.traffic_weight_pct = int(after[f"{source_region}_weight_pct"])
            dst.traffic_weight_pct = int(after[f"{target_region}_weight_pct"])
            src.p99_latency_ms = float(after[f"{source_region}_p99_ms"])
            src.p95_latency_ms = min(src.p95_latency_ms, round(src.p99_latency_ms * 0.65, 1))
            src.p50_latency_ms = min(src.p50_latency_ms, round(src.p95_latency_ms * 0.45, 1))
            src.cpu_utilization_pct = float(after[f"{source_region}_cpu_pct"])
            if src.status in {"degraded", "critical"} and shift_percent >= 30:
                src.status = "recovering"
                src.burn_rate_1h = round(max(1.0, src.burn_rate_1h * 0.3), 2)
                src.error_rate_pct = round(max(0.05, src.error_rate_pct * 0.35), 3)
            dst.cpu_utilization_pct = round(
                min(95.0, dst.cpu_utilization_pct + (shift_percent * 0.25)),
                1,
            )
            self._mutation_history.append(
                {
                    "kind": "traffic_failover",
                    "service": service,
                    "source_region": source_region,
                    "target_region": target_region,
                    "shift_percent": shift_percent,
                    "before": before,
                    "after": after,
                    "applied_at_utc": datetime.now(UTC).isoformat(),
                }
            )
            _LOGGER.info(
                "synthetic_traffic_failover_applied",
                service=service,
                source_region=source_region,
                target_region=target_region,
                shift_percent=shift_percent,
            )
            return before, after

    def apply_replica_plan(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
        target_replicas: int,
    ) -> tuple[dict[str, str | int | float | bool], dict[str, str | int | float | bool]]:
        """Atomically apply an approved synthetic replica scaling or rightsizing plan."""
        with self._lock:
            state = self._deployments[(service, region)]
            before_compute = round(state.compute_usd, 2)
            before: dict[str, str | int | float | bool] = {
                "active_replicas": state.active_replicas,
                "cpu_utilization_pct": state.cpu_utilization_pct,
                "compute_usd": before_compute,
            }
            delta = target_replicas - state.active_replicas
            projected_cpu = round(
                min(
                    100.0,
                    (state.cpu_utilization_pct * max(1, state.active_replicas))
                    / max(1, target_replicas),
                ),
                2,
            )
            state.active_replicas = target_replicas
            state.cpu_utilization_pct = projected_cpu
            state.compute_usd = round(
                max(0.0, state.compute_usd + delta * state.cost_per_replica_monthly_usd),
                2,
            )
            if delta > 0 and state.status in {"degraded", "critical"}:
                state.status = "recovering"
                state.p99_latency_ms = round(state.p99_latency_ms * 0.72, 1)
                state.p95_latency_ms = min(state.p95_latency_ms, round(state.p99_latency_ms * 0.65, 1))
                state.p50_latency_ms = min(state.p50_latency_ms, round(state.p95_latency_ms * 0.45, 1))
            after: dict[str, str | int | float | bool] = {
                "active_replicas": state.active_replicas,
                "cpu_utilization_pct": state.cpu_utilization_pct,
                "compute_usd": state.compute_usd,
            }
            self._mutation_history.append(
                {
                    "kind": "replica_plan",
                    "service": service,
                    "region": region,
                    "before": before,
                    "after": after,
                    "applied_at_utc": datetime.now(UTC).isoformat(),
                }
            )
            _LOGGER.info(
                "synthetic_replica_plan_applied",
                service=service,
                region=region,
                before_replicas=before["active_replicas"],
                after_replicas=after["active_replicas"],
            )
            return before, after

    def apply_budget_reallocation(
        self,
        source_pool_id: str,
        reclaim_monthly_usd: float,
        *,
        target_service: ServiceNameLiteral | None = None,
        target_region: RegionNameLiteral | None = None,
    ) -> tuple[dict[str, str | int | float | bool], dict[str, str | int | float | bool]]:
        """Atomically reclaim or reallocate idle reserved capacity USD across the constellation."""
        with self._lock:
            pool = self.get_reserved_capacity_pool(source_pool_id)
            if not pool.reallocation_eligible:
                raise ValueError(
                    f"Reserved capacity pool {source_pool_id!r} is not eligible for reallocation."
                )
            if reclaim_monthly_usd <= 0.0 or reclaim_monthly_usd > pool.wasted_monthly_usd:
                raise ValueError(
                    f"reclaim_monthly_usd ({reclaim_monthly_usd:.2f}) must be in "
                    f"(0.00, {pool.wasted_monthly_usd:.2f}]."
                )

            src_deploy = self._deployments[(pool.service, pool.region)]
            before: dict[str, str | int | float | bool] = {
                "pool_id": pool.pool_id,
                "wasted_monthly_usd": round(pool.wasted_monthly_usd, 2),
                "reserved_crystals": pool.reserved_crystals,
                "source_compute_usd": round(src_deploy.compute_usd, 2),
            }

            ratio = reclaim_monthly_usd / pool.wasted_monthly_usd
            crystals_released = min(pool.idle_crystals, round(pool.idle_crystals * ratio))
            pool.wasted_monthly_usd = round(max(0.0, pool.wasted_monthly_usd - reclaim_monthly_usd), 2)
            pool.monthly_committed_usd = round(
                max(0.0, pool.monthly_committed_usd - reclaim_monthly_usd), 2
            )
            pool.reserved_crystals = max(pool.utilized_crystals, pool.reserved_crystals - crystals_released)
            src_deploy.compute_usd = round(max(0.0, src_deploy.compute_usd - reclaim_monthly_usd), 2)

            if pool.wasted_monthly_usd == 0.0:
                self._anomalies = [
                    a
                    for a in self._anomalies
                    if not (a.service == pool.service and a.region == pool.region)
                ]

            if target_service is not None and target_region is not None:
                dst_deploy = self._deployments[(target_service, target_region)]
                dst_deploy.compute_usd = round(dst_deploy.compute_usd + (reclaim_monthly_usd * 0.25), 2)

            after: dict[str, str | int | float | bool] = {
                "pool_id": pool.pool_id,
                "wasted_monthly_usd": round(pool.wasted_monthly_usd, 2),
                "reserved_crystals": pool.reserved_crystals,
                "source_compute_usd": round(src_deploy.compute_usd, 2),
                "crystals_released": crystals_released,
            }
            self._mutation_history.append(
                {
                    "kind": "budget_reallocation",
                    "source_pool_id": source_pool_id,
                    "reclaim_monthly_usd": round(reclaim_monthly_usd, 2),
                    "target_service": target_service,
                    "target_region": target_region,
                    "before": before,
                    "after": after,
                    "applied_at_utc": datetime.now(UTC).isoformat(),
                }
            )
            _LOGGER.info(
                "synthetic_budget_reallocation_applied",
                source_pool_id=source_pool_id,
                reclaim_monthly_usd=round(reclaim_monthly_usd, 2),
                crystals_released=crystals_released,
            )
            return before, after

    def get_service_region_state(
        self,
        service: ServiceNameLiteral,
        region: RegionNameLiteral,
    ) -> ServiceRegionState:
        """Return a snapshot copy of the raw mutable deployment metrics."""
        with self._lock:
            state = self._deployments[(service, region)]
            return ServiceRegionState(**state.__dict__)

    def apply_service_budget_delta(
        self,
        service: ServiceNameLiteral,
        monthly_delta_usd: float,
        *,
        region: RegionNameLiteral | None = None,
    ) -> tuple[dict[str, str | int | float | bool], dict[str, str | int | float | bool]]:
        """Apply an approved monthly budget reallocation delta to ``service`` visibly.

        - Negative ``monthly_delta_usd`` reclaims wasted capacity from eligible
          reserved crystal pools first (e.g. ``aurora-stream`` -$14,800/mo), then
          reduces regional compute spend.
        - Positive ``monthly_delta_usd`` allocates surge compute capacity to the
          highest-utilization region (or explicit ``region``) for ``service``.
        """
        with self._lock:
            if monthly_delta_usd == 0.0:
                raise ValueError("monthly_delta_usd must be non-zero.")

            if monthly_delta_usd < 0.0:
                reclaim_usd = round(abs(monthly_delta_usd), 2)
                eligible_pools = [
                    p
                    for p in self._reserved_pools.values()
                    if p.service == service
                    and p.reallocation_eligible
                    and p.wasted_monthly_usd > 0.0
                    and (region is None or p.region == region)
                ]
                eligible_pools.sort(key=lambda p: -p.wasted_monthly_usd)
                if eligible_pools and reclaim_usd <= eligible_pools[0].wasted_monthly_usd:
                    return self.apply_budget_reallocation(
                        eligible_pools[0].pool_id,
                        reclaim_usd,
                    )

                # Otherwise reduce regional compute spend on the lowest-CPU region
                candidates = [
                    d
                    for (s, r), d in self._deployments.items()
                    if s == service and (region is None or r == region)
                ]
                candidates.sort(key=lambda d: d.cpu_utilization_pct)
                target = candidates[0]
                before: dict[str, str | int | float | bool] = {
                    "service": service,
                    "region": target.region,
                    "compute_usd": round(target.compute_usd, 2),
                }
                target.compute_usd = round(max(0.0, target.compute_usd - reclaim_usd), 2)
                after: dict[str, str | int | float | bool] = {
                    "service": service,
                    "region": target.region,
                    "compute_usd": round(target.compute_usd, 2),
                }
                self._mutation_history.append(
                    {
                        "kind": "budget_reallocation",
                        "service": service,
                        "region": target.region,
                        "monthly_delta_usd": round(monthly_delta_usd, 2),
                        "before": before,
                        "after": after,
                        "applied_at_utc": datetime.now(UTC).isoformat(),
                    }
                )
                return before, after

            # Positive allocation -> boost highest-pressure region (or specified region)
            candidates = [
                d
                for (s, r), d in self._deployments.items()
                if s == service and (region is None or r == region)
            ]
            candidates.sort(key=lambda d: (-d.cpu_utilization_pct, -d.p99_latency_ms))
            target = candidates[0]
            before = {
                "service": service,
                "region": target.region,
                "compute_usd": round(target.compute_usd, 2),
                "active_replicas": target.active_replicas,
                "cpu_utilization_pct": target.cpu_utilization_pct,
            }
            target.compute_usd = round(target.compute_usd + monthly_delta_usd, 2)
            added_replicas = min(
                2,
                max(1, int(monthly_delta_usd // max(1.0, target.cost_per_replica_monthly_usd))),
            )
            prev_replicas = target.active_replicas
            target.active_replicas += added_replicas
            target.cpu_utilization_pct = round(
                min(100.0, (target.cpu_utilization_pct * max(1, prev_replicas)) / target.active_replicas),
                2,
            )
            if target.status in {"degraded", "critical"}:
                target.status = "recovering"
                target.p99_latency_ms = round(target.p99_latency_ms * 0.75, 1)
                target.p95_latency_ms = min(target.p95_latency_ms, round(target.p99_latency_ms * 0.65, 1))
                target.p50_latency_ms = min(target.p50_latency_ms, round(target.p95_latency_ms * 0.45, 1))
            after = {
                "service": service,
                "region": target.region,
                "compute_usd": round(target.compute_usd, 2),
                "active_replicas": target.active_replicas,
                "cpu_utilization_pct": target.cpu_utilization_pct,
            }
            self._mutation_history.append(
                {
                    "kind": "budget_reallocation",
                    "service": service,
                    "region": target.region,
                    "monthly_delta_usd": round(monthly_delta_usd, 2),
                    "before": before,
                    "after": after,
                    "applied_at_utc": datetime.now(UTC).isoformat(),
                }
            )
            return before, after

    def get_constellation_snapshot(self) -> dict[str, Any]:
        """Return a complete live snapshot of The Grand Cloudspire Observatory."""
        with self._lock:
            total_wasted_usd = round(
                sum(p.wasted_monthly_usd for p in self._reserved_pools.values()), 2
            )
            degraded_deployments = [
                f"{s}@{r}"
                for (s, r), d in self._deployments.items()
                if d.status in {"degraded", "critical"}
            ]
            return {
                "observatory": "The Grand Cloudspire Observatory",
                "deployment_count": len(self._deployments),
                "degraded_deployments": sorted(degraded_deployments),
                "active_signal_count": len(self._signals),
                "active_anomaly_count": len(self._anomalies),
                "total_wasted_capacity_monthly_usd": total_wasted_usd,
                "reserved_pools": [p.to_dict() for p in self._reserved_pools.values()],
                "applied_mutations_count": len(self._mutation_history),
                "recorded_wax_seals_count": len(self._approvals),
            }

    def list_valid_targets(self) -> tuple[list[str], list[str]]:
        return (
            [s.value for s in ObservatoryService],
            [r.value for r in ObservatoryRegion],
        )


_STATE_LOCK = threading.Lock()
_STATE_SINGLETON: ObservatoryStateStore | None = None


def get_observatory_state() -> ObservatoryStateStore:
    """Return the process-wide mutable ``ObservatoryStateStore`` singleton."""
    global _STATE_SINGLETON
    with _STATE_LOCK:
        if _STATE_SINGLETON is None:
            _STATE_SINGLETON = ObservatoryStateStore()
        return _STATE_SINGLETON


def reset_observatory_state() -> ObservatoryStateStore:
    """Reset and return the process-wide ``ObservatoryStateStore`` for deterministic testing."""
    store = get_observatory_state()
    store.reset()
    return store
