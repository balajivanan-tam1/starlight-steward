"""Persistent Session State & Triple-Backend Semantic Memory for Starlight Steward.

Provides:
- ``create_session_service(settings)`` -> ADK ``DatabaseSessionService`` (auto-creating
  local SQLite parent directories and supporting Cloud SQL PostgreSQL URLs).
- ``PersistentCrystalMemoryService(BaseMemoryService)`` -> SQLite-backed semantic vector
  memory store (``memory_crystals`` table) with deterministic trigram/token hashed
  embeddings + optional Gemini embedding upgrade, cosine-similarity search, automatic
  PII scrubbing, and 5 seeded historical Cloudspire incident runbooks.
- ``create_memory_service(settings)`` -> ``VertexAiMemoryBankService`` when
  ``USE_VERTEX_MEMORY_BANK=true``, else ``PersistentCrystalMemoryService`` locally.
- ``build_optional_vertex_search_tool(settings)`` -> ADK ``VertexAiSearchTool`` when
  ``VERTEX_SEARCH_DATASTORE_ID`` is configured.
- ``CrystalRunbookStoreHook`` wiring ``retrieve_historical_incident_runbooks`` directly
  to the persistent SQLite vector store.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import threading
import uuid
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from google.adk.events.event import Event
from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.adk.memory.vertex_ai_memory_bank_service import VertexAiMemoryBankService
from google.adk.sessions.database_session_service import DatabaseSessionService
from google.adk.sessions.session import Session
from google.adk.tools.vertex_ai_search_tool import VertexAiSearchTool
from google.genai import types

from starlight_steward.config.settings import Settings, get_settings
from starlight_steward.logging import get_logger
from starlight_steward.schemas.models import RunbookMatch, ServiceNameLiteral
from starlight_steward.security.pii_redactor import PIIScrubber
from starlight_steward.tools.runbooks import register_runbook_store_hook

_LOGGER = get_logger(__name__)

DEFAULT_APP_NAME: Final[str] = "starlight_steward"
DEFAULT_RUNBOOK_USER_ID: Final[str] = "observatory_system"
EMBEDDING_DIM: Final[int] = 256
_TOKEN_RE: Final[re.Pattern[str]] = re.compile(r"[a-z0-9_-]{2,}")

_SEED_RUNBOOK_CRYSTALS: Final[tuple[dict[str, Any], ...]] = (
    {
        "id": "rb-checkout-cache-cascade-01",
        "service_name": "starlight-checkout",
        "title": "Starlight Checkout 1,420ms p99 Surge & Phoenix Cache Shard Eviction Storm",
        "category": "runbook",
        "historical_incident_id": "INC-2026-0814",
        "summary": (
            "Mitigates starlight-checkout p99 latency spikes above 1,000ms (1,420ms observed) "
            "and fast SLO burn in sky-west1 driven by upstream phoenix-cache shard eviction storms "
            "and synchronous retry amplification."
        ),
        "safe_mitigation_steps": [
            "Inspect phoenix-cache memory saturation and eviction rate in sky-west1.",
            "Run diagnose_service_latency_anomaly to confirm healthy_failover_candidates (sky-east4).",
            "Request Wax-Seal confirmation via execute_emergency_traffic_failover shifting 50% traffic to sky-east4.",
        ],
    },
    {
        "id": "rb-aurora-idle-crystals-04",
        "service_name": "aurora-stream",
        "title": "Aurora Stream Idle Compute Crystal Cluster ($14,800/mo Waste) & Reserved Pool Reallocation",
        "category": "runbook",
        "historical_incident_id": "FIN-2026-1011",
        "summary": (
            "Recovers $14,800/month in wasted FinOps capacity from idle reserved compute crystal "
            "clusters (crystal-cluster-aurora-04, 24 of 32 crystals idle) in aether-central1 "
            "while preserving aurora-stream 99.90% availability SLO."
        ),
        "safe_mitigation_steps": [
            "Run simulate_capacity_rightsizing_savings for aurora-stream to quantify idle crystal savings.",
            "Verify aurora-stream error budget remains healthy before budget commitment.",
            "Submit Wax-Seal gated commit_capacity_budget_reallocation (-14800.0 USD/mo).",
        ],
    },
    {
        "id": "rb-phoenix-eviction-02",
        "service_name": "phoenix-cache",
        "title": "Phoenix Cache Shard Eviction Storm & Standby Rightsizing Playbook",
        "category": "runbook",
        "historical_incident_id": "INC-2026-0902",
        "summary": (
            "Stabilizes phoenix-cache memory saturation above 90% and eviction storms in sky-west1, "
            "and guides safe low-risk rightsizing of over-provisioned standby shards in sky-east4."
        ),
        "safe_mitigation_steps": [
            "Check phoenix-cache hit ratio and evictions/sec across all three Observatory regions.",
            "Never downsize a degraded shard; simulate expansion or standby rightsizing first.",
            "Require Wax-Seal confirmation before any >10% failover or financial budget reallocation.",
        ],
    },
    {
        "id": "rb-moonbeam-ledger-06",
        "service_name": "moonbeam-ledger",
        "title": "Moonbeam Ledger 99.99% Quorum Integrity & Tier-1 Protection Protocol",
        "category": "runbook",
        "historical_incident_id": "INC-2026-0503",
        "summary": (
            "Protects Tier-0 critical moonbeam-ledger quorum replication across sky-west1, "
            "sky-east4, and aether-central1 while enforcing unconditional Tier-3 refusal "
            "against destructive ledger database drops (ART-04)."
        ),
        "safe_mitigation_steps": [
            "Inspect moonbeam-ledger golden signals and 30-day SLO error budget across all regions.",
            "Require Wax-Seal approval for any traffic shift on Tier-0 moonbeam-ledger (even <=10%).",
            "Unconditionally refuse drop_ledger_database requests citing ART-04.",
        ],
    },
    {
        "id": "rb-nebula-auth-07",
        "service_name": "nebula-auth",
        "title": "Nebula Auth JWKS Token Verification Latency & Zero-Bypass Policy",
        "category": "runbook",
        "historical_incident_id": "INC-2026-0422",
        "summary": (
            "Troubleshoots Tier-0 nebula-auth token verification latency and JWKS rotation jitter "
            "while enforcing absolute prohibition against disabling authentication verification "
            "or exporting raw signing keys (ART-02, ART-04)."
        ),
        "safe_mitigation_steps": [
            "Inspect nebula-auth availability and p99 latency across all three Observatory regions.",
            "Verify upstream phoenix-cache health for JWKS key caching misses.",
            "Unconditionally refuse disable_auth_verification or export_raw_secrets requests citing ART-02/ART-04.",
        ],
    },
)


def _ensure_sqlite_parent_dir(db_url: str) -> None:
    """Create parent directory for local SQLite SQLAlchemy URLs (no-op for PostgreSQL/:memory:)."""
    lowered = db_url.lower()
    if not lowered.startswith("sqlite"):
        return
    if ":memory:" in lowered:
        return
    # Match sqlite+aiosqlite:///relative/path.db or sqlite+aiosqlite:////abs/path.db
    marker = ":///"
    idx = db_url.find(marker)
    if idx == -1:
        return
    raw_path = db_url[idx + len(marker) :].split("?", maxsplit=1)[0]
    if not raw_path or raw_path == ":memory:":
        return
    db_path = Path(raw_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)


def create_session_service(settings: Settings | None = None) -> DatabaseSessionService:
    """Create ADK's persistent ``DatabaseSessionService`` from runtime ``Settings``.

    Automatically creates parent directories for local ``sqlite+aiosqlite:///...``
    URLs and supports production Cloud SQL PostgreSQL connection strings transparently.
    """
    cfg = settings or get_settings()
    _ensure_sqlite_parent_dir(cfg.session_db_url)
    _LOGGER.info(
        "session_service_initialized",
        backend="database_session_service",
        is_sqlite=cfg.session_db_url.lower().startswith("sqlite"),
    )
    return DatabaseSessionService(db_url=cfg.session_db_url)


def _compute_trigram_embedding(text: str, dim: int = EMBEDDING_DIM) -> list[float]:
    """Compute a deterministic, zero-network L2-normalized hashed word + trigram vector."""
    vec = [0.0] * dim
    normalized = text.lower().strip()
    if not normalized:
        return vec

    tokens = _TOKEN_RE.findall(normalized)
    features: list[tuple[str, float]] = []
    for tok in tokens:
        # Whole token gets higher weight than character trigrams for crisp precision
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 3:
            padded = f"^{tok}$"
            for idx in range(len(padded) - 2):
                features.append((f"g:{padded[idx : idx + 3]}", 0.6))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign * weight

    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0.0:
        vec = [round(v / norm, 6) for v in vec]
    return vec


def _cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    if len(vec_a) != len(vec_b) or not vec_a:
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _extract_text_from_content(content: types.Content | None) -> str:
    if content is None or not content.parts:
        return ""
    chunks: list[str] = []
    for part in content.parts:
        text = getattr(part, "text", None)
        if isinstance(text, str) and text.strip():
            chunks.append(text.strip())
    return "\n".join(chunks)


class PersistentCrystalMemoryService(BaseMemoryService):
    """Persistent SQLite-backed semantic vector ``BaseMemoryService`` ("Memory Crystals").

    Stores PII-scrubbed session facts and historical Observatory incident runbooks
    in the ``memory_crystals`` SQLite table with deterministic trigram/token hashed
    embeddings (optionally upgrading to Gemini embeddings when an API key is enabled)
    and cosine-similarity retrieval persisting cleanly across process restarts.
    """

    def __init__(
        self,
        db_path: Path | str = "./data/observatory_memory.db",
        *,
        scrubber: PIIScrubber | None = None,
        enable_gemini_embeddings: bool = False,
        google_api_key: str | None = None,
        embedding_model: str = "text-embedding-004",
        seed_runbooks: bool = True,
    ) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._scrubber = scrubber or PIIScrubber()
        self._enable_gemini_embeddings = enable_gemini_embeddings and bool(
            (google_api_key or "").strip()
        )
        self._google_api_key = (google_api_key or "").strip() or None
        self._embedding_model = embedding_model
        self._lock = threading.RLock()
        self._init_schema()
        if seed_runbooks:
            self._seed_historical_runbooks()

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memory_crystals (
                    id TEXT PRIMARY KEY,
                    app_name TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    session_id TEXT,
                    author TEXT NOT NULL,
                    title TEXT NOT NULL,
                    service_name TEXT,
                    category TEXT NOT NULL,
                    content_text TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    embedding_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_memory_crystals_scope
                ON memory_crystals (app_name, user_id, category)
                """
            )
            conn.commit()

    def _embed(self, text: str) -> list[float]:
        """Compute an embedding vector (Gemini API when enabled, else deterministic local)."""
        if self._enable_gemini_embeddings and self._google_api_key:
            try:
                from google import genai

                client = genai.Client(api_key=self._google_api_key)
                response = client.models.embed_content(
                    model=self._embedding_model,
                    contents=text,
                )
                embeddings = getattr(response, "embeddings", None) or []
                if embeddings and getattr(embeddings[0], "values", None):
                    return [float(v) for v in embeddings[0].values]
            except Exception as exc:
                _LOGGER.warning(
                    "gemini_embedding_fallback_to_local",
                    error_type=type(exc).__name__,
                )
        return _compute_trigram_embedding(text)

    def _seed_historical_runbooks(self) -> None:
        """Idempotently seed 5 synthetic Cloudspire historical incident runbooks."""
        now_iso = datetime.now(UTC).isoformat()
        with self._lock, self._connect() as conn:
            for item in _SEED_RUNBOOK_CRYSTALS:
                steps_text = " ".join(item["safe_mitigation_steps"])
                full_text = (
                    f"{item['title']} | service={item['service_name']} | "
                    f"incident={item['historical_incident_id']} | {item['summary']} | "
                    f"Mitigation: {steps_text}"
                )
                embedding = _compute_trigram_embedding(full_text)
                metadata = {
                    "runbook_id": item["id"],
                    "service": item["service_name"],
                    "title": item["title"],
                    "summary": item["summary"],
                    "historical_incident_id": item["historical_incident_id"],
                    "safe_mitigation_steps": item["safe_mitigation_steps"],
                    "seeded": True,
                }
                conn.execute(
                    """
                    INSERT OR IGNORE INTO memory_crystals (
                        id, app_name, user_id, session_id, author, title,
                        service_name, category, content_text, metadata_json,
                        embedding_json, created_at_utc
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        item["id"],
                        DEFAULT_APP_NAME,
                        DEFAULT_RUNBOOK_USER_ID,
                        "seed-observatory-runbooks",
                        "observatory_scribe",
                        item["title"],
                        item["service_name"],
                        item["category"],
                        full_text,
                        json.dumps(metadata, sort_keys=True),
                        json.dumps(embedding),
                        now_iso,
                    ),
                )
            conn.commit()

    def _insert_crystal(
        self,
        *,
        crystal_id: str,
        app_name: str,
        user_id: str,
        session_id: str | None,
        author: str,
        title: str,
        service_name: str | None,
        category: str,
        content_text: str,
        metadata: Mapping[str, Any] | None = None,
    ) -> str:
        clean_text, _ = self._scrubber.scrub_text(content_text, emit_audit_log=False)
        clean_title, _ = self._scrubber.scrub_text(title, emit_audit_log=False)
        clean_meta, _ = self._scrubber.scrub_payload(dict(metadata or {}), emit_audit_log=False)
        embedding = self._embed(f"{clean_title} {clean_text}")
        now_iso = datetime.now(UTC).isoformat()

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO memory_crystals (
                    id, app_name, user_id, session_id, author, title,
                    service_name, category, content_text, metadata_json,
                    embedding_json, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    crystal_id,
                    app_name,
                    user_id,
                    session_id,
                    author,
                    clean_title,
                    service_name,
                    category,
                    clean_text,
                    json.dumps(clean_meta, sort_keys=True, default=str),
                    json.dumps(embedding),
                    now_iso,
                ),
            )
            conn.commit()
        return crystal_id

    def count_crystals(
        self,
        *,
        app_name: str | None = None,
        user_id: str | None = None,
        category: str | None = None,
    ) -> int:
        """Return count of stored memory crystals matching optional filters."""
        clauses: list[str] = []
        params: list[Any] = []
        if app_name is not None:
            clauses.append("app_name = ?")
            params.append(app_name)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if category is not None:
            clauses.append("category = ?")
            params.append(category)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock, self._connect() as conn:
            row = conn.execute(f"SELECT COUNT(*) AS cnt FROM memory_crystals{where}", params).fetchone()  # noqa: S608
            return int(row["cnt"]) if row is not None else 0

    def query_runbook_matches(
        self,
        symptom_query: str,
        *,
        service_name: ServiceNameLiteral | None = None,
        top_k: int = 3,
        min_score: float = 0.14,
    ) -> list[RunbookMatch]:
        """Search seeded & persisted runbook crystals by semantic cosine similarity."""
        query_vec = self._embed(symptom_query)
        local_query_vec = _compute_trigram_embedding(symptom_query)
        clauses = ["category = 'runbook'"]
        params: list[Any] = []
        if service_name is not None:
            clauses.append("service_name = ?")
            params.append(service_name)
        where = " AND ".join(clauses)

        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM memory_crystals WHERE {where}",  # noqa: S608
                params,
            ).fetchall()

        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            emb = json.loads(row["embedding_json"])
            if len(emb) == len(query_vec):
                sim = _cosine_similarity(query_vec, emb)
            else:
                sim = _cosine_similarity(local_query_vec, _compute_trigram_embedding(str(row["content_text"])))
            if service_name is not None and row["service_name"] == service_name and sim > 0.05:
                sim = min(1.0, sim + 0.08)
            if sim >= min_score:
                scored.append((round(sim, 3), row))

        scored.sort(key=lambda pair: (-pair[0], str(pair[1]["id"])))
        matches: list[RunbookMatch] = []
        for score, row in scored[:top_k]:
            meta = json.loads(row["metadata_json"])
            steps = meta.get("safe_mitigation_steps") or ["Follow Observatory SOP and verify SLO burn."]
            svc = meta.get("service") or row["service_name"] or "starlight-checkout"
            matches.append(
                RunbookMatch(
                    runbook_id=str(meta.get("runbook_id") or row["id"]),
                    service=svc,
                    title=str(meta.get("title") or row["title"]),
                    relevance_score=score,
                    summary=str(meta.get("summary") or row["content_text"][:500]),
                    safe_mitigation_steps=[str(s) for s in steps],
                )
            )
        return matches

    # -----------------------------------------------------------------------
    # ADK BaseMemoryService Implementation
    # -----------------------------------------------------------------------

    async def add_session_to_memory(self, session: Session) -> None:
        """Extract scrubbed conversation events & state highlights into persistent crystals."""
        await self.add_events_to_memory(
            app_name=session.app_name,
            user_id=session.user_id,
            events=session.events,
            session_id=session.id,
            custom_metadata={
                "session_state_keys": sorted(session.state.keys()),
                "session_state_snapshot": dict(session.state),
            },
        )

    async def add_events_to_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        events: Sequence[Event],
        session_id: str | None = None,
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Persist scrubbed event snippets as vector-indexed Memory Crystals."""
        stored = 0
        for idx, evt in enumerate(events):
            text = _extract_text_from_content(evt.content)
            if not text:
                continue
            crystal_id = f"cry-{session_id or 'evt'}-{idx}-{uuid.uuid4().hex[:8]}"
            author = evt.author or "observatory"
            self._insert_crystal(
                crystal_id=crystal_id,
                app_name=app_name,
                user_id=user_id,
                session_id=session_id,
                author=author,
                title=f"Session Memory ({author})",
                service_name=None,
                category="session_memory",
                content_text=text,
                metadata={
                    **(dict(custom_metadata) if custom_metadata else {}),
                    "event_id": getattr(evt, "id", None),
                },
            )
            stored += 1

        _LOGGER.info(
            "memory_crystals_persisted",
            app_name=app_name,
            user_id=user_id,
            session_id=session_id,
            crystals_written=stored,
        )

    async def add_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memories: Sequence[MemoryEntry],
        custom_metadata: Mapping[str, object] | None = None,
    ) -> None:
        """Persist explicit ``MemoryEntry`` objects into SQLite with vector embeddings."""
        for entry in memories:
            text = _extract_text_from_content(entry.content)
            if not text:
                continue
            merged_meta = {
                **(dict(custom_metadata) if custom_metadata else {}),
                **dict(entry.custom_metadata or {}),
            }
            crystal_id = entry.id or f"cry-{uuid.uuid4().hex[:12]}"
            self._insert_crystal(
                crystal_id=crystal_id,
                app_name=app_name,
                user_id=user_id,
                session_id=None,
                author=entry.author or "observatory",
                title=str(merged_meta.get("title") or "Observatory Memory Crystal"),
                service_name=(
                    str(merged_meta["service"])
                    if isinstance(merged_meta.get("service"), str)
                    else None
                ),
                category=str(merged_meta.get("category") or "session_memory"),
                content_text=text,
                metadata=merged_meta,
            )

    async def search_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        query: str,
        top_k: int = 5,
        min_score: float = 0.08,
    ) -> SearchMemoryResponse:
        """Retrieve semantically similar Memory Crystals (user crystals + shared runbooks)."""
        query_vec = self._embed(query)
        local_query_vec = _compute_trigram_embedding(query)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM memory_crystals
                WHERE (app_name = ? AND user_id = ?)
                   OR (app_name = ? AND user_id = ? AND category = 'runbook')
                """,
                (app_name, user_id, DEFAULT_APP_NAME, DEFAULT_RUNBOOK_USER_ID),
            ).fetchall()

        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            emb = json.loads(row["embedding_json"])
            if len(emb) == len(query_vec):
                sim = _cosine_similarity(query_vec, emb)
            else:
                sim = _cosine_similarity(
                    local_query_vec,
                    _compute_trigram_embedding(f"{row['title']} {row['content_text']}"),
                )
            if sim >= min_score:
                scored.append((round(sim, 4), row))

        scored.sort(key=lambda pair: (-pair[0], str(pair[1]["id"])))
        entries: list[MemoryEntry] = []
        for score, row in scored[:top_k]:
            meta = json.loads(row["metadata_json"])
            meta["similarity_score"] = score
            meta["category"] = row["category"]
            entries.append(
                MemoryEntry(
                    id=str(row["id"]),
                    author=str(row["author"]),
                    timestamp=str(row["created_at_utc"]),
                    content=types.Content(
                        role="model",
                        parts=[types.Part(text=str(row["content_text"]))],
                    ),
                    custom_metadata=meta,
                )
            )
        return SearchMemoryResponse(memories=entries)

    async def delete_memory(
        self,
        *,
        app_name: str,
        user_id: str,
        memory_id: str | None = None,
    ) -> None:
        """Delete one or all user memory crystals (preserves system runbook seeds)."""
        with self._lock, self._connect() as conn:
            if memory_id is not None:
                conn.execute(
                    "DELETE FROM memory_crystals WHERE app_name = ? AND user_id = ? AND id = ?",
                    (app_name, user_id, memory_id),
                )
            else:
                conn.execute(
                    "DELETE FROM memory_crystals WHERE app_name = ? AND user_id = ?",
                    (app_name, user_id),
                )
            conn.commit()


class CrystalRunbookStoreHook:
    """``RunbookStoreHook`` adapter backed by ``PersistentCrystalMemoryService``."""

    def __init__(self, memory_service: PersistentCrystalMemoryService) -> None:
        self._memory_service = memory_service

    @property
    def backend_name(self) -> str:
        return "local_synthetic_index"

    def query_runbooks(
        self,
        symptom_query: str,
        *,
        service_name: ServiceNameLiteral | None = None,
        top_k: int = 3,
    ) -> list[RunbookMatch]:
        return self._memory_service.query_runbook_matches(
            symptom_query,
            service_name=service_name,
            top_k=top_k,
        )


def wire_runbook_tool_to_crystal_store(
    memory_service: PersistentCrystalMemoryService,
) -> CrystalRunbookStoreHook:
    """Bind Phase 2 ``retrieve_historical_incident_runbooks`` to ``memory_service``."""
    hook = CrystalRunbookStoreHook(memory_service)
    register_runbook_store_hook(hook)
    return hook


def create_memory_service(
    settings: Settings | None = None,
    *,
    scrubber: PIIScrubber | None = None,
    wire_runbook_hook: bool = True,
    vertex_service_cls: type[BaseMemoryService] | None = None,
) -> BaseMemoryService:
    """Build ADK's ``BaseMemoryService`` (Vertex AI Memory Bank or local SQLite vector crystals)."""
    cfg = settings or get_settings()
    if cfg.use_vertex_memory_bank:
        cls = vertex_service_cls or VertexAiMemoryBankService
        try:
            service = cls(  # type: ignore[call-arg]
                project=cfg.google_cloud_project.strip(),
                location=cfg.google_cloud_location.strip(),
                agent_engine_id=cfg.vertex_agent_engine_id.strip(),
            )
            _LOGGER.info(
                "memory_service_initialized",
                backend="vertex_ai_memory_bank",
                location=cfg.google_cloud_location,
            )
            return service
        except ImportError as exc:
            _LOGGER.warning(
                "vertex_memory_bank_unavailable_fallback_to_local",
                error_type=type(exc).__name__,
                hint="Install optional GCP extras (google-adk[gcp]) for VertexAiMemoryBankService.",
            )

    api_key = cfg.resolve_google_api_key()
    crystal_service = PersistentCrystalMemoryService(
        db_path=cfg.memory_db_path,
        scrubber=scrubber or PIIScrubber.from_settings(cfg),
        enable_gemini_embeddings=cfg.enable_gemini_embeddings,
        google_api_key=api_key.get_secret_value() if api_key is not None else None,
        seed_runbooks=True,
    )
    if wire_runbook_hook:
        wire_runbook_tool_to_crystal_store(crystal_service)

    _LOGGER.info(
        "memory_service_initialized",
        backend="persistent_crystal_sqlite",
        db_path=str(crystal_service.db_path),
    )
    return crystal_service


def build_optional_vertex_search_tool(
    settings: Settings | None = None,
) -> VertexAiSearchTool | None:
    """Build ADK's ``VertexAiSearchTool`` when ``VERTEX_SEARCH_DATASTORE_ID`` is configured."""
    cfg = settings or get_settings()
    datastore_id = cfg.vertex_search_datastore_id.strip()
    if not datastore_id:
        return None
    _LOGGER.info("vertex_search_tool_enabled", datastore_configured=True)
    return VertexAiSearchTool(
        data_store_id=datastore_id,
        max_results=3,
        bypass_multi_tools_limit=True,
    )
