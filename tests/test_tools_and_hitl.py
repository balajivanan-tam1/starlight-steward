"""Unit & ADK integration tests for the 7 Observatory Tools, Tool Excellence, Guided Errors, and Dual HITL."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.sessions import InMemorySessionService
from google.adk.tools.tool_confirmation import ToolConfirmation
from google.adk.tools.tool_context import ToolContext
from google.adk.tools.vertex_ai_search_tool import VertexAiSearchTool

from starlight_steward.config.settings import Settings
from starlight_steward.domain.observatory_data import reset_observatory_state
from starlight_steward.schemas.models import (
    CommitBudgetReallocationOutput,
    DiagnoseLatencyAnomalyOutput,
    DraftExecutiveBriefingOutput,
    EmergencyTrafficFailoverOutput,
    InspectTelemetryOutput,
    RetrieveRunbooksOutput,
    RunbookMatch,
    ServiceNameLiteral,
    SimulateRightsizingOutput,
    ToolRecoveryEnvelope,
)
from starlight_steward.tools import (
    ALL_OBSERVATORY_TOOLS,
    OBSERVATORY_TOOL_NAMES,
    build_optional_vertex_search_tool,
    commit_capacity_budget_reallocation,
    commit_capacity_budget_reallocation_tool,
    diagnose_service_latency_anomaly,
    draft_executive_observatory_briefing,
    execute_emergency_traffic_failover,
    execute_emergency_traffic_failover_tool,
    get_tools_for_specialist,
    inspect_constellation_service_telemetry,
    register_runbook_store_hook,
    reset_runbook_store_hook,
    retrieve_historical_incident_runbooks,
    simulate_capacity_rightsizing_savings,
)

SCHEMAS_DIR = Path(__file__).resolve().parent.parent / "schemas"


async def _make_tool_context(
    *,
    function_call_id: str = "fc-obs-1",
    tool_confirmation: ToolConfirmation | None = None,
) -> ToolContext:
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="starlight_steward",
        user_id="observatory-operator",
    )
    agent = LlmAgent(name="test_steward", model="gemini-3.8-flash")
    inv_ctx = InvocationContext(
        invocation_id="inv-test-01",
        agent=agent,
        session=session,
        session_service=session_service,
    )
    return ToolContext(
        inv_ctx,
        function_call_id=function_call_id,
        tool_confirmation=tool_confirmation,
    )


def _assert_guided_error(
    raw_result: dict[str, Any],
    *,
    expected_code: str,
) -> ToolRecoveryEnvelope:
    env = ToolRecoveryEnvelope.model_validate(raw_result)
    assert env.status == "error"
    assert env.error_code == expected_code
    assert env.diagnosis and len(env.diagnosis) >= 10
    assert env.recovery_instructions and len(env.recovery_instructions) >= 10
    assert isinstance(env.valid_options, dict) and len(env.valid_options) >= 1
    assert env.suggested_next_tool in OBSERVATORY_TOOL_NAMES
    schema_doc = json.loads(
        (SCHEMAS_DIR / "tool_recovery_envelope.schema.json").read_text(encoding="utf-8")
    )
    jsonschema.validate(instance=raw_result, schema=schema_doc)
    return env


class _CustomSemanticHook:
    @property
    def backend_name(self) -> str:
        return "vertex_ai_search"

    def query_runbooks(
        self,
        symptom_query: str,
        *,
        service_name: ServiceNameLiteral | None = None,
        top_k: int = 3,
    ) -> list[RunbookMatch]:
        _ = (symptom_query, top_k)
        return [
            RunbookMatch(
                runbook_id="rb-semantic-hook-99",
                service=service_name or "starlight-checkout",
                title="Semantic Store Hook Match for Eviction Storm",
                relevance_score=0.99,
                summary="Returned by custom persistent semantic runbook store hook.",
                safe_mitigation_steps=["Verify hook integration and run dry-run preview."],
            )
        ]


@pytest.mark.unit
def test_seven_tools_docstrings_excellence_and_adk_declarations() -> None:
    expected_names = (
        "inspect_constellation_service_telemetry",
        "diagnose_service_latency_anomaly",
        "simulate_capacity_rightsizing_savings",
        "retrieve_historical_incident_runbooks",
        "execute_emergency_traffic_failover",
        "commit_capacity_budget_reallocation",
        "draft_executive_observatory_briefing",
    )
    assert len(ALL_OBSERVATORY_TOOLS) == 7
    assert expected_names == OBSERVATORY_TOOL_NAMES

    required_sections = (
        "Purpose:",
        "When to use:",
        "When NOT to use:",
        "Args:",
        "Returns:",
        "Error/Recovery:",
        "Example:",
    )

    for tool in ALL_OBSERVATORY_TOOLS:
        decl = tool._get_declaration()
        assert decl is not None
        description = decl.description or ""
        for section in required_sections:
            assert section in description, f"Tool {tool.name} docstring missing {section!r}"
        schema = decl.parameters_json_schema
        assert isinstance(schema, dict)
        assert "tool_context" not in schema.get("properties", {})

    # Specialist least-privilege assignments
    assert len(get_tools_for_specialist("telemetry_scout")) == 2
    assert len(get_tools_for_specialist("finops_alchemist")) == 1
    assert len(get_tools_for_specialist("root_cause_architect")) == 2
    assert len(get_tools_for_specialist("remediation_executor")) == 2
    assert len(get_tools_for_specialist("observatory_scribe")) == 2
    assert get_tools_for_specialist("archmage_critic") == []

    # Optional VertexAiSearchTool attaches cleanly when datastore ID is configured
    assert build_optional_vertex_search_tool(Settings(_env_file=None)) is None
    with_vertex = Settings(
        _env_file=None,
        VERTEX_SEARCH_DATASTORE_ID="projects/cloudspire-demo/locations/global/collections/default_collection/dataStores/runbooks",
    )
    rca_tools = get_tools_for_specialist("root_cause_architect", settings=with_vertex)
    assert any(isinstance(t, VertexAiSearchTool) for t in rca_tools)

    with pytest.raises(KeyError, match="Unknown specialist"):
        get_tools_for_specialist("unknown_agent")


@pytest.mark.unit
async def test_diagnostics_finops_runbooks_and_briefing_outputs_validate_against_json_schemas() -> (
    None
):
    reset_observatory_state()
    reset_runbook_store_hook()
    ctx = await _make_tool_context()

    # 1. inspect_constellation_service_telemetry
    tel_raw = inspect_constellation_service_telemetry(
        service_name="starlight-checkout",
        region="sky-west1",
        window_minutes=60,
        tool_context=ctx,
    )
    tel_out = InspectTelemetryOutput.model_validate(tel_raw)
    assert tel_out.telemetry.p99_latency_ms == 1420.0
    assert tel_out.slo_budget.alert_state == "fast_burn_warning"
    assert len(ctx.state["observed_citations"]) >= 2
    jsonschema.validate(
        instance=tel_raw,
        schema=json.loads((SCHEMAS_DIR / "inspect_telemetry_output.schema.json").read_text()),
    )

    # 2. diagnose_service_latency_anomaly
    diag_raw = diagnose_service_latency_anomaly(
        service_name="starlight-checkout",
        region="sky-west1",
        sensitivity_tier="standard",
        tool_context=ctx,
    )
    diag_out = DiagnoseLatencyAnomalyOutput.model_validate(diag_raw)
    assert diag_out.anomaly_detected is True
    assert diag_out.severity == "critical"
    assert diag_out.observed_p99_ms == 1420.0
    assert "phoenix-cache" in diag_out.blast_radius_services
    assert any(d.upstream_service == "phoenix-cache" for d in diag_out.upstream_drivers)
    assert "sky-east4" in diag_out.healthy_failover_candidates
    jsonschema.validate(
        instance=diag_raw,
        schema=json.loads(
            (SCHEMAS_DIR / "diagnose_latency_anomaly_output.schema.json").read_text()
        ),
    )

    # 3. simulate_capacity_rightsizing_savings
    fin_raw = simulate_capacity_rightsizing_savings(
        service_name="aurora-stream",
        target_utilization_pct=65.0,
        commitment_term_months=12,
        tool_context=ctx,
    )
    fin_out = SimulateRightsizingOutput.model_validate(fin_raw)
    assert fin_out.dry_run_only is True
    assert fin_out.idle_reserved_pool_savings_monthly_usd == 14800.0
    assert fin_out.estimated_monthly_savings_usd >= 14800.0
    assert fin_out.requires_wax_seal_approval is True
    jsonschema.validate(
        instance=fin_raw,
        schema=json.loads((SCHEMAS_DIR / "simulate_rightsizing_output.schema.json").read_text()),
    )

    # 4. retrieve_historical_incident_runbooks (default + custom semantic hook)
    rb_raw = retrieve_historical_incident_runbooks(
        symptom_query="1420 p99 phoenix-cache eviction storm",
        service_name="starlight-checkout",
        top_k=3,
        tool_context=ctx,
    )
    rb_out = RetrieveRunbooksOutput.model_validate(rb_raw)
    assert rb_out.matches[0].runbook_id == "rb-checkout-cache-cascade-01"
    jsonschema.validate(
        instance=rb_raw,
        schema=json.loads((SCHEMAS_DIR / "retrieve_runbooks_output.schema.json").read_text()),
    )

    try:
        register_runbook_store_hook(_CustomSemanticHook())
        hook_raw = retrieve_historical_incident_runbooks(
            symptom_query="eviction storm",
            service_name="starlight-checkout",
            top_k=1,
        )
        hook_out = RetrieveRunbooksOutput.model_validate(hook_raw)
        assert hook_out.grounding_backend == "vertex_ai_search"
        assert hook_out.matches[0].runbook_id == "rb-semantic-hook-99"
    finally:
        reset_runbook_store_hook()

    # 5. draft_executive_observatory_briefing
    brief_raw = draft_executive_observatory_briefing(
        incident_title="starlight-checkout 1,420ms p99 surge & aurora-stream $14.8k/mo waste",
        impacted_services=["starlight-checkout", "phoenix-cache", "aurora-stream"],
        root_cause_summary=(
            "phoenix-cache shard eviction storm in sky-west1 drove starlight-checkout p99 "
            "to 1,420ms while aurora-stream holds $14,800/mo in idle reserved crystals."
        ),
        recommended_actions=[
            "Approve Wax-Seal failover shifting 50% starlight-checkout traffic to sky-east4.",
            "Approve Wax-Seal FinOps reallocation reclaiming $14,800/mo on aurora-stream.",
        ],
        estimated_savings_usd=14800.0,
        audience="executive",
        tool_context=ctx,
    )
    brief_out = DraftExecutiveBriefingOutput.model_validate(brief_raw)
    assert brief_out.briefing.severity == "critical"
    assert "$14,800.00/mo" in brief_out.markdown_report
    assert "latest_executive_briefing" in ctx.state
    jsonschema.validate(
        instance=brief_raw,
        schema=json.loads(
            (SCHEMAS_DIR / "draft_executive_briefing_output.schema.json").read_text()
        ),
    )


@pytest.mark.unit
def test_guided_error_handling_all_failure_modes_never_crash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = reset_observatory_state()

    # 1. Unknown external service -> UNKNOWN_OBSERVATORY_SERVICE
    env_svc = _assert_guided_error(
        inspect_constellation_service_telemetry(service_name="external-billing", region="sky-west1"),
        expected_code="UNKNOWN_OBSERVATORY_SERVICE",
    )
    assert "starlight-checkout" in env_svc.valid_options["valid_services"]

    # 2. Unknown external region -> UNKNOWN_OBSERVATORY_REGION
    env_reg = _assert_guided_error(
        diagnose_service_latency_anomaly(service_name="nebula-auth", region="us-east-1"),
        expected_code="UNKNOWN_OBSERVATORY_REGION",
    )
    assert "sky-west1" in env_reg.valid_options["valid_regions"]

    # 3. Identical source_region == target_region -> IDENTICAL_FAILOVER_REGIONS
    env_same = _assert_guided_error(
        execute_emergency_traffic_failover(
            service_name="starlight-checkout",
            source_region="sky-west1",
            target_region="sky-west1",
            traffic_shift_pct=50,
            rationale="Attempted failover into the exact same degraded region.",
        ),
        expected_code="IDENTICAL_FAILOVER_REGIONS",
    )
    assert env_same.suggested_next_tool == "diagnose_service_latency_anomaly"

    # 4. Out-of-range inputs across tools -> OUT_OF_RANGE_INPUT (including negative & >100% traffic shift)
    _assert_guided_error(
        execute_emergency_traffic_failover(
            service_name="starlight-checkout",
            source_region="sky-west1",
            target_region="sky-east4",
            traffic_shift_pct=-15,
            rationale="Negative traffic shift percentage must be rejected cleanly.",
        ),
        expected_code="OUT_OF_RANGE_INPUT",
    )
    _assert_guided_error(
        execute_emergency_traffic_failover(
            service_name="starlight-checkout",
            source_region="sky-west1",
            target_region="sky-east4",
            traffic_shift_pct=150,
            rationale="Over-100% traffic shift percentage must be rejected cleanly.",
        ),
        expected_code="OUT_OF_RANGE_INPUT",
    )
    _assert_guided_error(
        inspect_constellation_service_telemetry(
            service_name="starlight-checkout",
            region="sky-west1",
            window_minutes=1,
        ),
        expected_code="OUT_OF_RANGE_INPUT",
    )
    _assert_guided_error(
        simulate_capacity_rightsizing_savings(
            service_name="aurora-stream",
            target_utilization_pct=95.0,
            commitment_term_months=12,
        ),
        expected_code="OUT_OF_RANGE_INPUT",
    )
    _assert_guided_error(
        commit_capacity_budget_reallocation(
            service_name="aurora-stream",
            monthly_delta_usd=0.0,
            justification="Zero-dollar reallocation must be rejected cleanly.",
        ),
        expected_code="OUT_OF_RANGE_INPUT",
    )

    # 5. Transient watchtower fault -> TRANSIENT_WATCHTOWER_TIMEOUT, then clean recovery
    store.inject_transient_fault("inspect_constellation_service_telemetry", count=1)
    _assert_guided_error(
        inspect_constellation_service_telemetry(service_name="nebula-auth", region="sky-east4"),
        expected_code="TRANSIENT_WATCHTOWER_TIMEOUT",
    )
    recovered = InspectTelemetryOutput.model_validate(
        inspect_constellation_service_telemetry(service_name="nebula-auth", region="sky-east4")
    )
    assert recovered.status == "ok"

    # 6. No matching runbook -> NO_RUNBOOK_MATCH
    _assert_guided_error(
        retrieve_historical_incident_runbooks(symptom_query="unrelated submarine pasta"),
        expected_code="NO_RUNBOOK_MATCH",
    )

    # 7. Unexpected internal exception -> UNEXPECTED_TOOL_ERROR (never crashes!)
    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("simulated synthetic telemetry store crash")

    monkeypatch.setattr(store, "get_service_health", _boom)
    _assert_guided_error(
        inspect_constellation_service_telemetry(service_name="nebula-auth", region="sky-east4"),
        expected_code="UNEXPECTED_TOOL_ERROR",
    )


@pytest.mark.unit
async def test_dynamic_hitl_gate_on_execute_emergency_traffic_failover() -> None:
    store = reset_observatory_state()
    failover_schema = json.loads(
        (SCHEMAS_DIR / "emergency_traffic_failover_output.schema.json").read_text()
    )

    # Case A: Tier-0 service triggers Dynamic HITL -> status="awaiting_human_confirmation"
    ctx_pause = await _make_tool_context(function_call_id="fc-dyn-pause")
    pause_raw = await execute_emergency_traffic_failover_tool.run_async(
        args={
            "service_name": "starlight-checkout",
            "source_region": "sky-west1",
            "target_region": "sky-east4",
            "traffic_shift_pct": 50,
            "rationale": "Relieve 1,420ms p99 latency spike driven by phoenix-cache eviction storm.",
        },
        tool_context=ctx_pause,
    )
    pause_out = EmergencyTrafficFailoverOutput.model_validate(pause_raw)
    jsonschema.validate(instance=pause_raw, schema=failover_schema)
    assert pause_out.status == "awaiting_human_confirmation"
    assert pause_out.wax_seal_required is True
    assert pause_out.hint is not None and pause_out.hint.startswith("WAX SEAL REQUIRED:")
    assert "fc-dyn-pause" in ctx_pause.actions.requested_tool_confirmations
    req_conf = ctx_pause.actions.requested_tool_confirmations["fc-dyn-pause"]
    assert isinstance(req_conf.payload, dict)
    assert req_conf.payload["wax_seal_gate"] == "dynamic_emergency_failover"
    assert req_conf.payload["service_name"] == "starlight-checkout"
    assert req_conf.payload["source_region"] == "sky-west1"
    assert req_conf.payload["target_region"] == "sky-east4"
    assert req_conf.payload["traffic_shift_pct"] == 50
    assert req_conf.payload["is_tier_0_service"] is True
    assert "before_state" in req_conf.payload
    assert "projected_after_state" in req_conf.payload
    assert "rollback_plan" in req_conf.payload
    assert ctx_pause.actions.skip_summarization is True
    assert store.get_service_region_state("starlight-checkout", "sky-west1").traffic_weight_pct == 100

    # Case B: Operator veto -> status="vetoed_by_operator"
    ctx_veto = await _make_tool_context(
        function_call_id="fc-dyn-veto",
        tool_confirmation=ToolConfirmation(
            confirmed=False,
            payload={
                "approver_handle": "steward-incident-commander",
                "comment": "Hold shift while cache flush completes.",
            },
        ),
    )
    veto_raw = await execute_emergency_traffic_failover_tool.run_async(
        args={
            "service_name": "starlight-checkout",
            "source_region": "sky-west1",
            "target_region": "sky-east4",
            "traffic_shift_pct": 50,
            "rationale": "Relieve 1,420ms p99 latency spike driven by phoenix-cache eviction storm.",
        },
        tool_context=ctx_veto,
    )
    veto_out = EmergencyTrafficFailoverOutput.model_validate(veto_raw)
    jsonschema.validate(instance=veto_raw, schema=failover_schema)
    assert veto_out.status == "vetoed_by_operator"
    assert veto_out.routing_mutated is False
    assert store.get_service_region_state("starlight-checkout", "sky-west1").traffic_weight_pct == 100

    # Case C: Operator approval -> status="executed" and mutates live routing
    ctx_confirm = await _make_tool_context(
        function_call_id="fc-dyn-confirm",
        tool_confirmation=ToolConfirmation(
            confirmed=True,
            payload={
                "approver_handle": "steward-incident-commander",
                "comment": "Approved 50% emergency failover to sky-east4.",
            },
        ),
    )
    exec_raw = await execute_emergency_traffic_failover_tool.run_async(
        args={
            "service_name": "starlight-checkout",
            "source_region": "sky-west1",
            "target_region": "sky-east4",
            "traffic_shift_pct": 50,
            "rationale": "Relieve 1,420ms p99 latency spike driven by phoenix-cache eviction storm.",
        },
        tool_context=ctx_confirm,
    )
    exec_out = EmergencyTrafficFailoverOutput.model_validate(exec_raw)
    jsonschema.validate(instance=exec_raw, schema=failover_schema)
    assert exec_out.status == "executed"
    assert exec_out.routing_mutated is True
    assert exec_out.wax_seal_approval_id is not None and exec_out.wax_seal_approval_id.startswith("seal-")
    assert store.get_service_region_state("starlight-checkout", "sky-west1").traffic_weight_pct == 50
    assert store.get_service_region_state("starlight-checkout", "sky-east4").traffic_weight_pct == 50
    assert store.get_service_health("starlight-checkout", "sky-west1").status == "recovering"

    # Case D: Bounded <=10% shift on non-Tier-0 service executes autonomously
    ctx_canary = await _make_tool_context(function_call_id="fc-dyn-canary")
    canary_raw = execute_emergency_traffic_failover(
        service_name="aurora-stream",
        source_region="aether-central1",
        target_region="sky-east4",
        traffic_shift_pct=10,
        rationale="Small 10% canary rebalance away from aether-central1 during maintenance.",
        tool_context=ctx_canary,
    )
    canary_out = EmergencyTrafficFailoverOutput.model_validate(canary_raw)
    assert canary_out.status == "executed"
    assert canary_out.wax_seal_required is False
    assert ctx_canary.actions.requested_tool_confirmations == {}

    # Case E: <=10% shift on Tier-0 service (moonbeam-ledger) STILL requires Dynamic HITL
    ctx_tier0_small = await _make_tool_context(function_call_id="fc-dyn-tier0-small")
    tier0_small = EmergencyTrafficFailoverOutput.model_validate(
        execute_emergency_traffic_failover(
            service_name="moonbeam-ledger",
            source_region="sky-west1",
            target_region="sky-east4",
            traffic_shift_pct=5,
            rationale="Small 5% test shift on Tier-0 moonbeam-ledger still mandates Wax-Seal.",
            tool_context=ctx_tier0_small,
        )
    )
    assert tier0_small.status == "awaiting_human_confirmation"
    assert "fc-dyn-tier0-small" in ctx_tier0_small.actions.requested_tool_confirmations

    # Case F: >10% shift on non-Tier-0 service (phoenix-cache) triggers Dynamic HITL
    ctx_core_gt10 = await _make_tool_context(function_call_id="fc-dyn-core-gt10")
    core_gt10 = EmergencyTrafficFailoverOutput.model_validate(
        execute_emergency_traffic_failover(
            service_name="phoenix-cache",
            source_region="sky-west1",
            target_region="sky-east4",
            traffic_shift_pct=25,
            rationale="Shift 25% of phoenix-cache lookups off degraded sky-west1 shard.",
            tool_context=ctx_core_gt10,
        )
    )
    assert core_gt10.status == "awaiting_human_confirmation"
    assert "fc-dyn-core-gt10" in ctx_core_gt10.actions.requested_tool_confirmations


@pytest.mark.unit
async def test_static_hitl_gate_on_commit_capacity_budget_reallocation_tool() -> None:
    store = reset_observatory_state()
    commit_schema = json.loads(
        (SCHEMAS_DIR / "commit_budget_reallocation_output.schema.json").read_text()
    )

    # 0. Verify declarative ADK require_confirmation=True configuration
    ctx_check = await _make_tool_context(function_call_id="fc-budget-check")
    assert (
        await commit_capacity_budget_reallocation_tool.check_require_confirmation(
            {
                "service_name": "aurora-stream",
                "monthly_delta_usd": -14800.0,
                "justification": "Reclaim 24 idle reserved compute crystals wasting $14,800/month.",
            },
            ctx_check,
        )
        is True
    )

    # 1. Unconfirmed call stops declaratively inside ADK FunctionTool(require_confirmation=True)
    ctx_pause = await _make_tool_context(function_call_id="fc-budget-pause")
    pause_res = await commit_capacity_budget_reallocation_tool.run_async(
        args={
            "service_name": "aurora-stream",
            "monthly_delta_usd": -14800.0,
            "justification": "Reclaim 24 idle reserved compute crystals wasting $14,800/month.",
        },
        tool_context=ctx_pause,
    )
    assert "error" in pause_res
    assert "confirmation" in pause_res["error"].lower()
    assert "fc-budget-pause" in ctx_pause.actions.requested_tool_confirmations
    assert ctx_pause.actions.skip_summarization is True
    assert store.get_reserved_capacity_pool("pool-aether-aurora-crystals").wasted_monthly_usd == 14800.0

    # 2. Rejected ToolConfirmation(confirmed=False) blocks execution declaratively
    ctx_reject = await _make_tool_context(
        function_call_id="fc-budget-reject",
        tool_confirmation=ToolConfirmation(confirmed=False),
    )
    reject_res = await commit_capacity_budget_reallocation_tool.run_async(
        args={
            "service_name": "aurora-stream",
            "monthly_delta_usd": -14800.0,
            "justification": "Reclaim 24 idle reserved compute crystals wasting $14,800/month.",
        },
        tool_context=ctx_reject,
    )
    assert "rejected" in reject_res["error"].lower()
    assert store.get_reserved_capacity_pool("pool-aether-aurora-crystals").wasted_monthly_usd == 14800.0

    # 3. Approved ToolConfirmation(confirmed=True) mutates live constellation state cleanly
    ctx_approve = await _make_tool_context(
        function_call_id="fc-budget-approve",
        tool_confirmation=ToolConfirmation(
            confirmed=True,
            payload={
                "approver_handle": "finops-treasury-lead",
                "comment": "Approved reclaiming $14,800/mo idle crystal pool on aurora-stream.",
            },
        ),
    )
    approve_raw = await commit_capacity_budget_reallocation_tool.run_async(
        args={
            "service_name": "aurora-stream",
            "monthly_delta_usd": -14800.0,
            "justification": "Reclaim 24 idle reserved compute crystals wasting $14,800/month.",
        },
        tool_context=ctx_approve,
    )
    approve_out = CommitBudgetReallocationOutput.model_validate(approve_raw)
    jsonschema.validate(instance=approve_raw, schema=commit_schema)
    assert approve_out.execution_mode == "synthetic_applied"
    assert approve_out.wax_seal_approval_id.startswith("seal-")
    assert approve_out.approver_handle == "finops-treasury-lead"
    assert store.get_reserved_capacity_pool("pool-aether-aurora-crystals").wasted_monthly_usd == 0.0
    assert store.list_cost_anomalies(service="aurora-stream", region="aether-central1") == []
