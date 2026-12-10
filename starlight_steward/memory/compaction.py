"""Domain-Preserving History Compaction, Context Budget Guard, and Context Caching.

Implements:
- ``OBSERVATORY_COMPACTION_PROMPT`` instructing ADK's ``LlmEventSummarizer`` to
  strictly preserve active incident IDs, SLO error-budget deadlines, approved/vetoed
  Wax-Seal decisions, and unresolved root-cause hypotheses while compressing noisy
  raw telemetry chatter (including ADK's required ``{conversation_history}`` placeholder).
- ``build_compaction_config(settings)`` returning ADK's native ``EventsCompactionConfig``.
- ``ContextBudgetGuard`` enforcing deterministic sliding-window token budgets
  (``max_context_tokens=8000``) while pinning domain-critical incident/Wax-Seal anchors.
- ``ContextCacheSpec`` and ``build_context_cache_config(settings)`` documenting and
  configuring Vertex AI Context Caching for the static Observatory Lore & Runbook Corpus.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from typing import Final

from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models import Gemini
from pydantic import BaseModel, ConfigDict, Field

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.prompts.constitution import (
    CONSTITUTION_VERSION,
    build_observatory_constitution,
)

OBSERVATORY_COMPACTION_PROMPT: Final[str] = """You are the Archivist of The Grand Cloudspire Observatory compacting a multi-turn operational conversation.

Compress verbose raw telemetry dumps, repeated golden-signal tables, and routine tool chatter into a tight, structured operational summary.

STRICT PRESERVATION RULES — NEVER drop or paraphrase away any of the following facts:
1. Active Incident & Signal IDs: preserve every incident ID (`INC-*`, `FIN-*`), watchtower signal (`sig-*`), anomaly (`anom-*`), proposal (`prop-*`), receipt (`rcpt-*`), and runbook ID (`rb-*`) verbatim.
2. SLO Error-Budget Deadlines & Burn Metrics: preserve remaining error-budget percentages, fast-burn multipliers (e.g., `18.6x`), and exact projected exhaustion deadlines/hours.
3. Wax-Seal HITL Decisions: preserve every pending, approved, or vetoed Wax-Seal decision (`seal-*`), operator handle, target service/region, traffic shift %, and monthly USD budget commitment.
4. Unresolved Root-Cause Hypotheses: preserve active causal hypotheses, confidence scores, and pending disconfirming checks.
5. Grounded Citations & Zero-PII Hygiene: retain `source_id` citations and keep all `[REDACTED_*]` placeholders scrubbed.

Conversation history to compact:
{conversation_history}

Return a concise Markdown operational memory summary organized under:
- Active Incidents & SLO Deadlines
- Wax-Seal Decisions (Approved / Vetoed / Pending)
- Unresolved Root-Cause Hypotheses
- Key Telemetry & FinOps Takeaways
"""

_CRITICAL_ANCHOR_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?:"
    r"\b(?:INC|FIN)-[0-9]{4}-[0-9]{3,6}\b"
    r"|\b(?:sig|anom|prop|rcpt|seal|rb)-[a-z0-9-]{3,48}\b"
    r"|wax[- ]?seal"
    r"|vetoed|approved|awaiting_human_confirmation"
    r"|error[- ]?budget|burn[- ]?rate|exhaustion|deadline|slo\b"
    r"|root[- ]?cause|hypothesis|unresolved"
    r")",
    re.IGNORECASE,
)


def estimate_token_count(text: str) -> int:
    """Fast deterministic token estimator (~4 chars per token + framing overhead)."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / 4.0) + 4)


def build_compaction_config(settings: Settings | None = None) -> EventsCompactionConfig:
    """Build ADK's native ``EventsCompactionConfig`` with domain-preserving summarization."""
    cfg = settings or get_settings()
    summarizer = LlmEventSummarizer(
        llm=Gemini(model=cfg.fast_model),
        prompt_template=OBSERVATORY_COMPACTION_PROMPT,
    )
    return EventsCompactionConfig(
        compaction_interval=cfg.compaction_interval,
        overlap_size=cfg.compaction_overlap,
        summarizer=summarizer,
    )


class CompactionMessage(BaseModel):
    """Normalized turn message accepted by ``ContextBudgetGuard``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: str = Field(min_length=1, max_length=32, description="Message author or role.")
    text: str = Field(description="Text body of the conversation event.")


class CompactionReport(BaseModel):
    """Deterministic telemetry produced by ``ContextBudgetGuard.enforce``."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    max_context_tokens: int = Field(gt=0)
    original_tokens: int = Field(ge=0)
    compacted_tokens: int = Field(ge=0)
    compaction_applied: bool
    events_before: int = Field(ge=0)
    events_after: int = Field(ge=0)
    preserved_anchors: list[str] = Field(default_factory=list)
    messages: list[CompactionMessage] = Field(default_factory=list)


