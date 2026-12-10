"""Focused unit tests for explicit JSON Schemas and Secure Secret Management."""

from __future__ import annotations

import io
import json
import traceback
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from pydantic import SecretStr, ValidationError

from starlight_steward.config.secrets import (
    InvalidSecretNameError,
    SecretBackendUnavailableError,
    SecretManagerClient,
    SecretNotFoundError,
)
from starlight_steward.config.settings import Settings
from starlight_steward.logging import configure_logging
from starlight_steward.schemas.models import (
    CostLedgerInput,
    CostLedgerOutput,
    CritiqueVerdict,
    ExecutiveBriefing,
    IntentRecord,
    OutcomeRecord,
    PolicyCheckInput,
    PolicyCheckOutput,
    RemediationActionInput,
    ServiceHealthInput,
    ServiceHealthOutput,
    SloBurnOutput,
    ToolRecoveryEnvelope,
)
from starlight_steward.schemas.registry import (
    JSON_SCHEMA_DRAFT_2020_12,
    SCHEMA_REGISTRY,
    verify_exported_schemas,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = REPO_ROOT / "schemas"


@dataclass
class _MockPayload:
    data: bytes


@dataclass
class _MockSecretVersionResponse:
    payload: _MockPayload


class _MockGcpSecretClient:
    def __init__(self, store: dict[str, bytes], *, fail_with: Exception | None = None) -> None:
        self._store = store
        self._fail_with = fail_with
        self.requested_resources: list[str] = []

    def access_secret_version(self, *, request: dict[str, str]) -> _MockSecretVersionResponse:
        resource = request["name"]
        self.requested_resources.append(resource)
        if self._fail_with is not None:
            raise self._fail_with
        if resource not in self._store:

            class NotFound(Exception):
                pass

            raise NotFound(resource)
        return _MockSecretVersionResponse(payload=_MockPayload(data=self._store[resource]))


# ---------------------------------------------------------------------------
# Secret Management Tests
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_secret_manager_client_gcp_ttl_cache_and_safe_repr() -> None:
    log_stream = io.StringIO()
    configure_logging(log_level="DEBUG", stream=log_stream, force=True)

    raw_secret = "synthetic-observatory-api-credential-42"
    clock_now = [500.0]
    mock_gcp = _MockGcpSecretClient(
        {
            "projects/cloudspire-demo/secrets/GOOGLE_API_KEY/versions/latest": raw_secret.encode(
                "utf-8"
            )
        }
    )
    client = SecretManagerClient(
        project_id="cloudspire-demo",
        enable_cloud_secret_manager=True,
        ttl_seconds=120,
        environ={},
        gcp_client=mock_gcp,
        clock=lambda: clock_now[0],
    )

    first_val, first_meta = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert isinstance(first_val, SecretStr)
    assert first_val.get_secret_value() == raw_secret
    assert first_meta.backend == "gcp_secret_manager"
    assert first_meta.cached is False
    assert mock_gcp.requested_resources == [
        "projects/cloudspire-demo/secrets/GOOGLE_API_KEY/versions/latest"
    ]

    # Cache hit within TTL avoids a second GCP RPC
    clock_now[0] = 560.0
    second_val, second_meta = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert second_val.get_secret_value() == raw_secret
    assert second_meta.cached is True
    assert len(mock_gcp.requested_resources) == 1

    # Cache expiry triggers refresh
    clock_now[0] = 625.0
    _, third_meta = client.get_secret_with_metadata("GOOGLE_API_KEY")
    assert third_meta.cached is False
    assert len(mock_gcp.requested_resources) == 2

    # Safe __repr__, __str__, traceback, and structured logs never expose raw secret
    assert raw_secret not in repr(client)
    assert raw_secret not in str(client)
    assert raw_secret not in log_stream.getvalue()


@pytest.mark.unit
def test_secret_manager_client_graceful_env_fallback_and_strict_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Fallback when GCP secret is missing
    mock_missing = _MockGcpSecretClient({})
    client = SecretManagerClient(
        project_id="cloudspire-demo",
        enable_cloud_secret_manager=True,
        allow_env_fallback=True,
        environ={"OBSERVATORY_HMAC_KEY": "local-env-hmac-synthetic"},
        gcp_client=mock_missing,
    )
    resolved, meta = client.get_secret_with_metadata("OBSERVATORY_HMAC_KEY")
    assert resolved.get_secret_value() == "local-env-hmac-synthetic"
    assert meta.backend == "env"

    # Fallback when GCP client raises transport error
    mock_error = _MockGcpSecretClient({}, fail_with=ConnectionError("offline"))
    offline_client = SecretManagerClient(
        project_id="cloudspire-demo",
        enable_cloud_secret_manager=True,
        allow_env_fallback=True,
        environ={"OBSERVATORY_HMAC_KEY": "offline-fallback-synthetic"},
        gcp_client=mock_error,
    )
    resolved_offline = offline_client.get_secret("OBSERVATORY_HMAC_KEY")
    assert resolved_offline.get_secret_value() == "offline-fallback-synthetic"

    # Strict mode raises when optional gcp dependency is missing
    real_import = __import__

    def _fail_gcp_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == "google.cloud":
            raise ImportError("no gcp extra installed")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", _fail_gcp_import)
    strict_client = SecretManagerClient(
        project_id="cloudspire-demo",
        enable_cloud_secret_manager=True,
        allow_env_fallback=False,
        environ={"GOOGLE_API_KEY": "should-not-fallback"},
    )
    with pytest.raises(SecretBackendUnavailableError):
        strict_client.get_secret("GOOGLE_API_KEY")


@pytest.mark.unit
def test_settings_secret_str_and_traceback_redaction() -> None:
    secret_val = "synthetic-do-not-leak-token-777"
    settings = Settings(_env_file=None, GOOGLE_API_KEY=secret_val)
    assert isinstance(settings.google_api_key, SecretStr)
    assert secret_val not in repr(settings)
    assert secret_val not in str(settings)
    assert "[REDACTED]" in repr(settings)

    try:
        raise ValueError(f"Config dump: {settings!r}")
    except ValueError:
        formatted_tb = traceback.format_exc()
    assert secret_val not in formatted_tb


@pytest.mark.unit
def test_secret_name_and_placeholder_validation() -> None:
    client = SecretManagerClient(
        enable_cloud_secret_manager=False,
        environ={"GOOGLE_API_KEY": "your-key-here"},
    )
    with pytest.raises(SecretNotFoundError, match="placeholder"):
        client.get_secret("GOOGLE_API_KEY")

    with pytest.raises(InvalidSecretNameError):
        client.get_secret("../bad/path")


# ---------------------------------------------------------------------------
# Explicit JSON Schema Contract Tests
# ---------------------------------------------------------------------------


@pytest.mark.schema
def test_exported_schemas_match_draft_2020_12_and_forbid_extra_fields() -> None:
    assert verify_exported_schemas(SCHEMAS_DIR) == []

    required_contract_files = (
        "service_health_input",
        "service_health_output",
        "slo_burn_input",
        "slo_burn_output",
        "cost_ledger_input",
        "cost_ledger_output",
        "policy_check_input",
        "policy_check_output",
        "remediation_action_input",
        "remediation_action_output",
        "tool_recovery_envelope",
        "critique_verdict",
        "intent_record",
        "outcome_record",
        "executive_briefing",
    )
    for name in required_contract_files:
        assert name in SCHEMA_REGISTRY
        schema_path = SCHEMAS_DIR / f"{name}.schema.json"
        assert schema_path.exists()
        doc = json.loads(schema_path.read_text(encoding="utf-8"))
        assert doc["$schema"] == JSON_SCHEMA_DRAFT_2020_12
        assert doc.get("additionalProperties") is False
        jsonschema.Draft202012Validator.check_schema(doc)


@pytest.mark.schema
def test_core_governance_and_tool_models_enforce_bounds_patterns_and_literals() -> None:
    now = datetime(2026, 12, 10, 19, 25, tzinfo=UTC)

    # Reject non-Observatory service and region Literals
    with pytest.raises(ValidationError):
        ServiceHealthInput.model_validate({"service": "external-payments", "region": "sky-west1"})
    with pytest.raises(ValidationError):
        CostLedgerInput.model_validate({"service": "moonbeam-ledger", "region": "us-east-1"})

    # Reject out-of-bounds percentage (> 100.0) and bad source_id pattern
    with pytest.raises(ValidationError):
        ServiceHealthOutput(
            service="nebula-auth",
            region="sky-east4",
            window="1h",
            status="nominal",
            availability_pct=105.0,
            p50_latency_ms=10.0,
            p95_latency_ms=20.0,
            p99_latency_ms=30.0,
            error_rate_pct=0.0,
            requests_per_second=500.0,
            active_replicas=4,
            cpu_utilization_pct=30.0,
            memory_utilization_pct=40.0,
            source_id="metric:nebula-auth:sky-east4:golden",
            sampled_at_utc=now,
        )

    # Reject unreconciled CostLedgerOutput
    with pytest.raises(ValidationError, match="reconcile"):
        CostLedgerOutput(
            service="phoenix-cache",
            region="aether-central1",
            period_label="2026-12-MTD",
            compute_usd=500.0,
            storage_usd=100.0,
            network_egress_usd=50.0,
            observability_usd=25.0,
            total_usd=900.0,
            budget_cap_usd=11500.0,
            budget_utilization_pct=7.8,
            source_id="ledger:phoenix-cache:aether-central1:mtd",
            sampled_at_utc=now,
        )

    # Reject bad ID prefix patterns and invalid remediation failover
    with pytest.raises(ValidationError):
        PolicyCheckInput(
            proposal_id="invalid-prefix",
            action="scale_replicas",
            service="aurora-stream",
            region="sky-west1",
            rollback_plan="Revert aurora-stream replicas cleanly.",
        )

    with pytest.raises(ValidationError, match="failover_target_region"):
        RemediationActionInput(
            proposal_id="prop-failover-01",
            action="shift_regional_traffic",
            service="starlight-checkout",
            region="sky-west1",
            failover_target_region=None,
            rollback_plan="Restore 100% traffic to sky-west1.",
        )

    # Validate positive round-trip of all five required governance & briefing contracts
    envelope = ToolRecoveryEnvelope(
        envelope_id="rec-probe-01",
        tool_name="get_slo_burn",
        status="ok",
        attempt_number=1,
        max_attempts=3,
        payload={"burn_rate_1h": 1.2},
        recorded_at_utc=now,
    )
    critique = CritiqueVerdict(
        verdict_id="crt-audit-01",
        decision="PASS",
        overall_score=0.97,
        domain_containment_ok=True,
        evidence_grounding_ok=True,
        wax_seal_compliance_ok=True,
        zero_pii_ok=True,
        output_contract_ok=True,
        reviewed_at_utc=now,
    )
    intent = IntentRecord(
        intent_id="int-obs-01",
        session_id="sess-001",
        primary_domain="reliability",
        target_services=["moonbeam-ledger"],
        target_regions=["aether-central1"],
        selected_specialists=["telemetry_scout", "observatory_scribe"],
        autonomy_tier="tier_0_read_only",
        requires_wax_seal=False,
        confidence=0.96,
        summary="Inspect moonbeam-ledger availability and SLO burn in aether-central1.",
        recorded_at_utc=now,
    )
    outcome = OutcomeRecord(
        outcome_id="out-obs-01",
        intent_id="int-obs-01",
        session_id="sess-001",
        status="completed",
        executing_agents=["telemetry_scout", "observatory_scribe"],
        tools_invoked=["get_service_health", "get_slo_burn"],
        policy_verdict="allow",
        critique_decision="PASS",
        citation_ids=["slo:moonbeam-ledger:aether-central1:30d"],
        duration_ms=185.0,
        summary="moonbeam-ledger operating nominally in aether-central1.",
        recorded_at_utc=now,
    )
    briefing = ExecutiveBriefing(
        briefing_id="brf-obs-01",
        greeting="Clear skies over The Grand Cloudspire Observatory!",
        headline="moonbeam-ledger nominal in aether-central1",
        severity="info",
        affected_services=["moonbeam-ledger"],
        affected_regions=["aether-central1"],
        executive_summary="moonbeam-ledger meets its 99.99% SLO target in aether-central1 with 94.2% error budget remaining.",
        slo_highlights=[
            SloBurnOutput(
                service="moonbeam-ledger",
                region="aether-central1",
                slo_target_pct=99.99,
                error_budget_remaining_pct=94.2,
                burn_rate_1h=0.4,
                burn_rate_6h=0.5,
                burn_rate_24h=0.6,
                alert_state="healthy",
                source_id="slo:moonbeam-ledger:aether-central1:30d",
                evaluated_at_utc=now,
            )
        ],
        pending_wax_seal_actions=[
            PolicyCheckOutput(
                proposal_id="prop-none-01",
                autonomy_tier="tier_0_read_only",
                verdict="allow",
                requires_wax_seal_approval=False,
                evaluated_at_utc=now,
            )
        ],
        citations=["slo:moonbeam-ledger:aether-central1:30d"],
        next_steps=["Continue routine watchtower monitoring."],
        critique_verdict=critique,
        generated_at_utc=now,
    )

    for schema_name, instance in (
        ("tool_recovery_envelope", envelope),
        ("critique_verdict", critique),
        ("intent_record", intent),
        ("outcome_record", outcome),
        ("executive_briefing", briefing),
    ):
        schema_doc = json.loads((SCHEMAS_DIR / f"{schema_name}.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=instance.model_dump(mode="json"), schema=schema_doc)
