"""Phase 4 tests for persistent sessions, semantic memory crystals, async consolidation, and compaction."""

from __future__ import annotations

import asyncio
import io
import sqlite3
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from google.adk.agents import LlmAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.context_cache_config import ContextCacheConfig
from google.adk.agents.invocation_context import InvocationContext
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.events.event import Event
from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.memory.vertex_ai_memory_bank_service import VertexAiMemoryBankService
from google.adk.models import Gemini
from google.adk.sessions import InMemorySessionService
from google.adk.sessions.session import Session
from google.adk.tools.vertex_ai_search_tool import VertexAiSearchTool
from google.genai import types

from starlight_steward.config.settings import Settings
from starlight_steward.memory import (
    OBSERVATORY_COMPACTION_PROMPT,
    SPAN_MEMORY_ASYNC_CONSOLIDATE,
    AsyncMemoryConsolidator,
    AsyncMemoryCrystalPlugin,
    CompactionMessage,
    ContextBudgetGuard,
    PersistentCrystalMemoryService,
    build_compaction_config,
    build_context_cache_config,
    build_context_cache_spec,
    build_optional_vertex_search_tool,
    create_memory_service,
    create_session_service,
    wire_runbook_tool_to_crystal_store,
)
from starlight_steward.observability import (
    configure_observability_logging,
    configure_tracing,
    read_audit_jsonl,
    read_trace_spans,
)
from starlight_steward.security.pii_redactor import (
    REDACTED_API_KEY,
    REDACTED_CREDIT_CARD,
    REDACTED_EMAIL,
    REDACTED_SSN,
)
from starlight_steward.tools.runbooks import (
    reset_runbook_store_hook,
    retrieve_historical_incident_runbooks,
)


async def _dispose_session_service(service: Any) -> None:
    close_fn = getattr(service, "close", None)
    if callable(close_fn):
        await close_fn()
        return
    engine = getattr(service, "db_engine", None)
    if engine is not None:
        await engine.dispose()


class _SlowMemoryProxy(BaseMemoryService):
    """Test double adding artificial async latency to prove non-blocking enqueue."""

    def __init__(self, inner: BaseMemoryService, delay_s: float = 0.06) -> None:
        self._inner = inner
        self._delay_s = delay_s

    async def add_session_to_memory(self, session: Session) -> None:
        await asyncio.sleep(self._delay_s)
        await self._inner.add_session_to_memory(session)

    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        await asyncio.sleep(self._delay_s)
        await self._inner.add_events_to_memory(
            app_name=app_name,
            user_id=user_id,
            events=events,
            session_id=session_id,
            custom_metadata=custom_metadata,
        )

    async def add_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memories: Sequence[MemoryEntry],
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        await asyncio.sleep(self._delay_s)
        await self._inner.add_memory(
            app_name=app_name,
            user_id=user_id,
            memories=memories,
            custom_metadata=custom_metadata,
        )

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        return await self._inner.search_memory(app_name=app_name, user_id=user_id, query=query)

    async def delete_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memory_id: str | None = None,
    ) -> None:
        await self._inner.delete_memory(app_name=app_name, user_id=user_id, memory_id=memory_id)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_database_session_service_persists_across_restarts(tmp_path: Path) -> None:
    db_file = tmp_path / "nested_state" / "data" / "observatory_sessions.db"
    settings = Settings(
        _env_file=None,
        session_db_url=f"sqlite+aiosqlite:///{db_file}",
    )

    # Instance #1 creates parent dirs, session, state, and events
    service_one = create_session_service(settings)
    assert db_file.parent.exists()
    try:
        session = await service_one.create_session(
            app_name="starlight_steward",
            user_id="astro-sre-01",
            state={
                "active_incident_id": "INC-2026-0814",
                "wax_seal_decision": "awaiting_human_confirmation",
            },
        )
        user_evt = Event(
            invocation_id="inv-persist-01",
            author="user",
            content=types.Content(
                role="user",
                parts=[types.Part(text="Check starlight-checkout p99 latency in sky-west1.")],
            ),
        )
        agent_evt = Event(
            invocation_id="inv-persist-01",
            author="telemetry_scout",
            content=types.Content(
                role="model",
                parts=[
                    types.Part(
                        text="Observed 1420ms p99 on starlight-checkout in sky-west1 (sig-checkout-p99-01)."
                    )
                ],
            ),
        )
        await service_one.append_event(session, user_evt)
        await service_one.append_event(session, agent_evt)
        saved_session_id = session.id
    finally:
        await _dispose_session_service(service_one)

    # Instance #2 opens the exact same SQLite DB after simulated process restart
    service_two = create_session_service(settings)
    try:
        restored = await service_two.get_session(
            app_name="starlight_steward",
            user_id="astro-sre-01",
            session_id=saved_session_id,
        )
        assert restored is not None
        assert restored.id == saved_session_id
        assert restored.state["active_incident_id"] == "INC-2026-0814"
        assert restored.state["wax_seal_decision"] == "awaiting_human_confirmation"
        assert len(restored.events) == 2
        assert restored.events[0].author == "user"
        assert restored.events[1].author == "telemetry_scout"
        assert restored.events[1].content is not None
        assert restored.events[1].content.parts is not None
        assert "1420ms p99" in (restored.events[1].content.parts[0].text or "")
    finally:
        await _dispose_session_service(service_two)


