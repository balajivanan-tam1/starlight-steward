"""Seven hyper-specific Observatory tools, Guided Errors, and Dual Wax-Seal HITL."""

from __future__ import annotations

from starlight_steward.tools.briefing import draft_executive_observatory_briefing
from starlight_steward.tools.diagnostics import (
    diagnose_service_latency_anomaly,
    inspect_constellation_service_telemetry,
)
from starlight_steward.tools.errors import (
    build_error_envelope,
    build_ok_envelope,
    build_transient_fault_envelope,
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)
from starlight_steward.tools.finops import simulate_capacity_rightsizing_savings
from starlight_steward.tools.registry import (
    ALL_OBSERVATORY_TOOLS,
    OBSERVATORY_TOOL_NAMES,
    build_optional_vertex_search_tool,
    diagnose_service_latency_anomaly_tool,
    draft_executive_observatory_briefing_tool,
    execute_emergency_traffic_failover_tool,
    get_tools_for_specialist,
    inspect_constellation_service_telemetry_tool,
    retrieve_historical_incident_runbooks_tool,
    simulate_capacity_rightsizing_savings_tool,
)
from starlight_steward.tools.remediation import (
    TIER_0_CRITICAL_SERVICES,
    commit_capacity_budget_reallocation,
    commit_capacity_budget_reallocation_tool,
    execute_emergency_traffic_failover,
)
from starlight_steward.tools.runbooks import (
    DefaultSemanticRunbookStoreHook,
    RunbookStoreHook,
    get_runbook_store_hook,
    register_runbook_store_hook,
    reset_runbook_store_hook,
    retrieve_historical_incident_runbooks,
)

__all__ = [
    "ALL_OBSERVATORY_TOOLS",
    "OBSERVATORY_TOOL_NAMES",
    "TIER_0_CRITICAL_SERVICES",
    "DefaultSemanticRunbookStoreHook",
    "RunbookStoreHook",
    "build_error_envelope",
    "build_ok_envelope",
    "build_optional_vertex_search_tool",
    "build_transient_fault_envelope",
    "build_unexpected_error_envelope",
    "build_validation_error_envelope",
    "commit_capacity_budget_reallocation",
    "commit_capacity_budget_reallocation_tool",
    "diagnose_service_latency_anomaly",
    "diagnose_service_latency_anomaly_tool",
    "draft_executive_observatory_briefing",
    "draft_executive_observatory_briefing_tool",
    "execute_emergency_traffic_failover",
    "execute_emergency_traffic_failover_tool",
    "get_runbook_store_hook",
    "get_tools_for_specialist",
    "inspect_constellation_service_telemetry",
    "inspect_constellation_service_telemetry_tool",
    "register_runbook_store_hook",
    "reset_runbook_store_hook",
    "retrieve_historical_incident_runbooks",
    "retrieve_historical_incident_runbooks_tool",
    "simulate_capacity_rightsizing_savings",
    "simulate_capacity_rightsizing_savings_tool",
]
