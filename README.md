# ✦ Starlight Steward (`starlight-steward`)

> **A production-grade, 100% synthetic, whimsical multi-agent Reliability & FinOps Concierge for *The Grand Cloudspire Observatory*, engineered on Google Agent Development Kit (ADK-Python).**

```text
       ✦        *       .        ★        .       *       ✦
   *       THE GRAND CLOUDSPIRE OBSERVATORY       .     *
       .   ★   STARLIGHT STEWARD CONSOLE   ✦   *      .
```

Starlight Steward demonstrates end-to-end **Production AgentOps** across all 19 engineering criteria: versioned constitutional prompting, strict Pydantic v2 + JSON Schema Draft 2020-12 tool contracts, guided self-healing error envelopes, dual **Wax-Seal Human-in-the-Loop (HITL)** change gates, persistent SQLite/PostgreSQL session & vector memory with non-blocking async consolidation, domain-preserving history compaction, active Cloud DLP + local PII scrubbing, OpenTelemetry distributed tracing correlated to paired Intent-vs-Outcome JSON logs, strategic 3-tier Gemini model routing with `429`/`503` fallback resilience, an Archmage Critic self-evaluation `LoopAgent`, ADK `EvalSet` golden evaluation, modular Terraform + WIF CI/CD, and A2A `/.well-known/agent.json` protocol readiness.

> **100% Synthetic Public-Repo Guarantee:** Every service (`starlight-checkout`, `moonbeam-ledger`, `nebula-auth`, `phoenix-cache`, `aurora-stream`), region (`sky-west1`, `sky-east4`, `aether-central1`), alert, ledger, and runbook is fictional. Zero real customer data, proprietary hostnames, or credentials exist anywhere in this repository—enforced continuously by [`scripts/check_public_hygiene.py`](scripts/check_public_hygiene.py).

---

## 60-Second Quickstart

```bash
# 1. Install dependencies hermetically (Python 3.12 via uv)
uv sync --extra dev

# 2. Launch the zero-API-key Interactive Observatory Console (exercises all 7 rubric pillars live!)
make console

# 3. Run the complete verification suite (hygiene, 54 schemas, ruff, mypy, pytest + 8 golden evals, offline demo)
make verify-all

# 4. Launch Google ADK Web UI (flat root package auto-discovers starlight_steward/agent.py)
cp .env.example .env  # add your GOOGLE_API_KEY
make web

# 5. Launch the A2A Protocol Discovery Server (GET /.well-known/agent.json & GET /healthz)
uv run uvicorn starlight_steward.a2a.server:app --port 8080
```

> **Pip fallback:** Prefer `pip`? A synchronized runtime lockfile is maintained in [`requirements.txt`](requirements.txt) (`uv export --no-hashes --no-dev -o requirements.txt`).

---

## Multi-Agent, Guardrail & Observability Architecture

