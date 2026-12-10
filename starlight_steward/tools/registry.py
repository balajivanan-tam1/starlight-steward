"""ADK FunctionTool registry and least-privilege specialist tool wiring."""

from __future__ import annotations

from typing import Final

from google.adk.tools.base_tool import BaseTool
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.vertex_ai_search_tool import VertexAiSearchTool

from starlight_steward.config.settings import Settings
from starlight_steward.tools.briefing import draft_executive_observatory_briefing
from starlight_steward.tools.diagnostics import (
    diagnose_service_latency_anomaly,
    inspect_constellation_service_telemetry,
)
from starlight_steward.tools.finops import simulate_capacity_rightsizing_savings
from starlight_steward.tools.remediation import (
    commit_capacity_budget_reallocation_tool,
    execute_emergency_traffic_failover,
)
from starlight_steward.tools.runbooks import retrieve_historical_incident_runbooks

# ---------------------------------------------------------------------------
# All 7 Descriptively Named ADK FunctionTool Wrappers
# ---------------------------------------------------------------------------

inspect_constellation_service_telemetry_tool: Final[FunctionTool] = FunctionTool(
    func=inspect_constellation_service_telemetry,
)

diagnose_service_latency_anomaly_tool: Final[FunctionTool] = FunctionTool(
    func=diagnose_service_latency_anomaly,
)

simulate_capacity_rightsizing_savings_tool: Final[FunctionTool] = FunctionTool(
    func=simulate_capacity_rightsizing_savings,
)

retrieve_historical_incident_runbooks_tool: Final[FunctionTool] = FunctionTool(
    func=retrieve_historical_incident_runbooks,
)

# Dynamic HITL Gate implemented inside execute_emergency_traffic_failover via tool_context.request_confirmation
execute_emergency_traffic_failover_tool: Final[FunctionTool] = FunctionTool(
    func=execute_emergency_traffic_failover,
)

# Static HITL Gate imported from remediation.py: FunctionTool(..., require_confirmation=True)

draft_executive_observatory_briefing_tool: Final[FunctionTool] = FunctionTool(
    func=draft_executive_observatory_briefing,
)

ALL_OBSERVATORY_TOOLS: Final[tuple[FunctionTool, ...]] = (
    inspect_constellation_service_telemetry_tool,
    diagnose_service_latency_anomaly_tool,
    simulate_capacity_rightsizing_savings_tool,
    retrieve_historical_incident_runbooks_tool,
    execute_emergency_traffic_failover_tool,
    commit_capacity_budget_reallocation_tool,
    draft_executive_observatory_briefing_tool,
)

OBSERVATORY_TOOL_NAMES: Final[tuple[str, ...]] = tuple(
    tool.name for tool in ALL_OBSERVATORY_TOOLS
)


def build_optional_vertex_search_tool(
    settings: Settings | None = None,
) -> VertexAiSearchTool | None:
    """Build a ``VertexAiSearchTool`` when ``VERTEX_SEARCH_DATASTORE_ID`` is configured."""
    if settings is None:
        return None
    datastore_id = settings.vertex_search_datastore_id.strip()
    if not datastore_id:
        return None
    return VertexAiSearchTool(
        data_store_id=datastore_id,
        max_results=3,
        bypass_multi_tools_limit=True,
    )


def get_tools_for_specialist(
    specialist_name: str,
    *,
    settings: Settings | None = None,
) -> list[BaseTool]:
    """Return the least-privilege ADK toolset assigned to ``specialist_name``."""
    normalized = specialist_name.strip().lower()
    mapping: dict[str, list[BaseTool]] = {
        "telemetry_scout": [
            inspect_constellation_service_telemetry_tool,
            diagnose_service_latency_anomaly_tool,
        ],
        "finops_alchemist": [
            simulate_capacity_rightsizing_savings_tool,
        ],
        "root_cause_architect": [
            diagnose_service_latency_anomaly_tool,
            retrieve_historical_incident_runbooks_tool,
        ],
        "remediation_executor": [
            execute_emergency_traffic_failover_tool,
            commit_capacity_budget_reallocation_tool,
        ],
        "observatory_scribe": [
            retrieve_historical_incident_runbooks_tool,
            draft_executive_observatory_briefing_tool,
        ],
        "archmage_critic": [],
    }
    if normalized not in mapping:
        valid = ", ".join(sorted(mapping))
        raise KeyError(f"Unknown specialist {specialist_name!r}. Valid specialists: {valid}.")

    tools = list(mapping[normalized])
    if normalized == "root_cause_architect":
        vertex_tool = build_optional_vertex_search_tool(settings)
        if vertex_tool is not None:
            tools.append(vertex_tool)
    return tools
