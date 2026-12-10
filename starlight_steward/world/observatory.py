"""Unified compatibility facade over ``starlight_steward.domain.observatory_data``.

Ensures ``starlight_steward.world.observatory`` and
``starlight_steward.domain.observatory_data`` share the exact same mutable
synthetic constellation state store.
"""

from __future__ import annotations

from starlight_steward.domain.observatory_data import (
    HistoricalIncidentRunbook as SyntheticRunbook,
)
from starlight_steward.domain.observatory_data import (
    ObservatoryStateStore as ObservatoryWorld,
)
from starlight_steward.domain.observatory_data import (
    ReservedCapacityPool,
    ServiceRegionState,
)
from starlight_steward.domain.observatory_data import (
    get_observatory_state as get_observatory_world,
)
from starlight_steward.domain.observatory_data import (
    reset_observatory_state as reset_observatory_world,
)

__all__ = [
    "ObservatoryWorld",
    "ReservedCapacityPool",
    "ServiceRegionState",
    "SyntheticRunbook",
    "get_observatory_world",
    "reset_observatory_world",
]
