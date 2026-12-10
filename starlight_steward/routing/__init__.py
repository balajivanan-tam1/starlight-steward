"""Strategic Gemini model routing and transient quota/capacity fallback resilience."""

from __future__ import annotations

from starlight_steward.routing.model_router import (
    ModelTier,
    ResilientModelAdapter,
    RoutingDecision,
    classify_task_complexity,
    get_fallback_chain,
    is_transient_quota_or_capacity_error,
    resolve_model_for_tier,
)

__all__ = [
    "ModelTier",
    "ResilientModelAdapter",
    "RoutingDecision",
    "classify_task_complexity",
    "get_fallback_chain",
    "is_transient_quota_or_capacity_error",
    "resolve_model_for_tier",
]
