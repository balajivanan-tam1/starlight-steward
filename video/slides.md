---
marp: true
paginate: true
size: 16:9
theme: default
backgroundColor: "#0B1026"
color: "#E8EEF8"
title: "Starlight Steward — Production AgentOps on Google ADK"
description: "2-Minute Architecture & Live Demo Deck for The Grand Cloudspire Observatory"
---

<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap');

section {
  background-color: #0B1026 !important;
  background-image:
    radial-gradient(circle at 88% 12%, rgba(76, 201, 240, 0.16), transparent 34%),
    radial-gradient(circle at 12% 88%, rgba(245, 196, 81, 0.11), transparent 36%),
    linear-gradient(rgba(76, 201, 240, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(76, 201, 240, 0.045) 1px, transparent 1px);
  background-size: 100% 100%, 100% 100%, 36px 36px, 36px 36px;
  color: #E8EEF8 !important;
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  font-size: 20px;
  padding: 36px 46px 42px 46px;
  display: flex;
  flex-direction: column;
  justify-content: flex-start;
}

h1 {
  color: #F5C451 !important;
  font-size: 1.72em;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1.15;
  margin: 4px 0 8px 0;
  border: none !important;
}

h2 {
  color: #4CC9F0 !important;
  font-size: 0.96em;
  font-weight: 600;
  line-height: 1.25;
  margin: 0 0 14px 0;
  border: none !important;
}

h3 {
  color: #F5C451 !important;
  font-size: 0.80em;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.07em;
  margin: 0 0 10px 0;
}

p, li {
  color: #E8EEF8 !important;
  font-size: 0.80em;
  line-height: 1.42;
}

ul, ol {
  margin: 0;
  padding-left: 18px;
}

li {
  margin-bottom: 6px;
}

li:last-child {
  margin-bottom: 0;
}

strong {
  color: #F5C451 !important;
}

code {
  font-family: 'JetBrains Mono', monospace;
  background: rgba(76, 201, 240, 0.14) !important;
  color: #8BE4FF !important;
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.84em;
  word-break: break-word;
}

.badges {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 8px;
}

.badge {
  display: inline-block;
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.62em;
  font-weight: 600;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid #4CC9F0;
  color: #4CC9F0;
  background: rgba(76, 201, 240, 0.08);
}

.badge-gold {
  border-color: #F5C451;
  color: #F5C451;
  background: rgba(245, 196, 81, 0.10);
}

.cols {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 20px;
  margin-top: 8px;
}

.cols-3 {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1fr);
  gap: 16px;
  margin-top: 8px;
}

.card, .card-gold {
  min-width: 0;
  overflow-wrap: anywhere;
  border-radius: 12px;
  padding: 16px 18px;
}

.card {
  background: rgba(16, 24, 54, 0.88);
  border: 1px solid rgba(76, 201, 240, 0.34);
}

.card-gold {
  background: rgba(26, 24, 48, 0.90);
  border: 1px solid rgba(245, 196, 81, 0.48);
}

table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.72em;
  margin: 6px 0 10px 0;
  background: transparent !important;
}

thead, tbody, tr {
  background: transparent !important;
}

th {
  background: rgba(76, 201, 240, 0.18) !important;
  color: #F5C451 !important;
  text-align: left;
  white-space: nowrap;
  padding: 6px 8px;
  border: 1px solid rgba(76, 201, 240, 0.28) !important;
}

td {
  background: rgba(11, 16, 38, 0.65) !important;
  color: #E8EEF8 !important;
  padding: 6px 8px;
  border: 1px solid rgba(232, 238, 248, 0.16) !important;
}

td code {
  white-space: nowrap;
}

.cta {
  margin-top: 10px;
  font-size: 0.76em;
  color: #4CC9F0 !important;
}

section::after {
  color: #F5C451 !important;
  font-family: 'JetBrains Mono', monospace;
  font-size: 0.68em;
  bottom: 18px;
  right: 28px;
}
</style>

<!-- Slide 1 -->
<div class="badges">
  <span class="badge badge-gold">GOOGLE ADK-PYTHON</span>
  <span class="badge">100% SYNTHETIC DOMAIN</span>
  <span class="badge">PRODUCTION AGENTOPS</span>
