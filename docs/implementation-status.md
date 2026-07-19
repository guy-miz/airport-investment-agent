# Implementation Status

**Snapshot date:** 2026-07-19 (updated same day after Slice 0, Slice 1 and the OSM ski-market slice)

## Complete and Runnable

- Python project and Streamlit application.
- Nationwide FAA 2022–2025 preliminary passenger-enplanement ingestion.
- 535 unique commercial-service airport identifiers observed across the packaged years.
- Nationwide BTS T-100 Segment (All Carriers) ingestion for 2022–2025, domestic and international, fetched from the official TranStats download form with raw ZIP retention and per-file manifests.
- Curated route-year (`airport_route_annual`, 165,035 rows) and airport-year traffic (`airport_traffic_annual`, 7,728 rows) tables.
- Long-haul departure share with numerator, denominator, year, configurable threshold (default 2,500 statute miles) and source lineage. Passenger basis: T-100 service classes F and L with seats; all-cargo segments are excluded and the definition is returned with the metric.
- International departure share from the same layer.
- BTS On-Time ingestion for the trailing 12 complete reported months (2025-06 through 2026-05), with raw monthly ZIP retention and manifests.
- Curated per-airport congestion tables (`airport_ontime_monthly`, `airport_congestion_ttm`) covering 346 airports with reporting-carrier service: delayed-flight rate (15+ min), average departure delay, average taxi-out, cancellation and diversion rates, NAS delay share, and national peer-group percentiles within FAA hub categories.
- Real congestion comparison in `compare_airports` (raw values plus peer percentiles, peer-group difference warning, trailing-12-month period in the envelope) and five congestion metrics in `get_airport_metrics`.
- FAA NASR runway ingestion (28-day cycle effective 2026-07-09, cycle auto-discovered from the FAA subscription page) with raw ZIP retention and manifest.
- Curated runway tables (`airport_runways`, `airport_runway_summary`) covering 532 of 535 packaged airports: 1,161 land-runway records with length/width/surface, closed runways ('X'-suffixed) excluded, water lanes counted separately. `runway_count` and `longest_runway_ft` metrics are observed values with the cycle as-of date.
- Raw-features-to-pillars integration: `airport_pillars` and `airport_kpi_scores` tables computed at build time from FAA + T-100 + On-Time + NASR evidence, using the specified pillar weights, core-metric rules and coverage minimums. Coverage across 535 airports: demand_momentum 461, terminal_pressure 460, airfield_pressure 345, operational_friction 346, international_potential 492; gate_pressure, market_potential and tourism_access_gap are 0 by design (no verified/ingested evidence).
- Runtime scoring service (`airport_agent/scoring_service.py`) bridging pillar rows to the deterministic scoring engine with per-airport coverage-driven confidence and documented missing-layer reasons.
- Real `rank_airports`: evidence-adjusted investment ranking for best-overall or a specific type, exclusion list with reasons, and a labeled demand-screen fallback when no airport is eligible for the requested type (e.g. terminal expansion until Census/BEA lands).
- Real `diagnose_airport_opportunity`: full opportunity score, evidence-adjusted score, unmet-demand proxy index, primary/secondary constraint, recommendation, pillar breakdown, investment scores, drivers/limiters and confidence breakdown. SFO returns a 71.0/100 unmet-demand proxy with terminal pressure as the primary constraint.
- Diagnosis view in the Streamlit workspace (KPI cards, pillar chart, investment-score table, drivers/limiters, unavailable pillars listed explicitly).
- Census/BEA catchment ingestion (Vintage 2025 county population, 2025 Gazetteer centroids, BEA CAGDP1 real GDP and CAINC1 per-capita income) with raw retention and manifests.
- Estimated 50 km county-centroid catchments for 532 airports (92 flagged `nearest_county_fallback`), feeding a real Market Potential pillar (527 airports) and the population-growth KPI in Demand Momentum (coverage rose to 488). All catchment values carry `estimated` status and the approximation is disclosed.
- Structural investment rankings are now real: the New England terminal-expansion question returns a deterministic evidence-adjusted capacity ranking (ORH, BOS, PVD, PWM, BGR at packaging time) with per-airport recommendations and exclusion reasons.
- Real raw-feature scenario dependency engine (`airport_agent/scenario_engine.py`) behind `simulate_investment_scenario`: set/add/increase_pct/decrease_pct on passengers, seats, departures, runways, delay/taxi/cancellation/diversion/NAS rates and long-haul share; dependent KPIs are recalculated against baseline peer distributions (never renormalizing the national market), affected pillars rebuilt, and the airport rescored with a scenario confidence penalty. Baseline immutable; changed pillars, score delta, recommendation change and assumption log returned. Gate and tourism scenarios are refused with documented reasons (`INVALID_SCENARIO`). A `delays` alias moves the delayed-flight rate and average delay together.
- Offline natural-language scenario routing for simple patterns ("passenger demand grows by 15%") plus a scenario view in the workspace.
- Tourism ingestion (`scripts/fetch_tourism.py`): NPS IRMA monthly visitation 2022–2025 (398 units), NPS boundary centroids (442 units) and Census CBP NAICS-721 accommodation establishments (2020, 2023), all keyless official sources with raw retention and manifests.
- Curated `airport_tourism` table: park visits within 100 km, visit CAGR, nearest medium/large hub and distance, seats and nonstop destinations. Hospitality establishment counts aggregated over the 50 km catchments (proxy, not rooms/occupancy).
- Tourism Access Gap pillar live for 490 airports (visits-per-seat, hub distance, destination scarcity, hospitality/ski-per-seat); tourism growth feeds Demand Momentum; External Demand = 55% population growth + 45% tourism growth (renormalized to population when tourism is missing, documented).
- OSM/Overpass ski ingestion (`scripts/fetch_osm_ski.py`): named `landuse=winter_sports` areas and `aerialway=*` lift features across the US, keyless, raw JSON retained under `data/raw/osm_ski/` with manifests. A `sport=water_ski|wakeboard` exclusion filters out cable wakeboard-park tow lines that OSM otherwise tags identically to a snow drag lift (found and fixed during this slice; regression-tested against MIA). Coverage is inherently partial because OSM tagging of US ski areas is inconsistent (297 of 535 airports have a mapped lift within 100 km).
- The `hospitality_ski_capacity_gap` KPI (20% of Tourism Access Gap) is now a 60% hotels-per-seat / 40% OSM-ski-lifts-per-seat blend, each a peer-normalized log percentile within the same 100 km radius as NPS park attribution; an airport with only one signal uses that signal alone rather than being diluted by the other's absence (mirrors the existing tourism-growth-score fallback pattern). Airports whose score the ski signal actually influenced are flagged (`ski_evidence_used`) and receive the documented "public community source" confidence anchor (60, vs. 90) for the whole airport, since confidence has no per-pillar granularity in this engine.
- Real `find_underserved_markets`: airport-anchored markets ranked by Regional Access Demand with population, tourism, hospitality, hub-distance and capacity signals; typed Pydantic input and a strict LLM schema. Territory airports outside the county reference (e.g. Puerto Rico) keep unavailable catchments rather than borrowing mainland counties (fallback capped at 300 km).
- Underserved-markets view in the workspace and offline routing for market-discovery questions.
- Deterministic explanation engine (`airport_agent/explanations.py`) behind `explain_analysis`: summary, score_breakdown, why_recommended, why_not (per investment type), why_ranked (pillar-difference contributions between two ranked airports), missing_data, assumptions, sources, confidence and scenario_change. Findings are derived from stored scores/formula components or a deterministic re-score of the same packaged pillars; no KPI is recomputed when the stored analysis already answers it.
- Structured session state (`airport_agent/session.py`): the business source of truth for follow-ups. Records the last ranking order, last diagnosis, last scenario changes and active analysis id, and resolves references deterministically — "compare the top two", "why did the second airport rank lower", "why not runway expansion", "apply the same scenario to BOS". Stored-analysis envelope metadata (assumptions/warnings/missing_data) is attached so explanations can read it.
- Deterministic weight-perturbation sensitivity analysis (`airport_agent/sensitivity.py`): 200 perturbations at ±20% with a fixed seed, per-formula renormalization, raw-score range, recommendation stability and a disclosed sensitivity flag. A parameterized scorer mirrors the engine and is test-locked to it. Sensitivity is attached to every diagnosis and available as an `explain_analysis` type.
- UI completion: underserved-market map (US scatter-geo from packaged airport coordinates), dynamic follow-up buttons after ranking/diagnosis/scenario/market results, and the sensitivity verdict shown in the diagnosis view.
- Curated CSV tables and DuckDB snapshot.
- Passenger CAGR, absolute growth, peer demand percentile and evidence-adjusted demand screen.
- Pydantic domain/result models.
- Deterministic investment-type formulas.
- Missing-data eligibility logic and optional-weight renormalization.
- Confidence calculation and evidence shrinkage.
- Hybrid Recommendation Type logic.
- Pillar-level scenario methodology simulator with baseline immutability.
- Eight named agent tool endpoints.
- Direct tool-calling orchestrator with a three-round limit.
- Offline deterministic mode. Extracted three-letter tokens are validated against the airports table before use, and a detected region takes precedence over stray codes in ranking scope.
- Streamlit chat/dashboard with basic ranking and passenger history.
- Push-to-talk adapter, editable transcript and optional TTS summary.
- If the model call fails (quota, network, invalid model), the orchestrator falls back to the deterministic offline router, labels the answer `offline_fallback`, records `llm_error` and discloses the degradation in the response text. Session state still updates, so follow-ups keep working. Verified against a real OpenAI 429 `insufficient_quota`.
- Online mode (OpenAI Direct Tool Calling) is now live-validated end to end (2026-07-19): the account's quota issue cleared, and `resolve_airport_scope`, `get_airport_metrics`, `rank_airports`, `compare_airports`, `diagnose_airport_opportunity` and `simulate_investment_scenario` were each exercised for real against the live model with `mode: "online"` and no `llm_error`. This run also found and fixed a real multi-round tool-calling bug: `_online_handle` was re-sending `response.output` verbatim via `model_dump()` on the second round, and reasoning-model output items carry a `status` field the Responses API's input schema rejects on round-trip (`400 Unknown parameter: 'input[1].status'`) — any question needing more than one sequential tool round hit this and silently fell back to `offline_fallback`. Fixed in `airport_agent/agent.py` by chaining rounds with `previous_response_id` and sending only the new `function_call_output` items each round; regression-tested in `tests/test_online_multi_round.py` with a fake client that asserts the second round's input is exactly one `function_call_output` and carries the prior `previous_response_id`. Voice was also live-validated: `synthesize_summary` (`gpt-4o-mini-tts`) produced real MP3 audio, and `transcribe_audio` (`gpt-4o-transcribe`) round-tripped it back to the original text exactly.
- 104 automated tests passing (15 at packaging time, 5 offline-router, 7 T-100/long-haul, 7 On-Time/congestion, 4 NASR/runways, 8 pillar-integration, 3 catchment, 9 scenario-engine, 8 tourism/markets/ski, 13 explanations/session, 5 sensitivity, 5 config, 11 mathematical properties, 1 online multi-round tool-calling regression).
- `config/scoring.json` is loaded through `airport_agent/config.py` and is the single source of truth for the model version, long-haul threshold, winsorization bounds, classification thresholds and confidence weights (validated on load). Investment-type formula weights intentionally remain in `scoring.py`, with `sensitivity.py` test-locked to them.
- Acceptance-test mathematical properties are automated: peer isolation, winsorization of extremes, percentile monotonicity/bounds, log-transform ordering and External Demand monotonicity.