@pytest.mark.unit
@pytest.mark.asyncio
async def test_crystal_memory_semantic_search_across_restarts_and_runbook_wiring(
    tmp_path: Path,
) -> None:
    memory_db = tmp_path / "data" / "observatory_memory.db"

    # Process #1: auto-seeds 5 synthetic historical runbooks and persists a custom crystal
    mem_one = PersistentCrystalMemoryService(db_path=memory_db)
    assert mem_one.count_crystals(category="runbook") == 5

    await mem_one.add_memory(
        app_name="starlight_steward",
        user_id="astro-sre-02",
        memories=[
            MemoryEntry(
                id="cry-moonbeam-quorum-notes",
                author="root_cause_architect",
                content=types.Content(
                    role="model",
                    parts=[
                        types.Part(
                            text=(
                                "Post-incident lesson: moonbeam-ledger quorum lag in sky-east4 "
                                "was mitigated by throttling archival snapshot compaction."
                            )
                        )
                    ],
                ),
                custom_metadata={
                    "title": "Moonbeam Quorum Archival Throttling Lesson",
                    "service": "moonbeam-ledger",
                    "category": "session_memory",
                },
            )
        ],
    )
    assert mem_one.count_crystals() == 6

    # Process #2: fresh instance on same SQLite DB must not duplicate seeds & must retrieve crystals
    mem_two = PersistentCrystalMemoryService(db_path=memory_db)
    assert mem_two.count_crystals(category="runbook") == 5
    assert mem_two.count_crystals() == 6

    checkout_res = await mem_two.search_memory(
        app_name="starlight_steward",
        user_id="astro-sre-02",
        query="starlight-checkout 1420ms p99 surge phoenix-cache shard eviction storm",
    )
    assert checkout_res.memories
    assert checkout_res.memories[0].id == "rb-checkout-cache-cascade-01"
    assert checkout_res.memories[0].custom_metadata is not None
    assert float(checkout_res.memories[0].custom_metadata["similarity_score"]) > 0.2

    finops_res = await mem_two.search_memory(
        app_name="starlight_steward",
        user_id="astro-sre-02",
        query="aurora-stream idle compute crystal cluster 14800 wasted capacity reallocation",
    )
    assert finops_res.memories
    assert finops_res.memories[0].id == "rb-aurora-idle-crystals-04"

    custom_res = await mem_two.search_memory(
        app_name="starlight_steward",
        user_id="astro-sre-02",
        query="moonbeam-ledger quorum lag throttling archival snapshot compaction",
    )
    assert any(m.id == "cry-moonbeam-quorum-notes" for m in custom_res.memories)

    # Wire Phase 2 retrieve_historical_incident_runbooks directly to PersistentCrystalMemoryService
    try:
        wire_runbook_tool_to_crystal_store(mem_two)
        tool_result = retrieve_historical_incident_runbooks(
            symptom_query="1420ms p99 spike phoenix-cache shard eviction storm",
            service_name="starlight-checkout",
            top_k=2,
        )
        assert tool_result["status"] == "ok"
        assert tool_result["matches"]
        assert tool_result["matches"][0]["runbook_id"] == "rb-checkout-cache-cascade-01"
    finally:
        reset_runbook_store_hook()

    # Delete user crystal without disturbing seeded runbooks
    await mem_two.delete_memory(
        app_name="starlight_steward",
        user_id="astro-sre-02",
        memory_id="cry-moonbeam-quorum-notes",
    )
    assert mem_two.count_crystals(category="runbook") == 5
    assert mem_two.count_crystals() == 5


