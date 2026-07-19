# Data Model

## Design Principle

Separate evidence tables from calculated decision tables. The agent reads business-service outputs, not raw files.

> **Read this first.** The sections below the "As Built" block describe the *target* model, which uses a surrogate
> `airport_id` and a monthly grain. The implemented snapshot uses the FAA `airport_code` as the natural key and an
> annual grain for route/traffic data (with a separate monthly On-Time table). The As Built section is authoritative
> for anything you query today; the target section records the intended direction.

## As Built (snapshot rebuilt 2026-07-19)

Sixteen objects in `data/airport_intelligence.duckdb`. Join key throughout is `airport_code` (FAA/IATA-style
identifier from the FAA enplanement workbooks). Every curated table carries a `dataset_version`.

### Identity

| Object | Rows | Notes |
|---|---:|---|
| `airports` | 535 | `airport_code`, name, city, state, region, `hub_category` (peer group), `service_level`, `commercial_service`, `latest_data_year` |
| `airport_locations` | 532 | `lat`/`lon` from the FAA NASR APT base file; used for catchment, tourism and the market map |

Peer groups are the FAA `hub_category` column rather than a separate `airport_peer_groups` table; aliases are a
small in-code map in `tools.py` rather than an `airport_aliases` table.

### Aviation evidence

| Object | Rows | Notes |
|---|---:|---|
| `annual_enplanements` | 2,036 | airport-year FAA enplanements, `national_rank`, `is_preliminary` |
| `airport_route_annual` | 165,035 | origin-destination-year from BTS T-100: `distance_miles`, `departures_total`, `departures_passenger`, `seats_passenger`, `passengers_passenger`, `is_international`. Long-haul is derived at query time from the configured threshold, never stored as a flag |
| `airport_traffic_annual` | 7,728 | airport-year aggregation incl. `intl_departure_share_pct`, `destinations_passenger` |
| `airport_ontime_monthly` | 4,127 | airport-month BTS On-Time raw sums |
| `airport_congestion_ttm` | 346 | trailing-12-month rates (delay, taxi-out, cancellation, diversion, NAS share) plus national within-hub percentiles and `period_start`/`period_end` |
| `airport_runways` | 1,161 | NASR land runways with length/width/surface and `effective_date` |
| `airport_runway_summary` | 532 | `runway_count`, `water_runway_count`, `longest_runway_ft` |

There is no `airport_capacity` table: no verified active-gate or terminal-capacity source is ingested, so Gate
Pressure and Gate Expansion remain unavailable by design.

### Catchment, market and tourism

| Object | Rows | Notes |
|---|---:|---|
| `airport_catchment` | 532 | estimated 50 km county-centroid aggregates: population, growth, real GDP, income per capita, hotel establishments (2020/2023) and `catchment_method` (`counties_within_50km`, `nearest_county_fallback`, `no_county_reference_in_range`) |
| `airport_tourism` | 532 | NPS park count/visits within 100 km, visit CAGR, nearest medium/large hub and distance, seats, nonstop destinations, OSM `ski_areas_within_100km`/`ski_lift_count_within_100km` (community-sourced, partial coverage) |

`catchment_demographics`, `catchment_economics`, `catchment_hospitality`, `tourism_attractions` and
`airport_tourism_access` from the target model are consolidated into these two wide tables.

### Decision tables

| Object | Rows | Notes |
|---|---:|---|
| `airport_demand_features` | 535 | FAA-only demand screen: CAGR, absolute growth, percentiles, `demand_momentum_score`, `demand_confidence_score`, `demand_evidence_adjusted_score` |
| `airport_kpi_scores` | 535 | every KPI as a `*_raw` observed value plus its normalized percentile score — the target `airport_features` table |
| `airport_pillars` | 535 | the eight pillar scores plus `external_demand`, `traffic_scale`, `available_pillars`, `coverage_score`, `ski_evidence_used` (drives the confidence source-quality anchor) and a `pillar_details` JSON column holding per-pillar coverage, effective weights and contributions |
| `data_sources` | 8 | source lineage for every packaged layer |
| `latest_airport_demand` | 535 | convenience view over `airport_demand_features` |

`peer_distributions` is not materialized: percentiles are computed at build time inside hub-category groups, and the
scenario engine recomputes against the same baseline distributions read from `airport_kpi_scores` and
`airport_congestion_ttm`.

### Analysis state

Stored analyses live in memory (`AnalysisStore` in `tools.py`), not in DuckDB: `analysis_id`, `analysis_type`,
validated inputs, structured result, and the envelope's assumptions/warnings/missing data. Session continuity is
held by `SessionState` (`session.py`). Persisting analyses across process restarts is not implemented.

---

## Target Data Model (reference)

