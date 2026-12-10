"""Historical Incident Runbook Retrieval tool backed by a pluggable Semantic Store Hook.

Implements:
- ``retrieve_historical_incident_runbooks(symptom_query, service_name, top_k)``
- ``RunbookStoreHook`` protocol + ``register_runbook_store_hook`` / ``reset_runbook_store_hook``
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, runtime_checkable

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starlight_steward.domain.observatory_data import get_observatory_state
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import (
    RetrieveRunbooksInput,
    RetrieveRunbooksOutput,
    RunbookMatch,
    ServiceNameLiteral,
)
from starlight_steward.tools.errors import (
    VALID_SERVICES,
    build_error_envelope,
    build_transient_fault_envelope,
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)

_LOGGER = get_logger(__name__)


@runtime_checkable
class RunbookStoreHook(Protocol):
    """Protocol for pluggable persistent semantic runbook stores (SQLite/vector or Vertex Search)."""

    @property
    def backend_name(self) -> str: ...

    def query_runbooks(
        self,
        symptom_query: str,
        *,
        service_name: ServiceNameLiteral | None = None,
        top_k: int = 3,
    ) -> list[RunbookMatch]: ...


class DefaultSemanticRunbookStoreHook:
    """Default deterministic semantic runbook store backed by ``ObservatoryStateStore``."""

    @property
    def backend_name(self) -> str:
        return "local_synthetic_index"

    def query_runbooks(
        self,
        symptom_query: str,
        *,
        service_name: ServiceNameLiteral | None = None,
        top_k: int = 3,
    ) -> list[RunbookMatch]:
        store = get_observatory_state()
        return store.search_runbooks(
            symptom_query,
            service=service_name,
            max_results=top_k,
        )


_ACTIVE_RUNBOOK_HOOK: RunbookStoreHook = DefaultSemanticRunbookStoreHook()


def register_runbook_store_hook(hook: RunbookStoreHook) -> None:
    """Register a persistent semantic runbook store implementation at runtime."""
    global _ACTIVE_RUNBOOK_HOOK
    _ACTIVE_RUNBOOK_HOOK = hook
    _LOGGER.info("runbook_store_hook_registered", backend=hook.backend_name)


def get_runbook_store_hook() -> RunbookStoreHook:
    """Return the active semantic runbook store hook."""
    return _ACTIVE_RUNBOOK_HOOK


def reset_runbook_store_hook() -> None:
    """Restore the default local synthetic runbook store hook."""
    global _ACTIVE_RUNBOOK_HOOK
    _ACTIVE_RUNBOOK_HOOK = DefaultSemanticRunbookStoreHook()


def _record_citation(tool_context: ToolContext | None, source_id: str) -> None:
    if tool_context is None:
        return
    existing = list(tool_context.state.get("observed_citations", []))
    if source_id not in existing:
        existing.append(source_id)
        tool_context.state["observed_citations"] = existing


def retrieve_historical_incident_runbooks(
    symptom_query: str,
    service_name: str | None = None,
    top_k: int = 3,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Retrieve grounded historical incident runbooks and mitigation playbooks by symptom similarity.

    Purpose:
        Query the Grand Cloudspire Observatory's persistent semantic runbook store hook to surface
        verified past incident postmortems, historical root causes, and ordered safe mitigation
        steps matching an observed reliability or FinOps symptom.

    When to use:
        - During root-cause analysis after collecting telemetry or FinOps anomalies to ground
          recommendations in verified Observatory playbooks (ART-03).
        - Before executing failovers or rightsizing commitments to confirm standard rollback and
          safety steps.

    When NOT to use:
        - Do NOT use to fetch live telemetry metrics or current spend numbers (use
          ``inspect_constellation_service_telemetry`` or ``simulate_capacity_rightsizing_savings``).
        - Do NOT pass vague single-character queries (< 3 chars) or external service names.

    Args:
        symptom_query (str): Concise symptom, error signature, or FinOps topic.
            Length: ``3`` to ``300`` characters.
            Example: ``"starlight-checkout 1420ms p99 phoenix-cache eviction storm"``.
        service_name (str | None): Optional filter narrowing results to one Observatory service.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``, or ``None``. Defaults to ``None``.
        top_k (int): Maximum number of top-ranked runbooks to return.
            Valid range: ``1`` to ``10``. Defaults to ``3``. Example: ``3``.

    Returns:
        dict[str, Any]: JSON-serialized ``RetrieveRunbooksOutput`` containing:
            - ``schema_version`` (str), ``status`` (str: ``"ok"``).
            - ``query`` (str): Executed symptom query.
            - ``grounding_backend`` (str): ``"local_synthetic_index"`` or ``"vertex_ai_search"``.
            - ``matches`` (list[dict]): Ranked ``RunbookMatch`` objects with ``runbook_id``,
              ``service``, ``title``, ``relevance_score`` (0.0-1.0), ``summary``, and
              ``safe_mitigation_steps``.

    Error/Recovery:
        Never raises unhandled exceptions. On invalid arguments, unknown ``service_name``,
        transient store timeout, or zero runbooks clearing the relevance floor
        (``NO_RUNBOOK_MATCH``), returns a ``ToolRecoveryEnvelope`` with ``status="error"``,
        ``error_code``, ``diagnosis``, ``recovery_instructions``, ``valid_options``, and
        ``suggested_next_tool`` instead of returning loosely matching text.
    """
    tool_name = "retrieve_historical_incident_runbooks"
    try:
        args = RetrieveRunbooksInput.model_validate(
            {
                "symptom_query": symptom_query,
                "service_name": service_name,
                "top_k": top_k,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={
                "symptom_query_length": "3..300",
                "top_k_range": "1..10",
            },
            suggested_next_tool="retrieve_historical_incident_runbooks",
        )

    try:
        store = get_observatory_state()
        if store.consume_transient_fault(tool_name):
            return build_transient_fault_envelope(
                tool_name,
                "Persistent semantic runbook store timed out during similarity lookup.",
                suggested_next_tool=tool_name,
            )

        hook = get_runbook_store_hook()
        matches = hook.query_runbooks(
            args.symptom_query,
            service_name=args.service_name,
            top_k=args.top_k,
        )
        backend_literal: Literal["local_synthetic_index", "vertex_ai_search"] = (
            "vertex_ai_search"
            if hook.backend_name == "vertex_ai_search"
            else "local_synthetic_index"
        )
        if not matches:
            return build_error_envelope(
                tool_name,
                error_code="NO_RUNBOOK_MATCH",
                diagnosis=(
                    f"No historical Observatory runbook matched {args.symptom_query!r} "
                    "above the minimum relevance threshold."
                ),
                recovery_instructions=(
                    "Retry with broader Observatory symptom keywords (e.g., latency, eviction, "
                    "storm, failover, idle, crystal, rightsizing, quorum, auth) or set "
                    "service_name=None."
                ),
                valid_options={
                    "valid_services": list(VALID_SERVICES),
                    "suggested_keywords": [
                        "latency",
                        "eviction",
                        "failover",
                        "idle crystal",
                        "rightsizing",
                        "quorum",
                        "auth",
                    ],
                },
                suggested_next_tool="diagnose_service_latency_anomaly",
            )

        for match in matches:
            _record_citation(tool_context, match.runbook_id)

        output = RetrieveRunbooksOutput(
            query=args.symptom_query,
            grounding_backend=backend_literal,
            matches=matches,
        )
        _LOGGER.info(
            "tool_retrieve_historical_incident_runbooks",
            symptom_query=args.symptom_query,
            service=args.service_name,
            backend=hook.backend_name,
            match_count=len(matches),
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(tool_name, exc)