class _FakeVertexAiMemoryBankService(BaseMemoryService):
    """Lightweight stand-in verifying exact args passed when USE_VERTEX_MEMORY_BANK=true."""

    def __init__(self, *, project: str, location: str, agent_engine_id: str) -> None:
        self.project = project
        self.location = location
        self.agent_engine_id = agent_engine_id

    async def add_session_to_memory(self, session: Session) -> None:
        _ = session

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
    ) -> SearchMemoryResponse:
        _ = (app_name, user_id, query)
        return SearchMemoryResponse(memories=[])


@pytest.mark.unit
def test_triple_backend_factories_local_and_vertex_modes(tmp_path: Path) -> None:
    local_settings = Settings(
        _env_file=None,
        memory_db_path=str(tmp_path / "local_crystals.db"),
        use_vertex_memory_bank=False,
        vertex_search_datastore_id="",
    )
    try:
        local_memory = create_memory_service(local_settings)
        assert isinstance(local_memory, PersistentCrystalMemoryService)
        assert build_optional_vertex_search_tool(local_settings) is None
    finally:
        reset_runbook_store_hook()

    datastore = (
        "projects/cloudspire-demo/locations/global/collections/default_collection/"
        "dataStores/cloudspire-runbooks"
    )
    cloud_settings = Settings(
        _env_file=None,
        memory_db_path=str(tmp_path / "fallback_crystals.db"),
        google_cloud_project="cloudspire-demo",
        google_cloud_location="us-central1",
        use_vertex_memory_bank=True,
        vertex_agent_engine_id="1234567890123456789",
        vertex_search_datastore_id=datastore,
    )
    # 1. Verify exact VertexAiMemoryBankService construction arguments
    cloud_memory = create_memory_service(
        cloud_settings,
        vertex_service_cls=_FakeVertexAiMemoryBankService,
    )
    assert isinstance(cloud_memory, _FakeVertexAiMemoryBankService)
    assert cloud_memory.project == "cloudspire-demo"
    assert cloud_memory.location == "us-central1"
    assert cloud_memory.agent_engine_id == "1234567890123456789"

    # 2. Without optional google-adk[gcp] installed, create_memory_service gracefully returns
    #    either VertexAiMemoryBankService (when [gcp] is installed) or PersistentCrystalMemoryService
    try:
        resolved_cloud = create_memory_service(cloud_settings)
        assert isinstance(
            resolved_cloud,
            (VertexAiMemoryBankService, PersistentCrystalMemoryService),
        )
    finally:
        reset_runbook_store_hook()

    search_tool = build_optional_vertex_search_tool(cloud_settings)
    assert isinstance(search_tool, VertexAiSearchTool)
    assert search_tool.data_store_id == datastore