</div>

# ✦ Starlight Steward
## Reliability & FinOps Multi-Agent Concierge for *The Grand Cloudspire Observatory*

<div class="cols">
<div class="card">
<h3>The Engineering Challenge</h3>

- Production incidents collide with cloud cost waste across fragmented telemetry, FinOps ledgers, and incident runbooks.
- Naive LLM agents hallucinate metrics, bypass approvals, leak PII into logs, and loop uncontrollably under quota faults.

</div>
<div class="card-gold">
<h3>The Cloudspire Solution</h3>

- **5 Synthetic Services** (`starlight-checkout`, `moonbeam-ledger`, `nebula-auth`, `phoenix-cache`, `aurora-stream`) across **3 Regions**.
- Active dual-signal incident: **1,420ms p99 spike** (`18.6x` SLO burn) + **$14,800/mo** idle compute crystal waste.
- Zero-API-key **Interactive Console** (`make console`) + native `adk web .` flat-package discovery.

</div>
</div>

---

<!-- Slide 2 -->
# Multi-Agent ADK Topology & Strategic Model Routing
## Specialized Orchestration with Automatic `429`/`503` Fallback Resilience

<div class="cols">
<div class="card">
<h3>ADK Agent Graph (<code>agent.py</code>)</h3>

1. **`starlight_steward_coordinator`** — Read-only quick lookups + delegation
2. **`incident_remediation_pipeline`** (`SequentialAgent`)
   - **`astral_diagnostics_fanout`** (`ParallelAgent`): `telemetry_scout` + `finops_alchemist`
   - **`root_cause_architect`** — Synthesizes reports + RAG runbooks
   - **`remediation_executor`** — Dual Wax-Seal HITL actions
   - **`briefing_refinement_loop`** (`LoopAgent`, `max=3`): `observatory_scribe` + `archmage_critic` (`escalate=True` on score `>= 0.90`)

</div>
<div class="card-gold">
<h3>3-Tier Gemini Routing (<code>ResilientModelAdapter</code>)</h3>

| Tier | Model | Cost | Assigned Roles |
|---|---|---|---|
| `FAST` | `gemini-3.8-flash` | `1.0x` | Coordinator, Scout, FinOps, Critic, Compaction |
| `EXEC` | `gemini-4-hydrogen` | `2.5x` | Remediation Executor, Scribe |
| `REASON` | `gemini-4-carbon` | `6.0x` | Root Cause Architect |

- Degrades `gemini-4-carbon → gemini-4-hydrogen → gemini-3.8-flash` on `429`/`503` faults with structured `model.fallback_triggered` logs.

</div>
</div>

---

<!-- Slide 3 -->
# Tool Contracts, Guided Self-Recovery & Dual Wax-Seal HITL
## Zero Unhandled Crashes, Constitutional Guardrails & Explicit Human Authorization

<div class="cols-3">
<div class="card">
<h3>54 JSON Schemas</h3>

- Strict Pydantic v2 (`extra="forbid"`, numeric bounds, patterns, literals).
- Exported Draft 2020-12 files in `schemas/*.schema.json`.
- **7 hyper-specific tools** with complete Google-style docstrings.

</div>
<div class="card">
<h3>Guided Self-Recovery</h3>

- Bad input (`region="void-9"`) returns `ToolRecoveryEnvelope` (`error_code`, `recovery_instructions`, `valid_options`).
- `ReflectAndRetryToolPlugin(max_retries=3)` self-corrects to `sky-west1`.
- `ObservatorySafetyWardPlugin` blocks prompt injection (`ART-04`) & enforces a 12-turn cap.

</div>
<div class="card-gold">
<h3>Dual Wax-Seal HITL</h3>

- **Dynamic Gate:** `execute_emergency_traffic_failover` calls `request_confirmation(...)` when shift `>10%` or Tier-0.
- **Static Gate:** `commit_capacity_budget_reallocation_tool` uses `require_confirmation=True`.
- Operator types **`SEAL`** or **`VETO`** on live blast-radius card.

</div>
</div>

---

<!-- Slide 4 -->
# Context Compaction, Persistent Sessions & Async Memory Crystals
## Durable Cross-Restart State Without Blocking User Latency

