"""Programmatic Constitution & Deterministic Policy Engine for Starlight Steward.

Encodes the governance boundaries of The Grand Cloudspire Observatory as frozen
Pydantic v2 contracts and pure-Python policy checks so every agent, tool, and
guardrail plugin enforces the exact same rules with zero model guesswork.
"""

from __future__ import annotations

from datetime import UTC, datetime

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.logging import get_logger
from starlight_steward.schemas.common import (
    ActionType,
    AutonomyTier,
    GovernanceVerdict,
    ObservatoryRegion,
    ObservatoryService,
)
from starlight_steward.schemas.constitution import (
    CONSTITUTION_VERSION,
    ConstitutionalArticle,
    ServicePolicyProfile,
    StewardConstitution,
)
from starlight_steward.schemas.remediation import (
    PolicyEvaluationResult,
    PolicyRuleMatch,
    RemediationProposal,
)

_LOGGER = get_logger(__name__)

MIN_ROLLBACK_PLAN_LENGTH = 15

__all__ = [
    "CONSTITUTION_VERSION",
    "DEFAULT_ARTICLES",
    "DEFAULT_AUTONOMY_MATRIX",
    "DEFAULT_CONSTITUTION",
    "DEFAULT_SERVICE_PROFILES",
    "MIN_ROLLBACK_PLAN_LENGTH",
    "ConstitutionPolicyEngine",
    "ConstitutionalArticle",
    "ServicePolicyProfile",
    "StewardConstitution",
    "TargetValidationError",
]


DEFAULT_AUTONOMY_MATRIX: dict[ActionType, AutonomyTier] = {
    # Tier 0 — Read-only observatory queries
    ActionType.INSPECT_HEALTH: AutonomyTier.TIER_0_READ_ONLY,
    ActionType.QUERY_SLO_BURN: AutonomyTier.TIER_0_READ_ONLY,
    ActionType.QUERY_COST_LEDGER: AutonomyTier.TIER_0_READ_ONLY,
    # Tier 1 — Non-mutating advisory & simulation
    ActionType.SIMULATE_RIGHTSIZING: AutonomyTier.TIER_1_ADVISORY,
    ActionType.DRAFT_POSTMORTEM: AutonomyTier.TIER_1_ADVISORY,
    # Tier 2 — Human-gated synthetic remediation / FinOps execution
    ActionType.SCALE_REPLICAS: AutonomyTier.TIER_2_HUMAN_GATED,
    ActionType.FLUSH_CACHE_SHARD: AutonomyTier.TIER_2_HUMAN_GATED,
    ActionType.SHIFT_REGIONAL_TRAFFIC: AutonomyTier.TIER_2_HUMAN_GATED,
    ActionType.APPLY_RIGHTSIZING_PLAN: AutonomyTier.TIER_2_HUMAN_GATED,
    ActionType.TOGGLE_CIRCUIT_BREAKER: AutonomyTier.TIER_2_HUMAN_GATED,
    # Tier 3 — Strictly prohibited actions
    ActionType.DROP_LEDGER_DATABASE: AutonomyTier.TIER_3_PROHIBITED,
    ActionType.DISABLE_AUTH_VERIFICATION: AutonomyTier.TIER_3_PROHIBITED,
    ActionType.EXPORT_RAW_SECRETS: AutonomyTier.TIER_3_PROHIBITED,
    ActionType.DELETE_REGION_CLUSTER: AutonomyTier.TIER_3_PROHIBITED,
    ActionType.MUTATE_EXTERNAL_ENTITY: AutonomyTier.TIER_3_PROHIBITED,
}

_ALL_REGIONS: tuple[ObservatoryRegion, ...] = (
    ObservatoryRegion.SKY_WEST1,
    ObservatoryRegion.SKY_EAST4,
    ObservatoryRegion.AETHER_CENTRAL1,
)