```mermaid
flowchart TD
    Operator["Operator / A2A Client"] -->|"Prompt or /.well-known/agent.json"| App["ADK App (starlight_steward/agent.py)"]

    subgraph Plugins["ADK Runtime Governance & Observability Plugins"]
        Ward["ObservatorySafetyWardPlugin (Injection / Model Armor / 12-Turn Cap / PII Ward)"]
        Audit["IntentOutcomeAuditPlugin (Paired intent_id + OTel Spans)"]
        Retry["ReflectAndRetryToolPlugin (max_retries=3)"]
        AsyncMem["AsyncMemoryCrystalPlugin (Non-Blocking Queue + PII Scrub)"]
    end

    App --> Plugins
    App --> Coord["starlight_steward_coordinator (FAST_TRIAGE: gemini-3.8-flash)"]

    Coord -->|"Quick Read-Only Lookup"| ReadTools["Read-Only Observatory Tools"]
    Coord -->|"Multi-Signal Investigation"| Seq["incident_remediation_pipeline (SequentialAgent)"]

    Seq --> Par["astral_diagnostics_fanout (ParallelAgent)"]
    Par --> Scout["telemetry_scout (gemini-3.8-flash) -> telemetry_report"]
    Par --> FinOps["finops_alchemist (gemini-3.8-flash) -> finops_report"]

    Par --> Arch["root_cause_architect (FRONTIER_REASONING: gemini-4-carbon) -> remediation_blueprint"]
    Arch --> Exec["remediation_executor (BALANCED_EXECUTION: gemini-4-hydrogen) -> execution_status"]

    Exec -->|"Dynamic HITL (>10% or Tier-0)"| Failover["execute_emergency_traffic_failover (Wax-Seal Pause)"]
    Exec -->|"Static HITL (require_confirmation=True)"| Budget["commit_capacity_budget_reallocation (Wax-Seal Pause)"]

    Exec --> Loop["briefing_refinement_loop (LoopAgent, max_iterations=3)"]
    Loop --> Scribe["observatory_scribe (gemini-4-hydrogen) -> draft_briefing"]
    Scribe --> Critic["archmage_critic (gemini-3.8-flash) -> submit_critique_verdict"]
    Critic -->|"score >= 0.90 (escalate=True)"| Deliver["Grounded Executive Starlight Scroll"]
    Critic -->|"score < 0.90 (REVISE)"| Scribe

    subgraph Persistence["Persistent State, Memory & Telemetry"]
        SessionDB["DatabaseSessionService (SQLite / Cloud SQL PostgreSQL)"]
        CrystalDB["PersistentCrystalMemoryService / Vertex AI Memory Bank"]
        OTel["OpenTelemetry Traces & Scrubbed Cloud-Logging JSONL"]
    end

    App -.->|"EventsCompactionConfig + ContextCacheConfig"| SessionDB
    AsyncMem -.->|"memory.async_consolidate"| CrystalDB
    Audit -.->|"W3C trace_id / span_id"| OTel
```

---

## Complete 19-Criteria AgentOps Code Evidence Matrix (95 Points)

Every criterion of the official **FDE200 95-Point AgentOps Code Review Matrix** (19 criteria × 5 pts) maps directly to executable code, strict tests, and committed synthetic proof artifacts (expanded details in [`docs/RUBRIC_EVIDENCE.md`](docs/RUBRIC_EVIDENCE.md)):

