# Repository Gap Analysis

This file describes the repository as packaged on 2026-07-19. Re-audit it at the start of implementation and update any differences.

## Verified Existing Capabilities

- FAA 2022–2025 preliminary enplanement ingestion.
- Nationwide packaged demand snapshot covering 535 unique commercial-service airport identifiers observed across the packaged years.
- Demand CAGR, absolute growth, peer-normalized demand score and demand confidence.
- DuckDB repository and parameterized queries for current packaged tables.
- Deterministic investment-score formulas operating on precomputed pillar fixtures.
- Pillar weight-renormalization helper.
- Confidence shrinkage and hybrid recommendation logic.
- Pillar-level scenario methodology sandbox with immutable baseline.
- Eight named business tool methods.
- Direct tool-calling orchestrator plus offline deterministic routing (offline code extraction validates tokens against the airports table; fixed 2026-07-19 after the packaged build returned empty New England rankings offline).
- Streamlit chat, demand ranking, passenger history, audio input and methodology scenario expander.
- 103 passing pytest tests, including the acceptance-test mathematical properties (peer isolation, winsorization of extremes, monotonicity) and config-as-source-of-truth.
- Real underserved-market discovery with tourism/population/hub-distance signals; territory airports honestly excluded from borrowed catchments.
- Deterministic explanation engine and structured session state resolving "compare the top two", "why did the second rank lower", "why not X", "apply the same scenario to Y".
- Deterministic weight-perturbation sensitivity; UI map and dynamic follow-up buttons.
- Raw-feature scenario engine with monotonicity-verified dependencies and honest gate/tourism refusals.
- Real structural investment rankings (terminal/airfield/international) with catchment-backed Market Potential.
- Real pillar-based ranking/diagnosis: SFO unmet-demand proxy 71.0/100 with terminal pressure as primary constraint.
- NASR runway inventory with reality-checked counts (ANC 3, LAX 4, SNA 2, BOS 6).
- Nationwide T-100 route/traffic layer with deterministic long-haul and international shares (fixture-verified numerators/denominators).
- Trailing-12-month On-Time congestion layer with fixture-verified aggregation math and a real LAX/SNA comparison.

## Critical Data Gaps

### BTS T-100 — POPULATED (2026-07-19)

`scripts/fetch_bts_t100.py` now drives the official TranStats DL_SelectFields form (the previously referenced BTS ArcGIS layer is only an annual origin summary without destination, distance or seats and cannot support these metrics). Raw ZIPs for 2022–2025 are retained under `data/raw/bts/t100/` with retrieval manifests. Curated `airport_route_annual` and `airport_traffic_annual` tables are packaged.

Exposed today: long-haul departure share (threshold-configurable, with numerator/denominator) and international departure share.

Still pending on top of this layer (raw-features-to-pillars slice): load factor, departure/seat growth, capacity growth gap and route-count pillar inputs.

### BTS On-Time — POPULATED (2026-07-19)

`scripts/fetch_bts_ontime.py` downloads the trailing 12 published months from TranStats PREZIP with manifests (raw ZIPs under `data/raw/bts/on_time/`). Curated `airport_ontime_monthly` and `airport_congestion_ttm` tables cover 346 airports (reporting carriers only; airports without reporting-carrier service stay explicitly unavailable).

Exposed today: delayed-flight rate, average departure delay, average taxi-out, cancellation/diversion rates, NAS delay share — raw plus national peer-group percentiles — via `compare_airports` (congestion focus) and `get_airport_metrics`.

Still pending on top of this layer: Operational Friction and Airfield Pressure pillar integration (raw-features-to-pillars slice).

### FAA NASR — POPULATED (2026-07-19)

`scripts/fetch_faa_nasr.py` auto-discovers the current 28-day cycle from the FAA subscription page and downloads the APT CSV bundle (raw ZIP + manifest under `data/raw/faa_nasr/`). Curated `airport_runways`/`airport_runway_summary` tables cover 532 of 535 packaged airports; closed ('X'-suffixed) runways are excluded and water lanes counted separately. Exposed today: `runway_count` and `longest_runway_ft` observed metrics with the cycle as-of date.

Still pending: operations-per-runway and Airfield Pressure pillar integration (raw-features-to-pillars slice).

### Catchment Economics — POPULATED (2026-07-19, estimated)

`scripts/fetch_census_bea.py` downloads Census Vintage 2025 county population, the 2025 Gazetteer county centroids and BEA CAGDP1/CAINC1 (raw retention + manifests under `data/raw/census_bea/`). `airport_catchment` holds estimated 50 km county-centroid aggregates for 532 airports (92 nearest-county fallbacks, flagged). Market Potential covers 527 airports; population growth feeds Demand Momentum.

Still missing: employment growth (10% optional weight, renormalized away) and Census CBP hotel concentration (tourism slice). All catchment values are labeled `estimated` per the data-sources catchment policy.

