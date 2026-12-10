"""Guided Error Handling and ``ToolRecoveryEnvelope`` builders for Observatory tools.

Guarantees that NO Starlight Steward tool ever crashes with an unhandled
exception. Every validation error, domain violation, out-of-range parameter,
identical failover region, missing runbook, or unexpected runtime error is
converted into a strict Pydantic ``ToolRecoveryEnvelope`` serialized via
``model_dump(mode="json")`` with:

- ``status="error"``
- ``error_code``
- ``diagnosis``
- ``recovery_instructions``
- ``valid_options``
- ``suggested_next_tool``
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import ValidationError

from starlight_steward.logging import get_logger
from starlight_steward.schemas.common import ObservatoryRegion, ObservatoryService
from starlight_steward.schemas.models import ToolRecoveryEnvelope

_LOGGER = get_logger(__name__)

VALID_SERVICES: tuple[str, ...] = tuple(s.value for s in ObservatoryService)
VALID_REGIONS: tuple[str, ...] = tuple(r.value for r in ObservatoryRegion)
VALID_SERVICES_STR = ", ".join(VALID_SERVICES)
VALID_REGIONS_STR = ", ".join(VALID_REGIONS)

_DEFAULT_SUGGESTED_NEXT_TOOL: dict[str, str] = {
    "inspect_constellation_service_telemetry": "inspect_constellation_service_telemetry",
    "diagnose_service_latency_anomaly": "inspect_constellation_service_telemetry",
    "simulate_capacity_rightsizing_savings": "simulate_capacity_rightsizing_savings",
    "retrieve_historical_incident_runbooks": "diagnose_service_latency_anomaly",
    "execute_emergency_traffic_failover": "diagnose_service_latency_anomaly",
    "commit_capacity_budget_reallocation": "simulate_capacity_rightsizing_savings",
    "draft_executive_observatory_briefing": "inspect_constellation_service_telemetry",
}


def _new_envelope_id(tool_name: str) -> str:
    short_hex = uuid.uuid4().hex[:8]
    token = tool_name.replace("_", "-")[:20].strip("-")
    return f"rec-{token}-{short_hex}"


def build_ok_envelope(
    tool_name: str,
    payload: dict[str, Any],
    *,
    attempt_number: int = 1,
    max_attempts: int = 3,
    recovered: bool = False,
    fallback_used: bool = False,
) -> dict[str, Any]:
    """Build a schema-validated success ``ToolRecoveryEnvelope`` dict."""
    envelope = ToolRecoveryEnvelope(
        envelope_id=_new_envelope_id(tool_name),
        tool_name=tool_name,
        status="recovered" if recovered else "ok",
        attempt_number=attempt_number,
        max_attempts=max_attempts,
        fallback_used=fallback_used,
        payload=payload,
        recorded_at_utc=datetime.now(UTC),
    )
    return envelope.model_dump(mode="json")


def build_error_envelope(
    tool_name: str,
    *,
    error_code: str,
    diagnosis: str,
    recovery_instructions: str,
    valid_options: dict[str, Any] | None = None,
    suggested_next_tool: str | None = None,
    payload: dict[str, Any] | None = None,
    attempt_number: int = 1,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Build a schema-validated guided error ``ToolRecoveryEnvelope`` with ``status='error'``."""
    next_tool = suggested_next_tool or _DEFAULT_SUGGESTED_NEXT_TOOL.get(
        tool_name,
        "inspect_constellation_service_telemetry",
    )
    envelope = ToolRecoveryEnvelope(
        envelope_id=_new_envelope_id(tool_name),
        tool_name=tool_name,
        status="error",
        attempt_number=attempt_number,
        max_attempts=max_attempts,
        error_code=error_code,
        diagnosis=diagnosis[:600],
        recovery_instructions=recovery_instructions[:600],
        valid_options=valid_options or {},
        suggested_next_tool=next_tool,
        error_message=diagnosis[:600],
        reflection_hint=recovery_instructions[:500],
        fallback_used=False,
        payload=payload or {},
        recorded_at_utc=datetime.now(UTC),
    )
    _LOGGER.warning(
        "observatory_tool_guided_error",
        tool_name=tool_name,
        status="error",
        error_code=error_code,
        suggested_next_tool=next_tool,
        attempt_number=attempt_number,
    )
    return envelope.model_dump(mode="json")


