"""Strategic Model Router & Transient Quota Fallback Adapter for Starlight Steward.

Maps operational roles and task complexity onto three tiered Gemini model strata
configured via ``Settings``:

- ``ModelTier.FAST_TRIAGE`` -> ``settings.fast_model`` (default ``gemini-3.8-flash``)
- ``ModelTier.BALANCED_EXECUTION`` -> ``settings.execution_model`` (default ``gemini-4-hydrogen``)
- ``ModelTier.FRONTIER_REASONING`` -> ``settings.reasoning_model`` (default ``gemini-4-carbon``)

Provides:
- ``classify_task_complexity(query)`` returning a strict ``RoutingDecision`` with
  ordered ``fallback_models``, rationale, and relative cost multiplier.
- ``ResilientModelAdapter(BaseLlm)`` implementing ADK's ``BaseLlm`` interface and
  ``execute_with_fallback(...)`` to gracefully degrade down ``fallback_models`` on
  transient HTTP ``429`` / ``503`` quota or capacity errors while emitting structured
  ``model.routed`` and ``model.fallback_triggered`` JSON logs.
"""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Awaitable, Callable
from enum import StrEnum
from typing import Final, TypeVar

from google.adk.models import Gemini
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.observability.logging import get_observability_logger

_LOGGER = get_observability_logger("starlight_steward.routing.model_router")

_T = TypeVar("_T")


class ModelTier(StrEnum):
    """Three-tier strategic Gemini model hierarchy for The Grand Cloudspire Observatory."""

    FAST_TRIAGE = "fast_triage"
    BALANCED_EXECUTION = "balanced_execution"
    FRONTIER_REASONING = "frontier_reasoning"


_TIER_COST_MULTIPLIER: Final[dict[ModelTier, float]] = {
    ModelTier.FAST_TRIAGE: 1.0,
    ModelTier.BALANCED_EXECUTION: 2.5,
    ModelTier.FRONTIER_REASONING: 6.0,
}

_FRONTIER_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("root_cause_synthesis", re.compile(r"\b(root\s*cause|rca|causal|why\s+is|diagnos\w+.*cascade)\b", re.IGNORECASE)),
    ("multi_signal_correlation", re.compile(r"\b(multi[- ]signal|correlat\w+|cross[- ]region|cross[- ]service|blast\s*radius)\b", re.IGNORECASE)),
    ("multi_constraint_planning", re.compile(r"\b(remediation\s+plan|trade[- ]?off|multi[- ]constraint|architect\w+|postmortem)\b", re.IGNORECASE)),
    ("dual_reliability_finops", re.compile(r"\b(latency|p99|slo|eviction|outage)\b.*\b(cost|finops|budget|saving|usd|waste)\b|\b(cost|finops|budget|saving|usd|waste)\b.*\b(latency|p99|slo|eviction|outage)\b", re.IGNORECASE)),
)

_EXECUTION_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("emergency_failover_action", re.compile(r"\b(failover|shift\s+traffic|traffic\s+shift|reroute|evacuate)\b", re.IGNORECASE)),
    ("budget_commit_action", re.compile(r"\b(commit|reallocate|apply\s+rightsizing|budget\s+delta|wax[- ]?seal)\b", re.IGNORECASE)),
    ("executive_briefing_draft", re.compile(r"\b(briefing|starlight\s+scroll|executive\s+summary|incident\s+report|draft)\b", re.IGNORECASE)),
    ("remediation_execution", re.compile(r"\b(execute|remediat\w+|mitigat\w+|rollback)\b", re.IGNORECASE)),
)

_TRANSIENT_ERROR_MARKERS: Final[tuple[str, ...]] = (
    "429",
    "503",
    "resource_exhausted",
    "resource exhausted",
    "rate limit",
    "rate_limit",
    "quota",
    "service unavailable",
    "unavailable",
    "overloaded",
    "too many requests",
)


