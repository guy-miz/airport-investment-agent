# Definition of Done

The assignment is complete when all of the following are true.

## Product

- All relevant U.S. commercial-service airports are searchable.
- Airports have explicit Full, Partial or Discovery-only coverage.
- The four assignment questions return sourced deterministic answers where data is available.
- Recommendation Type works.
- Scenario Simulator works from raw feature changes.
- Follow-up references work.
- Push-to-talk input and spoken summary work.
- Assumptions, uncertainty, periods, sources and missing data are visible.

## Data

- FAA passenger history is nationwide.
- BTS T-100 route/seat/distance layer is populated.
- BTS On-Time congestion layer is populated.
- FAA runway layer is populated.
- At least an MVP catchment population/economic layer is populated.
- At least NPS/hospitality tourism access is populated for nationwide discovery.
- Gate data is used only when verified.
- Dataset version and lineage are recorded.

## Deterministic Analytics

- peer normalization and winsorization are implemented;
- all specified pillars are implemented or explicitly unavailable;
- investment scores and hybrid logic match the specification;
- unmet-demand and regional-access indices match the specification;
- confidence and evidence adjustment match the specification;
- missing-data rules are enforced;
- baseline scenarios are immutable.

## Agent

- only approved business tools are exposed;
- tool inputs are validated;
- maximum tool rounds are enforced;
- no free-form SQL/Python exists;
- numerical responses are grounded in tool output;
- stored analyses support explanations and follow-ups.

## UI

- main two-column workspace is usable;
- ranking, comparison, drivers, scenario and source views exist;
- unavailable metrics are not rendered as zero;
- partial analysis is clearly labeled;
- voice transcript is editable.

## Quality

- full pytest suite passes;
- acceptance tests are represented in automated tests where practical;
- README includes reproducible setup;
- architecture document explains scoring, tradeoffs and AI usage;
- implementation status contains no misleading claims;
- demo script has been executed end to end.