### Tourism — POPULATED including OSM ski (2026-07-19)

`scripts/fetch_tourism.py` ingests NPS IRMA visitation, NPS unit centroids and Census CBP NAICS-721 establishments (raw + manifests under `data/raw/tourism/`). `airport_tourism` covers 532 airports (312 with NPS units within 100 km); Tourism Access Gap scores 490 airports; `find_underserved_markets` returns real ranked airport-anchored markets with signals.

`scripts/fetch_osm_ski.py` ingests OSM/Overpass ski areas (`landuse=winter_sports`) and aerialway lift features (raw + manifests under `data/raw/osm_ski/`), keyless. `airport_tourism` gained `ski_areas_within_100km`/`ski_lift_count_within_100km`; the `hospitality_ski_capacity_gap` KPI is a 60/40 hotels-per-seat/ski-lifts-per-seat blend covering 297 of 535 airports with real ski evidence. Community-sourced (not official government data): flows through as the documented "public community source" confidence anchor (60, vs. 90) for any airport it actually influences (`airport_pillars.ski_evidence_used`). Coverage is inherently partial because OSM tagging of US ski areas is inconsistent — some major resorts are mapped without the tags this query filters on.

### Gate Capacity

No nationwide verified gate table. Gate Expansion must remain unavailable except for future curated entries.

## Domain Integration Gaps

- RESOLVED 2026-07-19: pillar assembly, real ranking, real diagnosis and the raw-feature scenario engine are implemented (`airport_pillars` build step, `airport_agent/scoring_service.py`, `airport_agent/scenario_engine.py`). Six pillars compute from real evidence; gate/tourism stay unavailable by design until their layers land.
- Contribution drivers are sorted pillar values plus deterministic pillar-difference attribution in `why_ranked`; full per-term counterfactual attribution for the GM formulas is not implemented.
- RESOLVED 2026-07-19: deterministic weight-perturbation sensitivity (`airport_agent/sensitivity.py`) reports score range and recommendation stability and is attached to every diagnosis.

## Agent and State Gaps

- RESOLVED 2026-07-19: structured `SessionState` (`airport_agent/session.py`) records ranking order, diagnosis, scenario changes and active analysis id; `Compare the top two`, `Why did the second rank lower`, `Why not X` and `Apply the same scenario to Y` resolve deterministically offline.
- RESOLVED 2026-07-19: `explain_analysis` computes deterministic score-breakdown, why-recommended, why-not and pillar-difference contribution findings.
- RESOLVED 2026-07-19: `find_underserved_markets` has a typed Pydantic input and a strict LLM schema.
- Some tool outputs still use untyped dictionaries instead of full domain models.

## UI Gaps — largely RESOLVED 2026-07-19

- Workspace now renders ranking, real-pillar diagnosis (drivers/limiters/sensitivity), raw + peer-relative congestion comparison, scenario deltas, underserved-market map and explanation views.
- Offline natural-language scenario routing exists; a confirmation step before applying parsed changes is still a future refinement.
- Dynamic follow-up buttons are implemented after ranking/diagnosis/scenario/market results.
- The Scenario Lab expander remains a labeled methodology sandbox alongside the real raw-feature scenario tool.

## Documentation/Configuration Gaps — RESOLVED 2026-07-19

- `config/scoring.json` is now loaded and validated by `airport_agent/config.py` and drives the model version, long-haul threshold, winsorization bounds, classification thresholds and confidence weights. Investment-type formula weights stay in `scoring.py` by design (formula structure, not tunable constants) with `sensitivity.py` test-locked to them.
- `docs/data-model.md` now leads with an authoritative "As Built" schema for all 16 DuckDB objects; the target model is retained below it and the deviations are named.
- `docs/architecture.md` now leads with an "As Built" layer→module map and names the deviations (function-level services, in-memory analysis store, partial observability).
- `scripts/refresh_external_layers.py` reports real per-connector status instead of claiming everything is unimplemented.
- Dataset/scoring metadata propagates through every envelope (analysis id, dataset version, period, assumptions, warnings, missing data).

Remaining: stored analyses are in-memory only, and latency/error-type telemetry is not recorded.

## Remaining Optional Work

The Definition of Done is met. Optional follow-ups: verified active-gate history (unlocks Gate Pressure/Expansion; attempted 2026-07-19 via web research and paused due to conflicting sources and blocked fetches -- see Claude's memory notes for this project), and moving the remaining Python-resident scoring weights into `config/scoring.json`.

Live online-mode validation with an OpenAI key is now done (2026-07-19): the account's prior 429 `insufficient_quota` cleared, and all tool-calling paths plus voice transcription/TTS were exercised for real. That run also caught and fixed a genuine multi-round tool-calling bug in `airport_agent/agent.py` (see `docs/implementation-status.md` and `tests/test_online_multi_round.py`).
