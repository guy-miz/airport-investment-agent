# Architecture and AI Use

## As Built (2026-07-19)

The target architecture below was followed. This table maps each layer to the modules that implement it.

| Layer | Implementation |
|---|---|
| UI | `app.py` — chat, ranking, diagnosis, congestion comparison, scenario, underserved-market map, explanations, follow-up buttons, voice |
| Orchestrator | `airport_agent/agent.py` (direct tool calling, three-round limit, offline deterministic router) + `airport_agent/session.py` (structured session state) |
| Business tools | `airport_agent/tools.py` — the eight approved tools, each returning the common envelope |
| Application services | `airport_agent/scoring_service.py` (pillars → scoring engine, ranking), `airport_agent/scenario_engine.py` (raw-feature scenarios), `airport_agent/explanations.py` (deterministic explanations), `airport_agent/sensitivity.py` (weight perturbation) |
| Domain | `airport_agent/scoring.py`, `pillars.py`, `normalization.py`, `models.py`, `kpi_map.py`, `scenario.py` (methodology sandbox) |
| Repository | `airport_agent/repository.py` (parameterized DuckDB), `AnalysisStore` in `tools.py` (in-memory analysis records) |
| Ingestion | `scripts/fetch_*.py` (raw retention + SHA-256 manifests) → `scripts/build_snapshot.py` (validation, normalization, curated tables) |
| Config | `config/scoring.json` via `airport_agent/config.py` — model version, long-haul threshold, winsorization bounds, classification thresholds, confidence weights |

Deviations from the target worth knowing:

- Application services are function-level modules rather than the named `AirportService`/`RankingService` classes;
  the boundary (callable without an LLM, no Streamlit imports) is preserved.
- Stored analyses are in-memory per process, not persisted to DuckDB, so analysis lineage does not survive a restart.
- Observability is partial: every result carries analysis id, dataset version, scoring-model version, assumptions,
  warnings and missing data, but latency and error-type telemetry are not recorded.
- Investment-type formula weights remain in `scoring.py` (they encode formula structure); `sensitivity.py` mirrors
  them and a test locks the two together. All other tunable constants live in `config/scoring.json`.

## Overview

```text
Streamlit UI
Chat | Voice | Rankings | Comparisons | Scenario Lab | Maps
                              ↓
Single Stateful Orchestrator
Intent, entity resolution, context, approved tool selection
                              ↓
Business Tool Layer
Resolve | Metrics | Rank | Compare | Diagnose | Discover | Simulate | Explain
                              ↓
Application Services
AirportService | RankingService | ComparisonService | ScenarioService
                              ↓
Deterministic Domain Layer
Normalization | Pillars | Investment Scores | Confidence | Recommendations
                              ↓
Repository Layer
Parameterized DuckDB queries and analysis-result store
                              ↓
Validated Nationwide Snapshot
FAA | BTS | Census | BEA | NPS | CBP | OSM/curated

Offline refresh path:
Public APIs / bulk files → raw retention → validation → normalization → DuckDB
```

## Architectural Style

Use one stateful orchestrator with direct tool calling. The workflows are bounded and normally contain entity resolution followed by one business tool, or at most two to three tools.

Do not introduce a multi-agent system for data, economics, tourism and aviation. The datasets are unified before runtime, so separate agents would add latency, duplicated context, conflicting conclusions and tracing difficulty without a meaningful autonomy boundary.

## Why Direct Tool Calling

Direct tool calling is preferred because the system has:

- one orchestrator;
- eight approved business tools;
- a maximum of three tool rounds;
- app-owned session state;
- no long-running workflow;
- no human approval checkpoint;
- no need for durable execution.

A graph framework may become appropriate only if future requirements add asynchronous research, human approvals, durable checkpoints or multiple genuinely independent specialist agents.

## AI Responsibilities

The runtime model may:

- interpret intent and entities;
- resolve conversational references using structured state;
- select approved tools;
- convert natural-language scenario requests into validated structured changes;
- produce an executive or analyst explanation from structured evidence;
- transcribe audio and generate a spoken summary through dedicated adapters.

The runtime model may not:

- calculate percentages or rankings;
- normalize metrics;
- select a recommendation contrary to the scoring engine;
- impute missing data;
- write SQL;
- write executable Python;
- treat a proxy as an observed fact.

## Layer Responsibilities

### UI Layer

Renders inputs and structured results. It performs no domain calculations.

### Orchestrator

Maintains conversation continuity, chooses tools and enforces a tool-round limit. Business state remains app-owned.

### Business Tools

Expose use cases, not tables or individual database operations. Each tool validates input and returns a common analytical envelope.

### Application Services

Coordinate repositories and deterministic domain components. They are callable without an LLM.

### Domain Layer

Contains pure/testable calculations for normalization, pillars, opportunity scores, unmet-demand indices, confidence, recommendation selection and scenarios.

### Repository Layer

Owns parameterized queries, dataset metadata and stored analysis records. No free-form model-generated SQL.

### Ingestion Layer

Downloads and retains raw public data, validates periods and units, creates curated tables and publishes a versioned snapshot.

## Reliability and Observability

Every analysis should record:

- user question;
- resolved entities;
- selected tool and validated arguments;
- analysis ID;
- dataset version;
- scoring-model version;
- tool result;
- assumptions, warnings and missing data;
- latency and error type.

This allows failures to be attributed to transcription, entity resolution, data, scoring, tool selection or answer wording.
