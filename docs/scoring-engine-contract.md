# Scoring Engine Contract

## Boundary

The scoring engine receives validated, typed airport features and peer distributions. It returns structured deterministic results. It does not query public APIs, render UI or call an LLM.

## Metric Value

Every raw input metric should carry:

- `value`
- `status`: observed, calculated, estimated, scenario or unavailable
- `source_id`
- `source_quality`
- `as_of_date`
- `notes`

A true observed zero is valid. An unavailable value has `value = null`.

## Main Input

Target `AirportScoringInput` groups:

- airport identity and peer group;
- analysis period;
- demand metrics;
- traffic/seat/capacity metrics;
- operational metrics;
- market/catchment metrics;
- tourism metrics;
- international/long-haul metrics;
- data-quality metadata.

## Validation

Validation must detect:

- negative gate/runway counts;
- impossible rates or unit mismatches;
- stale/misaligned periods;
- duplicate evidence;
- unsupported scenario operations;
- inadequate peer sample.

Return blocking errors separately from non-blocking warnings.

## Normalization Output

For each KPI:

- raw value;
- transformed value;
- winsorized value;
- percentile and normalized score;
- peer group and sample size;
- period;
- direction/transform metadata.

## Pillar Output

Each pillar returns:

- score or null;
- status;
- coverage;
- missing metrics;
- effective weights;
- contributions;
- notes and confidence penalties.

## Investment Score Output

Each type returns:

- investment type;
- score or null;
- eligibility;
- required pillars;
- missing requirements;
- formula components.

## Main Result

`AirportScoringResult` should include:

- airport identity;
- analysis period and peer group;
- raw opportunity score;
- evidence-adjusted score;
- existing-airport unmet-demand index;
- regional-access demand index;
- confidence and breakdown;
- primary/secondary/hybrid recommendation;
- pillar scores;
- investment-type scores;
- deterministic top drivers and limiting factors;
- assumptions, warnings and missing data;
- sources;
- dataset and scoring-model versions.

## Scenario Contract

Target scenario input supports raw-feature operations:

- `set`
- `add`
- `increase_pct`
- `decrease_pct`

A dependency map must recalculate affected features. Examples:

| Change | Recalculate |
|---|---|
| active gates | passengers/departures per gate, gate pressure |
| seat capacity | load factor, capacity growth gap, terminal pressure |
| passenger demand | throughput, load factor, passengers per gate/runway, demand metrics |
| flight volume | departures per gate, operations per runway, airfield pressure |
| delays | operational friction |
| taxi-out | airfield pressure |
| long-haul share | international potential |
| population/tourism growth | demand and external-demand pillars |

The output contains baseline, scenario, score/rank deltas, changed pillars, recommendation change and assumption log.

The current repository contains a pillar-level methodology simulator. That sandbox is not the final raw-feature scenario engine.

## Error Contract

Blocking errors:

- `AIRPORT_NOT_FOUND`
- `AMBIGUOUS_AIRPORT`
- `INSUFFICIENT_CORE_DATA`
- `PEER_GROUP_UNAVAILABLE`
- `INVALID_SCENARIO`
- `INCONSISTENT_DATA_PERIOD`

Warnings:

- `LOW_PEER_SAMPLE`
- `STALE_DATA`
- `ESTIMATED_METRIC`
- `LOW_QUALITY_SOURCE`
- `PRELIMINARY_DATA`
- `SENSITIVE_TO_WEIGHTS`

## Determinism

The engine must be callable directly from pytest or another service without an LLM. Same inputs and versions must produce identical output.