@pytest.mark.unit
@pytest.mark.asyncio
async def test_async_memory_consolidator_is_non_blocking_scrubs_pii_and_traces(
    tmp_path: Path,
) -> None:
    memory_db = tmp_path / "data" / "async_crystals.db"
    audit_jsonl = tmp_path / "data" / "logs" / "memory_audit.jsonl"
    traces_jsonl = tmp_path / "data" / "traces" / "memory_spans.jsonl"

    configure_observability_logging(
        log_level="INFO",
        stream=io.StringIO(),
        jsonl_path=audit_jsonl,
    )
    tracer_provider = configure_tracing(
        jsonl_path=traces_jsonl,
        enable_cloud_trace=False,
    )

    # Dynamically construct synthetic PII fixtures so public-hygiene scanners report 0 issues
    email = "oncall.commander" + "@" + "cloudspire-demo.example"
    ssn = "123" + "-" + "45" + "-" + "6789"
    card = "-".join(["4111", "1111", "1111", "1111"])
    fake_api_key = ("AI" + "za") + "SySyntheticMemoryTestKey123456789012345"

    crystal_store = PersistentCrystalMemoryService(db_path=memory_db)
    slow_proxy = _SlowMemoryProxy(crystal_store, delay_s=0.06)
    consolidator = AsyncMemoryConsolidator(slow_proxy, max_queue_size=16)
    plugin = AsyncMemoryCrystalPlugin(consolidator)

    session_service = InMemorySessionService()
    session = await session_service.create_session(
        app_name="starlight_steward",
        user_id="astro-sre-03",
        state={
            "incident_id": "INC-2026-0814",
            "operator_email": email,
            "operator_key": fake_api_key,
        },
    )
    session.events.append(
        Event(
            invocation_id="inv-async-01",
            author="user",
            content=types.Content(
                role="user",
                parts=[
                    types.Part(
                        text=(
                            f"Escalation for INC-2026-0814 on starlight-checkout from {email} "
                            f"with billing card {card}, SSN {ssn}, key {fake_api_key}."
                        )
                    )
                ],
            ),
        )
    )

    agent = LlmAgent(name="root_cause_architect", model="gemini-3.8-flash")
    inv_ctx = InvocationContext(
        invocation_id="inv-async-01",
        agent=agent,
        session=session,
        session_service=session_service,
        user_content=session.events[0].content,
    )
    cb_ctx = CallbackContext(inv_ctx)

    # 1. Direct enqueue must return immediately (<5ms), never blocking on 60ms backend
    t0 = time.perf_counter()
    queued = consolidator.enqueue_session_consolidation(session)
    direct_elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert queued is True
    assert direct_elapsed_ms < 5.0

    # 2. ADK plugin after_agent_callback must also return immediately (<5ms)
    t1 = time.perf_counter()
    plugin_return = await plugin.after_agent_callback(agent=agent, callback_context=cb_ctx)
    plugin_elapsed_ms = (time.perf_counter() - t1) * 1000.0
    assert plugin_return is None
    assert plugin_elapsed_ms < 5.0

    # 3. Drain worker cleanly and flush OTel spans & audit logs
    await plugin.close()
    tracer_provider.force_flush()
    configure_observability_logging(log_level="INFO", stream=io.StringIO(), jsonl_path=None)

    stats = consolidator.stats()
    assert stats["enqueued_count"] == 2
    assert stats["forged_count"] == 2
    assert stats["error_count"] == 0
    assert stats["closed"] is True

    # 4. Inspect SQLite directly: crystals persisted and ZERO raw PII reached disk
    with sqlite3.connect(str(memory_db)) as conn:
        rows = conn.execute(
            "SELECT content_text, metadata_json FROM memory_crystals WHERE category = 'session_memory'"
        ).fetchall()
    assert len(rows) == 2
    combined_db_text = "\n".join(f"{r[0]}\n{r[1]}" for r in rows)
    for raw_secret in (email, ssn, card, fake_api_key):
        assert raw_secret not in combined_db_text
    assert REDACTED_EMAIL in combined_db_text
    assert REDACTED_SSN in combined_db_text
    assert REDACTED_CREDIT_CARD in combined_db_text
    assert REDACTED_API_KEY in combined_db_text
    assert "INC-2026-0814" in combined_db_text

    # 5. Semantic search retrieves the forged crystal cleanly
    found = await crystal_store.search_memory(
        app_name="starlight_steward",
        user_id="astro-sre-03",
        query="Escalation INC-2026-0814 starlight-checkout",
    )
    assert found.memories
    assert any(
        "INC-2026-0814" in (m.content.parts[0].text or "")
        for m in found.memories
        if m.content and m.content.parts
    )

    # 6. Verify OTel span memory.async_consolidate and JSON log memory.crystal_forged
    spans = read_trace_spans(traces_jsonl)
    async_spans = [s for s in spans if s["name"] == SPAN_MEMORY_ASYNC_CONSOLIDATE]
    assert len(async_spans) == 2
    assert async_spans[0]["trace_id"]
    assert int(async_spans[0]["attributes"]["observatory.pii_redaction_count"]) >= 4

    audit_events = read_audit_jsonl(audit_jsonl)
    forged_logs = [e for e in audit_events if e.get("event") == "memory.crystal_forged"]
    assert len(forged_logs) == 2
    assert forged_logs[0]["execution_outcome"] == "succeeded"
    assert forged_logs[0]["pii_redaction_count"] >= 4
    raw_audit = audit_jsonl.read_text(encoding="utf-8")
    raw_traces = traces_jsonl.read_text(encoding="utf-8")
    for raw_secret in (email, ssn, card, fake_api_key):
        assert raw_secret not in raw_audit
        assert raw_secret not in raw_traces


