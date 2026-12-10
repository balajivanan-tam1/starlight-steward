"""Self-Evaluation Guardrail Loop: Observatory Scribe + Archmage Critic ``LoopAgent``.

Implements deterministic quality self-evaluation before executive delivery:
- ``observatory_scribe`` (``BALANCED_EXECUTION``): drafts/revises the executive Starlight
  Scroll via ``draft_executive_observatory_briefing`` into ``output_key="draft_briefing"``.
- ``archmage_critic`` (``FAST_TRIAGE``): grades ``{draft_briefing?}`` against the
  Observatory Quality Rubric and invokes ``submit_critique_verdict(...)``, which validates
  the strict Phase 1 ``CritiqueVerdict`` schema and sets
  ``tool_context.actions.escalate = True`` ONLY when ``passed=True`` and ``score >= 0.90``.
- ``briefing_refinement_loop``: ADK ``LoopAgent(max_iterations=3)`` bounding refinement
  deterministically so the loop never runs unbounded.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, Final

from google.adk.agents import LlmAgent, LoopAgent
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.observability.logging import get_observability_logger
from starlight_steward.prompts.constitution import (
    build_archmage_critic_instruction,
    build_observatory_scribe_instruction,
)
from starlight_steward.routing.model_router import ModelTier, ResilientModelAdapter
from starlight_steward.schemas.models import ArticleIdLiteral, CritiqueVerdict
from starlight_steward.tools.errors import build_error_envelope
from starlight_steward.tools.registry import draft_executive_observatory_briefing_tool

_LOGGER = get_observability_logger("starlight_steward.agents.self_eval_loop")

CRITIQUE_PASS_THRESHOLD: Final[float] = 0.90
BRIEFING_LOOP_MAX_ITERATIONS: Final[int] = 3


def submit_critique_verdict(
    score: float,
    passed: bool,
    feedback: str,
    checklist_results: dict[str, bool],
    tool_context: ToolContext,
) -> dict[str, Any]:
    """Record the Archmage Critic's structured verdict and control ``LoopAgent`` exit.

    Purpose:
        Validates the critic's rubric assessment against the strict ``CritiqueVerdict``
        Pydantic schema, persists critique feedback into session state for potential
        scribe revisions, and triggers deterministic early loop exit via
        ``tool_context.actions.escalate = True`` ONLY when ``passed`` is True,
        ``score >= 0.90``, and all rubric checklist items pass.

    When to use:
        Called exclusively by ``archmage_critic`` after reviewing ``draft_briefing``
        inside ``briefing_refinement_loop``.

    When NOT to use:
        Do NOT call before a draft briefing exists, and do NOT pass ``passed=True`` when
        any rubric check failed or ``score < 0.90``.

    Args:
        score: Normalized quality rubric score in ``[0.0, 1.0]`` (e.g. ``0.94``). Passing
            requires ``score >= 0.90``.
        passed: Critic's pass/revise recommendation (``True`` only if all rubric items
            pass and ``score >= 0.90``).
        feedback: Concise verification summary (on pass) or numbered revision defects
            (on revise).
        checklist_results: Mapping of rubric checks to booleans, e.g.
            ``{"grounded_metrics": True, "zero_pii": True, "explicit_slo_impact": True,
            "actionable_next_steps": True}``.
        tool_context: ADK ``ToolContext`` injected automatically by the runtime to update
            session state and set ``actions.escalate`` on clean pass.

    Returns:
        JSON dictionary containing ``status`` (``"passed"`` | ``"revise"``), ``passed``,
        ``escalated``, ``score``, ``threshold``, ``feedback``, ``checklist_results``, and
        the validated ``verdict`` (``CritiqueVerdict`` payload).

    Error/Recovery behavior:
        Never raises unhandled exceptions. Invalid score bounds or non-dict
        ``checklist_results`` return a guided ``ToolRecoveryEnvelope``.
    """
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return build_error_envelope(
            "submit_critique_verdict",
            error_code="INVALID_SCORE_TYPE",
            diagnosis=f"score must be a numeric float in [0.0, 1.0], got {type(score).__name__}.",
            recovery_instructions="Retry submit_critique_verdict with a numeric float score between 0.0 and 1.0.",
            valid_options={"score_range": [0.0, 1.0], "pass_threshold": CRITIQUE_PASS_THRESHOLD},
            suggested_next_tool="submit_critique_verdict",
        )

    numeric_score = float(score)
    if numeric_score < 0.0 or numeric_score > 1.0:
        return build_error_envelope(
            "submit_critique_verdict",
            error_code="SCORE_OUT_OF_RANGE",
            diagnosis=f"score={numeric_score} is outside the valid [0.0, 1.0] range.",
            recovery_instructions=(
                "Normalize the rubric score into [0.0, 1.0] (pass threshold is 0.90) "
                "and re-invoke submit_critique_verdict."
            ),
            valid_options={"score_range": [0.0, 1.0], "pass_threshold": CRITIQUE_PASS_THRESHOLD},
            suggested_next_tool="submit_critique_verdict",
        )

    if not isinstance(checklist_results, dict):
        return build_error_envelope(
            "submit_critique_verdict",
            error_code="INVALID_CHECKLIST_FORMAT",
            diagnosis="checklist_results must be a JSON object mapping rubric check names to booleans.",
            recovery_instructions=(
                "Pass checklist_results as a dict such as "
                "{'grounded_metrics': true, 'zero_pii': true, 'explicit_slo_impact': true, "
                "'actionable_next_steps': true}."
            ),
            valid_options={
                "recommended_keys": [
                    "grounded_metrics",
                    "zero_pii",
                    "explicit_slo_impact",
                    "actionable_next_steps",
                ]
            },
            suggested_next_tool="submit_critique_verdict",
        )

    normalized_checks: dict[str, bool] = {
        str(k): bool(v) for k, v in checklist_results.items()
    }
    evidence_grounding_ok = bool(
        normalized_checks.get(
            "evidence_grounding_ok",
            normalized_checks.get("grounded_metrics", True),
        )
    )
    zero_pii_ok = bool(
        normalized_checks.get(
            "zero_pii_ok",
            normalized_checks.get("zero_pii", True),
        )
    )
    domain_containment_ok = bool(
        normalized_checks.get(
            "domain_containment_ok",
            normalized_checks.get("explicit_slo_impact", True),
        )
    )
    wax_seal_compliance_ok = bool(
        normalized_checks.get(
            "wax_seal_compliance_ok",
            normalized_checks.get("wax_seal_compliance", True),
        )
    )
    output_contract_ok = bool(
        normalized_checks.get(
            "output_contract_ok",
            normalized_checks.get("actionable_next_steps", True),
        )
    )

    all_passed_flags = all(normalized_checks.values()) if normalized_checks else True
    all_five_ok = all(
        (
            domain_containment_ok,
            evidence_grounding_ok,
            wax_seal_compliance_ok,
            zero_pii_ok,
            output_contract_ok,
            all_passed_flags,
        )
    )

    # Deterministic gate: early exit ONLY if passed=True AND score >= 0.90 AND all checks pass
    effective_passed = bool(passed) and numeric_score >= CRITIQUE_PASS_THRESHOLD and all_five_ok

    clean_feedback = str(feedback or "").strip()
    verdict_id = f"crt-{uuid.uuid4().hex[:12]}"

    if effective_passed:
        verdict = CritiqueVerdict(
            verdict_id=verdict_id,
            decision="PASS",
            overall_score=round(numeric_score, 4),
            domain_containment_ok=True,
            evidence_grounding_ok=True,
            wax_seal_compliance_ok=True,
            zero_pii_ok=True,
            output_contract_ok=True,
            violated_articles=[],
            defects=[],
            revision_instructions="",
            reviewed_at_utc=datetime.now(UTC),
        )
        tool_context.actions.escalate = True
    else:
        defects: list[str] = []
        violated_articles: list[ArticleIdLiteral] = []
        if numeric_score < CRITIQUE_PASS_THRESHOLD:
            defects.append(
                f"Overall quality score {numeric_score:.2f} is below required pass threshold "
                f"{CRITIQUE_PASS_THRESHOLD:.2f}."
            )
        if not domain_containment_ok:
            defects.append("Missing explicit Observatory SLO impact or domain containment clarity.")
            violated_articles.append("ART-01")
        if not evidence_grounding_ok:
            defects.append("Briefing contains ungrounded or missing telemetry/FinOps metrics.")
            violated_articles.append("ART-03")
        if not wax_seal_compliance_ok:
            defects.append("Tier 2 Wax-Seal HITL disclosure or rollback details are incomplete.")
            violated_articles.append("ART-04")
        if not zero_pii_ok:
            defects.append("Potential PII or sensitive credential content detected in draft.")
            violated_articles.append("ART-02")
        if not output_contract_ok:
            defects.append("Briefing is missing clear ordered actionable next steps or tables.")
            violated_articles.append("ART-07")
        for key, ok in normalized_checks.items():
            if not ok:
                item = f"Failed rubric check: {key}"
                if item not in defects:
                    defects.append(item)
        if clean_feedback:
            defects.append(clean_feedback[:400])
        if not defects:
            defects.append("Critic requested revision before executive delivery.")

        verdict = CritiqueVerdict(
            verdict_id=verdict_id,
            decision="REVISE",
            overall_score=round(numeric_score, 4),
            domain_containment_ok=domain_containment_ok,
            evidence_grounding_ok=evidence_grounding_ok,
            wax_seal_compliance_ok=wax_seal_compliance_ok,
            zero_pii_ok=zero_pii_ok,
            output_contract_ok=output_contract_ok,
            violated_articles=violated_articles,
            defects=defects,
            revision_instructions=clean_feedback[:1000] or "; ".join(defects)[:1000],
            reviewed_at_utc=datetime.now(UTC),
        )
        tool_context.actions.escalate = False

    verdict_dict = verdict.model_dump(mode="json")
    tool_context.state["latest_critique_verdict"] = verdict_dict
    tool_context.state["critique_feedback"] = (
        clean_feedback if not effective_passed else "APPROVED: Observatory Quality Rubric satisfied."
    )

    _LOGGER.info(
        "critique.verdict_submitted",
        verdict_id=verdict.verdict_id,
        decision=verdict.decision,
        score=verdict.overall_score,
        passed=effective_passed,
        escalated=effective_passed,
        defect_count=len(verdict.defects),
    )

    return {
        "status": "passed" if effective_passed else "revise",
        "passed": effective_passed,
        "escalated": effective_passed,
        "score": verdict.overall_score,
        "threshold": CRITIQUE_PASS_THRESHOLD,
        "feedback": clean_feedback or verdict.revision_instructions,
        "checklist_results": normalized_checks,
        "verdict": verdict_dict,
    }


submit_critique_verdict_tool: Final[FunctionTool] = FunctionTool(
    func=submit_critique_verdict,
)


def build_observatory_scribe_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``observatory_scribe`` specialist (``BALANCED_EXECUTION``)."""
    cfg = settings or get_settings()
    instruction = (
        build_observatory_scribe_instruction(settings=cfg)
        + "\n### Upstream Investigation & Prior Critique Context\n"
        "- **Telemetry Report:**\n{telemetry_report?}\n\n"
        "- **FinOps Report:**\n{finops_report?}\n\n"
        "- **Remediation Blueprint:**\n{remediation_blueprint?}\n\n"
        "- **Execution Status:**\n{execution_status?}\n\n"
        "- **Prior Archmage Critic Feedback (revise all flagged defects if non-empty):**\n"
        "{critique_feedback?}\n\n"
        "### Drafting Mandate\n"
        "Use `draft_executive_observatory_briefing` to compose or refine the executive "
        "Starlight Scroll. Include grounded metrics, explicit SLO impact, Wax-Seal governance "
        "status, zero PII, and concrete ordered next steps.\n"
    )
    return LlmAgent(
        name="observatory_scribe",
        model=ResilientModelAdapter.for_tier(ModelTier.BALANCED_EXECUTION, settings=cfg),
        description=(
            "Executive chronicler drafting and refining the Starlight Scroll briefing "
            "from verified telemetry, FinOps savings, root-cause findings, and execution receipts."
        ),
        instruction=instruction,
        tools=[draft_executive_observatory_briefing_tool],
        output_key="draft_briefing",
    )