<div class="cols">
<div class="card">
<h3>Persistent State & Compaction</h3>

- **Sessions:** ADK `DatabaseSessionService` (`sqlite+aiosqlite` locally, Cloud SQL PostgreSQL in prod) persists across restarts.
- **Compaction:** `EventsCompactionConfig` + `LlmEventSummarizer` + deterministic `ContextBudgetGuard(8000 tokens)`.
- Strictly pins active incident IDs (`INC-*`), SLO exhaustion deadlines, Wax-Seal decisions, and root-cause hypotheses.
- **Context Caching:** `ContextCacheConfig` fingerprints static Observatory lore.

</div>
<div class="card-gold">
<h3>Triple-Backend Memory & Async Crystals</h3>

- **Local Vector Store:** `PersistentCrystalMemoryService` (SQLite `memory_crystals`, cosine similarity, 5 seeded runbooks).
- **Cloud Native:** `VertexAiMemoryBankService` + optional `VertexAiSearchTool`.
- **Non-Blocking:** `AsyncMemoryCrystalPlugin` enqueues via bounded `asyncio.Queue` (**`<5ms`**), scrubs PII first, writes under OTel span `memory.async_consolidate`, and emits `memory.crystal_forged`.

</div>
</div>

---

<!-- Slide 5 -->
# Observability: Intent vs. Outcome, OTel Spans & PII Redaction
## Full Traceability & Zero Sensitive Data Leakage by Construction

<div class="cols">
<div class="card">
<h3>Intent vs. Outcome + OpenTelemetry</h3>

- `IntentOutcomeAuditPlugin` pairs every agent & tool turn by **`intent_id`** before and after execution.
- Classifies 5 outcomes: `succeeded`, `awaiting_hitl`, `vetoed`, `recovered_error`, `blocked_by_guardrail`.
- Nested W3C OTel waterfall (`observatory.turn → agent.invoke → tool.execute / guardrail.inspect / memory.async_consolidate`) exported to Cloud Trace & `examples/sample_otel_trace.jsonl`.
- **Zero bare `print()`** in package (AST-enforced).

</div>
<div class="card-gold">
<h3>Active PII & Secret Redaction</h3>

- `PIIScrubber` pairs optional **Cloud DLP** with an always-on local engine (email, SSN, phone, Luhn cards, API keys, IPv4).
- Scrubs recursively **BEFORE** `structlog` JSON serialization, **BEFORE** OTel export, **BEFORE** SQLite/Vertex storage, and on outbound LLM replies.
- Verified proof in `examples/sample_telemetry_output.jsonl`: `[REDACTED_EMAIL]` & `[REDACTED_SSN]`, zero raw PII on disk.

</div>
</div>

---

<!-- Slide 6 -->
# Automated Eval, Terraform IaC, `agents-cli` & 95/95 Summary
## Reproducible Production Engineering Ready for Google Cloud

<div class="cols">
<div class="card">
<h3>Eval, IaC & Keyless CI/CD</h3>

- **ADK Eval:** `eval/golden_dataset.evalset.json` (8 cases validated against ADK `EvalSet`) + `eval/test_config.json` (`make eval-adk`).
- **Modular Terraform (`terraform/`):** Cloud Run v2, Cloud SQL PostgreSQL, Artifact Registry, Secret Manager **containers only**, least-privilege IAM & keyless GitHub Actions **WIF**.
- **Deploy & A2A:** `uvx google-agents-cli deploy`, non-root `Dockerfile`, and FastAPI `/.well-known/agent.json` `AgentCard`.

</div>
<div class="card-gold">
<h3>Verified Gates (<code>make verify-all</code>)</h3>

| Gate | Verified Result |
|---|---|
| Public Hygiene Scanner | **161 files, 0 violations** |
| Explicit JSON Schemas | **54 Draft 2020-12 synced** |
| Lint & Strict Typing | **`ruff` & `mypy` 0 errors** |
| Hermetic Tests & Eval | **81 passed, 93% coverage** |
| Offline Console Proof | **40 scrubbed logs, 16 OTel spans** |

<div class="cta"><strong>Try it now:</strong> <code>uv sync --extra dev && make console</code></div>

</div>
</div>