The remainder of this document is the original target design. Differences from As Built are deliberate
simplifications for the packaged snapshot, not undocumented drift.

## Core Identity Tables

### `airports`

One row per relevant U.S. airport.

- `airport_id`
- `iata_code`
- `icao_code`
- `faa_code`
- `airport_name`
- `city`
- `state_code`
- `region`
- `latitude`
- `longitude`
- `county_fips`
- `commercial_service_category`
- `hub_category`
- `latest_activity_year`
- `coverage_tier`
- `data_as_of`

### `airport_aliases`

- `alias`
- `airport_id`
- `alias_type`
- `priority`

Used for names such as LA, Santa Ana, Anchorage and official airport names.

### `airport_peer_groups`

- `airport_id`
- `peer_group_id`
- `peer_group_name`
- `classification_year`
- `fallback_level`

## Aviation Evidence Tables

### `airport_annual_enplanements`

- `airport_id`
- `year`
- `enplanements`
- `national_rank`
- `is_preliminary`
- `source_id`
- `data_as_of`

### `airport_route_monthly`

One row per origin, destination, year and month.

- `origin_airport_id`
- `destination_airport_id`
- `year`
- `month`
- `passengers`
- `seats`
- `departures_scheduled`
- `departures_performed`
- `distance_miles`
- `is_international`
- `source_id`

`is_long_haul` should be derived from the configured threshold, not permanently stored as a universal truth.

### `airport_monthly_traffic`

Airport-month aggregation:

- passengers;
- seats;
- scheduled/performed departures;
- load factor;
- route count;
- international departures;
- long-haul departures/passengers.

### `airport_monthly_operations`

- flight count;
- delayed flights and rate;
- average departure/arrival delay;
- taxi-in/out;
- cancellation/diversion rate;
- NAS, weather and carrier delay shares.

### `runways`

- `airport_id`
- `runway_id`
- `length_ft`
- `width_ft`
- `surface_type`
- `heading`
- `is_active`
- `source_id`
- `as_of_date`

### `airport_capacity`

Versioned capacity observations:

- `airport_id`
- `active_gates`
- `passenger_terminals`
- `active_runways`
- `annual_terminal_capacity`
- `source_type`
- `source_reference`
- `as_of_date`
- `confidence_level`
- `notes`

## Catchment and Market Tables

### `catchment_demographics`

- `airport_id`
- `year`
- `catchment_radius_km`
- `catchment_population`
- `population_growth_1y_pct`
- `population_growth_3y_pct`
- `population_growth_3y_abs`
- `median_household_income`
- `included_geographies`
- `calculation_method`
- `confidence_level`

### `catchment_economics`

- `airport_id`
- `year`
- `catchment_gdp`
- `real_gdp_growth_pct`
- `personal_income_per_capita`
- `employment_count`
- `employment_growth_pct`
- `included_geographies`
- `confidence_level`

### `catchment_hospitality`

- `airport_id`
- `year`
- `hotel_establishments`
- `hotel_employment`
- `hotels_per_100k_population`
- `hotel_growth_3y_pct`
- `source_naics_code`
- `confidence_level`

## Tourism Tables

### `tourism_attractions`

- `attraction_id`
- `name`
- `attraction_type`
- `latitude`
- `longitude`
- `state_code`
- `annual_visitors`
- `visitor_growth_3y_pct`
- `ski_lift_count`
- `source_id`
- `confidence_level`
- `data_as_of`

### `airport_tourism_access`

- `airport_id`
- `attraction_id`
- `distance_km`
- `estimated_drive_time_min`
- `is_nearest_commercial_airport`
- `nearest_major_hub_distance_km`
- `annual_available_seats`
- `direct_destination_count`

## Decision Tables

### `airport_features`

One row per airport and analysis period. Contains the raw calculated KPIs required by the scoring engine, not only final pillar scores.

Groups include:

- demand growth;
- seat and flight growth;
- gate/runway throughput;
- delays and taxi time;
- catchment population/economics;
- tourism access;
- international and long-haul profile;
- data completeness/freshness/source quality.

### `peer_distributions`

- `metric_name`
- `peer_group`
- `period`
- `sample_size`
- `p05`
- `median`
- `p95`
- percentile mapping or sorted values
- transformation

### `data_sources`

- `source_id`
- `source_name`
- `dataset_name`
- `source_type`
- `retrieved_at`
- `data_period_start`
- `data_period_end`
- `is_official`
- `notes`

## Analysis State

Stored analyses should include:

- `analysis_id`
- `analysis_type`
- validated inputs
- structured result
- airport codes/region
- parent analysis ID
- dataset version
- scoring-model version
- creation time

This allows deterministic follow-up explanations and scenario lineage.
