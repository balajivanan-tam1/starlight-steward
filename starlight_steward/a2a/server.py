"""Lightweight FastAPI A2A Discovery Server exposing ``/.well-known/agent.json`` & ``/healthz``.

Provides Agent2Agent (A2A) protocol readiness for Starlight Steward without exposing
any real credentials, internal endpoints, or proprietary metadata.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final, Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.prompts.constitution import CONSTITUTION_VERSION, SPECIALIST_AGENT_NAMES

A2A_PROTOCOL_VERSION: Final[str] = "0.2.1"
A2A_SERVICE_VERSION: Final[str] = "2.0.0"
DEFAULT_A2A_BASE_URL: Final[str] = "http://localhost:8080"


class AgentProvider(BaseModel):
    """A2A AgentCard provider metadata (100% synthetic)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    organization: str = Field(description="Synthetic Observatory organization name.")
    url: str = Field(description="Synthetic RFC 2606 documentation URL.")


class AgentCapabilities(BaseModel):
    """A2A protocol capability flags."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    streaming: bool = True
    pushNotifications: bool = False
    stateTransitionHistory: bool = True


class AgentSkill(BaseModel):
    """A2A AgentSkill descriptor advertised in ``/.well-known/agent.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9-]{3,64}$", description="Unique skill identifier.")
    name: str = Field(min_length=3, max_length=120, description="Human-readable skill title.")
    description: str = Field(min_length=10, max_length=600, description="Skill purpose and guardrails.")
    tags: list[str] = Field(min_length=1, description="Discovery tags for A2A registries.")
    examples: list[str] = Field(min_length=1, description="Representative synthetic prompts.")
    inputModes: list[str] = Field(
        default_factory=lambda: ["text/plain", "application/json"]
    )
    outputModes: list[str] = Field(
        default_factory=lambda: ["text/plain", "application/json", "text/markdown"]
    )


class ObservatoryGovernanceExtension(BaseModel):
    """Explicit HITL, PII redaction, and constitutional posture metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    constitution_version: str = Field(default=CONSTITUTION_VERSION)
    domain_scope: str = Field(default="The Grand Cloudspire Observatory (100% Synthetic)")
    wax_seal_hitl_required: bool = True
    dynamic_hitl_tools: list[str] = Field(
        default_factory=lambda: ["execute_emergency_traffic_failover"]
    )
    static_hitl_tools: list[str] = Field(
        default_factory=lambda: ["commit_capacity_budget_reallocation"]
    )
    tier_0_services: list[str] = Field(
        default_factory=lambda: ["starlight-checkout", "moonbeam-ledger", "nebula-auth"]
    )
    active_pii_redaction: bool = True
    prompt_injection_guard: bool = True
    max_self_eval_iterations: int = 3
    self_eval_pass_threshold: float = 0.90


class AgentCard(BaseModel):
    """A2A-compliant AgentCard published at ``GET /.well-known/agent.json``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(default="Starlight Steward")
    description: str = Field(
        default=(
            "Production-grade, 100% synthetic multi-agent reliability & FinOps concierge "
            "for The Grand Cloudspire Observatory, featuring dual Wax-Seal HITL governance, "
            "active PII scrubbing, strategic Gemini model routing, and Archmage Critic self-evaluation."
        )
    )
    url: str = Field(default=DEFAULT_A2A_BASE_URL)
    version: str = Field(default=A2A_SERVICE_VERSION)
    protocolVersion: str = Field(default=A2A_PROTOCOL_VERSION)
    provider: AgentProvider
    capabilities: AgentCapabilities
    defaultInputModes: list[str] = Field(
        default_factory=lambda: ["text/plain", "application/json"]
    )
    defaultOutputModes: list[str] = Field(
        default_factory=lambda: ["text/plain", "application/json", "text/markdown"]
    )
    securitySchemes: dict[str, dict[str, str]] = Field(
        default_factory=lambda: {
            "bearerAuth": {
                "type": "http",
                "scheme": "bearer",
                "description": "OIDC / Identity token for authenticated A2A peer invocation.",
            },
            "waxSealHitl": {
                "type": "apiKey",
                "in": "header",
                "name": "X-Observatory-Wax-Seal",
                "description": "Mandatory human confirmation gate before failover or budget commits.",
            },
        }
    )
    skills: list[AgentSkill]
    governance: ObservatoryGovernanceExtension


