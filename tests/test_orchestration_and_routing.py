"""Phase 5 tests for multi-agent ADK orchestration, strategic model routing, self-eval loop, ADK discovery, and A2A card."""

from __future__ import annotations

import io
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any

import httpx
import pytest
from google.adk.agents import LlmAgent, LoopAgent, ParallelAgent, SequentialAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.apps.app import App
from google.adk.cli.utils.agent_loader import AgentLoader
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.reflect_retry_tool_plugin import ReflectAndRetryToolPlugin
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from google.adk.tools.vertex_ai_search_tool import VertexAiSearchTool
from google.genai import types

from starlight_steward.a2a import AgentCard, HealthStatus, create_a2a_app
from starlight_steward.agents import (
    BRIEFING_LOOP_MAX_ITERATIONS,
    CRITIQUE_PASS_THRESHOLD,
    build_observatory_topology,
    submit_critique_verdict,
)
from starlight_steward.config.settings import Settings
from starlight_steward.memory import AsyncMemoryCrystalPlugin, PersistentCrystalMemoryService
from starlight_steward.observability import configure_observability_logging, read_audit_jsonl
from starlight_steward.plugins import IntentOutcomeAuditPlugin, ObservatorySafetyWardPlugin
from starlight_steward.routing import (
    ModelTier,
    ResilientModelAdapter,
    classify_task_complexity,
    get_fallback_chain,
)
from starlight_steward.runtime import APP_NAME, build_observatory_runner
from starlight_steward.schemas.models import CritiqueVerdict, ToolRecoveryEnvelope
from starlight_steward.tools.runbooks import reset_runbook_store_hook