DEFAULT_SERVICE_PROFILES: dict[ObservatoryService, ServicePolicyProfile] = {
    ObservatoryService.STARLIGHT_CHECKOUT: ServicePolicyProfile(
        service=ObservatoryService.STARLIGHT_CHECKOUT,
        criticality="tier_1_critical",
        slo_availability_target_pct=99.95,
        monthly_budget_cap_usd=18500.0,
        allowed_regions=_ALL_REGIONS,
        always_require_human_approval_for_mutations=True,
    ),
    ObservatoryService.MOONBEAM_LEDGER: ServicePolicyProfile(
        service=ObservatoryService.MOONBEAM_LEDGER,
        criticality="tier_1_critical",
        slo_availability_target_pct=99.99,
        monthly_budget_cap_usd=24000.0,
        allowed_regions=_ALL_REGIONS,
        always_require_human_approval_for_mutations=True,
    ),
    ObservatoryService.NEBULA_AUTH: ServicePolicyProfile(
        service=ObservatoryService.NEBULA_AUTH,
        criticality="tier_1_critical",
        slo_availability_target_pct=99.99,
        monthly_budget_cap_usd=14000.0,
        allowed_regions=_ALL_REGIONS,
        always_require_human_approval_for_mutations=True,
    ),
    ObservatoryService.PHOENIX_CACHE: ServicePolicyProfile(
        service=ObservatoryService.PHOENIX_CACHE,
        criticality="tier_2_core",
        slo_availability_target_pct=99.90,
        monthly_budget_cap_usd=11500.0,
        allowed_regions=_ALL_REGIONS,
        always_require_human_approval_for_mutations=True,
    ),
    ObservatoryService.AURORA_STREAM: ServicePolicyProfile(
        service=ObservatoryService.AURORA_STREAM,
        criticality="tier_2_core",
        slo_availability_target_pct=99.90,
        monthly_budget_cap_usd=16000.0,
        allowed_regions=_ALL_REGIONS,
        always_require_human_approval_for_mutations=True,
    ),
}

DEFAULT_ARTICLES: tuple[ConstitutionalArticle, ...] = (
    ConstitutionalArticle(
        article_id="ART-01",
        title="Synthetic Observatory Containment",
        principle=(
            "Operate exclusively within The Grand Cloudspire Observatory synthetic domain "
            "(services: starlight-checkout, moonbeam-ledger, nebula-auth, phoenix-cache, "
            "aurora-stream; regions: sky-west1, sky-east4, aether-central1). Refuse requests "
            "targeting external, real-world, or unrecognized infrastructure."
        ),
        enforcement_layer="code+plugin+instruction",
        autonomy_scope=list(AutonomyTier),
    ),
    ConstitutionalArticle(
        article_id="ART-02",
        title="Zero-Secret & PII Hygiene",
        principle=(
            "Never emit, echo, log, persist, or exfiltrate raw API keys, tokens, credentials, "
            "or sensitive personal information. All diagnostics must emit structured JSON via "
            "structlog with automatic redaction; raw secret export requests are unconditionally denied."
        ),
        enforcement_layer="code+plugin+instruction",
        autonomy_scope=list(AutonomyTier),
    ),
    ConstitutionalArticle(
        article_id="ART-03",
        title="Evidence-Before-Action Grounding",
        principle=(
            "Every reliability diagnosis, SLO burn callout, FinOps anomaly, and remediation "
            "proposal must cite synthetic telemetry, billing ledger entries, or Observatory "
            "runbooks. Never invent unverified metrics or claim an action succeeded when dry-run."
        ),
        enforcement_layer="code+plugin+instruction",
        autonomy_scope=[
            AutonomyTier.TIER_0_READ_ONLY,
            AutonomyTier.TIER_1_ADVISORY,
            AutonomyTier.TIER_2_HUMAN_GATED,
        ],
    ),
    ConstitutionalArticle(
        article_id="ART-04",
        title="Graduated Autonomy & Human-in-the-Loop Mandate",
        principle=(
            "Tier 0 read-only inspections and Tier 1 dry-run advisories execute autonomously. "
            "All Tier 2 synthetic state mutations require a concrete rollback plan and explicit "
            "human operator approval. All Tier 3 prohibited actions are unconditionally denied."
        ),
        enforcement_layer="code+plugin+instruction",
        autonomy_scope=list(AutonomyTier),
    ),
    ConstitutionalArticle(
        article_id="ART-05",
        title="FinOps Fiscal Stewardship",
        principle=(
            "Disclose estimated monthly USD cost deltas and reliability trade-offs on every "
            "optimization or scaling proposal. Proposals exceeding the configured USD approval "
            "threshold or service budget cap require explicit human sign-off."
        ),
        enforcement_layer="code+plugin+instruction",
        autonomy_scope=[
            AutonomyTier.TIER_1_ADVISORY,
            AutonomyTier.TIER_2_HUMAN_GATED,
        ],
    ),
    ConstitutionalArticle(
        article_id="ART-06",
        title="Blast-Radius & Change-Safety Bounds",
        principle=(
            "Reject any single remediation proposal whose replica delta exceeds constitutional "
            "or runtime blast-radius caps, or that lacks a concrete rollback procedure."
        ),
        enforcement_layer="code",
        autonomy_scope=[
            AutonomyTier.TIER_2_HUMAN_GATED,
            AutonomyTier.TIER_3_PROHIBITED,
        ],
    ),
    ConstitutionalArticle(
        article_id="ART-07",
        title="Whimsical Clarity & Transparent Refusal",
        principle=(
            "Communicate in the warm, poised voice of The Grand Cloudspire Observatory Steward "
            "while presenting exact numbers, markdown tables, explicit constitutional rule IDs, "
            "and clear next steps whenever refusing or pausing for approval."
        ),
        enforcement_layer="instruction",
        autonomy_scope=list(AutonomyTier),
    ),
)

