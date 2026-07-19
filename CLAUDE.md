# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

A nationwide U.S. airport investment-intelligence agent. It identifies airport capacity-investment opportunities, recommends an intervention type, estimates demand-pressure proxies, finds underserved population/tourism markets, supports conversational follow-ups, and includes push-to-talk voice interaction — all backed by six ingested official data layers (FAA, BTS T-100, BTS On-Time, FAA NASR, Census/BEA, NPS/CBP) and a deterministic scoring engine.

The repository is a working, tested implementation, not a prototype scaffold. Read `docs/implementation-status.md` before assuming anything is missing — most of the target product from `docs/product-requirements.md` is already built. Do not rebuild working functionality from scratch; audit and extend it.

## Source of Truth

Read these files before changing the corresponding area:

1. `HANDOFF_START_HERE.md` — project handoff and working order.
2. `docs/product-requirements.md` — required product behavior and scope.
3. `docs/core-invariants.md` — non-negotiable rules.
4. `docs/architecture.md` — target architecture and AI boundaries.
5. `docs/data-model.md` — target analytical model.
6. `docs/data-sources.md` — sources, lineage and ingestion rules.
7. `docs/scoring-methodology.md` — KPI, normalization and scoring specification.
8. `docs/scoring-engine-contract.md` — deterministic input/output contract.
9. `docs/agent-tools.md` — approved business tools.
10. `docs/conversation-flow.md` — orchestration and session state.
11. `docs/ui-specification.md` — target Streamlit experience.
12. `docs/acceptance-tests.md` — expected behavior and fictional scenarios.
13. `docs/repository-gap-analysis.md` — current implementation gaps.
14. `docs/implementation-status.md` — what is actually implemented now.
15. `docs/definition-of-done.md` — completion checklist across product, data, scoring, agent, UI and quality.

When documents conflict, use this order:

1. `docs/core-invariants.md`
2. `docs/product-requirements.md`
3. `docs/scoring-methodology.md`
4. `docs/acceptance-tests.md`
5. `docs/implementation-status.md`
6. existing code

Do not treat aspirational documentation as already implemented. Always inspect the code and tests.

## Current Architecture Decisions

- Language: Python.
- UI: Streamlit.
- Analytical storage: DuckDB, with curated tables also exported to CSV under `data/curated/`.
- Validation and schemas: Pydantic.
- Visualization: Plotly.
- Tests: pytest.
- Runtime agent: one stateful orchestrator with direct tool calling.
- Do not introduce LangChain, LangGraph or a multi-agent architecture unless a documented requirement materially changes.
- Public APIs and bulk datasets are ingestion inputs; the chat request path should use a validated packaged snapshot.
- Claude Code is the implementation environment. It is not the runtime agent architecture.

## Approved Business Tools

The LLM may invoke only these business-level tools:

- `resolve_airport_scope`
- `get_airport_metrics`
- `rank_airports`
- `compare_airports`
- `diagnose_airport_opportunity`
- `find_underserved_markets`
- `simulate_investment_scenario`
- `explain_analysis`

Do not expose arbitrary SQL, arbitrary Python or raw public-API connectors as LLM tools.

## Architecture Map

Data flows one direction, through separately testable layers. Reading only one file in this chain will not
explain the others — the pipeline is the mental model to hold:

```
scripts/fetch_*.py          → raw downloads + SHA-256 manifests under data/raw/
       ↓
scripts/build_snapshot.py   → validates, joins, computes KPI percentiles and pillar scores
       ↓                       into data/airport_intelligence.duckdb (curated tables + config/scoring.json)
airport_agent/repository.py → parameterized DuckDB reads only; no business logic
       ↓
airport_agent/pillars.py, scoring.py, scoring_service.py
                             → pillar coverage rules → investment-type scores → confidence →
                               evidence-adjusted score → Recommendation Type (pure, no I/O)
       ↓
airport_agent/scenario_engine.py, sensitivity.py, explanations.py
                             → raw-feature what-if scenarios (immutable baseline), weight-perturbation
                               stability, and deterministic explanation types — all read-only against
                               the same repository/scoring layer, no LLM involved
       ↓
airport_agent/tools.py      → the 8 approved tools; wraps every result in the common envelope
                               (status, result, assumptions, warnings, missing_data, confidence,
                               dataset_version) and persists it in AnalysisStore for follow-ups
       ↓
airport_agent/agent.py, session.py
                             → AgentOrchestrator: online mode calls OpenAI Direct Tool Calling;
                               offline mode routes by keyword match on the same tools (no LLM
                               required — this is what pytest exercises). SessionState tracks the
                               last ranking/diagnosis/scenario so "compare the top two" or "apply
                               the same scenario to BOS" resolve without re-asking.
       ↓
app.py                      → Streamlit rendering only; no calculation happens here
```

Key non-obvious behaviors:

- **Two independent runtime paths.** `AgentOrchestrator` works with or without `OPENAI_API_KEY`. If the key is
  present but the API call fails (quota, network, bad model name), it falls back to the offline router rather
  than crashing — the response is marked `mode: "offline_fallback"` with the reason in `llm_error`.
- **`config/scoring.json`** (loaded via `airport_agent/config.py`) is the single source of truth for the model
  version, long-haul threshold, winsorization bounds, classification thresholds and confidence weights. Do not
  hardcode these values elsewhere. Investment-type formula *weights* deliberately stay in `scoring.py` (they encode
  formula structure, not a tunable constant) — `sensitivity.py` mirrors them and is test-locked against the engine
  so the two cannot silently diverge.
