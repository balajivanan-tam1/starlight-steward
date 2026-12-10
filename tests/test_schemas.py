"""Contract, validation, and JSON Schema Draft 2020-12 drift tests."""

from __future__ import annotations

import json
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from starlight_steward.constitution import DEFAULT_CONSTITUTION
from starlight_steward.schemas import (
    SCHEMA_REGISTRY,
    ActionType,
    AuditLogEnvelope,
    AutonomyTier,
    CostAnomalyFinding,
    CostAnomalyInput,
    CostAnomalyOutput,
    CostLedgerInput,
    CostLedgerOutput,
    CritiqueVerdict,
    EvidenceCitation,
    ExecutiveBriefing,
    FinOpsAuditReport,
    GovernanceVerdict,
    HumanApprovalRecord,
    IncidentSignal,
    IncidentSignalItem,
    IncidentSignalsInput,
    IncidentSignalsOutput,
    IntentRecord,
    ObservatoryRegion,
    ObservatoryService,
    OutcomeRecord,
    PolicyCheckInput,
    PolicyCheckOutput,
    PolicyEvaluationResult,
    PolicyRuleMatch,
    RegionalCostBreakdown,
    ReliabilityTriageReport,
    RemediationActionInput,
    RemediationActionOutput,
    RemediationExecutionReceipt,
    RemediationProposal,
    RightsizingRecommendation,
    RightsizingSimulationInput,
    RightsizingSimulationOutput,
    RootCauseAnalysisInput,
    RootCauseAnalysisOutput,
    RootCauseHypothesis,
    RootCauseHypothesisEntry,
    RunbookMatch,
    RunbookSearchInput,
    RunbookSearchOutput,
    ServiceHealthInput,
    ServiceHealthOutput,
    ServiceHealthSnapshot,
    SeverityLevel,
    SloBurnInput,
    SloBurnOutput,
    SLOBurnReport,
    StewardBriefing,
    StewardRequest,
    TelemetryWindow,
    ToolRecoveryEnvelope,
    build_json_schema,
    verify_exported_schemas,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"


def _sample_briefing() -> StewardBriefing:
    now = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)
    citation = EvidenceCitation(
        source_id="metric:starlight-checkout:sky-west1:p99",
        source_type="metric",
        summary="p99 latency rose to 410ms during synthetic meteor-shower checkout surge.",
        observed_at_utc=now,
    )
    health = ServiceHealthSnapshot(
        service=ObservatoryService.STARLIGHT_CHECKOUT,
        region=ObservatoryRegion.SKY_WEST1,
        availability_pct=99.82,
        p95_latency_ms=245.0,
        p99_latency_ms=410.0,
        error_rate_pct=0.42,
        active_replicas=6,
        saturation_cpu_pct=84.5,
        status="degraded",
        sampled_at_utc=now,
    )
    slo = SLOBurnReport(
        service=ObservatoryService.STARLIGHT_CHECKOUT,
        region=ObservatoryRegion.SKY_WEST1,
        slo_target_pct=99.95,
        error_budget_remaining_pct=62.5,
        burn_rate_1h=15.2,
        burn_rate_6h=4.1,
        burn_rate_24h=1.8,
        projected_exhaustion_hours=18.5,
        budget_alert_state="fast_burn_warning",
    )
    signal = IncidentSignal(
        signal_id="sig-001",
        service=ObservatoryService.STARLIGHT_CHECKOUT,
        region=ObservatoryRegion.SKY_WEST1,
        severity=SeverityLevel.HIGH,
        title="Fast error-budget burn on starlight-checkout",
        symptom="Elevated HTTP 503 retries from cache misses in sky-west1.",
        detected_at_utc=now,
    )
    hypothesis = RootCauseHypothesis(
        hypothesis_id="hyp-001",
        summary="phoenix-cache eviction storm increased upstream checkout saturation.",
        confidence=0.84,
        supporting_citations=[citation],
        disconfirming_checks=["Verify phoenix-cache hit ratio remained above 98%."],
    )
    reliability = ReliabilityTriageReport(
        report_id="rel-001",
        generated_at_utc=now,
        affected_services=[ObservatoryService.STARLIGHT_CHECKOUT],
        affected_regions=[ObservatoryRegion.SKY_WEST1],
        overall_severity=SeverityLevel.HIGH,
        executive_summary="starlight-checkout in sky-west1 is burning SLO budget at 15.2x.",
        health_snapshots=[health],
        slo_burn_reports=[slo],
        active_signals=[signal],
        hypotheses=[hypothesis],
        recommended_runbook_ids=["rb-checkout-latency-01"],
    )
    cost = RegionalCostBreakdown(
        service=ObservatoryService.STARLIGHT_CHECKOUT,
        region=ObservatoryRegion.SKY_WEST1,
        period_label="2026-12-MTD",
        compute_usd=4200.0,
        storage_usd=850.0,
        network_egress_usd=610.0,
        observability_usd=340.0,
        total_usd=6000.0,
        budget_cap_usd=18500.0,
        utilization_pct=32.43,
    )
    anomaly = CostAnomalyFinding(
        anomaly_id="anom-001",
        service=ObservatoryService.AURORA_STREAM,
        region=ObservatoryRegion.AETHER_CENTRAL1,
        severity=SeverityLevel.MEDIUM,
        baseline_daily_usd=310.0,
        observed_daily_usd=496.0,
        delta_pct=60.0,
        likely_driver="Uncompacted synthetic telemetry partitions in aurora-stream.",
        detected_at_utc=now,
    )
    rec = RightsizingRecommendation(
        recommendation_id="rec-001",
        service=ObservatoryService.PHOENIX_CACHE,
        region=ObservatoryRegion.SKY_EAST4,
        action_summary="Rightsize idle phoenix-cache standby shard from 4 to 2 replicas.",
        estimated_monthly_savings_usd=380.0,
        reliability_risk="low",
        requires_human_approval=True,
        dry_run_command_preview="cloudspire-ctl --dry-run scale phoenix-cache --region sky-east4 --replicas 2",
    )
    finops = FinOpsAuditReport(
        report_id="fin-001",
        generated_at_utc=now,
        observatory_window=TelemetryWindow(
            start_utc=now - timedelta(hours=24),
            end_utc=now,
            window_label="last_24h",
        ),
        total_spend_usd=6000.0,
        total_budget_usd=18500.0,
        cost_breakdowns=[cost],
        anomalies=[anomaly],
        recommendations=[rec],
        executive_summary="Spend remains within cap, with one moderate anomaly in aurora-stream.",
    )
    proposal = RemediationProposal(
        proposal_id="prop-101",
        action_type=ActionType.SCALE_REPLICAS,
        target_service=ObservatoryService.STARLIGHT_CHECKOUT,
        target_region=ObservatoryRegion.SKY_WEST1,
        rationale="Add +2 replicas in sky-west1 to absorb synthetic traffic crest.",
        estimated_monthly_cost_delta_usd=290.0,
        replica_delta=2,
        rollback_plan="Revert starlight-checkout replicas from 8 back to 6 in sky-west1.",
        dry_run_only=False,
        requested_by_agent="reliability_observatory_agent",
        created_at_utc=now,
    )
    policy = PolicyEvaluationResult(
        proposal_id="prop-101",
        constitution_version="1.0.0",
        autonomy_tier=AutonomyTier.TIER_2_HUMAN_GATED,
        verdict=GovernanceVerdict.REQUIRE_HUMAN_APPROVAL,
        requires_human_approval=True,
        matched_rules=[
            PolicyRuleMatch(
                rule_id="ART-04-HITL",
                title="Tier 2 Human-in-the-Loop Gate",
                triggered=True,
                verdict=GovernanceVerdict.REQUIRE_HUMAN_APPROVAL,
                explanation="Requires human operator approval before scaling.",
            )
        ],
        denial_reasons=[],
        evaluated_at_utc=now,
    )
    return StewardBriefing(
        briefing_id="brief-001",
        concierge_greeting="Starlit greetings from The Grand Cloudspire Observatory!",
        summary="starlight-checkout is experiencing elevated p99 latency in sky-west1 while FinOps spend stays healthy.",
        severity=SeverityLevel.HIGH,
        reliability_report=reliability,
        finops_report=finops,
        proposals=[proposal],
        policy_evaluations=[policy],
        citations=[citation],
        next_steps=["Approve or reject proposal prop-101 to scale starlight-checkout by +2 replicas."],
        generated_at_utc=now,
    )


