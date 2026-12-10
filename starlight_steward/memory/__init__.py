"""Persistent Sessions, Triple-Backend Semantic Memory, Compaction, and Async Consolidation."""

from __future__ import annotations

from starlight_steward.memory.async_consolidator import (
    SPAN_MEMORY_ASYNC_CONSOLIDATE,
    AsyncMemoryConsolidator,
    AsyncMemoryCrystalPlugin,
)
from starlight_steward.memory.compaction import (
    OBSERVATORY_COMPACTION_PROMPT,
    CompactionMessage,
    CompactionReport,
    ContextBudgetGuard,
    ContextCacheSpec,
    build_compaction_config,
    build_context_cache_config,
    build_context_cache_spec,
    estimate_token_count,
)
from starlight_steward.memory.store import (
    CrystalRunbookStoreHook,
    PersistentCrystalMemoryService,
    build_optional_vertex_search_tool,
    create_memory_service,
    create_session_service,
    wire_runbook_tool_to_crystal_store,
)

__all__ = [
    "OBSERVATORY_COMPACTION_PROMPT",
    "SPAN_MEMORY_ASYNC_CONSOLIDATE",
    "AsyncMemoryConsolidator",
    "AsyncMemoryCrystalPlugin",
    "CompactionMessage",
    "CompactionReport",
    "ContextBudgetGuard",
    "ContextCacheSpec",
    "CrystalRunbookStoreHook",
    "PersistentCrystalMemoryService",
    "build_compaction_config",
    "build_context_cache_config",
    "build_context_cache_spec",
    "build_optional_vertex_search_tool",
    "create_memory_service",
    "create_session_service",
    "estimate_token_count",
    "wire_runbook_tool_to_crystal_store",
]