class HealthStatus(BaseModel):
    """Lightweight liveness/readiness payload served at ``GET /healthz``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: Literal["ok"] = "ok"
    service: str = "starlight-steward"
    version: str = A2A_SERVICE_VERSION
    protocol_version: str = A2A_PROTOCOL_VERSION
    constitution_version: str = CONSTITUTION_VERSION
    specialist_agents: list[str]
    hitl_enforced: bool = True
    checked_at_utc: datetime


def build_agent_card(
    settings: Settings | None = None,
    *,
    base_url: str = DEFAULT_A2A_BASE_URL,
) -> AgentCard:
    """Build the A2A-compliant ``AgentCard`` for Starlight Steward."""
    cfg = settings or get_settings()
    return AgentCard(
        url=base_url.rstrip("/"),
        provider=AgentProvider(
            organization=f"{cfg.observatory_name} (Synthetic Demo)",
            url="https://cloudspire-observatory.example.invalid",
        ),
        capabilities=AgentCapabilities(
            streaming=True,
            pushNotifications=False,
            stateTransitionHistory=True,
        ),
        skills=[
            AgentSkill(
                id="constellation-telemetry-diagnostics",
                name="Constellation Telemetry & Latency Diagnostics",
                description=(
                    "Read-only golden-signal telemetry inspection, SLO error-budget burn "
                    "analysis, and upstream latency root-cause diagnostics across Cloudspire regions."
                ),
                tags=["sre", "telemetry", "slo", "diagnostics", "read-only"],
                examples=[
                    "Inspect starlight-checkout telemetry in sky-west1 over the last 30 minutes.",
                    "Diagnose the p99 latency spike on starlight-checkout in sky-west1.",
                ],
            ),
            AgentSkill(
                id="finops-capacity-rightsizing",
                name="FinOps Idle Capacity & Rightsizing Simulation",
                description=(
                    "Simulates reserved compute crystal rightsizing savings, utilization targets, "
                    "and reliability-cost trade-offs without mutating live budgets."
                ),
                tags=["finops", "rightsizing", "cost-optimization", "simulation"],
                examples=[
                    "Simulate capacity rightsizing savings for aurora-stream targeting 70% utilization.",
                ],
            ),
            AgentSkill(
                id="multi-signal-root-cause-synthesis",
                name="Multi-Signal Root-Cause & Runbook Synthesis",
                description=(
                    "Correlates parallel reliability and FinOps signals with persistent SQLite "
                    "vector Memory Crystals and optional Vertex AI Search runbooks."
                ),
                tags=["root-cause", "runbooks", "rag", "multi-agent"],
                examples=[
                    "Why is starlight-checkout spiking to 1420ms in sky-west1 and where is FinOps waste?",
                ],
            ),
            AgentSkill(
                id="wax-seal-remediation-execution",
                name="Wax-Seal HITL Remediation Execution",
                description=(
                    "Executes emergency regional traffic failovers (dynamic HITL gate) and "
                    "FinOps budget reallocations (static require_confirmation=True HITL gate)."
                ),
                tags=["remediation", "failover", "hitl", "wax-seal", "governance"],
                examples=[
                    "Shift 50% of starlight-checkout traffic from sky-west1 to sky-east4 after Wax-Seal approval.",
                    "Commit a -$14,800/month capacity budget reallocation for aurora-stream with Wax-Seal approval.",
                ],
            ),
            AgentSkill(
                id="executive-starlight-briefings",
                name="Self-Evaluated Executive Starlight Briefings",
                description=(
                    "Drafts grounded executive incident and FinOps briefings refined via the "
                    "Archmage Critic LoopAgent until quality rubric score >= 0.90."
                ),
                tags=["briefing", "postmortem", "self-evaluation", "executive"],
                examples=[
                    "Draft an executive Starlight Scroll summarizing INC-2026-0814 and FinOps savings.",
                ],
            ),
        ],
        governance=ObservatoryGovernanceExtension(),
    )


def create_a2a_app(
    settings: Settings | None = None,
    *,
    base_url: str = DEFAULT_A2A_BASE_URL,
) -> FastAPI:
    """Create the FastAPI application serving A2A AgentCard discovery and health checks."""
    cfg = settings or get_settings()
    card = build_agent_card(cfg, base_url=base_url)

    fastapi_app = FastAPI(
        title="Starlight Steward A2A Discovery Gateway",
        version=A2A_SERVICE_VERSION,
        description="Agent2Agent (A2A) AgentCard and health endpoint for The Grand Cloudspire Observatory.",
    )

    @fastapi_app.get("/.well-known/agent.json", response_model=AgentCard)
    async def get_agent_card() -> AgentCard:
        return card

    @fastapi_app.get("/healthz", response_model=HealthStatus)
    async def get_healthz() -> HealthStatus:
        return HealthStatus(
            specialist_agents=list(SPECIALIST_AGENT_NAMES),
            checked_at_utc=datetime.now(UTC),
        )

    return fastapi_app


app: FastAPI = create_a2a_app()
