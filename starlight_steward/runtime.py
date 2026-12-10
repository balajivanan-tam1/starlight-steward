"""ADK ``App`` & ``Runner`` Runtime Factory for Starlight Steward.

Assembles the full production stack:
- Multi-agent ADK topology (Coordinator -> Sequential -> Parallel + Architect + Executor + Loop)
- Four runtime plugins:
  1. ``ObservatorySafetyWardPlugin`` (prompt injection, Model Armor, turn cap, tool allowlist, PII ward)
  2. ``IntentOutcomeAuditPlugin`` (paired intent_id logs + OTel trace correlation)
  3. ``ReflectAndRetryToolPlugin(max_retries=3)`` (resilient tool self-correction)
  4. ``AsyncMemoryCrystalPlugin`` (non-blocking PII-scrubbed background memory consolidation)
- Native ``EventsCompactionConfig`` (domain-preserving summarizer)
- Native ``ContextCacheConfig`` (Vertex AI Context Caching spec)
- Native ``ResumabilityConfig(is_resumable=True)`` (Wax-Seal HITL pause/resume)
- ``Runner`` wired with persistent ``DatabaseSessionService`` and ``create_memory_service(settings)``.
"""

from __future__ import annotations

from dataclasses import dataclass

from google.adk.apps.app import App, ResumabilityConfig
from google.adk.memory.base_memory_service import BaseMemoryService
from google.adk.plugins.reflect_retry_tool_plugin import ReflectAndRetryToolPlugin
from google.adk.runners import Runner
from google.adk.sessions.database_session_service import DatabaseSessionService

from starlight_steward.agents.orchestrator import (
    ObservatoryTopology,
    build_observatory_topology,
)
from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.memory.async_consolidator import (
    AsyncMemoryConsolidator,
    AsyncMemoryCrystalPlugin,
)
from starlight_steward.memory.compaction import (
    build_compaction_config,
    build_context_cache_config,
)
from starlight_steward.memory.store import (
    create_memory_service,
    create_session_service,
)
from starlight_steward.plugins.intent_outcome_plugin import IntentOutcomeAuditPlugin
from starlight_steward.plugins.safety_ward_plugin import ObservatorySafetyWardPlugin
from starlight_steward.security.pii_redactor import PIIScrubber

APP_NAME = "starlight_steward"


@dataclass(frozen=True)
class ObservatoryAppBundle:
    """Wired ADK ``App`` alongside its topology, memory service, and governance plugins."""

    settings: Settings
    topology: ObservatoryTopology
    memory_service: BaseMemoryService
    consolidator: AsyncMemoryConsolidator
    safety_ward_plugin: ObservatorySafetyWardPlugin
    intent_outcome_plugin: IntentOutcomeAuditPlugin
    retry_plugin: ReflectAndRetryToolPlugin
    async_memory_plugin: AsyncMemoryCrystalPlugin
    app: App


@dataclass(frozen=True)
class ObservatoryRuntime:
    """Complete executable runtime combining ``ObservatoryAppBundle``, sessions, and ADK ``Runner``."""

    bundle: ObservatoryAppBundle
    session_service: DatabaseSessionService
    runner: Runner

    @property
    def app(self) -> App:
        return self.bundle.app

    @property
    def memory_service(self) -> BaseMemoryService:
        return self.bundle.memory_service

    async def close(self, *, drain_timeout_s: float = 5.0) -> None:
        """Drain background async memory worker and close database session connections."""
        await self.bundle.consolidator.drain_and_close(timeout_s=drain_timeout_s)
        close_fn = getattr(self.session_service, "close", None)
        if callable(close_fn):
            await close_fn()
            return
        engine = getattr(self.session_service, "db_engine", None)
        if engine is not None:
            await engine.dispose()


def build_observatory_app(
    settings: Settings | None = None,
    *,
    memory_service: BaseMemoryService | None = None,
    scrubber: PIIScrubber | None = None,
    max_turns_per_invocation: int = 12,
    max_tool_retries: int = 3,
    wire_runbook_hook: bool = True,
) -> ObservatoryAppBundle:
    """Construct the canonical Starlight Steward ADK ``App`` and all four plugins."""
    cfg = settings or get_settings()
    active_scrubber = scrubber or PIIScrubber.from_settings(cfg)
    active_memory = memory_service or create_memory_service(
        cfg,
        scrubber=active_scrubber,
        wire_runbook_hook=wire_runbook_hook,
    )
    consolidator = AsyncMemoryConsolidator(
        active_memory,
        scrubber=active_scrubber,
    )

    safety_ward = ObservatorySafetyWardPlugin(
        max_turns_per_invocation=max_turns_per_invocation,
        enable_model_armor=cfg.enable_model_armor,
        project_id=cfg.google_cloud_project.strip() or None,
        location=cfg.google_cloud_location,
        scrubber=active_scrubber,
    )
    intent_audit = IntentOutcomeAuditPlugin(
        scrubber=active_scrubber,
    )
    retry_plugin = ReflectAndRetryToolPlugin(
        max_retries=max_tool_retries,
        throw_exception_if_retry_exceeded=False,
    )
    async_memory_plugin = AsyncMemoryCrystalPlugin(consolidator)

    topology = build_observatory_topology(cfg)
    adk_app = App(
        name=APP_NAME,
        root_agent=topology.root_agent,
        events_compaction_config=build_compaction_config(cfg),
        context_cache_config=build_context_cache_config(cfg),
        resumability_config=ResumabilityConfig(is_resumable=True),
        plugins=[
            safety_ward,
            intent_audit,
            retry_plugin,
            async_memory_plugin,
        ],
    )

    return ObservatoryAppBundle(
        settings=cfg,
        topology=topology,
        memory_service=active_memory,
        consolidator=consolidator,
        safety_ward_plugin=safety_ward,
        intent_outcome_plugin=intent_audit,
        retry_plugin=retry_plugin,
        async_memory_plugin=async_memory_plugin,
        app=adk_app,
    )


def build_observatory_runner(
    settings: Settings | None = None,
    *,
    session_service: DatabaseSessionService | None = None,
    memory_service: BaseMemoryService | None = None,
    scrubber: PIIScrubber | None = None,
    max_turns_per_invocation: int = 12,
    max_tool_retries: int = 3,
    wire_runbook_hook: bool = True,
) -> ObservatoryRuntime:
    """Build the complete ADK ``Runner`` backed by persistent sessions and semantic memory."""
    cfg = settings or get_settings()
    bundle = build_observatory_app(
        cfg,
        memory_service=memory_service,
        scrubber=scrubber,
        max_turns_per_invocation=max_turns_per_invocation,
        max_tool_retries=max_tool_retries,
        wire_runbook_hook=wire_runbook_hook,
    )
    active_sessions = session_service or create_session_service(cfg)
    runner = Runner(
        app=bundle.app,
        session_service=active_sessions,
        memory_service=bundle.memory_service,
    )
    return ObservatoryRuntime(
        bundle=bundle,
        session_service=active_sessions,
        runner=runner,
    )
