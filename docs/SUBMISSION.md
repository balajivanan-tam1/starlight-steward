# Starlight Steward — Submission & Public Walkthrough Package

## Public Video Demonstration Walkthrough

- **YouTube Walkthrough URL:** `https://youtu.be/YOUR-PUBLIC-WALKTHROUGH-VIDEO-ID` *(replace with published unlisted/public YouTube link prior to final submission)*
- **Presentation Deck (Marp 16:9):** [`video/slides.md`](../video/slides.md)
- **Synchronized 120-Second Narration Script:** [`video/script.md`](../video/script.md)
- **Live Interactive Demo Command:** `uv run starlight-console --demo-offline` (zero API key required)

### Timestamp-to-Rubric Mapping

| Timestamp | Walkthrough Segment | Rubric Categories & Criteria Demonstrated | Primary Code & Proof Links |
|---|---|---|---|
| `0:00–0:20` | Problem, Cloudspire Observatory & Constellation Health Banner | Cat 1 (Persona/Constitution), Synthetic Domain Framing | [`starlight_steward/prompts/constitution.py`](../starlight_steward/prompts/constitution.py), [`starlight_steward/cli/console.py`](../starlight_steward/cli/console.py) |
| `0:20–0:45` | Multi-Agent ADK Topology & 3-Tier Gemini Routing (`429`/`503` Fallback) | Cat 3 (Multi-Agent Orchestration, Strategic Model Routing) | [`starlight_steward/agents/orchestrator.py`](../starlight_steward/agents/orchestrator.py), [`starlight_steward/routing/model_router.py`](../starlight_steward/routing/model_router.py) |
| `0:45–1:05` | 54 Schemas, Guided Recovery (`void-9 → sky-west1`), Safety Ward & Live `SEAL` HITL | Cat 1 (Explicit Schemas, 7 Tools, Guided Errors) & Cat 3 (Guardrails, Dual Wax-Seal HITL) | [`starlight_steward/tools/errors.py`](../starlight_steward/tools/errors.py), [`starlight_steward/tools/remediation.py`](../starlight_steward/tools/remediation.py), [`starlight_steward/plugins/safety_ward_plugin.py`](../starlight_steward/plugins/safety_ward_plugin.py) |
| `1:05–1:25` | Archmage Critic `LoopAgent`, Persistent Sessions, Compaction & Async Memory Crystals | Cat 2 (Persistent Sessions, Vector Memory/RAG, Compaction, Async Memory) & Cat 3 (Self-Eval Loop) | [`starlight_steward/agents/self_eval_loop.py`](../starlight_steward/agents/self_eval_loop.py), [`starlight_steward/memory/store.py`](../starlight_steward/memory/store.py), [`starlight_steward/memory/compaction.py`](../starlight_steward/memory/compaction.py), [`starlight_steward/memory/async_consolidator.py`](../starlight_steward/memory/async_consolidator.py) |
| `1:25–1:45` | Active PII Redaction, Paired Intent vs. Outcome Logs & OTel Span Waterfall | Cat 4 (Active PII Redaction, Structured JSON Logging, OTel Tracing, Intent vs. Outcome) | [`starlight_steward/security/pii_redactor.py`](../starlight_steward/security/pii_redactor.py), [`starlight_steward/plugins/intent_outcome_plugin.py`](../starlight_steward/plugins/intent_outcome_plugin.py), [`examples/sample_telemetry_output.jsonl`](../examples/sample_telemetry_output.jsonl), [`examples/sample_otel_trace.jsonl`](../examples/sample_otel_trace.jsonl) |
| `1:45–2:00` | ADK `EvalSet`, Modular Terraform WIF, `agents-cli`, A2A Card & `make verify-all` | Cat 5 (Pydantic-Validated Eval Suite, Secret Hygiene, IaC, CI/CD, A2A Readiness) | [`eval/golden_dataset.evalset.json`](../eval/golden_dataset.evalset.json), [`terraform/`](../terraform/README.md), [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), [`starlight_steward/a2a/server.py`](../starlight_steward/a2a/server.py) |

---

## Public Security & Synthetic Data Compliance Attestation

We attest that this repository (`starlight-steward`) is **100% public-safe** and complies strictly with all public-repository security and data-hygiene requirements:

1. **100% Synthetic Domain Data:** All telemetry metrics, SLO budgets, FinOps ledgers, reserved compute crystal pools, incident signals, and historical runbooks belong exclusively to the fictional *Grand Cloudspire Observatory* (`starlight-checkout`, `moonbeam-ledger`, `nebula-auth`, `phoenix-cache`, `aurora-stream` across `sky-west1`, `sky-east4`, `aether-central1`).
2. **Zero Proprietary Internals or Real Customer Data:** No internal company hostnames, internal URLs, private RFC1918 IP ranges, real user names, or customer telemetry appear anywhere in source code, tests, docs, slides, or committed proof artifacts.
3. **Zero Hardcoded Credentials or Secrets:**
   - [`.env.example`](../.env.example) and [`terraform/terraform.tfvars.example`](../terraform/terraform.tfvars.example) contain strictly placeholder values.
   - [`terraform/secrets.tf`](../terraform/secrets.tf) creates Google Cloud Secret Manager **containers only**—zero `google_secret_manager_secret_version` resources or plaintext secrets exist in HCL or state.
   - Runtime credentials use `pydantic.SecretStr`, safe redacted `__repr__`, and `SecretManagerClient` (`starlight_steward/config/secrets.py`).
4. **Zero Raw PII on Disk:** Committed runtime proof files ([`examples/sample_telemetry_output.jsonl`](../examples/sample_telemetry_output.jsonl) and [`examples/sample_otel_trace.jsonl`](../examples/sample_otel_trace.jsonl)) demonstrate active PII scrubbing (`[REDACTED_EMAIL]`, `[REDACTED_SSN]`) with zero raw PII retained.
5. **Automated Continuous Enforcement:** Every commit and PR runs [`scripts/check_public_hygiene.py`](../scripts/check_public_hygiene.py) (scanning all tracked files for API keys, tokens, PEM headers, PII, and internal hostnames with **0 violations**) alongside `make verify-all` (`ruff`, `mypy`, 54 schema checks, 81 hermetic tests including ADK `EvalSet` validation).
