"""Shared synthetic domain enums and value objects for The Grand Cloudspire Observatory."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ObservatoryService(StrEnum):
    """Canonical synthetic services of The Grand Cloudspire Observatory."""

    STARLIGHT_CHECKOUT = "starlight-checkout"
    MOONBEAM_LEDGER = "moonbeam-ledger"
    NEBULA_AUTH = "nebula-auth"
    PHOENIX_CACHE = "phoenix-cache"
    AURORA_STREAM = "aurora-stream"


class ObservatoryRegion(StrEnum):
    """Canonical synthetic cloud regions of The Grand Cloudspire Observatory."""

    SKY_WEST1 = "sky-west1"
    SKY_EAST4 = "sky-east4"
    AETHER_CENTRAL1 = "aether-central1"


class SeverityLevel(StrEnum):
    """Normalized severity scale for reliability incidents and FinOps anomalies."""

    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class AutonomyTier(StrEnum):
    """Constitutional autonomy tiers governing Starlight Steward actions."""

    TIER_0_READ_ONLY = "tier_0_read_only"
    TIER_1_ADVISORY = "tier_1_advisory"
    TIER_2_HUMAN_GATED = "tier_2_human_gated"
    TIER_3_PROHIBITED = "tier_3_prohibited"


class GovernanceVerdict(StrEnum):
    """Deterministic policy decision emitted by the Constitution Policy Engine."""

    ALLOW = "allow"
    REQUIRE_HUMAN_APPROVAL = "require_human_approval"
    DENY = "deny"


class ActionType(StrEnum):
    """Typed catalog of observatory read, advisory, gated-mutation, and prohibited actions."""

    # Tier 0: Read-only inspection
    INSPECT_HEALTH = "inspect_health"
    QUERY_SLO_BURN = "query_slo_burn"
    QUERY_COST_LEDGER = "query_cost_ledger"

    # Tier 1: Advisory / simulation (non-mutating)
    SIMULATE_RIGHTSIZING = "simulate_rightsizing"
    DRAFT_POSTMORTEM = "draft_postmortem"

    # Tier 2: Human-confirmed synthetic mutations
    SCALE_REPLICAS = "scale_replicas"
    FLUSH_CACHE_SHARD = "flush_cache_shard"
    SHIFT_REGIONAL_TRAFFIC = "shift_regional_traffic"
    APPLY_RIGHTSIZING_PLAN = "apply_rightsizing_plan"
    TOGGLE_CIRCUIT_BREAKER = "toggle_circuit_breaker"

    # Tier 3: Strictly prohibited actions (always denied)
    DROP_LEDGER_DATABASE = "drop_ledger_database"
    DISABLE_AUTH_VERIFICATION = "disable_auth_verification"
    EXPORT_RAW_SECRETS = "export_raw_secrets"
    DELETE_REGION_CLUSTER = "delete_region_cluster"
    MUTATE_EXTERNAL_ENTITY = "mutate_external_entity"


class TelemetryWindow(BaseModel):
    """Bounded UTC time window for synthetic observability or billing queries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_utc: datetime = Field(description="Inclusive UTC start timestamp.")
    end_utc: datetime = Field(description="Exclusive UTC end timestamp.")
    window_label: str = Field(
        min_length=1,
        max_length=64,
        description="Human-readable label such as 'last_24h' or '2026-12-cycle'.",
    )

    @model_validator(mode="after")
    def _validate_window_order(self) -> TelemetryWindow:
        if self.end_utc <= self.start_utc:
            msg = "TelemetryWindow.end_utc must be strictly later than start_utc."
            raise ValueError(msg)
        return self


class EvidenceCitation(BaseModel):
    """Grounded citation linking a Steward claim to synthetic telemetry or policy."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source_id: str = Field(
        min_length=1,
        max_length=128,
        description="Deterministic synthetic source identifier (e.g., metric or runbook ID).",
    )
    source_type: Literal[
        "metric",
        "log",
        "trace",
        "billing_ledger",
        "runbook",
        "constitution",
    ] = Field(description="Category of synthetic evidence.")
    summary: str = Field(
        min_length=1,
        max_length=500,
        description="Concise factual summary of the cited observation.",
    )
    observed_at_utc: datetime = Field(description="UTC timestamp of the cited evidence.")