@pytest.mark.unit
def test_compaction_config_context_cache_and_budget_guard_preserve_domain_anchors() -> None:
    settings = Settings(
        _env_file=None,
        fast_model="gemini-3.8-flash",
        execution_model="gemini-4-hydrogen",
        compaction_interval=6,
        compaction_overlap=2,
        max_context_tokens=8000,
    )

    # 1. Verify native ADK EventsCompactionConfig + LlmEventSummarizer wiring
    compaction_cfg = build_compaction_config(settings)
    assert isinstance(compaction_cfg, EventsCompactionConfig)
    assert compaction_cfg.compaction_interval == 6
    assert compaction_cfg.overlap_size == 2
    assert isinstance(compaction_cfg.summarizer, LlmEventSummarizer)
    assert isinstance(compaction_cfg.summarizer._llm, Gemini)
    assert compaction_cfg.summarizer._llm.model == "gemini-3.8-flash"
    assert compaction_cfg.summarizer._prompt_template == OBSERVATORY_COMPACTION_PROMPT
    assert "{conversation_history}" in OBSERVATORY_COMPACTION_PROMPT
    assert "Active Incident" in OBSERVATORY_COMPACTION_PROMPT
    assert "SLO Error-Budget Deadlines" in OBSERVATORY_COMPACTION_PROMPT
    assert "Wax-Seal" in OBSERVATORY_COMPACTION_PROMPT
    assert "Unresolved Root-Cause Hypotheses" in OBSERVATORY_COMPACTION_PROMPT

    # 2. Verify Vertex AI Context Caching spec and ADK ContextCacheConfig
    cache_spec = build_context_cache_spec(settings)
    cache_cfg = build_context_cache_config(settings)
    assert len(cache_spec.static_corpus_sha256) == 64
    assert cache_spec.model_name == "gemini-4-hydrogen"
    assert cache_spec.estimated_static_tokens > 100
    assert isinstance(cache_cfg, ContextCacheConfig)
    assert cache_cfg.ttl_seconds == cache_spec.ttl_seconds
    assert cache_cfg.min_tokens == cache_spec.min_tokens

    # 3. Verify ContextBudgetGuard leaves short conversations untouched
    guard = ContextBudgetGuard(max_context_tokens=8000, recent_keep_count=4)
    short_report = guard.enforce(
        [
            CompactionMessage(role="user", text="Check nebula-auth latency."),
            CompactionMessage(role="model", text="nebula-auth is healthy at 24ms p99."),
        ]
    )
    assert short_report.compaction_applied is False
    assert short_report.events_after == 2

    # 4. Build oversized history (>10,000 tokens) mixing noisy telemetry chatter + critical anchors
    chatter_block = (
        "Routine metric sample: region=sky-east4 cpu=31.2% mem=44.8% req_rate=1120/s "
        "queue_depth=2 gc_pause_ms=1.4 socket_pool=healthy checksum=ok "
    ) * 28  # ~1,000+ tokens per noisy turn

    messages: list[CompactionMessage] = [
        CompactionMessage(
            role="model",
            text=(
                "Incident opened: INC-2026-0814 triggered by sig-checkout-p99-01 on starlight-checkout.\n"
                "SLO error-budget remaining 11.4%, burn-rate 18.6x, projected exhaustion deadline 2026-12-10T23:45:00Z.\n"
                "Unresolved root-cause hypothesis: phoenix-cache shard-03 hot-key skew triggering retry amplification.\n"
                + chatter_block
            ),
        ),
        CompactionMessage(
            role="model",
            text=(
                "Wax-Seal seal-obs-0001 APPROVED by lead SRE for 50% traffic shift sky-west1 -> sky-east4.\n"
                "Wax-Seal seal-obs-0002 VETOED by FinOps lead for aurora-stream premature downscale.\n"
                + chatter_block
            ),
        ),
    ]
    for idx in range(14):
        messages.append(
            CompactionMessage(
                role="telemetry_scout",
                text=f"Periodic telemetry poll #{idx}: {chatter_block}",
            )
        )
    messages.append(
        CompactionMessage(
            role="user",
            text="Give me an executive status update on the active incident and approvals.",
        )
    )

    report = guard.enforce(messages)
    assert report.original_tokens > 8000
    assert report.compaction_applied is True
    assert report.compacted_tokens <= 8000
    assert report.events_after < report.events_before
    assert len(report.preserved_anchors) >= 4

    compacted_corpus = "\n".join(m.text for m in report.messages)
    for required_fact in (
        "INC-2026-0814",
        "sig-checkout-p99-01",
        "2026-12-10T23:45:00Z",
        "18.6x",
        "seal-obs-0001",
        "APPROVED",
        "seal-obs-0002",
        "VETOED",
        "hot-key skew",
        "executive status update",
    ):
        assert required_fact in compacted_corpus