| # | Category | Criterion | Implementation Evidence & Symbols | Verification & Proof Artifacts |
|---|---|---|---|---|
| 1 | Cat 1 (20 pts) | **Comprehensive Tool Docstrings** | All 7 tools in [`starlight_steward/tools/`](starlight_steward/tools/__init__.py) (`diagnostics.py`, `finops.py`, `runbooks.py`, `remediation.py`, `briefing.py`) + [`submit_critique_verdict`](starlight_steward/agents/self_eval_loop.py) (Purpose, When/When NOT, Args, Returns, Error recovery) | [`tests/test_tools_and_hitl.py`](tests/test_tools_and_hitl.py) |
| 2 | Cat 1 (20 pts) | **Descriptive Naming** | Verb-noun hyper-specific tool names in [`starlight_steward/tools/registry.py`](starlight_steward/tools/registry.py) (`inspect_constellation_service_telemetry`, `diagnose_service_latency_anomaly`, `simulate_capacity_rightsizing_savings`, `retrieve_historical_incident_runbooks`, `execute_emergency_traffic_failover`, `commit_capacity_budget_reallocation`, `draft_executive_observatory_briefing`) | [`tests/test_tools_and_hitl.py`](tests/test_tools_and_hitl.py) |
| 3 | Cat 1 (20 pts) | **Explicit JSON Schemas** | [`starlight_steward/schemas/models.py`](starlight_steward/schemas/models.py) (`extra="forbid"`), [`scripts/export_schemas.py`](scripts/export_schemas.py), 54 Draft 2020-12 [`schemas/*.schema.json`](schemas/index.json) | [`tests/test_schemas.py`](tests/test_schemas.py), `make schemas` |
| 4 | Cat 1 (20 pts) | **Guided Error Handling** | [`starlight_steward/tools/errors.py`](starlight_steward/tools/errors.py) (`ToolRecoveryEnvelope`, `build_error_envelope`), `ReflectAndRetryToolPlugin(max_retries=3)` in [`runtime.py`](starlight_steward/runtime.py) | [`tests/test_tools_and_hitl.py`](tests/test_tools_and_hitl.py), [`examples/sample_telemetry_output.jsonl`](examples/sample_telemetry_output.jsonl) |
| 5 | Cat 2 (20 pts) | **Robust System Instructions** | [`starlight_steward/prompts/constitution.py`](starlight_steward/prompts/constitution.py) (`CONSTITUTION_VERSION = "1.0.0"`, root + 6 specialist builders), [`starlight_steward/constitution.py`](starlight_steward/constitution.py), [`CONSTITUTION.md`](CONSTITUTION.md) | [`tests/test_prompts.py`](tests/test_prompts.py), [`tests/test_constitution.py`](tests/test_constitution.py) |
| 6 | Cat 2 (20 pts) | **History Compaction** | [`starlight_steward/memory/compaction.py`](starlight_steward/memory/compaction.py) (`build_compaction_config` -> ADK `EventsCompactionConfig` + `LlmEventSummarizer` + `OBSERVATORY_COMPACTION_PROMPT`, `ContextBudgetGuard`, `ContextCacheSpec`) | [`tests/test_memory_and_compaction.py`](tests/test_memory_and_compaction.py) |
| 7 | Cat 2 (20 pts) | **Persistent Session State** | [`starlight_steward/memory/store.py`](starlight_steward/memory/store.py) (`create_session_service` -> ADK `DatabaseSessionService`, `PersistentCrystalMemoryService`, `VertexAiMemoryBankService`, `VertexAiSearchTool`) | [`tests/test_memory_and_compaction.py`](tests/test_memory_and_compaction.py) |
| 8 | Cat 2 (20 pts) | **Async Memory Operations** | [`starlight_steward/memory/async_consolidator.py`](starlight_steward/memory/async_consolidator.py) (`AsyncMemoryConsolidator`, `AsyncMemoryCrystalPlugin`, `<5ms` non-blocking queue, `memory.async_consolidate`) | [`tests/test_memory_and_compaction.py`](tests/test_memory_and_compaction.py), [`examples/sample_otel_trace.jsonl`](examples/sample_otel_trace.jsonl) |
| 9 | Cat 3 (20 pts) | **Multi-Agent Patterns** | [`starlight_steward/agents/orchestrator.py`](starlight_steward/agents/orchestrator.py), [`specialists.py`](starlight_steward/agents/specialists.py), [`self_eval_loop.py`](starlight_steward/agents/self_eval_loop.py) (`ParallelAgent` + `SequentialAgent` + `LoopAgent(max_iterations=3)`), [`starlight_steward/agent.py`](starlight_steward/agent.py) | [`tests/test_orchestration_and_routing.py`](tests/test_orchestration_and_routing.py) |
| 10 | Cat 3 (20 pts) | **Strategic Model Routing** | [`starlight_steward/routing/model_router.py`](starlight_steward/routing/model_router.py) (`ModelTier`, `classify_task_complexity`, `ResilientModelAdapter(BaseLlm)` with `429`/`503` fallback chain) | [`tests/test_orchestration_and_routing.py`](tests/test_orchestration_and_routing.py) |
| 11 | Cat 3 (20 pts) | **Guardrails & Policy Plugins** | [`starlight_steward/plugins/safety_ward_plugin.py`](starlight_steward/plugins/safety_ward_plugin.py) (`ObservatorySafetyWardPlugin`: prompt-injection, Model Armor, 12-turn cap, tool allowlist, outbound PII scrub) | [`tests/test_safety_ward_plugin.py`](tests/test_safety_ward_plugin.py), [`tests/test_observability_and_guardrails.py`](tests/test_observability_and_guardrails.py) |
| 12 | Cat 3 (20 pts) | **Human-in-the-Loop Hooks** | [`starlight_steward/tools/remediation.py`](starlight_steward/tools/remediation.py) (`execute_emergency_traffic_failover` Dynamic `request_confirmation` + `commit_capacity_budget_reallocation_tool` Static `require_confirmation=True`), `ResumabilityConfig(is_resumable=True)` | [`tests/test_tools_and_hitl.py`](tests/test_tools_and_hitl.py), [`tests/test_console_demo.py`](tests/test_console_demo.py) |
| 13 | Cat 4 (20 pts) | **Structured JSON Logging** | [`starlight_steward/observability/logging.py`](starlight_steward/observability/logging.py) (`configure_observability_logging`, Cloud Logging JSON + W3C trace injection), [`starlight_steward/logging.py`](starlight_steward/logging.py) auto-JSON on cold import, AST zero-`print()` check | [`tests/test_logging.py`](tests/test_logging.py), [`tests/test_observability_logging.py`](tests/test_observability_logging.py) |
| 14 | Cat 4 (20 pts) | **Intent vs. Outcome Capture** | [`starlight_steward/plugins/intent_outcome_plugin.py`](starlight_steward/plugins/intent_outcome_plugin.py) (`IntentOutcomeAuditPlugin`: paired `intent_id`, 5 outcome classes, `intent_matched`, bounded ring buffer) | [`tests/test_intent_outcome_plugin.py`](tests/test_intent_outcome_plugin.py), [`examples/sample_telemetry_output.jsonl`](examples/sample_telemetry_output.jsonl) |
| 15 | Cat 4 (20 pts) | **Distributed Tracing** | [`starlight_steward/observability/tracing.py`](starlight_steward/observability/tracing.py) (`TracerProvider`, `CloudTraceSpanExporter`, `JsonlFileSpanExporter`, nested `observatory.turn` → `agent.invoke` → `tool.execute` / `guardrail.inspect` / `memory.async_consolidate`) | [`tests/test_observability_tracing.py`](tests/test_observability_tracing.py), [`examples/sample_otel_trace.jsonl`](examples/sample_otel_trace.jsonl) |
| 16 | Cat 4 (20 pts) | **PII Redaction** | [`starlight_steward/security/pii_redactor.py`](starlight_steward/security/pii_redactor.py) (`PIIScrubber`: Cloud DLP + local email/SSN/phone/Luhn card/API key/IPv4 recursive `scrub_payload`) | [`tests/test_pii_redactor.py`](tests/test_pii_redactor.py), [`examples/sample_telemetry_output.jsonl`](examples/sample_telemetry_output.jsonl) |
| 17 | Cat 5 (15 pts) | **Automated Evaluation Suites** | [`eval/golden_dataset.evalset.json`](eval/golden_dataset.evalset.json) (8 ADK `EvalSet` scenarios), [`eval/test_config.json`](eval/test_config.json), [`.github/workflows/ci.yml`](.github/workflows/ci.yml), [`Makefile`](Makefile) (`eval-adk`, `verify-all`) | [`tests/test_eval_harness.py`](tests/test_eval_harness.py) |
| 18 | Cat 5 (15 pts) | **Infrastructure as Code** | Modular Terraform >= 1.6 in [`terraform/`](terraform/README.md) (Cloud Run v2, Cloud SQL, Artifact Registry, WIF), non-root [`Dockerfile`](Dockerfile), A2A [`starlight_steward/a2a/server.py`](starlight_steward/a2a/server.py), [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | [`.github/workflows/ci.yml`](.github/workflows/ci.yml), [`tests/test_orchestration_and_routing.py`](tests/test_orchestration_and_routing.py) |
| 19 | Cat 5 (15 pts) | **Secure Secret Management** | [`starlight_steward/config/secrets.py`](starlight_steward/config/secrets.py) (`SecretManagerClient` TTL + GCP/env fallback), [`settings.py`](starlight_steward/config/settings.py) (`SecretStr` + safe `__repr__`), [`terraform/secrets.tf`](terraform/secrets.tf) (containers only, zero `secret_data`), [`scripts/check_public_hygiene.py`](scripts/check_public_hygiene.py) | [`tests/test_config_and_secrets.py`](tests/test_config_and_secrets.py), [`tests/test_public_hygiene.py`](tests/test_public_hygiene.py) |

---

## Strategic 3-Tier Gemini Model Routing

Configured in [`starlight_steward/routing/model_router.py`](starlight_steward/routing/model_router.py) and [`.env.example`](.env.example):

| Model Tier | Default Model | Assigned Specialists / Tasks | Relative Cost | Automatic 429/503 Fallback Chain |
|---|---|---|---|---|
| `FAST_TRIAGE` | `gemini-3.8-flash` | Coordinator triage, `telemetry_scout`, `finops_alchemist`, `archmage_critic`, Compaction Summarizer | `1.0x` | `gemini-3.8-flash` → `gemini-4-hydrogen` |
| `BALANCED_EXECUTION` | `gemini-4-hydrogen` | `remediation_executor` (Wax-Seal HITL), `observatory_scribe` (Starlight Scrolls) | `2.5x` | `gemini-4-hydrogen` → `gemini-3.8-flash` |
| `FRONTIER_REASONING` | `gemini-4-carbon` | `root_cause_architect` (multi-signal correlation & remediation blueprinting) | `6.0x` | `gemini-4-carbon` → `gemini-4-hydrogen` → `gemini-3.8-flash` |

---

## Evaluation, Terraform IaC & Cloud Deployment

- **Automated Evaluation (`eval/`):** [`eval/golden_dataset.evalset.json`](eval/golden_dataset.evalset.json) contains 8 golden scenarios validated directly against ADK's `EvalSet` Pydantic model in [`tests/test_eval_harness.py`](tests/test_eval_harness.py) alongside [`eval/test_config.json`](eval/test_config.json) (`tool_trajectory_avg_score: 0.85`, `response_match_score: 0.75`). Run live ADK evaluation anytime via `make eval-adk`.
- **Modular Terraform (`terraform/`):** Provisions least-privilege runtime IAM, keyless GitHub Actions Workload Identity Federation (WIF), Secret Manager **containers only** (zero secrets in HCL/state), Artifact Registry, Cloud SQL PostgreSQL 16 for ADK `DatabaseSessionService`, GCS eval storage, and a non-root Cloud Run v2 service. See [`terraform/README.md`](terraform/README.md).
- **`google-agents-cli` & CI/CD:** GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs public hygiene, `ruff`, `mypy`, `pytest`, offline console smoke, and `terraform fmt/validate` on every PR, with an optional keyless WIF `workflow_dispatch` CD job deploying via `uvx google-agents-cli deploy`. Full instructions in [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

---

## Video Demonstration Walkthrough

- **Public YouTube Walkthrough:** [https://youtu.be/TpMYSebcKqQ](https://youtu.be/TpMYSebcKqQ)
- **Presentation Kit:** 6-slide Astral Observatory Marp deck ([`video/slides.md`](video/slides.md)) + narration script ([`video/script.md`](video/script.md)) + full submission package ([`docs/SUBMISSION.md`](docs/SUBMISSION.md)).

| Timestamp | Segment | Rubric Pillars Highlighted |
|---|---|---|
| [`0:00–0:26`](https://youtu.be/TpMYSebcKqQ?t=0) | Cloudspire Observatory Concept & Live Constellation Health Banner | Constitution, Synthetic Domain Framing |
| [`0:26–0:55`](https://youtu.be/TpMYSebcKqQ?t=26) | Multi-Agent ADK Topology & 3-Tier Gemini Routing (`429`/`503` Fallback) | Orchestration (`Parallel`/`Sequential`), Strategic Routing |
| [`0:55–1:22`](https://youtu.be/TpMYSebcKqQ?t=55) | 54 Schemas, Guided Self-Recovery (`void-9 → sky-west1`), Safety Ward & Live `SEAL` | Tool Excellence, Guardrails, Dual Wax-Seal HITL |
| [`1:22–1:49`](https://youtu.be/TpMYSebcKqQ?t=82) | Archmage Critic `LoopAgent`, Persistent Sessions, Compaction & Async Memory Crystals | Self-Evaluation, State Persistence, Compaction, Async Memory |
| [`1:49–2:12`](https://youtu.be/TpMYSebcKqQ?t=109) | Active PII Redaction, Intent vs. Outcome JSON Logs & OTel Span Waterfall | Cloud DLP/Regex PII Scrub, Structured Logging, OTel Tracing |
| [`2:12–2:35`](https://youtu.be/TpMYSebcKqQ?t=132) | ADK `EvalSet` Suite, Modular Terraform WIF, `agents-cli`, A2A & `make verify-all` | Automated Evaluation, Secret Hygiene, IaC, CI/CD, A2A Card |

> **Public Security & Synthetic Data Compliance Attestation:** This repository contains **100% synthetic data** (*The Grand Cloudspire Observatory*), **zero proprietary/internal URLs or real customer data**, and **zero hardcoded credentials or Secret Manager secret values**. Enforced on every run by [`scripts/check_public_hygiene.py`](scripts/check_public_hygiene.py) (**0 violations**) and detailed in [`docs/SUBMISSION.md`](docs/SUBMISSION.md).

---

## Repository Layout (Flat Root Package for ADK Auto-Discovery)

```text
.
├── starlight_steward/              # Flat root package (adk web . / adk eval compatible)
│   ├── agent.py                    # Canonical ADK discovery entrypoint (exports root_agent & app)
│   ├── runtime.py                  # ADK App + Runner factory (DatabaseSessionService, Memory, 4 Plugins)
│   ├── a2a/server.py               # FastAPI A2A discovery gateway (/.well-known/agent.json & /healthz)
│   ├── agents/                     # Multi-agent ADK topology (Coordinator, Sequential, Parallel, Loop)
│   ├── cli/console.py              # Whimsical Rich terminal console (starlight-console --demo-offline / --live)
│   ├── config/                     # Typed pydantic-settings (SecretStr) & SecretManagerClient (TTL + fallback)
│   ├── domain/ & world/            # Deterministic synthetic Observatory state store & reset_observatory_state()
│   ├── memory/                     # DatabaseSessionService, SQLite/Vertex Memory, Compaction, Async Consolidator
│   ├── observability/              # Cloud Logging JSON (PII-scrubbed) & OpenTelemetry distributed tracing
│   ├── plugins/                    # Safety Ward, Intent-vs-Outcome Audit, and Async Memory Crystal plugins
│   ├── prompts/constitution.py     # Versioned Observatory Constitution & 6 specialist instruction builders
│   ├── routing/model_router.py     # 3-tier Gemini router & ResilientModelAdapter (BaseLlm 429/503 fallback)
│   ├── schemas/                    # Strict Pydantic v2 models & JSON Schema Draft 2020-12 export registry
│   ├── security/pii_redactor.py    # Cloud DLP + always-on deterministic local PIIScrubber
│   └── tools/                      # 7 hyper-specific tools, guided ToolRecoveryEnvelope, Dual Wax-Seal HITL
├── eval/                           # ADK EvalSet golden_dataset.evalset.json (8 cases) & test_config.json
├── examples/                       # Committed scrubbed telemetry JSONL & linked 16-span OTel trace waterfall
├── schemas/                        # 54 exported *.schema.json Draft 2020-12 files + index.json
├── scripts/                        # export_schemas.py & check_public_hygiene.py
├── terraform/                      # Modular Terraform >= 1.6 GCP infrastructure (WIF, Cloud Run, Cloud SQL, IAM)
├── docs/                           # DEPLOYMENT.md, RUBRIC_EVIDENCE.md & SUBMISSION.md
├── video/                          # 6-slide Marp deck (slides.md) & 120s narration script (script.md)
├── tests/                          # Comprehensive hermetic pytest unit, integration, console & eval suites
├── .github/workflows/ci.yml        # 5-gate CI pipeline + optional keyless WIF CD job
├── Dockerfile                      # Multi-stage non-root Python 3.12 production container
├── Makefile                        # install, lint, typecheck, test, hygiene, console, web, eval-adk, verify-all
├── pyproject.toml / uv.lock        # Primary uv project definition & lockfile
└── requirements.txt                # Pip-compatible runtime lockfile (uv export --no-hashes --no-dev)
```