class _QuotaHttpError(RuntimeError):
    """Synthetic transient HTTP error simulating 429/503 upstream model faults."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


class _StubBackendLlm(BaseLlm):
    """Deterministic BaseLlm test double for ResilientModelAdapter fallback tests."""

    fail_with: Any = None
    reply_text: str = "ok"

    @classmethod
    def supported_models(cls) -> list[str]:
        return []

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        _ = (llm_request, stream)
        if self.fail_with is not None:
            raise self.fail_with
        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part(text=f"[{self.model}] {self.reply_text}")],
            )
        )


def _tool_names(agent: LlmAgent) -> list[str]:
    names: list[str] = []
    for tool in agent.tools:
        name = getattr(tool, "name", None)
        if isinstance(name, str):
            names.append(name)
        else:
            names.append(type(tool).__name__)
    return names


async def _make_critic_tool_context() -> ToolContext:
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name=APP_NAME,
        user_id="archmage-critic-test",
    )
    agent = LlmAgent(name="archmage_critic", model="gemini-3.8-flash")
    inv_ctx = InvocationContext(
        invocation_id="inv-critic-01",
        agent=agent,
        session=session,
        session_service=session_service,
        user_content=types.Content(role="user", parts=[types.Part(text="Review draft briefing.")]),
    )
    return ToolContext(inv_ctx, function_call_id="fc-critique-01")


@pytest.mark.unit
def test_multi_agent_adk_topology_graph_and_model_tiers() -> None:
    base_settings = Settings(
        _env_file=None,
        fast_model="gemini-3.8-flash",
        execution_model="gemini-4-hydrogen",
        reasoning_model="gemini-4-carbon",
        vertex_search_datastore_id="",
    )
    topo = build_observatory_topology(base_settings)

    # 1. Root Coordinator -> read-only tools only, delegates complex work to SequentialAgent
    assert isinstance(topo.root_agent, LlmAgent)
    assert topo.root_agent.name == "starlight_steward_coordinator"
    assert isinstance(topo.root_agent.model, ResilientModelAdapter)
    assert topo.root_agent.model.tier == ModelTier.FAST_TRIAGE
    assert topo.root_agent.model.model == "gemini-3.8-flash"

    root_tools = _tool_names(topo.root_agent)
    assert "inspect_constellation_service_telemetry" in root_tools
    assert "diagnose_service_latency_anomaly" in root_tools
    assert "simulate_capacity_rightsizing_savings" in root_tools
    assert "retrieve_historical_incident_runbooks" in root_tools
    # Mutating tools MUST NOT live directly on the root coordinator
    assert "execute_emergency_traffic_failover" not in root_tools
    assert "commit_capacity_budget_reallocation" not in root_tools
    assert topo.root_agent.sub_agents == [topo.incident_remediation_pipeline]

    # 2. Sequential Pipeline: Parallel Fan-out -> Architect -> Executor -> Self-Eval Loop
    assert isinstance(topo.incident_remediation_pipeline, SequentialAgent)
    assert topo.incident_remediation_pipeline.name == "incident_remediation_pipeline"
    assert topo.incident_remediation_pipeline.sub_agents == [
        topo.astral_diagnostics_fanout,
        topo.root_cause_architect_agent,
        topo.remediation_executor_agent,
        topo.briefing_refinement_loop,
    ]

    # 3. Parallel Diagnostics Fan-out: Telemetry Scout + FinOps Alchemist
    assert isinstance(topo.astral_diagnostics_fanout, ParallelAgent)
    assert topo.astral_diagnostics_fanout.name == "astral_diagnostics_fanout"
    assert topo.astral_diagnostics_fanout.sub_agents == [
        topo.telemetry_scout_agent,
        topo.finops_alchemist_agent,
    ]

    assert topo.telemetry_scout_agent.output_key == "telemetry_report"
    assert isinstance(topo.telemetry_scout_agent.model, ResilientModelAdapter)
    assert topo.telemetry_scout_agent.model.model == "gemini-3.8-flash"
    assert _tool_names(topo.telemetry_scout_agent) == [
        "inspect_constellation_service_telemetry",
        "diagnose_service_latency_anomaly",
    ]

    assert topo.finops_alchemist_agent.output_key == "finops_report"
    assert isinstance(topo.finops_alchemist_agent.model, ResilientModelAdapter)
    assert topo.finops_alchemist_agent.model.model == "gemini-3.8-flash"
    assert _tool_names(topo.finops_alchemist_agent) == [
        "simulate_capacity_rightsizing_savings",
    ]

    # 4. Root Cause Architect: FRONTIER_REASONING, synthesizes upstream reports
    assert topo.root_cause_architect_agent.output_key == "remediation_blueprint"
    assert isinstance(topo.root_cause_architect_agent.model, ResilientModelAdapter)
    assert topo.root_cause_architect_agent.model.tier == ModelTier.FRONTIER_REASONING
    assert topo.root_cause_architect_agent.model.model == "gemini-4-carbon"
    assert topo.root_cause_architect_agent.model.ordered_models() == [
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
    ]
    assert isinstance(topo.root_cause_architect_agent.instruction, str)
    assert "{telemetry_report?}" in topo.root_cause_architect_agent.instruction
    assert "{finops_report?}" in topo.root_cause_architect_agent.instruction
    assert _tool_names(topo.root_cause_architect_agent) == [
        "retrieve_historical_incident_runbooks",
    ]

    # Verify optional VertexAiSearchTool attaches cleanly when datastore ID is configured
    rag_settings = Settings(
        _env_file=None,
        vertex_search_datastore_id=(
            "projects/cloudspire-demo/locations/global/collections/"
            "default_collection/dataStores/cloudspire-runbooks"
        ),
    )
    rag_topo = build_observatory_topology(rag_settings)
    assert any(
        isinstance(t, VertexAiSearchTool) for t in rag_topo.root_cause_architect_agent.tools
    )

    # 5. Remediation Executor: BALANCED_EXECUTION, dual HITL tools
    assert topo.remediation_executor_agent.output_key == "execution_status"
    assert isinstance(topo.remediation_executor_agent.model, ResilientModelAdapter)
    assert topo.remediation_executor_agent.model.tier == ModelTier.BALANCED_EXECUTION
    assert topo.remediation_executor_agent.model.model == "gemini-4-hydrogen"
    assert _tool_names(topo.remediation_executor_agent) == [
        "execute_emergency_traffic_failover",
        "commit_capacity_budget_reallocation",
    ]
    commit_tool = topo.remediation_executor_agent.tools[1]
    assert isinstance(commit_tool, FunctionTool)
    assert commit_tool._require_confirmation is True

    # 6. Self-Eval LoopAgent: max_iterations=3, Observatory Scribe + Archmage Critic
    assert isinstance(topo.briefing_refinement_loop, LoopAgent)
    assert topo.briefing_refinement_loop.name == "briefing_refinement_loop"
    assert topo.briefing_refinement_loop.max_iterations == BRIEFING_LOOP_MAX_ITERATIONS == 3
    assert topo.briefing_refinement_loop.sub_agents == [
        topo.observatory_scribe_agent,
        topo.archmage_critic_agent,
    ]
    assert topo.observatory_scribe_agent.output_key == "draft_briefing"
    assert isinstance(topo.observatory_scribe_agent.model, ResilientModelAdapter)
    assert topo.observatory_scribe_agent.model.model == "gemini-4-hydrogen"
    assert _tool_names(topo.observatory_scribe_agent) == [
        "draft_executive_observatory_briefing",
    ]

    assert topo.archmage_critic_agent.output_key == "critique_verdict"
    assert isinstance(topo.archmage_critic_agent.model, ResilientModelAdapter)
    assert topo.archmage_critic_agent.model.model == "gemini-3.8-flash"
    assert _tool_names(topo.archmage_critic_agent) == ["submit_critique_verdict"]
    assert isinstance(topo.archmage_critic_agent.instruction, str)
    assert "{draft_briefing?}" in topo.archmage_critic_agent.instruction


@pytest.mark.unit
@pytest.mark.asyncio
async def test_strategic_model_routing_and_fallback_resilience(tmp_path: Path) -> None:
    audit_jsonl = tmp_path / "routing_audit.jsonl"
    configure_observability_logging(
        log_level="INFO",
        stream=io.StringIO(),
        jsonl_path=audit_jsonl,
    )
    settings = Settings(
        _env_file=None,
        fast_model="gemini-3.8-flash",
        execution_model="gemini-4-hydrogen",
        reasoning_model="gemini-4-carbon",
    )

    # 1. Verify strategic complexity classification & ordered fallback chains
    fast_decision = classify_task_complexity(
        "Check nebula-auth telemetry health in sky-west1.",
        settings=settings,
    )
    assert fast_decision.tier == ModelTier.FAST_TRIAGE
    assert fast_decision.primary_model == "gemini-3.8-flash"
    assert fast_decision.fallback_models == ["gemini-3.8-flash", "gemini-4-hydrogen"]
    assert fast_decision.estimated_cost_multiplier == 1.0

    exec_decision = classify_task_complexity(
        "Execute a 50% failover on starlight-checkout with Wax-Seal approval.",
        settings=settings,
    )
    assert exec_decision.tier == ModelTier.BALANCED_EXECUTION
    assert exec_decision.primary_model == "gemini-4-hydrogen"
    assert exec_decision.fallback_models == ["gemini-4-hydrogen", "gemini-3.8-flash"]
    assert exec_decision.estimated_cost_multiplier == 2.5

    frontier_decision = classify_task_complexity(
        "Perform root cause analysis of the starlight-checkout 1420ms p99 cascade and aurora-stream FinOps waste.",
        settings=settings,
    )
    assert frontier_decision.tier == ModelTier.FRONTIER_REASONING
    assert frontier_decision.primary_model == "gemini-4-carbon"
    assert frontier_decision.fallback_models == [
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
    ]
    assert frontier_decision.estimated_cost_multiplier == 6.0
    assert get_fallback_chain(ModelTier.FRONTIER_REASONING, settings=settings) == [
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
    ]

    # 2. Test graceful degradation across 429 and 503 via BaseLlm.generate_content_async
    attempted_models: list[str] = []

    def _stub_factory(model_name: str) -> BaseLlm:
        attempted_models.append(model_name)
        if model_name == "gemini-4-carbon":
            return _StubBackendLlm(
                model=model_name,
                fail_with=_QuotaHttpError(429, "RESOURCE_EXHAUSTED quota exceeded"),
            )
        if model_name == "gemini-4-hydrogen":
            return _StubBackendLlm(
                model=model_name,
                fail_with=_QuotaHttpError(503, "Service Unavailable overloaded"),
            )
        return _StubBackendLlm(model=model_name, reply_text="recovered-blueprint")

    adapter = ResilientModelAdapter.from_decision(
        frontier_decision,
        backend_factory=_stub_factory,
    )
    chunks: list[LlmResponse] = []
    async for resp in adapter.generate_content_async(LlmRequest(model="gemini-4-carbon")):
        chunks.append(resp)

    assert attempted_models == [
        "gemini-4-carbon",
        "gemini-4-hydrogen",
        "gemini-3.8-flash",
    ]
    assert len(chunks) == 1
    assert chunks[0].content is not None
    assert chunks[0].content.parts is not None
    assert chunks[0].content.parts[0].text == "[gemini-3.8-flash] recovered-blueprint"

    # 3. Verify execute_with_fallback does NOT swallow non-transient validation errors
    async def _non_transient_call(model_name: str) -> str:
        _ = model_name
        raise ValueError("Malformed prompt schema")

    with pytest.raises(ValueError, match="Malformed prompt schema"):
        await adapter.execute_with_fallback(_non_transient_call)

    configure_observability_logging(log_level="INFO", stream=io.StringIO(), jsonl_path=None)
    events = read_audit_jsonl(audit_jsonl)
    routed_events = [e for e in events if e.get("event") == "model.routed"]
    fallback_events = [e for e in events if e.get("event") == "model.fallback_triggered"]
    assert len(routed_events) >= 4
    assert len(fallback_events) == 2
    assert fallback_events[0]["from_model"] == "gemini-4-carbon"
    assert fallback_events[0]["to_model"] == "gemini-4-hydrogen"
    assert fallback_events[0]["error_code"] == "429"
    assert fallback_events[1]["from_model"] == "gemini-4-hydrogen"
    assert fallback_events[1]["to_model"] == "gemini-3.8-flash"
    assert fallback_events[1]["error_code"] == "503"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_submit_critique_verdict_escalates_only_on_score_gte_090_and_clean_rubric() -> None:
    all_ok_checks = {
        "grounded_metrics": True,
        "zero_pii": True,
        "explicit_slo_impact": True,
        "actionable_next_steps": True,
    }

    # 1. Score 0.89 (< 0.90) MUST NOT escalate even if passed=True was supplied
    ctx_below = await _make_critic_tool_context()
    res_below = submit_critique_verdict(
        score=0.89,
        passed=True,
        feedback="Missing exact 1h burn multiplier citation.",
        checklist_results=all_ok_checks,
        tool_context=ctx_below,
    )
    assert res_below["status"] == "revise"
    assert res_below["passed"] is False
    assert res_below["escalated"] is False
    assert ctx_below.actions.escalate is False
    verdict_below = CritiqueVerdict.model_validate(res_below["verdict"])
    assert verdict_below.decision == "REVISE"
    assert verdict_below.overall_score == 0.89

    # 2. Score >= 0.90 but a failed rubric check (zero_pii=False) MUST NOT escalate
    ctx_pii = await _make_critic_tool_context()
    res_pii = submit_critique_verdict(
        score=0.95,
        passed=True,
        feedback="Scrub operator contact field before delivery.",
        checklist_results={**all_ok_checks, "zero_pii": False},
        tool_context=ctx_pii,
    )
    assert res_pii["passed"] is False
    assert ctx_pii.actions.escalate is False
    verdict_pii = CritiqueVerdict.model_validate(res_pii["verdict"])
    assert verdict_pii.decision == "REVISE"
    assert "ART-02" in verdict_pii.violated_articles

    # 3. Score >= 0.90 but passed=False MUST NOT escalate
    ctx_not_passed = await _make_critic_tool_context()
    res_not_passed = submit_critique_verdict(
        score=0.92,
        passed=False,
        feedback="Clarify rollback timing window.",
        checklist_results=all_ok_checks,
        tool_context=ctx_not_passed,
    )
    assert res_not_passed["passed"] is False
    assert ctx_not_passed.actions.escalate is False

    # 4. Score == 0.90 AND passed=True AND all checks True MUST escalate cleanly
    ctx_pass = await _make_critic_tool_context()
    res_pass = submit_critique_verdict(
        score=CRITIQUE_PASS_THRESHOLD,
        passed=True,
        feedback="All Observatory quality rubric checks verified.",
        checklist_results=all_ok_checks,
        tool_context=ctx_pass,
    )
    assert res_pass["status"] == "passed"
    assert res_pass["passed"] is True
    assert res_pass["escalated"] is True
    assert ctx_pass.actions.escalate is True
    verdict_pass = CritiqueVerdict.model_validate(res_pass["verdict"])
    assert verdict_pass.decision == "PASS"
    assert verdict_pass.defects == []
    assert ctx_pass.state["latest_critique_verdict"]["decision"] == "PASS"

    # 5. Out-of-range score returns a guided ToolRecoveryEnvelope without crashing
    ctx_bad = await _make_critic_tool_context()
    res_bad = submit_critique_verdict(
        score=1.45,
        passed=True,
        feedback="Out of bounds.",
        checklist_results=all_ok_checks,
        tool_context=ctx_bad,
    )
    envelope = ToolRecoveryEnvelope.model_validate(res_bad)
    assert envelope.status == "error"
    assert envelope.error_code == "SCORE_OUT_OF_RANGE"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_canonical_adk_discovery_entrypoint_app_and_runner(tmp_path: Path) -> None:
    try:
        import starlight_steward
        from starlight_steward import agent as agent_mod
        from starlight_steward.agent import app, root_agent

        assert starlight_steward.agent is agent_mod
        assert isinstance(app, App)
        assert app.name == APP_NAME
        assert isinstance(root_agent, LlmAgent)
        assert app.root_agent is root_agent
        assert root_agent.name == "starlight_steward_coordinator"
        assert app.events_compaction_config is not None
        assert app.context_cache_config is not None
        assert app.resumability_config is not None
        assert app.resumability_config.is_resumable is True

        plugin_types = [type(p) for p in app.plugins]
        assert ObservatorySafetyWardPlugin in plugin_types
        assert IntentOutcomeAuditPlugin in plugin_types
        assert ReflectAndRetryToolPlugin in plugin_types
        assert AsyncMemoryCrystalPlugin in plugin_types
        retry_plugin = next(p for p in app.plugins if isinstance(p, ReflectAndRetryToolPlugin))
        assert retry_plugin.max_retries == 3

        # Verify ADK's own AgentLoader discovers our App from repository root (adk web . / adk eval)
        repo_root = Path(__file__).resolve().parent.parent
        loaded = AgentLoader(agents_dir=str(repo_root)).load_agent("starlight_steward")
        assert isinstance(loaded, App)
        assert loaded.name == APP_NAME
        assert loaded.root_agent is not None
        assert loaded.root_agent.name == "starlight_steward_coordinator"

        # Verify full executable Runner wiring with isolated SQLite session & memory stores
        runtime_settings = Settings(
            _env_file=None,
            session_db_url=f"sqlite+aiosqlite:///{tmp_path / 'runtime_sessions.db'}",
            memory_db_path=str(tmp_path / "runtime_memory.db"),
        )
        runtime = build_observatory_runner(runtime_settings)
        try:
            assert isinstance(runtime.runner, Runner)
            assert isinstance(runtime.session_service, DatabaseSessionService)
            assert isinstance(runtime.memory_service, PersistentCrystalMemoryService)
            assert runtime.runner.app_name == APP_NAME
            assert runtime.runner.memory_service is runtime.memory_service
            session = await runtime.session_service.create_session(
                app_name=APP_NAME,
                user_id="runtime-smoke-user",
            )
            assert session.id
        finally:
            await runtime.close()
    finally:
        reset_runbook_store_hook()


@pytest.mark.unit
@pytest.mark.asyncio
async def test_a2a_agent_card_and_healthz_endpoints() -> None:
    a2a_app = create_a2a_app(base_url="https://observatory-gateway.example.invalid")
    transport = httpx.ASGITransport(app=a2a_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        card_resp = await client.get("/.well-known/agent.json")
        assert card_resp.status_code == 200
        card = AgentCard.model_validate(card_resp.json())
        assert card.name == "Starlight Steward"
        assert card.url == "https://observatory-gateway.example.invalid"
        assert card.protocolVersion == "0.2.1"
        assert card.capabilities.streaming is True
        assert card.governance.wax_seal_hitl_required is True
        assert card.governance.active_pii_redaction is True
        assert card.governance.max_self_eval_iterations == 3
        assert card.governance.self_eval_pass_threshold == 0.90
        assert len(card.skills) == 5
        skill_ids = {s.id for s in card.skills}
        assert {
            "constellation-telemetry-diagnostics",
            "finops-capacity-rightsizing",
            "multi-signal-root-cause-synthesis",
            "wax-seal-remediation-execution",
            "executive-starlight-briefings",
        } == skill_ids

        health_resp = await client.get("/healthz")
        assert health_resp.status_code == 200
        health = HealthStatus.model_validate(health_resp.json())
        assert health.status == "ok"
        assert health.service == "starlight-steward"
        assert health.hitl_enforced is True
        assert len(health.specialist_agents) == 6