@pytest.mark.schema
def test_all_exported_json_schemas_are_valid_draft_2020_12_and_in_sync() -> None:
    assert verify_exported_schemas(SCHEMAS_DIR) == []
    index_data = json.loads((SCHEMAS_DIR / "index.json").read_text(encoding="utf-8"))
    assert index_data["schema_count"] == len(SCHEMA_REGISTRY)

    for schema_name in SCHEMA_REGISTRY:
        schema_doc = json.loads(
            (SCHEMAS_DIR / f"{schema_name}.schema.json").read_text(encoding="utf-8")
        )
        jsonschema.Draft202012Validator.check_schema(schema_doc)
        assert schema_doc == build_json_schema(schema_name)


@pytest.mark.schema
def test_sample_models_validate_against_exported_json_schemas() -> None:
    now = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)
    briefing = _sample_briefing()
    briefing_schema = json.loads(
        (SCHEMAS_DIR / "steward_briefing.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(instance=briefing.model_dump(mode="json"), schema=briefing_schema)

    constitution_schema = json.loads(
        (SCHEMAS_DIR / "steward_constitution.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(
        instance=DEFAULT_CONSTITUTION.model_dump(mode="json"),
        schema=constitution_schema,
    )

    request_model = StewardRequest(
        request_id="req-001",
        session_id="sess-001",
        user_prompt="Check starlight-checkout SLO burn in sky-west1.",
        focus_services=[ObservatoryService.STARLIGHT_CHECKOUT],
        focus_regions=[ObservatoryRegion.SKY_WEST1],
        submitted_at_utc=now,
    )
    approval = HumanApprovalRecord(
        approval_id="appr-001",
        proposal_id="prop-101",
        approver_handle="steward-oncall-lead",
        decision="approved",
        comment="Approved +2 replicas during meteor traffic spike.",
        decided_at_utc=now,
    )
    receipt = RemediationExecutionReceipt(
        receipt_id="rcpt-001",
        proposal_id="prop-101",
        action_type=ActionType.SCALE_REPLICAS,
        target_service=ObservatoryService.STARLIGHT_CHECKOUT,
        target_region=ObservatoryRegion.SKY_WEST1,
        execution_mode="synthetic_applied",
        policy_verdict=GovernanceVerdict.REQUIRE_HUMAN_APPROVAL,
        approval_id=approval.approval_id,
        outcome_summary="Synthetic replica count updated from 6 to 8.",
        executed_at_utc=now,
    )
    audit = AuditLogEnvelope(
        event_id="evt-001",
        trace_id="trace-001",
        agent_name="starlight_steward",
        action="scale_replicas",
        verdict=GovernanceVerdict.REQUIRE_HUMAN_APPROVAL,
        target_service=ObservatoryService.STARLIGHT_CHECKOUT,
        target_region=ObservatoryRegion.SKY_WEST1,
        timestamp_utc=now,
        metadata={"replica_delta": 2, "dry_run": False},
    )

    for name, instance in (
        ("steward_request", request_model),
        ("human_approval_record", approval),
        ("remediation_execution_receipt", receipt),
        ("audit_log_envelope", audit),
    ):
        schema_doc = json.loads((SCHEMAS_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=instance.model_dump(mode="json"), schema=schema_doc)


@pytest.mark.unit
def test_schema_invariants_reject_invalid_payloads() -> None:
    now = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)

    # p99 < p95 must fail
    with pytest.raises(ValidationError, match="p99_latency_ms"):
        ServiceHealthSnapshot(
            service=ObservatoryService.NEBULA_AUTH,
            region=ObservatoryRegion.SKY_EAST4,
            availability_pct=99.99,
            p95_latency_ms=120.0,
            p99_latency_ms=90.0,
            error_rate_pct=0.01,
            active_replicas=4,
            saturation_cpu_pct=35.0,
            status="nominal",
            sampled_at_utc=now,
        )

    # Reversed TelemetryWindow must fail
    with pytest.raises(ValidationError, match="end_utc"):
        TelemetryWindow(start_utc=now, end_utc=now, window_label="empty")

    # Unreconciled RegionalCostBreakdown must fail
    with pytest.raises(ValidationError, match="reconcile"):
        RegionalCostBreakdown(
            service=ObservatoryService.MOONBEAM_LEDGER,
            region=ObservatoryRegion.AETHER_CENTRAL1,
            period_label="2026-12-MTD",
            compute_usd=100.0,
            storage_usd=50.0,
            network_egress_usd=25.0,
            observability_usd=25.0,
            total_usd=999.0,
            budget_cap_usd=24000.0,
            utilization_pct=4.16,
        )

    # Extra unknown field must fail (extra="forbid")
    with pytest.raises(ValidationError):
        TelemetryWindow.model_validate(
            {
                "start_utc": now - timedelta(hours=1),
                "end_utc": now,
                "window_label": "1h",
                "rogue_field": True,
            }
        )


@pytest.mark.unit
def test_dual_lockfiles_exist_and_cover_core_dependencies() -> None:
    uv_lock = REPO_ROOT / "uv.lock"
    req_txt = REPO_ROOT / "requirements.txt"
    assert uv_lock.exists() and uv_lock.stat().st_size > 1000
    assert req_txt.exists() and req_txt.stat().st_size > 500

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    req_text = req_txt.read_text(encoding="utf-8").lower()
    for dep in pyproject["project"]["dependencies"]:
        pkg_name = dep.split("[")[0].split(">=")[0].split("==")[0].split("<")[0].strip().lower()
        assert f"{pkg_name}==" in req_text, f"Core dependency {pkg_name!r} missing from requirements.txt"


@pytest.mark.schema
def test_models_module_strict_tool_io_and_governance_schemas() -> None:
    now = datetime(2026, 12, 10, 19, 20, tzinfo=UTC)

    health_in = ServiceHealthInput(service="starlight-checkout", region="sky-west1", window="1h")
    health_out = ServiceHealthOutput(
        service="starlight-checkout",
        region="sky-west1",
        window="1h",
        status="degraded",
        availability_pct=99.81,
        p50_latency_ms=85.0,
        p95_latency_ms=240.0,
        p99_latency_ms=420.0,
        error_rate_pct=0.45,
        requests_per_second=1420.5,
        active_replicas=6,
        cpu_utilization_pct=83.2,
        memory_utilization_pct=68.4,
        source_id="metric:starlight-checkout:sky-west1:golden_1h",
        sampled_at_utc=now,
    )
    slo_in = SloBurnInput(service="starlight-checkout", region="sky-west1")
    slo_out = SloBurnOutput(
        service="starlight-checkout",
        region="sky-west1",
        slo_target_pct=99.95,
        error_budget_remaining_pct=61.0,
        burn_rate_1h=15.1,
        burn_rate_6h=4.3,
        burn_rate_24h=1.9,
        projected_exhaustion_hours=17.2,
        alert_state="fast_burn_warning",
        source_id="slo:starlight-checkout:sky-west1:rolling_30d",
        evaluated_at_utc=now,
    )
    signals_in = IncidentSignalsInput(service="starlight-checkout", region="sky-west1")
    signals_out = IncidentSignalsOutput(
        total_count=1,
        signals=[
            IncidentSignalItem(
                signal_id="sig-checkout-01",
                service="starlight-checkout",
                region="sky-west1",
                severity="high",
                title="Elevated p99 latency in sky-west1",
                symptom="Cache eviction cascade increased checkout retry amplification.",
                trace_sample_id="trc-sky-west1-9921",
                detected_at_utc=now,
            )
        ],
        queried_at_utc=now,
    )
    cost_in = CostLedgerInput(service="starlight-checkout", region="sky-west1")
    cost_out = CostLedgerOutput(
        service="starlight-checkout",
        region="sky-west1",
        period_label="2026-12-MTD",
        compute_usd=4200.0,
        storage_usd=850.0,
        network_egress_usd=610.0,
        observability_usd=340.0,
        total_usd=6000.0,
        budget_cap_usd=18500.0,
        budget_utilization_pct=32.43,
        source_id="ledger:starlight-checkout:sky-west1:2026_12_mtd",
        sampled_at_utc=now,
    )
    anom_in = CostAnomalyInput(service="aurora-stream", region="aether-central1")
    anom_out = CostAnomalyOutput(
        anomaly_id="anom-aurora-01",
        service="aurora-stream",
        region="aether-central1",
        severity="medium",
        baseline_daily_usd=310.0,
        observed_daily_usd=496.0,
        delta_pct=60.0,
        likely_driver="Uncompacted synthetic telemetry partitions.",
        source_id="ledger:aurora-stream:aether-central1:daily_anom",
        detected_at_utc=now,
    )
    sim_in = RightsizingSimulationInput(
        service="phoenix-cache",
        region="sky-east4",
        target_replicas=2,
    )
    sim_out = RightsizingSimulationOutput(
        simulation_id="sim-cache-01",
        service="phoenix-cache",
        region="sky-east4",
        current_replicas=4,
        proposed_replicas=2,
        estimated_monthly_cost_delta_usd=-380.0,
        projected_cpu_utilization_pct=52.0,
        reliability_risk="low",
        requires_wax_seal_approval=True,
        dry_run_command_preview="cloudspire-ctl --dry-run scale phoenix-cache --region sky-east4 --replicas 2",
        simulated_at_utc=now,
    )
    rb_in = RunbookSearchInput(query="checkout cache eviction p99", service="starlight-checkout")
    rb_out = RunbookSearchOutput(
        query="checkout cache eviction p99",
        grounding_backend="local_synthetic_index",
        matches=[
            RunbookMatch(
                runbook_id="rb-checkout-latency-01",
                service="starlight-checkout",
                title="Starlight Checkout p99 Surge & Cache Eviction Mitigation",
                relevance_score=0.94,
                summary="Mitigates checkout latency surges caused by upstream phoenix-cache evictions.",
                safe_mitigation_steps=[
                    "Verify phoenix-cache hit ratio in sky-west1.",
                    "Propose +2 starlight-checkout replicas with Wax-Seal approval.",
                ],
            )
        ],
    )
    rca_in = RootCauseAnalysisInput(
        incident_summary="starlight-checkout p99 surge correlated with phoenix-cache evictions.",
        services=["starlight-checkout", "phoenix-cache"],
        regions=["sky-west1"],
        evidence_source_ids=[health_out.source_id, slo_out.source_id],
    )
    rca_out = RootCauseAnalysisOutput(
        analysis_id="rca-checkout-01",
        blast_radius_services=["starlight-checkout", "phoenix-cache"],
        hypotheses=[
            RootCauseHypothesisEntry(
                hypothesis_id="hyp-cache-evict-01",
                summary="phoenix-cache shard saturation triggered retry amplification in starlight-checkout.",
                confidence=0.86,
                supporting_source_ids=[health_out.source_id, slo_out.source_id],
                disconfirming_checks=["Check whether phoenix-cache hit ratio remained >= 98%."],
            )
        ],
        recommended_runbook_ids=["rb-checkout-latency-01"],
        analyzed_at_utc=now,
    )
    pol_in = PolicyCheckInput(
        proposal_id="prop-scale-01",
        action="scale_replicas",
        service="starlight-checkout",
        region="sky-west1",
        replica_delta=2,
        estimated_monthly_cost_delta_usd=290.0,
        rollback_plan="Scale starlight-checkout back down by 2 replicas in sky-west1.",
        dry_run=False,
    )
    pol_out = PolicyCheckOutput(
        proposal_id="prop-scale-01",
        autonomy_tier="tier_2_human_gated",
        verdict="require_human_approval",
        requires_wax_seal_approval=True,
        triggered_articles=["ART-04", "ART-05"],
        denial_reasons=[],
        evaluated_at_utc=now,
    )
    rem_in = RemediationActionInput(
        proposal_id="prop-scale-01",
        action="shift_regional_traffic",
        service="starlight-checkout",
        region="sky-west1",
        failover_target_region="sky-east4",
        replica_delta=0,
        estimated_monthly_cost_delta_usd=180.0,
        rollback_plan="Restore 100% traffic weight to sky-west1 once latency stabilizes.",
        dry_run=True,
    )
    rem_out = RemediationActionOutput(
        receipt_id="rcpt-shift-01",
        proposal_id="prop-scale-01",
        action="shift_regional_traffic",
        service="starlight-checkout",
        region="sky-west1",
        execution_mode="dry_run",
        policy_verdict="require_human_approval",
        before_state={"sky-west1_weight_pct": 100},
        after_state={"sky-west1_weight_pct": 50, "sky-east4_weight_pct": 50},
        summary="Dry-run traffic shift simulated cleanly; awaiting Wax-Seal approval.",
        executed_at_utc=now,
    )
    envelope = ToolRecoveryEnvelope(
        envelope_id="rec-health-01",
        tool_name="get_service_health",
        status="recovered",
        attempt_number=2,
        max_attempts=3,
        error_code="TRANSIENT_TIMEOUT",
        error_message="First synthetic watchtower probe timed out; retry succeeded.",
        reflection_hint="Retry with explicit 1h window.",
        fallback_used=False,
        payload={"availability_pct": 99.81},
        recorded_at_utc=now,
    )
    critique = CritiqueVerdict(
        verdict_id="crt-brief-01",
        decision="PASS",
        overall_score=0.98,
        domain_containment_ok=True,
        evidence_grounding_ok=True,
        wax_seal_compliance_ok=True,
        zero_pii_ok=True,
        output_contract_ok=True,
        violated_articles=[],
        defects=[],
        revision_instructions="",
        reviewed_at_utc=now,
    )
    intent = IntentRecord(
        intent_id="int-turn-01",
        session_id="sess-observatory-01",
        primary_domain="multi_domain",
        target_services=["starlight-checkout"],
        target_regions=["sky-west1"],
        selected_specialists=["telemetry_scout", "finops_alchemist", "root_cause_architect"],
        autonomy_tier="tier_2_human_gated",
        requires_wax_seal=True,
        confidence=0.95,
        summary="Investigate starlight-checkout latency in sky-west1 and estimate scaling cost.",
        recorded_at_utc=now,
    )
    outcome = OutcomeRecord(
        outcome_id="out-turn-01",
        intent_id="int-turn-01",
        session_id="sess-observatory-01",
        status="awaiting_wax_seal",
        executing_agents=["telemetry_scout", "finops_alchemist", "observatory_scribe"],
        tools_invoked=["get_service_health", "get_slo_burn", "get_cost_ledger"],
        policy_verdict="require_human_approval",
        wax_seal_approved=None,
        estimated_monthly_cost_delta_usd=290.0,
        critique_decision="PASS",
        citation_ids=[health_out.source_id, slo_out.source_id, cost_out.source_id],
        duration_ms=412.5,
        summary="Triage complete; proposal prop-scale-01 paused for Wax-Seal approval.",
        recorded_at_utc=now,
    )
    briefing = ExecutiveBriefing(
        briefing_id="brf-observatory-01",
        greeting="Starlit greetings from The Grand Cloudspire Observatory!",
        headline="starlight-checkout fast-burn in sky-west1; FinOps within cap",
        severity="high",
        affected_services=["starlight-checkout"],
        affected_regions=["sky-west1"],
        executive_summary="starlight-checkout is burning error budget at 15.1x in sky-west1 while monthly spend sits at 32.43% of budget cap.",
        reliability_highlights=[health_out],
        slo_highlights=[slo_out],
        finops_highlights=[cost_out],
        anomalies=[anom_out],
        rightsizing_options=[sim_out],
        root_cause_analysis=rca_out,
        pending_wax_seal_actions=[pol_out],
        citations=[health_out.source_id, slo_out.source_id, cost_out.source_id],
        next_steps=["Review and approve Wax-Seal proposal prop-scale-01 (+2 replicas, +$290/mo)."],
        critique_verdict=critique,
        generated_at_utc=now,
    )

    instances = {
        "service_health_input": health_in,
        "service_health_output": health_out,
        "slo_burn_input": slo_in,
        "slo_burn_output": slo_out,
        "incident_signals_input": signals_in,
        "incident_signals_output": signals_out,
        "cost_ledger_input": cost_in,
        "cost_ledger_output": cost_out,
        "cost_anomaly_input": anom_in,
        "cost_anomaly_output": anom_out,
        "rightsizing_simulation_input": sim_in,
        "rightsizing_simulation_output": sim_out,
        "runbook_search_input": rb_in,
        "runbook_search_output": rb_out,
        "root_cause_analysis_input": rca_in,
        "root_cause_analysis_output": rca_out,
        "policy_check_input": pol_in,
        "policy_check_output": pol_out,
        "remediation_action_input": rem_in,
        "remediation_action_output": rem_out,
        "tool_recovery_envelope": envelope,
        "critique_verdict": critique,
        "intent_record": intent,
        "outcome_record": outcome,
        "executive_briefing": briefing,
    }

    for schema_name, model_instance in instances.items():
        schema_doc = json.loads((SCHEMAS_DIR / f"{schema_name}.schema.json").read_text(encoding="utf-8"))
        assert schema_doc.get("additionalProperties") is False, f"{schema_name} must forbid extra fields"
        jsonschema.validate(instance=model_instance.model_dump(mode="json"), schema=schema_doc)


@pytest.mark.unit
def test_strict_models_reject_invalid_bounds_and_invariants() -> None:
    now = datetime(2026, 12, 10, 19, 20, tzinfo=UTC)

    # ToolRecoveryEnvelope: attempt_number > max_attempts
    with pytest.raises(ValidationError, match="attempt_number"):
        ToolRecoveryEnvelope(
            envelope_id="rec-bad-01",
            tool_name="get_service_health",
            status="ok",
            attempt_number=4,
            max_attempts=3,
            recorded_at_utc=now,
        )

    # ToolRecoveryEnvelope: retryable_error without error_code
    with pytest.raises(ValidationError, match="error_code"):
        ToolRecoveryEnvelope(
            envelope_id="rec-bad-02",
            tool_name="get_service_health",
            status="retryable_error",
            attempt_number=1,
            max_attempts=3,
            recorded_at_utc=now,
        )

    # CritiqueVerdict: PASS with defects rejected
    with pytest.raises(ValidationError, match="PASS"):
        CritiqueVerdict(
            verdict_id="crt-bad-01",
            decision="PASS",
            overall_score=0.8,
            domain_containment_ok=True,
            evidence_grounding_ok=True,
            wax_seal_compliance_ok=True,
            zero_pii_ok=True,
            output_contract_ok=True,
            defects=["Fabricated latency"],
            reviewed_at_utc=now,
        )

    # CritiqueVerdict: REVISE without defects rejected
    with pytest.raises(ValidationError, match="at least one defect"):
        CritiqueVerdict(
            verdict_id="crt-bad-02",
            decision="REVISE",
            overall_score=0.5,
            domain_containment_ok=True,
            evidence_grounding_ok=False,
            wax_seal_compliance_ok=True,
            zero_pii_ok=True,
            output_contract_ok=True,
            defects=[],
            reviewed_at_utc=now,
        )

    # RemediationActionInput: failover to identical region rejected
    with pytest.raises(ValidationError, match="must differ"):
        RemediationActionInput(
            proposal_id="prop-bad-01",
            action="shift_regional_traffic",
            service="starlight-checkout",
            region="sky-west1",
            failover_target_region="sky-west1",
            rollback_plan="Restore traffic weight to sky-west1 immediately.",
        )

    # Extra field rejected on ServiceHealthInput
    with pytest.raises(ValidationError):
        ServiceHealthInput.model_validate(
            {"service": "starlight-checkout", "region": "sky-west1", "injected": True}
        )