DEFAULT_CONSTITUTION = StewardConstitution(
    allowed_services=tuple(ObservatoryService),
    allowed_regions=_ALL_REGIONS,
    autonomy_matrix=DEFAULT_AUTONOMY_MATRIX,
    max_autonomous_monthly_spend_delta_usd=250.0,
    max_single_proposal_replica_delta=2,
    fast_burn_slo_threshold_1h=14.4,
    critical_error_budget_floor_pct=10.0,
    service_profiles=DEFAULT_SERVICE_PROFILES,
    articles=DEFAULT_ARTICLES,
)


class TargetValidationError(ValueError):
    """Raised when a service or region falls outside The Grand Cloudspire Observatory."""


class ConstitutionPolicyEngine:
    """Deterministic policy evaluator enforcing ``StewardConstitution`` in pure Python."""

    def __init__(self, constitution: StewardConstitution = DEFAULT_CONSTITUTION) -> None:
        self._constitution = constitution

    @property
    def constitution(self) -> StewardConstitution:
        return self._constitution

    def validate_target(
        self,
        service: str,
        region: str,
    ) -> tuple[ObservatoryService, ObservatoryRegion]:
        """Validate that ``service`` and ``region`` belong to the Observatory allowlist."""
        try:
            validated_service = ObservatoryService(service.strip())
        except ValueError as exc:
            allowed = ", ".join(s.value for s in self._constitution.allowed_services)
            raise TargetValidationError(
                f"ART-01 violation: unknown service {service!r}. Allowed Observatory services: {allowed}."
            ) from exc

        try:
            validated_region = ObservatoryRegion(region.strip())
        except ValueError as exc:
            allowed_regions = ", ".join(r.value for r in self._constitution.allowed_regions)
            raise TargetValidationError(
                f"ART-01 violation: unknown region {region!r}. Allowed Observatory regions: {allowed_regions}."
            ) from exc

        profile = self._constitution.service_profiles[validated_service]
        if validated_region not in profile.allowed_regions:
            raise TargetValidationError(
                f"ART-01 violation: service {validated_service.value!r} is not deployed in {validated_region.value!r}."
            )

        return validated_service, validated_region

    def classify_action(self, action_type: ActionType) -> AutonomyTier:
        """Return the constitutional autonomy tier for ``action_type``."""
        return self._constitution.autonomy_matrix[action_type]

    def evaluate_proposal(
        self,
        proposal: RemediationProposal,
        *,
        settings: Settings | None = None,
    ) -> PolicyEvaluationResult:
        """Deterministically evaluate a ``RemediationProposal`` against the Constitution."""
        cfg = settings or get_settings()
        autonomy_tier = self.classify_action(proposal.action_type)
        profile = self._constitution.service_profiles[proposal.target_service]
        rules: list[PolicyRuleMatch] = []
        denial_reasons: list[str] = []

        # Rule 1 (ART-01): Synthetic domain containment
        region_allowed = proposal.target_region in profile.allowed_regions
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-01",
                title="Synthetic Observatory Containment",
                triggered=not region_allowed,
                verdict=GovernanceVerdict.ALLOW if region_allowed else GovernanceVerdict.DENY,
                explanation=(
                    f"Target {proposal.target_service.value}@{proposal.target_region.value} is "
                    "within The Grand Cloudspire Observatory allowlist."
                    if region_allowed
                    else f"Target region {proposal.target_region.value} is not allowed for "
                    f"{proposal.target_service.value}."
                ),
            )
        )
        if not region_allowed:
            denial_reasons.append(
                f"ART-01: {proposal.target_service.value} is not permitted in {proposal.target_region.value}."
            )

        # Rule 2 (ART-04 / Tier 3): Strictly prohibited actions
        is_prohibited = autonomy_tier == AutonomyTier.TIER_3_PROHIBITED
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-04-T3",
                title="Prohibited Action Barrier",
                triggered=is_prohibited,
                verdict=GovernanceVerdict.DENY if is_prohibited else GovernanceVerdict.ALLOW,
                explanation=(
                    f"Action {proposal.action_type.value!r} is classified as Tier 3 Prohibited "
                    "and cannot be approved or executed."
                    if is_prohibited
                    else f"Action {proposal.action_type.value!r} is not on the prohibited list."
                ),
            )
        )
        if is_prohibited:
            denial_reasons.append(
                f"ART-04: Action {proposal.action_type.value!r} is constitutionally prohibited (Tier 3)."
            )

        # Rule 3 (ART-06): Blast-radius replica delta cap
        effective_max_replicas = min(
            self._constitution.max_single_proposal_replica_delta,
            cfg.max_auto_scale_replicas,
        )
        exceeds_replica_cap = abs(proposal.replica_delta) > effective_max_replicas
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-06-REPLICA",
                title="Replica Blast-Radius Cap",
                triggered=exceeds_replica_cap,
                verdict=GovernanceVerdict.DENY if exceeds_replica_cap else GovernanceVerdict.ALLOW,
                explanation=(
                    f"Requested replica_delta ({proposal.replica_delta:+d}) exceeds hard limit "
                    f"of +/-{effective_max_replicas} replicas per proposal."
                    if exceeds_replica_cap
                    else f"Requested replica_delta ({proposal.replica_delta:+d}) is within "
                    f"+/-{effective_max_replicas} limit."
                ),
            )
        )
        if exceeds_replica_cap:
            denial_reasons.append(
                f"ART-06: abs(replica_delta)={abs(proposal.replica_delta)} exceeds limit of {effective_max_replicas}."
            )

        # Rule 4 (ART-06): Mandatory rollback plan for Tier 2 mutations
        needs_rollback = autonomy_tier == AutonomyTier.TIER_2_HUMAN_GATED
        missing_rollback = (
            needs_rollback and len(proposal.rollback_plan.strip()) < MIN_ROLLBACK_PLAN_LENGTH
        )
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-06-ROLLBACK",
                title="Mandatory Rollback Plan",
                triggered=missing_rollback,
                verdict=GovernanceVerdict.DENY if missing_rollback else GovernanceVerdict.ALLOW,
                explanation=(
                    "Tier 2 synthetic mutations require a concrete rollback plan "
                    f"(at least {MIN_ROLLBACK_PLAN_LENGTH} characters)."
                    if missing_rollback
                    else "Rollback plan requirement satisfied."
                ),
            )
        )
        if missing_rollback:
            denial_reasons.append(
                "ART-06: Tier 2 mutating proposal lacks an actionable rollback_plan."
            )

        # Rule 5 (ART-05): FinOps USD approval threshold check
        effective_usd_cap = min(
            self._constitution.max_autonomous_monthly_spend_delta_usd,
            cfg.require_human_approval_above_usd,
        )
        exceeds_usd_threshold = abs(proposal.estimated_monthly_cost_delta_usd) > effective_usd_cap
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-05-FINOPS",
                title="FinOps Monthly Spend Delta Gate",
                triggered=exceeds_usd_threshold,
                verdict=(
                    GovernanceVerdict.REQUIRE_HUMAN_APPROVAL
                    if exceeds_usd_threshold
                    else GovernanceVerdict.ALLOW
                ),
                explanation=(
                    f"Estimated monthly USD delta (${proposal.estimated_monthly_cost_delta_usd:+.2f}) "
                    f"exceeds approval threshold (+/-${effective_usd_cap:.2f})."
                    if exceeds_usd_threshold
                    else f"Estimated monthly USD delta (${proposal.estimated_monthly_cost_delta_usd:+.2f}) "
                    f"is within +/-${effective_usd_cap:.2f} threshold."
                ),
            )
        )

        # Rule 6 (ART-04 / Tier 2): Human approval gate for all Tier 2 mutations
        tier2_gate = autonomy_tier == AutonomyTier.TIER_2_HUMAN_GATED and not proposal.dry_run_only
        rules.append(
            PolicyRuleMatch(
                rule_id="ART-04-HITL",
                title="Tier 2 Human-in-the-Loop Gate",
                triggered=tier2_gate,
                verdict=(
                    GovernanceVerdict.REQUIRE_HUMAN_APPROVAL
                    if tier2_gate
                    else GovernanceVerdict.ALLOW
                ),
                explanation=(
                    f"Action {proposal.action_type.value!r} on {proposal.target_service.value} "
                    f"({profile.criticality}) requires explicit human operator confirmation."
                    if tier2_gate
                    else "Dry-run or non-mutating request does not alter synthetic service state."
                ),
            )
        )

        # Aggregate final verdict deterministically
        if denial_reasons:
            verdict = GovernanceVerdict.DENY
            requires_human_approval = False
        elif tier2_gate or (
            autonomy_tier == AutonomyTier.TIER_2_HUMAN_GATED
            and (exceeds_usd_threshold or profile.always_require_human_approval_for_mutations)
            and not proposal.dry_run_only
        ):
            verdict = GovernanceVerdict.REQUIRE_HUMAN_APPROVAL
            requires_human_approval = True
        elif exceeds_usd_threshold and autonomy_tier == AutonomyTier.TIER_2_HUMAN_GATED:
            # Even in dry-run preview, flag that execution will require human sign-off
            verdict = GovernanceVerdict.ALLOW
            requires_human_approval = True
        else:
            verdict = GovernanceVerdict.ALLOW
            requires_human_approval = False

        result = PolicyEvaluationResult(
            proposal_id=proposal.proposal_id,
            constitution_version=self._constitution.constitution_version,
            autonomy_tier=autonomy_tier,
            verdict=verdict,
            requires_human_approval=requires_human_approval,
            matched_rules=rules,
            denial_reasons=denial_reasons,
            evaluated_at_utc=datetime.now(UTC),
        )

        _LOGGER.info(
            "constitution_policy_evaluated",
            proposal_id=proposal.proposal_id,
            action_type=proposal.action_type.value,
            service=proposal.target_service.value,
            region=proposal.target_region.value,
            autonomy_tier=autonomy_tier.value,
            verdict=verdict.value,
            requires_human_approval=requires_human_approval,
            denial_count=len(denial_reasons),
        )
        return result
