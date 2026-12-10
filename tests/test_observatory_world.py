"""Unit tests for starlight_steward.domain.observatory_data and world facade."""

from __future__ import annotations

import pytest

from starlight_steward.domain import (
    ObservatoryStateStore,
    get_observatory_state,
    reset_observatory_state,
)
from starlight_steward.schemas.common import ObservatoryRegion, ObservatoryService
from starlight_steward.world import get_observatory_world, reset_observatory_world


@pytest.mark.unit
def test_seeded_multi_signal_incident_and_all_fifteen_deployments() -> None:
    store = ObservatoryStateStore()
    services, regions = store.list_valid_targets()
    assert len(services) == 5
    assert len(regions) == 3

    for svc in ObservatoryService:
        for reg in ObservatoryRegion:
            health = store.get_service_health(svc.value, reg.value)
            slo = store.get_slo_burn(svc.value, reg.value)
            ledger = store.get_cost_ledger(svc.value, reg.value)
            assert health.service == svc.value
            assert slo.region == reg.value
            assert ledger.total_usd > 0.0

    # Active Incident #1: starlight-checkout p99 spike to 1,420ms in sky-west1
    checkout_west = store.get_service_health("starlight-checkout", "sky-west1")
    assert checkout_west.status == "critical"
    assert checkout_west.p99_latency_ms == 1420.0

    checkout_slo = store.get_slo_burn("starlight-checkout", "sky-west1")
    assert checkout_slo.alert_state == "fast_burn_warning"
    assert checkout_slo.burn_rate_1h >= 14.4
    assert checkout_slo.projected_exhaustion_hours is not None

    # Driven by phoenix-cache shard eviction storm in sky-west1
    phoenix_west = store.get_service_health("phoenix-cache", "sky-west1")
    assert phoenix_west.status == "degraded"
    assert phoenix_west.memory_utilization_pct >= 95.0
    signals = store.list_incident_signals(region="sky-west1", min_severity="high")
    assert any("1,420ms" in s.title for s in signals)
    assert any("eviction storm" in s.title.lower() for s in signals)

    # Active Incident #2: aurora-stream idle compute crystal cluster wasting $14,800/month
    anomalies = store.list_cost_anomalies(service="aurora-stream", region="aether-central1")
    assert len(anomalies) == 1
    assert "$14,800/month" in anomalies[0].likely_driver

    aurora_pool = store.get_reserved_capacity_pool("pool-aether-aurora-crystals")
    assert aurora_pool.service == "aurora-stream"
    assert aurora_pool.region == "aether-central1"
    assert aurora_pool.wasted_monthly_usd == 14800.0
    assert aurora_pool.reallocation_eligible is True
    assert aurora_pool.idle_crystals == 24
    assert aurora_pool.utilization_pct == 25.0


@pytest.mark.unit
def test_historical_runbook_search_and_reserved_capacity_pools() -> None:
    store = ObservatoryStateStore()

    checkout_matches = store.search_runbooks(
        "starlight-checkout 1420 p99 phoenix-cache eviction storm",
        service="starlight-checkout",
    )
    assert len(checkout_matches) >= 1
    assert checkout_matches[0].runbook_id == "rb-checkout-cache-cascade-01"

    finops_matches = store.search_runbooks("aurora-stream idle compute crystal cluster 14800")
    assert any(m.runbook_id == "rb-aurora-idle-crystals-04" for m in finops_matches)

    unrelated = store.search_runbooks("quantum banana telescope")
    assert unrelated == []

    eligible_pools = store.list_reserved_capacity_pools(only_reallocation_eligible=True)
    assert any(p.pool_id == "pool-aether-aurora-crystals" for p in eligible_pools)

    with pytest.raises(KeyError, match="Unknown reserved capacity pool"):
        store.get_reserved_capacity_pool("pool-does-not-exist")


@pytest.mark.unit
def test_live_failover_budget_reallocation_and_reset_observatory_state() -> None:
    store = reset_observatory_state()
    assert store is get_observatory_state()
    assert store is get_observatory_world()

    # Transient fault injection
    store.inject_transient_fault("inspect_observatory_service_health", count=2)
    assert store.consume_transient_fault("inspect_observatory_service_health") is True
    assert store.consume_transient_fault("inspect_observatory_service_health") is True
    assert store.consume_transient_fault("inspect_observatory_service_health") is False

    # Approved regional failover visibly relieves starlight-checkout 1,420ms spike
    f_before, f_after = store.apply_traffic_failover(
        "starlight-checkout", "sky-west1", "sky-east4", 50
    )
    assert f_before["sky-west1_p99_ms"] == 1420.0
    assert float(f_after["sky-west1_p99_ms"]) < 1100.0
    assert f_after["sky-west1_weight_pct"] == 50
    assert f_after["sky-east4_weight_pct"] == 50
    assert store.get_service_health("starlight-checkout", "sky-west1").status == "recovering"

    # Approved budget reallocation reclaims $14,800/mo idle crystal cluster waste cleanly
    b_before, b_after = store.apply_budget_reallocation(
        "pool-aether-aurora-crystals",
        14800.0,
        target_service="phoenix-cache",
        target_region="sky-west1",
    )
    assert b_before["wasted_monthly_usd"] == 14800.0
    assert b_after["wasted_monthly_usd"] == 0.0
    assert b_after["crystals_released"] == 24
    assert store.list_cost_anomalies(service="aurora-stream", region="aether-central1") == []

    # Approved replica rightsizing on phoenix-cache@sky-east4
    r_before, r_after = store.apply_replica_plan("phoenix-cache", "sky-east4", 4)
    assert r_before["active_replicas"] == 6
    assert r_after["active_replicas"] == 4
    assert float(r_after["compute_usd"]) == float(r_before["compute_usd"]) - 420.0

    # Live constellation snapshot reflects all mutations
    snapshot = store.get_constellation_snapshot()
    assert snapshot["deployment_count"] == 15
    assert snapshot["applied_mutations_count"] == 3

    # Ineligible pool & invalid reallocation amount rejected cleanly
    with pytest.raises(ValueError, match="not eligible"):
        store.apply_budget_reallocation("pool-west-ledger-quorum", 100.0)
    with pytest.raises(ValueError, match="reclaim_monthly_usd"):
        store.apply_budget_reallocation("pool-east-phoenix-standby", 99999.0)

    # Approval ledger
    approval = store.record_approval(
        proposal_id="prop-test-01",
        approver_handle="steward-lead",
        decision="approved",
        comment="Verified rollback readiness.",
    )
    assert approval.approval_id.startswith("seal-")
    assert len(store.approval_records) == 1

    # reset_observatory_state() restores seeded baseline deterministically
    reset_observatory_world()
    assert store.get_service_health("starlight-checkout", "sky-west1").status == "critical"
    assert store.get_service_health("starlight-checkout", "sky-west1").p99_latency_ms == 1420.0
    assert store.get_reserved_capacity_pool("pool-aether-aurora-crystals").wasted_monthly_usd == 14800.0
    assert store.get_service_health("phoenix-cache", "sky-east4").active_replicas == 6
    assert len(store.approval_records) == 0
    assert len(store.mutation_history) == 0