## Partially Implemented

- `rank_airports` ranks real evidence-adjusted opportunity for best-overall and available types; structural-expansion types (terminal/gate/airfield/international) stay ineligible until Market Potential exists, with a labeled demand-screen fallback.
- `compare_airports` returns congestion (real) and demand focuses; terminal/gate/airfield pressure comparison focuses are not yet dedicated views.
- `diagnose_airport_opportunity` is real for the packaged pillars; Market Potential, Tourism Access and Gate Pressure remain disclosed gaps in every diagnosis.
- `explain_analysis` produces deterministic explanation types including pillar-difference contributions and weight-perturbation sensitivity.
- The raw-feature scenario engine recomputes affected KPIs at runtime with the mid-rank ECDF percentile; baseline pillar values can differ from the build-time stored values by up to ~1 point for those KPIs (methods are documented and internally consistent within a scenario comparison).
- UI demonstrates the methodology but does not yet implement all target views (no underserved-market map, no dynamic follow-up buttons).

## Scaffolded but Not Populated

- Verified active-gate history.

## Honest Runtime Behavior

Until the remaining layers are populated:

- congestion metrics exist only for the 346 airports with BTS reporting-carrier coverage; others are explicitly unavailable;
- Gate Pressure and Gate Expansion stay unavailable pending verified gate counts;
- ski-heavy markets whose resorts are not mapped in OSM may still be under-represented (disclosed per-market in `find_underserved_markets` rather than as a blanket "not ingested" warning, since ski evidence is now real for 297 of 535 airports);
- territory airports outside the county reference (PR and other territories) have unavailable catchment and market pillars;
- catchment-derived values are estimates (county-centroid, 50 km) and are labeled as such;
- OSM ski evidence is community-maintained, not an official government source, and pulls an airport's overall confidence source-quality anchor down to 60 (from 90) whenever it actually contributes to that airport's score.

## Remaining Optional Work

All four assignment questions, all eight business tools, Recommendation Type, the raw-feature scenario engine,
follow-up references, sensitivity, voice and the full UI are implemented and tested. Remaining items are optional
enrichments, not gaps against the Definition of Done:

- verified active-gate history (would unlock Gate Pressure / Gate Expansion and gate scenarios). Attempted 2026-07-19 via web research and paused: sources conflicted and most official airport sites blocked automated fetching, so it needs either careful single-source-at-a-time verification or a user-supplied dataset (see the note this session left in Claude's memory for this project);
- persisting stored analyses beyond process lifetime (analysis lineage currently resets on restart);
- latency/error-type observability;
- online-mode (OpenAI) live validation: a valid key was loaded and authenticated on 2026-07-19, but the account returned 429 `insufficient_quota`, so LLM tool selection, transcription and text-to-speech remain **unverified end to end**. The failure path itself is verified. Re-run once the account has credit.