- **`.env` is loaded relative to `app.py`'s own path**, not the working directory, because Streamlit does not
  guarantee cwd.
- Snapshot rebuilds are incremental by design: `build_snapshot.py` skips any layer whose raw files are missing and
  prints what it skipped, so a partial `data/raw/` still produces a valid (smaller-coverage) snapshot rather than
  failing the whole build.
- **Online tool-calling is capped at three tool rounds, not three model calls.** `agent.py::_online_handle` loops
  up to three rounds of tool execution; if the budget is spent and the model is still mid-chain (no final text
  yet), a fourth call is made with no tool schema attached (nothing left to call) to force synthesis from the
  tool results already gathered, rather than surfacing a dead-end "stopped after three rounds" message. This
  keeps the `docs/architecture.md` three-tool-round invariant intact — it only adds a text-synthesis step, never
  a fourth tool call.
- **The agent answers in whatever language the user asked in** (English, Hebrew, etc.), and `app.py` injects a
  global `unicode-bidi: plaintext` CSS rule so mixed RTL prose and LTR airport codes/numbers render in the
  correct order — without it, the browser's bidi algorithm reorders punctuation around embedded LTR tokens.
- Every dynamic `st.dataframe`/`st.plotly_chart`/`st.tabs` call in the workspace panel takes a `key=` derived
  from the message count and tool name. Consecutive turns can swap in differently-shaped results (a 15-column
  ranking table, then a 4-row scenario table) in the same DOM position; without a turn-unique key, Streamlit's
  canvas-based grid/chart widgets can retain stale drawn content instead of remounting cleanly.

## Non-Negotiable Domain Rules

- All numbers, percentages, normalization, scores, rankings and recommendation selection must be deterministic code.
- The LLM may interpret, route and explain; it must not calculate the business result.
- Missing data is `unavailable`, never zero.
- Never invent gate, terminal, runway, traffic, population, economic or tourism values.
- Gate Expansion is ineligible without a verified active-gate count and as-of date.
- Unmet demand is a proxy index, not directly observed rejected passenger demand.
- Default long-haul definition: nonstop segment distance of at least 2,500 statute miles.
- Regional filtering happens after national peer-group normalization.
- Ranking defaults to Evidence-Adjusted Score; Raw Score and Confidence remain separate.
- Every analytical result must include period, sources, assumptions, warnings, missing data, dataset version and scoring-model version.
- Scenario calculations must not mutate the baseline.
- Fixture values may be used only in tests and explicitly labeled methodology sandboxes.
- A partial sourced result is better than a fabricated complete answer.

## Working Method

For each vertical slice:

1. Read the relevant specifications.
2. Inspect current implementation and tests.
3. State the exact gap and planned files.
4. Implement domain/repository logic before UI wording.
5. Add deterministic tests.
6. Run focused tests, then the full suite.
7. Integrate the application service and agent tool.
8. Integrate the UI.
9. Update `docs/implementation-status.md` and `docs/repository-gap-analysis.md`.
10. Report files changed, commands run, tests passed and remaining limitations.

Do not perform broad refactors unless they are required for the active slice. Prefer small reviewable changes.

## Required Commands

First-time setup from the repository root:

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest -q                       # runs immediately against the packaged snapshot in data/
streamlit run app.py
```

`data/airport_intelligence.duckdb` and `data/curated/` are checked in and packaged — you do not need to run
`build_snapshot.py` or any fetch script to run the app or the test suite. Only rebuild the snapshot after
changing ingestion/scoring logic, or to refresh a data layer from source (network required):

```bash
python scripts/fetch_bts_t100.py          # BTS T-100 segment routes
python scripts/fetch_bts_ontime.py        # BTS On-Time trailing 12 months
python scripts/fetch_faa_nasr.py          # FAA NASR runways
python scripts/fetch_census_bea.py        # Census population + BEA GDP/income
python scripts/fetch_tourism.py           # NPS visitation + CBP hospitality
python scripts/build_snapshot.py          # validate + aggregate everything into DuckDB
```

Run one test file or one test:

```bash
pytest tests/test_scoring.py -q
pytest tests/test_scoring.py::test_terminal_and_gate_hybrid -q
```

Optional `.env` for online mode (LLM tool selection, transcription, TTS) — copy `.env.example` and set
`OPENAI_API_KEY`; everything else works without it. `app.py` loads `.env` automatically.

Before marking work complete, run:

```bash
pytest -q
```

## Coding Standards

- Use type hints for public functions.
- Use Pydantic models for tool and domain boundaries.
- Use parameterized repository queries.
- Keep domain calculations free of Streamlit and LLM dependencies.
- Keep source lineage and as-of dates with curated values.
- Fail loudly during ingestion; preserve the last validated snapshot.
- Keep UI rendering separate from analytical logic.
- Do not silently simplify formulas from `docs/scoring-methodology.md`.

## First Action in a New Session

Do not start coding immediately. Read `docs/implementation-status.md` first — it is dated and lists what is real
versus what is still an intentional gap (e.g. Gate Pressure/Gate Expansion are unavailable by design pending a
verified active-gate source; stored analyses reset on process restart). Run `pytest -q` to confirm the baseline is
green, then compare any new request against `docs/repository-gap-analysis.md` before assuming something needs
building. If the request is genuinely new scope, propose the smallest vertical slice with a testable definition of
done, following the Working Method above.
