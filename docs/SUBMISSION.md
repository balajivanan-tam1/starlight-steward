# Starlight Steward — Submission & Public Walkthrough Package

## Public Video Demonstration Walkthrough

- **YouTube Walkthrough URL:** [https://youtu.be/TpMYSebcKqQ](https://youtu.be/TpMYSebcKqQ)
- **Public GitHub Repository:** [https://github.com/balajivanan-tam1/starlight-steward](https://github.com/balajivanan-tam1/starlight-steward)
- **Presentation Deck (Marp 16:9):** [`video/slides.md`](../video/slides.md)
- **Narration Script:** [`video/script.md`](../video/script.md)
- **Live Interactive Demo Command:** `uv run starlight-console --demo-offline` (zero API key required)

### Timestamp-to-Rubric Mapping

| Timestamp | Walkthrough Segment | Rubric Categories & Criteria Demonstrated | Primary Code & Proof Links |
|---|---|---|---|
| [`0:00–0:26`](https://youtu.be/TpMYSebcKqQ?t=0) | Problem, Cloudspire Observatory & Constellation Health Banner | Cat 2 (Robust System Instructions), Synthetic Domain Framing | [`starlight_steward/prompts/constitution.py`](../starlight_steward/prompts/constitution.py), [`starlight_steward/cli/console.py`](../starlight_steward/cli/console.py) |
| [`0:26–0:55`](https://youtu.be/TpMYSebcKqQ?t=26) | Multi-Agent ADK Topology & 3-Tier Gemini Routing (`429`/`503` Fallback) | Cat 3 (Multi-Agent Patterns, Strategic Model Routing) | [`starlight_steward/agents/orchestrator.py`](../starlight_steward/agents/orchestrator.py), [`starlight_steward/routing/model_router.py`](../starlight_steward/routing/model_router.py) |
| [`0:55–1:22`](https://youtu.be/TpMYSebcKqQ?t=55) | 54 Schemas, Guided Recovery (`void-9 → sky-west1`), Safety Ward & Live `SEAL` HITL | Cat 1 (Docstrings, Naming, Explicit Schemas, Guided Errors) & Cat 3 (Guardrails, HITL Hooks) | [`starlight_steward/tools/errors.py`](../starlight_steward/tools/errors.py), [`starlight_steward/tools/remediation.py`](../starlight_steward/tools/remediation.py), [`starlight_steward/plugins/safety_ward_plugin.py`](../starlight_steward/plugins/safety_ward_plugin.py) |
| [`1:22–1:49`](https://youtu.be/TpMYSebcKqQ?t=82) | Archmage Critic `LoopAgent`, Persistent Sessions, Compaction & Async Memory Crystals | Cat 2 (History Compaction, Persistent Session State, Async Memory Operations) & Cat 3 (Self-Eval Loop) | [`starlight_steward/agents/self_eval_loop.py`](../starlight_steward/agents/self_eval_loop.py), [`starlight_steward/memory/store.py`](../starlight_steward/memory/store.py), [`starlight_steward/memory/compaction.py`](../starlight_steward/memory/compaction.py), [`starlight_steward/memory/async_consolidator.py`](../starlight_steward/memory/async_consolidator.py) |
| [`1:49–2:12`](https://youtu.be/TpMYSebcKqQ?t=109) | Active PII Redaction, Paired Intent vs. Outcome Logs & OTel Span Waterfall | Cat 4 (Structured JSON Logging, Intent vs. Outcome, Distributed Tracing, PII Redaction) | [`starlight_steward/security/pii_redactor.py`](../starlight_steward/security/pii_redactor.py), [`starlight_steward/plugins/intent_outcome_plugin.py`](../starlight_steward/plugins/intent_outcome_plugin.py), [`examples/sample_telemetry_output.jsonl`](../examples/sample_telemetry_output.jsonl), [`examples/sample_otel_trace.jsonl`](../examples/sample_otel_trace.jsonl) |
| [`2:12–2:35`](https://youtu.be/TpMYSebcKqQ?t=132) | ADK `EvalSet`, Modular Terraform WIF, `agents-cli`, A2A Card & `make verify-all` | Cat 5 (Automated Evaluation Suites, Infrastructure as Code, Secure Secret Management) | [`eval/golden_dataset.evalset.json`](../eval/golden_dataset.evalset.json), [`terraform/`](../terraform/README.md), [`.github/workflows/ci.yml`](../.github/workflows/ci.yml), [`starlight_steward/a2a/server.py`](../starlight_steward/a2a/server.py) |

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
5. **Automated Continuous Enforcement:** Every commit and PR runs [`scripts/check_public_hygiene.py`](../scripts/check_public_hygiene.py) (scanning all tracked files for API keys, tokens, PEM headers, PII, internal hostnames, and non-PyPI lockfile URLs with **0 violations**) alongside `make verify-all` (`ruff`, `mypy`, 54 schema checks, 83 hermetic tests including ADK `EvalSet` validation).