class RoutingDecision(BaseModel):
    """Structured strategic model-routing decision with ordered fallback chain."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tier: ModelTier = Field(description="Selected strategic Gemini model tier.")
    primary_model: str = Field(
        min_length=3,
        max_length=120,
        description="Primary Gemini model identifier selected for this task.",
    )
    fallback_models: list[str] = Field(
        min_length=1,
        description="Ordered fallback model chain beginning with primary_model.",
    )
    rationale: str = Field(
        min_length=8,
        max_length=500,
        description="Human-readable rationale explaining the tier assignment.",
    )
    estimated_cost_multiplier: float = Field(
        ge=0.5,
        le=20.0,
        description="Estimated relative per-token cost multiplier vs FAST_TRIAGE (1.0x).",
    )
    matched_signals: list[str] = Field(
        default_factory=list,
        description="Complexity classifier signals that triggered the selected tier.",
    )


def _dedupe_models(models: list[str]) -> list[str]:
    ordered: list[str] = []
    for item in models:
        cleaned = item.strip()
        if cleaned and cleaned not in ordered:
            ordered.append(cleaned)
    return ordered


def resolve_model_for_tier(
    tier: ModelTier,
    settings: Settings | None = None,
) -> str:
    """Resolve the configured primary Gemini model ID for ``tier``."""
    cfg = settings or get_settings()
    if tier == ModelTier.FRONTIER_REASONING:
        return cfg.reasoning_model
    if tier == ModelTier.BALANCED_EXECUTION:
        return cfg.execution_model
    return cfg.fast_model


def get_fallback_chain(
    tier: ModelTier,
    settings: Settings | None = None,
) -> list[str]:
    """Return the ordered degradation chain starting with ``tier``'s primary model."""
    cfg = settings or get_settings()
    if tier == ModelTier.FRONTIER_REASONING:
        raw = [cfg.reasoning_model, cfg.execution_model, cfg.fast_model]
    elif tier == ModelTier.BALANCED_EXECUTION:
        raw = [cfg.execution_model, cfg.fast_model]
    else:
        raw = [cfg.fast_model, cfg.execution_model]
    return _dedupe_models(raw)


def classify_task_complexity(
    query: str,
    *,
    settings: Settings | None = None,
) -> RoutingDecision:
    """Classify an operator query into a strategic ``ModelTier`` with fallback chain."""
    cfg = settings or get_settings()
    text = query.strip()

    frontier_hits = [name for name, pat in _FRONTIER_PATTERNS if pat.search(text)]
    if frontier_hits:
        tier = ModelTier.FRONTIER_REASONING
        rationale = (
            "Complex multi-signal synthesis, root-cause correlation, or multi-constraint "
            "planning detected; routing to FRONTIER_REASONING with tiered fallback."
        )
        matched = frontier_hits
    else:
        exec_hits = [name for name, pat in _EXECUTION_PATTERNS if pat.search(text)]
        if exec_hits:
            tier = ModelTier.BALANCED_EXECUTION
            rationale = (
                "Actionable remediation execution, Wax-Seal change preparation, or executive "
                "briefing synthesis detected; routing to BALANCED_EXECUTION."
            )
            matched = exec_hits
        else:
            tier = ModelTier.FAST_TRIAGE
            rationale = (
                "Single-turn status check, telemetry inspection, or lightweight triage; "
                "routing to FAST_TRIAGE for minimal latency and cost."
            )
            matched = ["default_fast_triage"]

    chain = get_fallback_chain(tier, settings=cfg)
    decision = RoutingDecision(
        tier=tier,
        primary_model=chain[0],
        fallback_models=chain,
        rationale=rationale,
        estimated_cost_multiplier=_TIER_COST_MULTIPLIER[tier],
        matched_signals=matched,
    )
    _LOGGER.info(
        "model.routed",
        tier=decision.tier.value,
        primary_model=decision.primary_model,
        fallback_models=decision.fallback_models,
        estimated_cost_multiplier=decision.estimated_cost_multiplier,
        matched_signals=decision.matched_signals,
    )
    return decision