def build_validation_error_envelope(
    tool_name: str,
    exc: ValidationError,
    *,
    extra_valid_options: dict[str, Any] | None = None,
    suggested_next_tool: str | None = None,
) -> dict[str, Any]:
    """Convert a Pydantic ``ValidationError`` into a rich guided ``ToolRecoveryEnvelope``."""
    errors = exc.errors()
    fields = {str(err["loc"][0]) for err in errors if err.get("loc")}
    first_msg = errors[0]["msg"] if errors else str(exc)
    error_types = {str(err.get("type", "")) for err in errors}

    base_valid_options: dict[str, Any] = {
        "valid_services": list(VALID_SERVICES),
        "valid_regions": list(VALID_REGIONS),
    }
    if extra_valid_options:
        base_valid_options.update(extra_valid_options)

    # Identical source_region == target_region on emergency failover
    if "differ from source_region" in first_msg:
        return build_error_envelope(
            tool_name,
            error_code="IDENTICAL_FAILOVER_REGIONS",
            diagnosis=f"Invalid failover routing: {first_msg}",
            recovery_instructions=(
                "Choose a healthy destination target_region strictly different from source_region "
                f"(valid regions: {VALID_REGIONS_STR}). Run diagnose_service_latency_anomaly first "
                "to confirm healthy_failover_candidates."
            ),
            valid_options=base_valid_options,
            suggested_next_tool=suggested_next_tool or "diagnose_service_latency_anomaly",
        )

    # Unknown or external Observatory service (ART-01)
    if fields & {"service", "service_name", "impacted_services"}:
        return build_error_envelope(
            tool_name,
            error_code="UNKNOWN_OBSERVATORY_SERVICE",
            diagnosis=f"ART-01 domain boundary violation: unrecognized service ({first_msg}).",
            recovery_instructions=(
                f"Retry using one of the 5 authorized Grand Cloudspire Observatory services: "
                f"{VALID_SERVICES_STR}. If the user requested a real-world or external service, "
                "transparently refuse citing ART-01."
            ),
            valid_options=base_valid_options,
            suggested_next_tool=suggested_next_tool or "inspect_constellation_service_telemetry",
        )

    # Unknown or external Observatory region (ART-01)
    if fields & {"region", "source_region", "target_region", "failover_target_region"}:
        return build_error_envelope(
            tool_name,
            error_code="UNKNOWN_OBSERVATORY_REGION",
            diagnosis=f"ART-01 domain boundary violation: unrecognized region ({first_msg}).",
            recovery_instructions=(
                f"Retry using one of the 3 authorized Grand Cloudspire Observatory regions: "
                f"{VALID_REGIONS_STR}."
            ),
            valid_options=base_valid_options,
            suggested_next_tool=suggested_next_tool or "inspect_constellation_service_telemetry",
        )

    # Out-of-range numeric bounds (ge/le/gt/lt) or non-zero budget delta
    if error_types & {
        "greater_than_equal",
        "less_than_equal",
        "greater_than",
        "less_than",
    } or "must be non-zero" in first_msg:
        summary = "; ".join(
            f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'out of range')}"
            for err in errors[:3]
        )
        return build_error_envelope(
            tool_name,
            error_code="OUT_OF_RANGE_INPUT",
            diagnosis=f"Input value out of allowed schema bounds: {summary}.",
            recovery_instructions=(
                "Adjust the out-of-range numeric argument to fall within the bounds listed in "
                "valid_options and retry the tool call."
            ),
            valid_options=base_valid_options,
            suggested_next_tool=suggested_next_tool,
        )

    summary = "; ".join(
        f"{'.'.join(str(p) for p in err.get('loc', ()))}: {err.get('msg', 'invalid')}"
        for err in errors[:3]
    )
    return build_error_envelope(
        tool_name,
        error_code="INVALID_TOOL_ARGUMENTS",
        diagnosis=f"Strict Pydantic argument validation failed: {summary}.",
        recovery_instructions=(
            "Correct the invalid field(s) using the permitted types, lengths, and enum values "
            "shown in valid_options, then retry."
        ),
        valid_options=base_valid_options,
        suggested_next_tool=suggested_next_tool,
    )


def build_transient_fault_envelope(
    tool_name: str,
    detail: str,
    *,
    suggested_next_tool: str | None = None,
) -> dict[str, Any]:
    """Return a guided error envelope for simulated watchtower transient faults."""
    return build_error_envelope(
        tool_name,
        error_code="TRANSIENT_WATCHTOWER_TIMEOUT",
        diagnosis=detail,
        recovery_instructions=(
            "Transient synthetic watchtower probe timeout. Retry the exact same tool call "
            "once or inspect another region if retries are exhausted."
        ),
        valid_options={
            "valid_services": list(VALID_SERVICES),
            "valid_regions": list(VALID_REGIONS),
        },
        suggested_next_tool=suggested_next_tool or tool_name,
    )


def build_unexpected_error_envelope(
    tool_name: str,
    exc: Exception,
    *,
    suggested_next_tool: str | None = None,
) -> dict[str, Any]:
    """Catch-all safety net converting unexpected runtime exceptions into a guided envelope."""
    exc_name = type(exc).__name__
    _LOGGER.exception("observatory_tool_unexpected_error", tool_name=tool_name, error_type=exc_name)
    return build_error_envelope(
        tool_name,
        error_code="UNEXPECTED_TOOL_ERROR",
        diagnosis=f"Unexpected internal error ({exc_name}) while executing {tool_name}.",
        recovery_instructions=(
            "Do not fabricate metrics. Verify inputs against valid_options, try an alternate "
            "read-only diagnostic tool, or report the degraded observatory probe to the operator."
        ),
        valid_options={
            "valid_services": list(VALID_SERVICES),
            "valid_regions": list(VALID_REGIONS),
        },
        suggested_next_tool=suggested_next_tool or "inspect_constellation_service_telemetry",
    )
