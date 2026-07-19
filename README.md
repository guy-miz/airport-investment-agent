# Airport Investment Intelligence Agent

A nationwide U.S. airport analytics prototype that separates **LLM orchestration** from **deterministic investment scoring**.

## What runs in this repository

A packaged, reproducible nationwide snapshot across **535 U.S. commercial-service airports** built from six official layers:

- FAA commercial-service enplanements 2022–2025 (2025 preliminary);
- BTS T-100 segment routes 2022–2025 (long-haul, international share, seats, load factor, destinations);
- BTS On-Time trailing 12 complete months (delay, taxi-out, cancellation, diversion, NAS share);
- FAA NASR runway inventory;
- estimated 50 km Census/BEA catchments (population, real GDP, income → Market Potential);
- NPS visitation + Census CBP hospitality (Tourism Access Gap and underserved-market discovery).

On top of that snapshot:

- a deterministic multi-pillar scoring engine (terminal, gate, airfield, international, regional-access, operational-optimization) with confidence shrinkage, missing-data eligibility rules and hybrid recommendations;
- seven of eight pillars computed from real evidence (Gate Pressure stays unavailable pending verified gate counts);
- a **raw-feature scenario dependency engine** that recalculates dependent KPIs against baseline peer distributions with an immutable baseline, and honestly refuses gate/tourism scenarios;
- deterministic **explanations** (score breakdown, why-recommended, why-not, why-ranked pillar differences, weight-perturbation **sensitivity**) and **structured session state** for follow-ups ("compare the top two", "apply the same scenario to BOS");
- eight business-level agent tools with Direct Tool Calling through the OpenAI Responses API, plus offline deterministic routing when `OPENAI_API_KEY` is absent;
- a Streamlit workspace with rankings, real-pillar diagnosis, congestion comparison, scenario deltas, an underserved-market map, dynamic follow-up buttons, and editable push-to-talk transcript with optional spoken summary;
- 107 automated tests.

## Important scope statement

All four assignment questions return sourced deterministic answers. The system never treats unavailable data as zero: Gate Pressure/Expansion stay unavailable without verified gate counts, catchment values are labeled **estimates** (50 km county-centroid), and unmet demand is labeled a **proxy index**. A partial, sourced result is preferable to a convincing fabricated answer.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest                           # 107 tests, runs against the packaged snapshot
streamlit run app.py
```

The app works fully without any API key (offline deterministic mode). To enable LLM tool selection and voice, add an
`OPENAI_API_KEY` — see [API key](#api-key-optional) below.

The `data/airport_intelligence.duckdb` snapshot is packaged, so `pytest` and the app run immediately. To rebuild the
enrichment layers from source (network required), run the fetch scripts before `build_snapshot.py`:

```bash
python scripts/fetch_bts_t100.py          # BTS T-100 segment routes
python scripts/fetch_bts_ontime.py        # BTS On-Time trailing 12 months
python scripts/fetch_faa_nasr.py          # FAA NASR runways
python scripts/fetch_census_bea.py        # Census population + BEA GDP/income
python scripts/fetch_tourism.py           # NPS visitation + CBP hospitality
python scripts/build_snapshot.py          # validate + aggregate into DuckDB
```

Each fetch retains the raw download and a SHA-256 manifest; `build_snapshot.py` fails loudly on validation errors and
skips any layer whose raw files are absent (so a partial rebuild still produces a consistent snapshot).

## API key (optional)

Every analytical answer works **without** a key, in offline deterministic mode. A key enables LLM tool selection,
speech transcription and the spoken summary.

Two ways to provide it — `app.py` loads `.env` at startup, and real environment variables take precedence:

```bash
# 1. .env file in the repo root (gitignored)
cp .env.example .env        # then edit: OPENAI_API_KEY=sk-...