def is_transient_quota_or_capacity_error(exc: BaseException) -> bool:
    """Return True when ``exc`` indicates a transient HTTP 429/503 quota or capacity fault."""
    for attr in ("status_code", "code", "http_status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and val in {429, 503}:
            return True
        if isinstance(val, str) and val.strip() in {"429", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE"}:
            return True
    msg = f"{type(exc).__name__}: {exc}".lower()
    return any(marker in msg for marker in _TRANSIENT_ERROR_MARKERS)


def _extract_error_code(exc: BaseException) -> str:
    for attr in ("status_code", "code", "http_status"):
        val = getattr(exc, attr, None)
        if val is not None:
            return str(val)
    msg = str(exc)
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg.upper():
        return "429"
    if "503" in msg or "UNAVAILABLE" in msg.upper():
        return "503"
    return type(exc).__name__


class ResilientModelAdapter(BaseLlm):
    """ADK ``BaseLlm`` wrapper degrading gracefully across ``fallback_models`` on 429/503."""

    tier: ModelTier = Field(
        default=ModelTier.FAST_TRIAGE,
        description="Strategic model tier associated with this adapter.",
    )
    fallback_models: list[str] = Field(
        default_factory=list,
        description="Ordered fallback chain starting with the primary model.",
    )
    _backend_factory: Callable[[str], BaseLlm] | None = PrivateAttr(default=None)

    @classmethod
    def supported_models(cls) -> list[str]:
        """Return empty registry override list (instantiated explicitly on Observatory agents)."""
        return []

    @classmethod
    def for_tier(
        cls,
        tier: ModelTier,
        *,
        settings: Settings | None = None,
        backend_factory: Callable[[str], BaseLlm] | None = None,
    ) -> ResilientModelAdapter:
        """Build a ``ResilientModelAdapter`` configured for ``tier`` from ``settings``."""
        chain = get_fallback_chain(tier, settings=settings)
        adapter = cls(
            model=chain[0],
            tier=tier,
            fallback_models=chain,
        )
        adapter._backend_factory = backend_factory
        return adapter

    @classmethod
    def from_decision(
        cls,
        decision: RoutingDecision,
        *,
        backend_factory: Callable[[str], BaseLlm] | None = None,
    ) -> ResilientModelAdapter:
        """Build a ``ResilientModelAdapter`` directly from a ``RoutingDecision``."""
        adapter = cls(
            model=decision.primary_model,
            tier=decision.tier,
            fallback_models=list(decision.fallback_models),
        )
        adapter._backend_factory = backend_factory
        return adapter

    def ordered_models(self) -> list[str]:
        """Return deduplicated model chain beginning with ``self.model``."""
        return _dedupe_models([self.model, *self.fallback_models])

    def _build_backend(self, model_name: str) -> BaseLlm:
        if self._backend_factory is not None:
            return self._backend_factory(model_name)
        return Gemini(model=model_name)

    async def execute_with_fallback(
        self,
        invoker: Callable[[str], Awaitable[_T]],
    ) -> tuple[_T, str]:
        """Invoke ``invoker(model_name)`` across ``ordered_models()`` on transient 429/503."""
        candidates = self.ordered_models()
        _LOGGER.info(
            "model.routed",
            tier=self.tier.value,
            primary_model=candidates[0],
            fallback_models=candidates,
        )
        last_exc: Exception | None = None
        for idx, candidate in enumerate(candidates):
            try:
                result = await invoker(candidate)
                return result, candidate
            except Exception as exc:
                last_exc = exc
                has_next = idx + 1 < len(candidates)
                if not has_next or not is_transient_quota_or_capacity_error(exc):
                    raise
                next_model = candidates[idx + 1]
                _LOGGER.warning(
                    "model.fallback_triggered",
                    tier=self.tier.value,
                    from_model=candidate,
                    to_model=next_model,
                    attempt=idx + 1,
                    error_code=_extract_error_code(exc),
                    error_type=type(exc).__name__,
                )
        if last_exc is not None:
            raise last_exc
        msg = "ResilientModelAdapter has no configured models."
        raise RuntimeError(msg)

    async def generate_content_async(
        self,
        llm_request: LlmRequest,
        stream: bool = False,
    ) -> AsyncGenerator[LlmResponse, None]:
        """Stream/generate content with automatic 429/503 fallback across ``ordered_models()``."""
        candidates = self.ordered_models()
        _LOGGER.info(
            "model.routed",
            tier=self.tier.value,
            primary_model=candidates[0],
            fallback_models=candidates,
            stream=stream,
        )
        for idx, candidate in enumerate(candidates):
            backend = self._build_backend(candidate)
            emitted_any = False
            try:
                async for response in backend.generate_content_async(
                    llm_request,
                    stream=stream,
                ):
                    emitted_any = True
                    yield response
                return
            except Exception as exc:
                has_next = idx + 1 < len(candidates)
                if emitted_any or not has_next or not is_transient_quota_or_capacity_error(exc):
                    raise
                next_model = candidates[idx + 1]
                _LOGGER.warning(
                    "model.fallback_triggered",
                    tier=self.tier.value,
                    from_model=candidate,
                    to_model=next_model,
                    attempt=idx + 1,
                    error_code=_extract_error_code(exc),
                    error_type=type(exc).__name__,
                )
