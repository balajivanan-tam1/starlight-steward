"""Diagnostic & Telemetry Observatory tools (Tier 0 Read-Only).

Implements:
- ``inspect_constellation_service_telemetry(service_name, region, window_minutes)``
- ``diagnose_service_latency_anomaly(service_name, region, sensitivity_tier)``
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from google.adk.tools.tool_context import ToolContext
from pydantic import ValidationError

from starlight_steward.domain.observatory_data import get_observatory_state
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import (
    CacheDiagnosticsSnapshot,
    DiagnoseLatencyAnomalyInput,
    DiagnoseLatencyAnomalyOutput,
    InspectTelemetryInput,
    InspectTelemetryOutput,
    RegionNameLiteral,
    ServiceNameLiteral,
    SeverityLiteral,
    TimeWindowLiteral,
    UpstreamDriverDetail,
)
from starlight_steward.tools.errors import (
    build_transient_fault_envelope,
    build_unexpected_error_envelope,
    build_validation_error_envelope,
)

_LOGGER = get_logger(__name__)

_UPSTREAM_DEPENDENCIES: dict[ServiceNameLiteral, tuple[ServiceNameLiteral, ...]] = {
    "starlight-checkout": ("phoenix-cache", "nebula-auth", "moonbeam-ledger"),
    "moonbeam-ledger": ("nebula-auth",),
    "nebula-auth": ("phoenix-cache",),
    "phoenix-cache": (),
    "aurora-stream": ("moonbeam-ledger",),
}

_BASELINE_P99_MS: dict[ServiceNameLiteral, float] = {
    "starlight-checkout": 130.0,
    "moonbeam-ledger": 65.0,
    "nebula-auth": 45.0,
    "phoenix-cache": 35.0,
    "aurora-stream": 85.0,
}

_SENSITIVITY_MULTIPLIER: dict[Literal["relaxed", "standard", "strict"], float] = {
    "relaxed": 2.5,
    "standard": 1.75,
    "strict": 1.25,
}


def _window_minutes_to_label(window_minutes: int) -> TimeWindowLiteral:
    if window_minutes <= 15:
        return "15m"
    if window_minutes <= 60:
        return "1h"
    if window_minutes <= 360:
        return "6h"
    if window_minutes <= 1440:
        return "24h"
    if window_minutes <= 10080:
        return "7d"
    return "30d"


def _record_citation(tool_context: ToolContext | None, source_id: str) -> None:
    if tool_context is None:
        return
    existing = list(tool_context.state.get("observed_citations", []))
    if source_id not in existing:
        existing.append(source_id)
        tool_context.state["observed_citations"] = existing


def inspect_constellation_service_telemetry(
    service_name: str,
    region: str = "sky-west1",
    window_minutes: int = 60,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Inspect synthetic golden-signal telemetry and rolling 30-day SLO burn for one service and region.

    Purpose:
        Retrieve verified synthetic telemetry (availability, latency percentiles, 5xx error rate,
        throughput, active replicas, CPU/memory saturation, traffic routing weight, and cache
        eviction diagnostics) plus multi-window SLO error-budget burn from The Grand Cloudspire
        Observatory watchtower.

    When to use:
        - As the first read-only telemetry probe when investigating service health, latency,
          error rates, saturation, or SLO burn in a specific region.
        - When comparing golden signals across multiple regions (call once per region).
        - Before drafting an executive briefing or validating failover destination headroom.

    When NOT to use:
        - Do NOT use for FinOps cost audits or idle reserved capacity pool analysis
          (use ``simulate_capacity_rightsizing_savings`` instead).
        - Do NOT use to mutate routing weights or replicas (use ``execute_emergency_traffic_failover``
          or ``commit_capacity_budget_reallocation`` instead).
        - Do NOT call on external or non-Observatory services (ART-01).

    Args:
        service_name (str): Authorized Grand Cloudspire Observatory service name.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``. Example: ``"starlight-checkout"``.
        region (str): Authorized Observatory region identifier.
            Valid values: ``"sky-west1"``, ``"sky-east4"``, ``"aether-central1"``.
            Defaults to ``"sky-west1"``. Example: ``"sky-west1"``.
        window_minutes (int): Telemetry lookback aggregation window in minutes.
            Valid range: ``5`` to ``43200`` (5 minutes to 30 days). Defaults to ``60``.
            Example: ``60``.

    Returns:
        dict[str, Any]: JSON-serialized ``InspectTelemetryOutput`` containing:
            - ``schema_version`` (str): Contract version (``"1.0.0"``).
            - ``status`` (str): ``"ok"``.
            - ``service_name`` (str), ``region`` (str), ``window_minutes`` (int).
            - ``traffic_weight_pct`` (int): Live traffic share ``0..100``.
            - ``telemetry`` (dict): ``ServiceHealthOutput`` (``availability_pct``,
              ``p50_latency_ms``, ``p95_latency_ms``, ``p99_latency_ms``, ``error_rate_pct``,
              ``requests_per_second``, ``active_replicas``, ``cpu_utilization_pct``,
              ``memory_utilization_pct``, ``status``, ``source_id``, ``sampled_at_utc``).
            - ``slo_budget`` (dict): ``SloBurnOutput`` (``slo_target_pct``,
              ``error_budget_remaining_pct``, ``burn_rate_1h``, ``burn_rate_6h``,
              ``burn_rate_24h``, ``projected_exhaustion_hours``, ``alert_state``, ``source_id``).
            - ``cache_diagnostics`` (dict | None): ``cache_hit_ratio_pct`` and
              ``evictions_per_second`` when inspecting ``phoenix-cache``.
            - ``citations`` (list[str]): Grounded metric and SLO ``source_id`` references.

    Error/Recovery:
        Never raises unhandled exceptions. On invalid ``service_name``, ``region``, out-of-range
        ``window_minutes``, or transient watchtower timeouts, returns a ``ToolRecoveryEnvelope``
        with ``status="error"``, ``error_code``, ``diagnosis``, ``recovery_instructions``,
        ``valid_options``, and ``suggested_next_tool`` so the caller can self-correct.
    """
    tool_name = "inspect_constellation_service_telemetry"
    try:
        args = InspectTelemetryInput.model_validate(
            {
                "service_name": service_name,
                "region": region,
                "window_minutes": window_minutes,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={"window_minutes_range": "5..43200"},
            suggested_next_tool="inspect_constellation_service_telemetry",
        )

    try:
        store = get_observatory_state()
        if store.consume_transient_fault(tool_name):
            return build_transient_fault_envelope(
                tool_name,
                f"Watchtower telemetry probe timed out for {args.service_name}@{args.region} "
                f"(window={args.window_minutes}m).",
                suggested_next_tool=tool_name,
            )

        window_label = _window_minutes_to_label(args.window_minutes)
        health = store.get_service_health(args.service_name, args.region, window=window_label)
        slo = store.get_slo_burn(args.service_name, args.region, include_projection=True)
        raw_state = store.get_service_region_state(args.service_name, args.region)

        _record_citation(tool_context, health.source_id)
        _record_citation(tool_context, slo.source_id)

        cache_diag = (
            CacheDiagnosticsSnapshot(
                cache_hit_ratio_pct=raw_state.cache_hit_ratio_pct,
                evictions_per_second=raw_state.evictions_per_second or 0.0,
            )
            if raw_state.cache_hit_ratio_pct is not None
            else None
        )
        output = InspectTelemetryOutput(
            service_name=args.service_name,
            region=args.region,
            window_minutes=args.window_minutes,
            traffic_weight_pct=raw_state.traffic_weight_pct,
            telemetry=health,
            slo_budget=slo,
            cache_diagnostics=cache_diag,
            citations=[health.source_id, slo.source_id],
        )
        _LOGGER.info(
            "tool_inspect_constellation_service_telemetry",
            service=args.service_name,
            region=args.region,
            window_minutes=args.window_minutes,
            status=health.status,
            p99_latency_ms=health.p99_latency_ms,
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(tool_name, exc)


def diagnose_service_latency_anomaly(
    service_name: str,
    region: str = "sky-west1",
    sensitivity_tier: str = "standard",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Diagnose latency anomalies and trace upstream dependency blast radius across Cloudspire.

    Purpose:
        Evaluate whether a service's p99 latency exceeds its nominal baseline threshold under a
        configurable sensitivity tier, correlate active watchtower alerts, inspect degraded
        upstream dependencies (e.g., ``phoenix-cache`` shard eviction storms cascading into
        ``starlight-checkout``), and identify healthy failover destination regions.

    When to use:
        - When investigating a latency spike, 5xx surge, or fast SLO burn to uncover root cause
          and cross-service blast radius.
        - Before proposing an emergency traffic failover to confirm ``healthy_failover_candidates``.

    When NOT to use:
        - Do NOT use for FinOps rightsizing or reserved capacity pool audits
          (use ``simulate_capacity_rightsizing_savings`` instead).
        - Do NOT use when you need historical mitigation steps from past incidents
          (pair with ``retrieve_historical_incident_runbooks``).
        - Do NOT call on unrecognized external services (ART-01).

    Args:
        service_name (str): Authorized Grand Cloudspire Observatory service name.
            Valid values: ``"starlight-checkout"``, ``"moonbeam-ledger"``, ``"nebula-auth"``,
            ``"phoenix-cache"``, ``"aurora-stream"``. Example: ``"starlight-checkout"``.
        region (str): Authorized Observatory region identifier.
            Valid values: ``"sky-west1"``, ``"sky-east4"``, ``"aether-central1"``.
            Defaults to ``"sky-west1"``. Example: ``"sky-west1"``.
        sensitivity_tier (str): Anomaly detection threshold multiplier tier.
            Valid values: ``"relaxed"`` (2.5x baseline p99), ``"standard"`` (1.75x baseline p99),
            ``"strict"`` (1.25x baseline p99). Defaults to ``"standard"``. Example: ``"standard"``.

    Returns:
        dict[str, Any]: JSON-serialized ``DiagnoseLatencyAnomalyOutput`` containing:
            - ``schema_version`` (str), ``status`` (str: ``"ok"``).
            - ``service_name`` (str), ``region`` (str), ``sensitivity_tier`` (str).
            - ``anomaly_detected`` (bool), ``severity`` (str: info|low|medium|high|critical).
            - ``observed_p99_ms`` (float), ``baseline_p99_ms`` (float),
              ``threshold_p99_ms`` (float), ``p99_multiplier`` (float).
            - ``slo_burn_rate_1h`` (float), ``error_budget_remaining_pct`` (float).
            - ``blast_radius_services`` (list[str]): Impacted Observatory services.
            - ``upstream_drivers`` (list[dict]): Degraded upstream dependencies with metrics.
            - ``correlated_signals`` (list[dict]): Active watchtower ``IncidentSignalItem`` records.
            - ``healthy_failover_candidates`` (list[str]): Nominal alternate regions.
            - ``citations`` (list[str]), ``diagnosed_at_utc`` (str ISO-8601).

    Error/Recovery:
        Never raises unhandled exceptions. Invalid service/region names, invalid
        ``sensitivity_tier`` values, or transient probe timeouts return a ``ToolRecoveryEnvelope``
        with ``status="error"``, ``error_code``, ``diagnosis``, ``recovery_instructions``,
        ``valid_options``, and ``suggested_next_tool``.
    """
    tool_name = "diagnose_service_latency_anomaly"
    try:
        args = DiagnoseLatencyAnomalyInput.model_validate(
            {
                "service_name": service_name,
                "region": region,
                "sensitivity_tier": sensitivity_tier,
            }
        )
    except ValidationError as exc:
        return build_validation_error_envelope(
            tool_name,
            exc,
            extra_valid_options={"valid_sensitivity_tiers": ["relaxed", "standard", "strict"]},
            suggested_next_tool="inspect_constellation_service_telemetry",
        )

    try:
        store = get_observatory_state()
        if store.consume_transient_fault(tool_name):
            return build_transient_fault_envelope(
                tool_name,
                f"Anomaly correlator timed out for {args.service_name}@{args.region}.",
                suggested_next_tool=tool_name,
            )

        health = store.get_service_health(args.service_name, args.region, window="1h")
        slo = store.get_slo_burn(args.service_name, args.region)
        baseline_p99 = _BASELINE_P99_MS[args.service_name]
        threshold_p99 = round(baseline_p99 * _SENSITIVITY_MULTIPLIER[args.sensitivity_tier], 1)
        p99_ratio = round(health.p99_latency_ms / baseline_p99, 2)
        anomaly_detected = health.p99_latency_ms > threshold_p99 or health.status in {
            "degraded",
            "critical",
        }

        citations: list[str] = [health.source_id, slo.source_id]
        _record_citation(tool_context, health.source_id)
        _record_citation(tool_context, slo.source_id)

        direct_signals = store.list_incident_signals(
            service=args.service_name,
            region=args.region,
            min_severity="low",
        )
        correlated_signals = list(direct_signals)
        for sig in direct_signals:
            citations.append(sig.signal_id)
            _record_citation(tool_context, sig.signal_id)

        upstream_drivers: list[UpstreamDriverDetail] = []
        blast_radius: list[ServiceNameLiteral] = [args.service_name]
        for dep_service in _UPSTREAM_DEPENDENCIES[args.service_name]:
            dep_health = store.get_service_health(dep_service, args.region, window="1h")
            dep_raw = store.get_service_region_state(dep_service, args.region)
            dep_signals = store.list_incident_signals(
                service=dep_service,
                region=args.region,
                min_severity="medium",
            )
            if dep_health.status in {"degraded", "critical"} or dep_signals:
                blast_radius.append(dep_service)
                citations.append(dep_health.source_id)
                _record_citation(tool_context, dep_health.source_id)
                for dsig in dep_signals:
                    correlated_signals.append(dsig)
                    citations.append(dsig.signal_id)
                    _record_citation(tool_context, dsig.signal_id)
                upstream_drivers.append(
                    UpstreamDriverDetail(
                        upstream_service=dep_service,
                        region=args.region,
                        status=dep_health.status,
                        p99_latency_ms=dep_health.p99_latency_ms,
                        cpu_utilization_pct=dep_health.cpu_utilization_pct,
                        memory_utilization_pct=dep_health.memory_utilization_pct,
                        cache_hit_ratio_pct=dep_raw.cache_hit_ratio_pct,
                        evictions_per_second=dep_raw.evictions_per_second,
                        source_id=dep_health.source_id,
                    )
                )

        severity: SeverityLiteral
        if health.status == "critical" or p99_ratio >= 5.0:
            severity = "critical"
        elif anomaly_detected:
            severity = "high"
        else:
            severity = "info"

        all_regions: tuple[RegionNameLiteral, ...] = ("sky-west1", "sky-east4", "aether-central1")
        healthy_failover_regions: list[RegionNameLiteral] = [
            r
            for r in all_regions
            if r != args.region
            and store.get_service_health(args.service_name, r).status == "nominal"
        ]

        output = DiagnoseLatencyAnomalyOutput(
            service_name=args.service_name,
            region=args.region,
            sensitivity_tier=args.sensitivity_tier,
            anomaly_detected=anomaly_detected,
            severity=severity,
            observed_p99_ms=health.p99_latency_ms,
            baseline_p99_ms=baseline_p99,
            threshold_p99_ms=threshold_p99,
            p99_multiplier=p99_ratio,
            slo_burn_rate_1h=slo.burn_rate_1h,
            error_budget_remaining_pct=slo.error_budget_remaining_pct,
            blast_radius_services=blast_radius,
            upstream_drivers=upstream_drivers,
            correlated_signals=correlated_signals,
            healthy_failover_candidates=healthy_failover_regions,
            citations=list(dict.fromkeys(citations)),
            diagnosed_at_utc=datetime.now(UTC),
        )
        _LOGGER.info(
            "tool_diagnose_service_latency_anomaly",
            service=args.service_name,
            region=args.region,
            anomaly_detected=anomaly_detected,
            severity=severity,
            p99_multiplier=p99_ratio,
            upstream_driver_count=len(upstream_drivers),
        )
        return output.model_dump(mode="json")
    except Exception as exc:
        return build_unexpected_error_envelope(tool_name, exc)
