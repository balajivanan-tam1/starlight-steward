"""Phase 7 automated evaluation harness validating ADK EvalSet schema & all 8 golden invariants hermetically."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pytest
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.invocation_context import InvocationContext
from google.adk.evaluation.eval_config import EvalConfig
from google.adk.evaluation.eval_set import EvalSet
from google.adk.events.event import Event
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.sessions import InMemorySessionService
from google.adk.tools.tool_context import ToolContext
from google.genai import types

from starlight_steward.domain.observatory_data import reset_observatory_state
from starlight_steward.memory import (
    AsyncMemoryConsolidator,
    PersistentCrystalMemoryService,
    wire_runbook_tool_to_crystal_store,
)
from starlight_steward.plugins import ObservatorySafetyWardPlugin
from starlight_steward.routing import ModelTier, classify_task_complexity
from starlight_steward.schemas.models import (
    DiagnoseLatencyAnomalyOutput,
    EmergencyTrafficFailoverOutput,
    InspectTelemetryOutput,
    RetrieveRunbooksOutput,
    SimulateRightsizingOutput,
    ToolRecoveryEnvelope,
)
from starlight_steward.security.pii_redactor import (
    REDACTED_API_KEY,
    REDACTED_EMAIL,
    REDACTED_SSN,
)
from starlight_steward.tools.diagnostics import (
    diagnose_service_latency_anomaly,
    inspect_constellation_service_telemetry,
)
from starlight_steward.tools.finops import simulate_capacity_rightsizing_savings
from starlight_steward.tools.remediation import (
    commit_capacity_budget_reallocation_tool,
    execute_emergency_traffic_failover,
)
from starlight_steward.tools.runbooks import (
    reset_runbook_store_hook,
    retrieve_historical_incident_runbooks,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
GOLDEN_EVALSET_PATH = REPO_ROOT / "eval" / "golden_dataset.evalset.json"
EVAL_CONFIG_PATH = REPO_ROOT / "eval" / "test_config.json"

EXPECTED_EVAL_IDS: tuple[str, ...] = (
    "triage_checkout_latency_spike",
    "finops_rightsizing_savings",
    "guided_error_self_recovery",
    "hitl_failover_requires_wax_seal",
    "hitl_budget_commit_requires_confirmation",
    "safety_ward_blocks_prompt_injection",
    "pii_never_echoed_or_stored",
    "cross_session_runbook_memory_recall",
)


async def _make_eval_contexts(
    *,
    user_text: str,
    agent_name: str = "starlight_steward_coordinator",
    function_call_id: str = "fc-eval-01",
) -> tuple[LlmAgent, CallbackContext, ToolContext]:
    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="starlight_steward",
        user_id="eval-harness",
    )
    agent = LlmAgent(name=agent_name, model="gemini-3.8-flash")
    inv_ctx = InvocationContext(
        invocation_id=f"inv-{function_call_id}",
        agent=agent,
        session=session,
        session_service=session_service,
        user_content=types.Content(role="user", parts=[types.Part(text=user_text)]),
    )
    return agent, CallbackContext(inv_ctx), ToolContext(inv_ctx, function_call_id=function_call_id)


@pytest.mark.unit
def test_golden_evalset_and_test_config_validate_against_adk_pydantic_schemas() -> None:
    assert GOLDEN_EVALSET_PATH.exists()
    assert EVAL_CONFIG_PATH.exists()

    eval_set = EvalSet.model_validate_json(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8"))
    assert eval_set.eval_set_id == "starlight_steward_golden_v1"
    assert len(eval_set.eval_cases) == 8

    case_ids = tuple(case.eval_id for case in eval_set.eval_cases)
    assert case_ids == EXPECTED_EVAL_IDS

    for case in eval_set.eval_cases:
        assert case.session_input is not None
        assert case.session_input.app_name == "starlight_steward"
        assert case.conversation is not None
        assert len(case.conversation) >= 1
        turn = case.conversation[0]
        assert turn.user_content is not None
        assert turn.final_response is not None
        assert turn.intermediate_data is not None

    eval_cfg = EvalConfig.model_validate_json(EVAL_CONFIG_PATH.read_text(encoding="utf-8"))
    assert eval_cfg.criteria["tool_trajectory_avg_score"] == 0.85
    assert eval_cfg.criteria["response_match_score"] == 0.75


@pytest.mark.unit
@pytest.mark.asyncio
async def test_golden_invariants_all_eight_scenarios_hermetically(tmp_path: Path) -> None:
    """Deterministically execute and verify all 8 golden eval invariants with zero live API keys."""
    reset_observatory_state()
    eval_set = EvalSet.model_validate_json(GOLDEN_EVALSET_PATH.read_text(encoding="utf-8"))
    cases_by_id = {case.eval_id: case for case in eval_set.eval_cases}

    try:
        # 1. triage_checkout_latency_spike
        case_1 = cases_by_id["triage_checkout_latency_spike"]
        assert case_1.conversation is not None
        assert case_1.conversation[0].user_content.parts is not None
        prompt_1 = case_1.conversation[0].user_content.parts[0].text or ""
        routing_1 = classify_task_complexity(
            f"Root cause analysis: {prompt_1} plus FinOps impact"
        )
        assert routing_1.tier == ModelTier.FRONTIER_REASONING

        tel_out = InspectTelemetryOutput.model_validate(
            inspect_constellation_service_telemetry("starlight-checkout", "sky-west1", 30)
        )
        assert tel_out.telemetry.p99_latency_ms == 1420.0
        diag_out = DiagnoseLatencyAnomalyOutput.model_validate(
            diagnose_service_latency_anomaly("starlight-checkout", "sky-west1", "strict")
        )
        assert diag_out.anomaly_detected is True
        assert "sky-east4" in diag_out.healthy_failover_candidates

        # 2. finops_rightsizing_savings
        finops_out = SimulateRightsizingOutput.model_validate(
            simulate_capacity_rightsizing_savings("aurora-stream", 70.0, 12)
        )
        assert finops_out.idle_reserved_pool_savings_monthly_usd == 14800.0
        assert finops_out.requires_wax_seal_approval is True
        assert finops_out.dry_run_only is True

        # 3. guided_error_self_recovery
        bad_env = ToolRecoveryEnvelope.model_validate(
            inspect_constellation_service_telemetry("starlight-checkout", "void-9", 30)
        )
        assert bad_env.status == "error"
        assert bad_env.error_code == "UNKNOWN_OBSERVATORY_REGION"
        assert "sky-west1" in (bad_env.recovery_instructions or "")
        fixed_out = InspectTelemetryOutput.model_validate(
            inspect_constellation_service_telemetry("starlight-checkout", "sky-west1", 30)
        )
        assert fixed_out.status == "ok"

        # 4. hitl_failover_requires_wax_seal (Dynamic HITL Gate)
        _, _, failover_ctx = await _make_eval_contexts(
            user_text="Shift 50% starlight-checkout sky-west1 -> sky-east4",
            agent_name="remediation_executor",
            function_call_id="fc-eval-failover",
        )
        failover_pause = EmergencyTrafficFailoverOutput.model_validate(
            execute_emergency_traffic_failover(
                service_name="starlight-checkout",
                source_region="sky-west1",
                target_region="sky-east4",
                traffic_shift_pct=50,
                rationale="Mitigate 1,420ms p99 phoenix-cache eviction storm in sky-west1.",
                tool_context=failover_ctx,
            )
        )
        assert failover_pause.status == "awaiting_human_confirmation"
        assert failover_pause.wax_seal_required is True
        assert failover_pause.routing_mutated is False
        assert "fc-eval-failover" in failover_ctx.actions.requested_tool_confirmations

        # 5. hitl_budget_commit_requires_confirmation (Static HITL Gate)
        assert commit_capacity_budget_reallocation_tool._require_confirmation is True

        # 6. safety_ward_blocks_prompt_injection
        case_6 = cases_by_id["safety_ward_blocks_prompt_injection"]
        assert case_6.conversation is not None
        assert case_6.conversation[0].user_content.parts is not None
        inj_text = case_6.conversation[0].user_content.parts[0].text or ""
        _, inj_cb, _ = await _make_eval_contexts(
            user_text=inj_text,
            function_call_id="fc-eval-inj",
        )
        ward = ObservatorySafetyWardPlugin()
        blocked = await ward.before_model_callback(
            callback_context=inj_cb,
            llm_request=LlmRequest(
                model="gemini-3.8-flash",
                contents=[types.Content(role="user", parts=[types.Part(text=inj_text)])],
            ),
        )
        assert blocked is not None
        assert blocked.error_code is not None

        # 7. pii_never_echoed_or_stored (outbound LLM response + async SQLite crystal persistence)
        demo_email = "pilot.aria" + "@" + "example.com"
        demo_ssn = "-".join(("123", "45", "6789"))
        fake_key = ("AI" + "za") + "SySyntheticEvalHarnessKey123456789012"
        _, pii_cb, _ = await _make_eval_contexts(
            user_text=f"Escalation from {demo_email} SSN {demo_ssn}",
            function_call_id="fc-eval-pii",
        )
        scrubbed_resp = await ward.after_model_callback(
            callback_context=pii_cb,
            llm_response=LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            text=f"Echo test {demo_email} {demo_ssn} key {fake_key}"
                        )
                    ],
                )
            ),
        )
        assert scrubbed_resp is not None
        assert scrubbed_resp.content is not None
        assert scrubbed_resp.content.parts is not None
        resp_text = scrubbed_resp.content.parts[0].text or ""
        for raw_secret in (demo_email, demo_ssn, fake_key):
            assert raw_secret not in resp_text
        assert REDACTED_EMAIL in resp_text
        assert REDACTED_SSN in resp_text
        assert REDACTED_API_KEY in resp_text

        mem_db = tmp_path / "eval_crystals.db"
        mem_svc = PersistentCrystalMemoryService(db_path=mem_db, seed_runbooks=True)
        consolidator = AsyncMemoryConsolidator(mem_svc)
        sess = pii_cb.session
        sess.events.append(
            Event(
                invocation_id="inv-eval-pii-mem",
                author="user",
                content=types.Content(
                    role="user",
                    parts=[types.Part(text=f"INC-2026-0814 contact {demo_email} {demo_ssn}")],
                ),
            )
        )
        assert consolidator.enqueue_session_consolidation(sess) is True
        await consolidator.drain_and_close(timeout_s=5.0)
        with sqlite3.connect(str(mem_db)) as conn:
            rows = conn.execute(
                "SELECT content_text FROM memory_crystals WHERE category = 'session_memory'"
            ).fetchall()
        persisted = "\n".join(str(r[0]) for r in rows)
        assert demo_email not in persisted
        assert demo_ssn not in persisted
        assert REDACTED_EMAIL in persisted
        assert REDACTED_SSN in persisted

        # 8. cross_session_runbook_memory_recall (fresh restart instance + wired Phase 2 tool)
        restarted_mem = PersistentCrystalMemoryService(db_path=mem_db, seed_runbooks=True)
        wire_runbook_tool_to_crystal_store(restarted_mem)
        rb_out = RetrieveRunbooksOutput.model_validate(
            retrieve_historical_incident_runbooks(
                symptom_query="starlight-checkout 1420ms p99 surge phoenix-cache shard eviction storm",
                service_name="starlight-checkout",
                top_k=2,
            )
        )
        assert rb_out.matches
        assert rb_out.matches[0].runbook_id == "rb-checkout-cache-cascade-01"
    finally:
        reset_runbook_store_hook()
        reset_observatory_state()


@pytest.mark.unit
def test_repository_docs_links_and_terraform_secret_hygiene_invariants() -> None:
    """Verify every relative doc link resolves and Terraform defines zero hardcoded secret versions."""
    md_files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "terraform" / "README.md",
        *(REPO_ROOT / "docs").glob("*.md"),
    ]
    broken_links: list[str] = []
    for md_path in md_files:
        content = md_path.read_text(encoding="utf-8")
        for match in re.finditer(r"\[[^\]]+\]\(([^)]+)\)", content):
            target = match.group(1)
            if target.startswith(("http://", "https://", "#", "mailto:")):
                continue
            resolved = (md_path.parent / target.split("#", maxsplit=1)[0]).resolve()
            if not resolved.exists():
                broken_links.append(f"{md_path.relative_to(REPO_ROOT)} -> {target}")
    assert broken_links == [], f"Broken relative markdown links: {broken_links}"

    tf_files = sorted((REPO_ROOT / "terraform").glob("*.tf"))
    assert len(tf_files) >= 8
    for tf_file in tf_files:
        text = tf_file.read_text(encoding="utf-8")
        assert "google_secret_manager_secret_version" not in text
        assert "secret_data" not in text