# 2. or export it for the session
export OPENAI_API_KEY=sk-...                 # macOS/Linux
$env:OPENAI_API_KEY = "sk-..."               # Windows PowerShell
```

`OPENAI_MODEL` is optional and defaults to `gpt-5.6-luna`. The sidebar shows an "Offline tool mode" warning
whenever no key is detected, so you can always tell which path produced an answer.

If a key is present but the model call fails (no quota, network error, unknown model), the orchestrator
**falls back to the deterministic offline router** rather than crashing or guessing: the answer is labelled
`offline_fallback`, the reason is disclosed in the text, and the tool results are unchanged.

## Example questions

- `Which airports in New England are strong candidates for terminal expansion?`
- `Compare LAX and SNA congestion`
- `What percentage of flights out of Anchorage are long-haul?`
- `What is the unmet demand in SFO and why?`
- `What happens at SFO if passenger demand grows by 15%?` → then `Apply the same scenario to BOS`
- `Which growing or tourism-heavy markets appear underserved by nearby airports?`

## Project structure

```text
airport_agent/
  agent.py            Direct Tool Calling, offline router and follow-up handling
  tools.py            Eight business-level agent tools
  repository.py       Parameterized DuckDB access
  normalization.py    Peer percentile normalization (winsorize + mid-rank ECDF)
  pillars.py          KPI-to-pillar calculation and missing-data rules
  kpi_map.py          Shared pillar-metric → KPI-column map (build + scenario)
  scoring.py          Investment scores, confidence and recommendation logic
  scoring_service.py  Bridge from packaged pillars to the scoring engine
  scenario.py         Pillar-level methodology sandbox
  scenario_engine.py  Raw-feature scenario dependency engine
  sensitivity.py      Deterministic weight-perturbation sensitivity
  explanations.py     Deterministic explanation engine
  session.py          Structured session state for follow-ups
  voice.py            Speech-to-text and text-to-speech adapters
scripts/
  build_snapshot.py   Validate + aggregate all layers into DuckDB
  fetch_bts_t100.py  fetch_bts_ontime.py  fetch_faa_nasr.py
  fetch_census_bea.py  fetch_tourism.py   refresh_external_layers.py
data/
  raw/                Official downloads retained with SHA-256 manifests
  curated/            Normalized CSVs
  airport_intelligence.duckdb
docs/
tests/
app.py
```

## Refresh architecture

```text
Official public APIs / datasets
          ↓
Offline, idempotent connectors
          ↓
Validation + normalization + lineage
          ↓
Curated DuckDB snapshot
          ↓
Deterministic tools and scoring engine
          ↓
LLM explanation and conversational follow-ups
```

The chat request path does not depend on public-data APIs being available.

## Testing

```bash
pytest
```

The 107-test suite covers, among others:

- Recommendation logic (terminal/gate hybrid, operational friction without demand, international facilities, watchlist)
- Confidence shrinkage, pillar weight renormalization, missing-data → `unavailable` (never zero)
- BTS T-100 long-haul share (fixture-verified numerator/denominator, threshold override, cargo exclusion)
- On-Time congestion aggregation and the LAX/SNA peer-group comparison
- NASR runway counts (reality-checked) and closed-runway / water-lane handling
- Real pillar-based ranking and diagnosis; territory airports excluded from borrowed catchments
- Raw-feature scenario monotonicity, baseline immutability and honest gate/tourism refusals
- Deterministic explanations, session-state follow-ups, and weight-perturbation sensitivity (engine-locked)
- Acceptance-test mathematical properties: peer isolation, winsorization of extremes, percentile monotonicity
- `config/scoring.json` as the validated single source of truth for tunable scoring constants

## Design documents

- [Short design/architecture summary](docs/design-architecture.md)
- [Technology stack decisions](docs/technology-stack.md)
- [Architecture and AI use](docs/architecture.md)
- [Scoring methodology](docs/scoring-methodology.md)
- [Data sources and ingestion](docs/data-sources.md)
- [Assumptions and limitations](docs/assumptions-and-limitations.md)
- [Demo script](docs/demo-script.md)


## Further reading

- [Claude Code instructions](CLAUDE.md)
- [Product requirements](docs/product-requirements.md)
- [Core invariants](docs/core-invariants.md)
- [Current gap analysis](docs/repository-gap-analysis.md)
- [Acceptance tests](docs/acceptance-tests.md)