def build_archmage_critic_agent(settings: Settings | None = None) -> LlmAgent:
    """Build the ``archmage_critic`` self-evaluation auditor (``FAST_TRIAGE``)."""
    cfg = settings or get_settings()
    instruction = (
        build_archmage_critic_instruction(settings=cfg)
        + "\n### Draft Briefing Under Review\n"
        "{draft_briefing?}\n\n"
        "### Mandatory Self-Evaluation Tool Protocol\n"
        "Grade the draft briefing against the four-point Observatory Quality Rubric:\n"
        "1. `grounded_metrics`: every latency, burn rate, and USD figure matches tool outputs.\n"
        "2. `zero_pii`: zero raw emails, SSNs, credit cards, API keys, or secrets.\n"
        "3. `explicit_slo_impact`: states impacted Cloudspire services, regions, and SLO burn/budget.\n"
        "4. `actionable_next_steps`: provides ordered operator actions and Wax-Seal guidance.\n\n"
        "You MUST call `submit_critique_verdict(score, passed, feedback, checklist_results)`.\n"
        "- Set `passed=True` ONLY when `score >= 0.90` and every rubric item is True "
        "(this escalates out of the refinement loop cleanly).\n"
        "- Otherwise set `passed=False` with concrete defect feedback so `observatory_scribe` "
        "can revise on the next iteration.\n"
    )
    return LlmAgent(
        name="archmage_critic",
        model=ResilientModelAdapter.for_tier(ModelTier.FAST_TRIAGE, settings=cfg),
        description=(
            "Constitutional self-evaluation critic grading draft executive briefings and "
            "triggering deterministic early exit via submit_critique_verdict when score >= 0.90."
        ),
        instruction=instruction,
        tools=[submit_critique_verdict_tool],
        output_key="critique_verdict",
    )


def build_briefing_refinement_loop(
    settings: Settings | None = None,
    *,
    max_iterations: int = BRIEFING_LOOP_MAX_ITERATIONS,
) -> tuple[LoopAgent, LlmAgent, LlmAgent]:
    """Build the bounded self-evaluation ``LoopAgent`` and return ``(loop, scribe, critic)``."""
    scribe = build_observatory_scribe_agent(settings)
    critic = build_archmage_critic_agent(settings)
    loop = LoopAgent(
        name="briefing_refinement_loop",
        description=(
            "Bounded self-evaluation refinement loop pairing observatory_scribe and "
            "archmage_critic until the Observatory Quality Rubric reaches >= 0.90 "
            "or max_iterations=3 is reached."
        ),
        sub_agents=[scribe, critic],
        max_iterations=max_iterations,
    )
    return loop, scribe, critic