class ContextBudgetGuard:
    """Deterministic sliding-window token-budget guard preserving domain-critical anchors."""

    def __init__(
        self,
        *,
        max_context_tokens: int = 8000,
        recent_keep_count: int = 4,
    ) -> None:
        self._max_context_tokens = max(256, max_context_tokens)
        self._recent_keep_count = max(1, recent_keep_count)

    @property
    def max_context_tokens(self) -> int:
        return self._max_context_tokens

    def _extract_anchor_lines(self, messages: Sequence[CompactionMessage]) -> list[str]:
        anchors: list[str] = []
        seen: set[str] = set()
        for msg in messages:
            for raw_line in msg.text.splitlines():
                line = raw_line.strip()
                if not line or not _CRITICAL_ANCHOR_PATTERN.search(line):
                    continue
                clipped = line[:220]
                if clipped not in seen:
                    seen.add(clipped)
                    anchors.append(clipped)
        return anchors

    def enforce(self, messages: Sequence[CompactionMessage]) -> CompactionReport:
        """Compact ``messages`` under ``max_context_tokens`` while pinning domain anchors."""
        items = list(messages)
        original_tokens = sum(estimate_token_count(m.text) for m in items)

        if original_tokens <= self._max_context_tokens:
            return CompactionReport(
                max_context_tokens=self._max_context_tokens,
                original_tokens=original_tokens,
                compacted_tokens=original_tokens,
                compaction_applied=False,
                events_before=len(items),
                events_after=len(items),
                preserved_anchors=[],
                messages=items,
            )

        # Greedily keep newest sliding-window messages within ~55% of budget;
        # every message before that cut goes into `older` so zero anchors are lost.
        recent_budget = max(64, int(self._max_context_tokens * 0.55))
        fitted_recent: list[CompactionMessage] = []
        used_recent = 0
        kept_indices: set[int] = set()
        for idx in range(len(items) - 1, -1, -1):
            if len(fitted_recent) >= self._recent_keep_count:
                break
            msg = items[idx]
            msg_tokens = estimate_token_count(msg.text)
            if used_recent + msg_tokens <= recent_budget:
                fitted_recent.append(msg)
                used_recent += msg_tokens
                kept_indices.add(idx)
            elif not fitted_recent:
                max_chars = max(64, (recent_budget - 12) * 4)
                truncated = CompactionMessage(
                    role=msg.role,
                    text=msg.text[:max_chars] + " [truncated]",
                )
                fitted_recent.append(truncated)
                used_recent += estimate_token_count(truncated.text)
                kept_indices.add(idx)
                break
            else:
                break
        fitted_recent.reverse()

        older = [msg for idx, msg in enumerate(items) if idx not in kept_indices]

        # Extract critical incident IDs, SLO deadlines, Wax-Seal decisions, and hypotheses
        anchors = self._extract_anchor_lines(older)

        anchor_budget = max(64, self._max_context_tokens - used_recent)
        kept_anchors: list[str] = []
        header = (
            f"### Compacted Observatory Memory Anchors ({len(older)} earlier events condensed)"
        )
        anchor_tokens = estimate_token_count(header)
        for line in anchors:
            candidate_text = "\n".join([header, *(f"- {a}" for a in (*kept_anchors, line))])
            if estimate_token_count(candidate_text) > anchor_budget:
                break
            kept_anchors.append(line)
            anchor_tokens = estimate_token_count(candidate_text)
        _ = anchor_tokens

        summary_lines = [
            header,
            *(f"- {a}" for a in kept_anchors),
        ]
        if not kept_anchors:
            summary_lines.append("- Routine telemetry chatter condensed with zero open alerts.")
        summary_msg = CompactionMessage(role="system", text="\n".join(summary_lines))

        final_messages = [summary_msg, *fitted_recent]
        compacted_tokens = sum(estimate_token_count(m.text) for m in final_messages)
        return CompactionReport(
            max_context_tokens=self._max_context_tokens,
            original_tokens=original_tokens,
            compacted_tokens=compacted_tokens,
            compaction_applied=True,
            events_before=len(items),
            events_after=len(final_messages),
            preserved_anchors=kept_anchors,
            messages=final_messages,
        )


class ContextCacheSpec(BaseModel):
    """Specification documenting Vertex AI Context Caching for static Observatory Lore & Runbooks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    corpus_name: str = Field(
        default="grand-cloudspire-observatory-constitution-and-runbooks",
        description="Logical identifier for the static cached prefix corpus.",
    )
    constitution_version: str = Field(default=CONSTITUTION_VERSION)
    model_name: str = Field(description="Target Gemini model using cached static context.")
    ttl_seconds: int = Field(default=1800, gt=0, description="Cache TTL in seconds (default 30m).")
    cache_intervals: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Max invocations reusing the same Vertex AI cache handle before refresh.",
    )
    min_tokens: int = Field(
        default=2048,
        ge=0,
        description="Minimum prompt token count required to activate Vertex AI Context Caching.",
    )
    static_corpus_sha256: str = Field(
        description="Deterministic SHA-256 fingerprint of the static Constitution & Runbook corpus."
    )
    estimated_static_tokens: int = Field(
        ge=1,
        description="Estimated token size of the cacheable Observatory Constitution & lore prefix.",
    )


def build_context_cache_spec(settings: Settings | None = None) -> ContextCacheSpec:
    """Build a deterministic ``ContextCacheSpec`` fingerprinting static Observatory lore."""
    cfg = settings or get_settings()
    static_prompt = build_observatory_constitution(settings=cfg)
    digest = hashlib.sha256(static_prompt.encode("utf-8")).hexdigest()
    return ContextCacheSpec(
        model_name=cfg.execution_model,
        static_corpus_sha256=digest,
        estimated_static_tokens=estimate_token_count(static_prompt),
    )


def build_context_cache_config(settings: Settings | None = None) -> ContextCacheConfig:
    """Build ADK's native ``ContextCacheConfig`` matching ``ContextCacheSpec``."""
    spec = build_context_cache_spec(settings)
    return ContextCacheConfig(
        cache_intervals=spec.cache_intervals,
        ttl_seconds=spec.ttl_seconds,
        min_tokens=spec.min_tokens,
    )
