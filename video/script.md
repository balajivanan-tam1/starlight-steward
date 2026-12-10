# Starlight Steward — 120-Second Public Walkthrough Script

- **Target Runtime:** 2 minutes (120 seconds)
- **Speaking Pace:** ~130 words per minute (~260 spoken words)
- **Visual Pairing:** Marp deck (`video/slides.md`) + live terminal (`uv run starlight-console --demo-offline`)
- **Recording Tip:** Render slides via `npx @marp-team/marp-cli video/slides.md --html -o video/slides.html` (or `--pdf`), split screen or quick-cut to a 130-column terminal running `uv run starlight-console --demo-offline`.

---

## Segment 1 — `0:00–0:20` (Slide 1 + Console Startup)

> **[VISUAL]** Show **Slide 1** (`✦ Starlight Steward`). At `0:10`, switch to terminal and run `uv run starlight-console --demo-offline` to reveal the Rich **Constellation Health Banner** with `starlight-checkout` `▲ Degraded` (`1,420ms` p99) and `aurora-stream` `◆ Anomaly` (`$14,800/mo` waste).

**Narration:**
Meet Starlight Steward—a 100% synthetic multi-agent Reliability and FinOps concierge built with Google ADK-Python for The Grand Cloudspire Observatory. Our live star chart flags two colliding problems: a 1,420-millisecond checkout latency spike and $14,800 in monthly idle compute crystal waste.

---

## Segment 2 — `0:20–0:45` (Slide 2 + Parallel Diagnostics Stage 1)

> **[VISUAL]** Show **Slide 2** (Multi-Agent Topology & Strategic Model Routing), then cut to **Stage 1** in the console showing `telemetry_scout`, `finops_alchemist`, and `root_cause_architect` routing (`gemini-4-carbon -> gemini-4-hydrogen -> gemini-3.8-flash`).

**Narration:**
Our coordinator delegates complex investigations to a Sequential pipeline. A Parallel fan-out runs Telemetry Scout and FinOps Alchemist on fast `gemini-3.8-flash`. Next, Root Cause Architect escalates to `gemini-4-carbon` to correlate the `phoenix-cache` eviction storm with runbooks—falling back cleanly through `gemini-4-hydrogen` and `gemini-3.8-flash` on `429` or `503` faults.

---

## Segment 3 — `0:45–1:05` (Slide 3 + Safety Ward, Guided Recovery & Interactive `SEAL`)

> **[VISUAL]** Flash **Slide 3**, then show **Stage 2** (`ObservatorySafetyWardPlugin` blocking prompt injection), **Stage 4** (`void-9` recovering via `ToolRecoveryEnvelope` to `sky-west1`), and pause at **Stage 5**'s gold **WAX-SEAL GATE** card. Type **`SEAL`** live and press Enter!

**Narration:**
Every tool enforces strict Pydantic schemas and guided error envelopes—watch invalid region `void-9` self-recover to `sky-west1` while Safety Ward blocks prompt injection. Before shifting 50% of Tier-0 checkout traffic, our dynamic Wax-Seal gate pauses with the blast radius. I type `SEAL`, and live routing updates immediately.

---

## Segment 4 — `1:05–1:25` (Slide 4 + Async Memory Crystal Pulse)

> **[VISUAL]** Show **Slide 4**, then highlight **Stage 6** (`MEMORY CRYSTAL FORGED ASYNCHRONOUSLY`, `<5ms` enqueue, cross-session vector recall hit) and the Archmage Critic self-evaluation pass (`score=0.96`, `escalated=True`).

**Narration:**
An Archmage Critic `LoopAgent` grades the executive briefing until it scores at least `0.90`. Persistent sessions use ADK's `DatabaseSessionService` with domain-preserving compaction pinning incident IDs and Wax-Seal states, while our Async Memory Crystal plugin forges SQLite vector memories in under five milliseconds without blocking user turns.

---

## Segment 5 — `1:25–1:45` (Slide 5 + PII Redaction, Intent vs. Outcome & OTel Waterfall)

> **[VISUAL]** Show **Slide 5**, then pan across **Stage 3** (`[REDACTED_EMAIL]`, `[REDACTED_SSN]`) and **Stage 7**'s **Live Intent vs. Outcome Audit Table** and hierarchical **OpenTelemetry Span Waterfall**.

**Narration:**
Observability is built in everywhere. Our Cloud DLP and local PII scrubber redacts emails and sensitive IDs before logs, traces, or memories touch disk. Every tool call logs paired `intent_id` intent-versus-outcome records correlated to one live OpenTelemetry span waterfall.

---

## Segment 6 — `1:45–2:00` (Slide 6 + Closing Verification)

> **[VISUAL]** Show **Slide 6** (`95/95` Rubric Summary, `eval/golden_dataset.evalset.json`, `terraform/`, `uvx google-agents-cli deploy`, and `make verify-all` passing 81 tests at 93% coverage).

**Narration:**
Starlight Steward ships with an 8-case ADK `EvalSet`, modular Terraform with keyless Workload Identity Federation and zero secrets in code, an A2A Agent Card, and `google-agents-cli` deployment. Clone the repo and run `make console` or `make verify-all` today.

---

## Pacing Check

| Segment | Window | Duration | Focus |
|---|---|---|---|
| 1 | `0:00–0:20` | 20s | Problem, Cloudspire concept & live Constellation Health Banner |
| 2 | `0:20–0:45` | 25s | Multi-agent ADK topology & 3-tier Gemini routing + fallback |
| 3 | `0:45–1:05` | 20s | Schemas, guided recovery, Safety Ward & live `SEAL` HITL approval |
| 4 | `1:05–1:25` | 20s | Archmage Critic loop, persistent sessions, compaction & async memory |
| 5 | `1:25–1:45` | 20s | Active PII redaction, Intent vs. Outcome JSON & OTel waterfall |
| 6 | `1:45–2:00` | 15s | ADK `EvalSet`, Terraform WIF, `agents-cli`, A2A & `make verify-all` |
