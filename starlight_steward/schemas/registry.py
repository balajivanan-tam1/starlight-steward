"""Explicit JSON Schema Draft 2020-12 registry, exporter, and drift verifier."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from starlight_steward.logging import get_logger
from starlight_steward.schemas.concierge import (
    AuditLogEnvelope,
    StewardBriefing,
    StewardRequest,
)
from starlight_steward.schemas.constitution import StewardConstitution
from starlight_steward.schemas.finops import (
    CostAnomalyFinding,
    FinOpsAuditReport,
    RegionalCostBreakdown,
    RightsizingRecommendation,
)
from starlight_steward.schemas.models import (
    CommitBudgetReallocationInput,
    CommitBudgetReallocationOutput,
    CostAnomalyInput,
    CostAnomalyOutput,
    CostLedgerInput,
    CostLedgerOutput,
    CritiqueVerdict,
    DiagnoseLatencyAnomalyInput,
    DiagnoseLatencyAnomalyOutput,
    DraftExecutiveBriefingInput,
    DraftExecutiveBriefingOutput,
    EmergencyTrafficFailoverInput,
    EmergencyTrafficFailoverOutput,
    ExecutiveBriefing,
    IncidentSignalsInput,
    IncidentSignalsOutput,
    InspectTelemetryInput,
    InspectTelemetryOutput,
    IntentRecord,
    OutcomeRecord,
    PolicyCheckInput,
    PolicyCheckOutput,
    RemediationActionInput,
    RemediationActionOutput,
    RetrieveRunbooksInput,
    RetrieveRunbooksOutput,
    RightsizingSimulationInput,
    RightsizingSimulationOutput,
    RootCauseAnalysisInput,
    RootCauseAnalysisOutput,
    RunbookSearchInput,
    RunbookSearchOutput,
    ServiceHealthInput,
    ServiceHealthOutput,
    SimulateRightsizingInput,
    SimulateRightsizingOutput,
    SloBurnInput,
    SloBurnOutput,
    ToolRecoveryEnvelope,
)
from starlight_steward.schemas.reliability import (
    ReliabilityTriageReport,
    ServiceHealthSnapshot,
    SLOBurnReport,
)
from starlight_steward.schemas.remediation import (
    HumanApprovalRecord,
    PolicyEvaluationResult,
    RemediationExecutionReceipt,
    RemediationProposal,
)

_LOGGER = get_logger(__name__)

JSON_SCHEMA_DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"
SYNTHETIC_SCHEMA_BASE_URI = "https://cloudspire-observatory.synthetic/schemas"

SCHEMA_REGISTRY: dict[str, type[BaseModel]] = {
    # Exact 7 Hyper-Specific Observatory Tool I/O Schemas
    "commit_budget_reallocation_input": CommitBudgetReallocationInput,
    "commit_budget_reallocation_output": CommitBudgetReallocationOutput,
    "diagnose_latency_anomaly_input": DiagnoseLatencyAnomalyInput,
    "diagnose_latency_anomaly_output": DiagnoseLatencyAnomalyOutput,
    "draft_executive_briefing_input": DraftExecutiveBriefingInput,
    "draft_executive_briefing_output": DraftExecutiveBriefingOutput,
    "emergency_traffic_failover_input": EmergencyTrafficFailoverInput,
    "emergency_traffic_failover_output": EmergencyTrafficFailoverOutput,
    "inspect_telemetry_input": InspectTelemetryInput,
    "inspect_telemetry_output": InspectTelemetryOutput,
    "retrieve_runbooks_input": RetrieveRunbooksInput,
    "retrieve_runbooks_output": RetrieveRunbooksOutput,
    "simulate_rightsizing_input": SimulateRightsizingInput,
    "simulate_rightsizing_output": SimulateRightsizingOutput,
    # Tool Inputs & Outputs + Governance / Briefing Models (starlight_steward.schemas.models)
    "cost_anomaly_input": CostAnomalyInput,
    "cost_anomaly_output": CostAnomalyOutput,
    "cost_ledger_input": CostLedgerInput,
    "cost_ledger_output": CostLedgerOutput,
    "critique_verdict": CritiqueVerdict,
    "executive_briefing": ExecutiveBriefing,
    "incident_signals_input": IncidentSignalsInput,
    "incident_signals_output": IncidentSignalsOutput,
    "intent_record": IntentRecord,
    "outcome_record": OutcomeRecord,
    "policy_check_input": PolicyCheckInput,
    "policy_check_output": PolicyCheckOutput,
    "remediation_action_input": RemediationActionInput,
    "remediation_action_output": RemediationActionOutput,
    "rightsizing_simulation_input": RightsizingSimulationInput,
    "rightsizing_simulation_output": RightsizingSimulationOutput,
    "root_cause_analysis_input": RootCauseAnalysisInput,
    "root_cause_analysis_output": RootCauseAnalysisOutput,
    "runbook_search_input": RunbookSearchInput,
    "runbook_search_output": RunbookSearchOutput,
    "service_health_input": ServiceHealthInput,
    "service_health_output": ServiceHealthOutput,
    "slo_burn_input": SloBurnInput,
    "slo_burn_output": SloBurnOutput,
    "tool_recovery_envelope": ToolRecoveryEnvelope,
    # Core Domain, Constitution & Audit Models
    "audit_log_envelope": AuditLogEnvelope,
    "cost_anomaly_finding": CostAnomalyFinding,
    "finops_audit_report": FinOpsAuditReport,
    "human_approval_record": HumanApprovalRecord,
    "policy_evaluation_result": PolicyEvaluationResult,
    "regional_cost_breakdown": RegionalCostBreakdown,
    "reliability_triage_report": ReliabilityTriageReport,
    "remediation_execution_receipt": RemediationExecutionReceipt,
    "remediation_proposal": RemediationProposal,
    "rightsizing_recommendation": RightsizingRecommendation,
    "service_health_snapshot": ServiceHealthSnapshot,
    "slo_burn_report": SLOBurnReport,
    "steward_briefing": StewardBriefing,
    "steward_constitution": StewardConstitution,
    "steward_request": StewardRequest,
}


def build_json_schema(schema_name: str) -> dict[str, Any]:
    """Generate a deterministic JSON Schema Draft 2020-12 document for ``schema_name``."""
    if schema_name not in SCHEMA_REGISTRY:
        known = ", ".join(sorted(SCHEMA_REGISTRY))
        raise KeyError(f"Unknown schema {schema_name!r}. Known schemas: {known}")

    model_cls = SCHEMA_REGISTRY[schema_name]
    raw_schema = model_cls.model_json_schema(mode="validation")
    document: dict[str, Any] = {
        "$schema": JSON_SCHEMA_DRAFT_2020_12,
        "$id": f"{SYNTHETIC_SCHEMA_BASE_URI}/{schema_name}.schema.json",
        **raw_schema,
    }
    return document


def render_schema_json(schema_name: str) -> str:
    """Serialize a JSON Schema document with deterministic formatting and trailing newline."""
    return json.dumps(build_json_schema(schema_name), indent=2, sort_keys=True) + "\n"


def export_all_schemas(output_dir: Path) -> list[Path]:
    """Write every registered explicit ``*.schema.json`` file plus ``index.json``."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written_paths: list[Path] = []
    manifest_entries: list[dict[str, str]] = []

    for schema_name in sorted(SCHEMA_REGISTRY):
        content = render_schema_json(schema_name)
        target_path = output_dir / f"{schema_name}.schema.json"
        target_path.write_text(content, encoding="utf-8")
        written_paths.append(target_path)

        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        manifest_entries.append(
            {
                "name": schema_name,
                "file": target_path.name,
                "model": SCHEMA_REGISTRY[schema_name].__name__,
                "schema_id": f"{SYNTHETIC_SCHEMA_BASE_URI}/{schema_name}.schema.json",
                "sha256": digest,
            }
        )

    index_payload = {
        "observatory": "The Grand Cloudspire Observatory",
        "json_schema_draft": JSON_SCHEMA_DRAFT_2020_12,
        "schema_count": len(manifest_entries),
        "schemas": manifest_entries,
    }
    index_path = output_dir / "index.json"
    index_path.write_text(
        json.dumps(index_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    written_paths.append(index_path)

    _LOGGER.info(
        "json_schemas_exported",
        output_dir=str(output_dir),
        schema_count=len(manifest_entries),
    )
    return written_paths


def verify_exported_schemas(output_dir: Path) -> list[str]:
    """Check that exported ``schemas/*.schema.json`` files match live Pydantic models.

    Returns a list of mismatch descriptions (empty list means zero drift).
    """
    mismatches: list[str] = []
    for schema_name in sorted(SCHEMA_REGISTRY):
        expected = render_schema_json(schema_name)
        target_path = output_dir / f"{schema_name}.schema.json"
        if not target_path.exists():
            mismatches.append(f"Missing schema file: {target_path.name}")
            continue
        actual = target_path.read_text(encoding="utf-8")
        if actual != expected:
            mismatches.append(f"Drifted schema file: {target_path.name}")

    index_path = output_dir / "index.json"
    if not index_path.exists():
        mismatches.append("Missing schema manifest: index.json")

    return mismatches
