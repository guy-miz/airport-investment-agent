# Agent Tool Specification

## Tool Design Principle

Expose a small number of business-level use cases. Do not expose each metric, database table, API connector or calculation as an individual LLM tool.

All tools return a common envelope:

```json
{
  "analysis_id": "...",
  "status": "success|partial|error",
  "data_period": {},
  "result": {},
  "assumptions": [],
  "warnings": [],
  "missing_data": [],
  "sources": [],
  "confidence": null,
  "dataset_version": "...",
  "scoring_model_version": "..."
}
```

## 1. `resolve_airport_scope`

### Purpose

Resolve airport codes, names, cities, regions, attractions and conversational references.

### Inputs

- airport mentions;
- region/state filters;
- nearby attraction/market where relevant;
- whether to use conversation context.

### Outputs

- resolved airports;
- scope airport list;
- resolution confidence;
- assumptions;
- ambiguities requiring clarification.

### Rules

Use exact codes and official/alias matches before fuzzy matching. Continue with a disclosed assumption when one interpretation has high confidence. Clarify when multiple plausible interpretations materially change the analysis.

## 2. `get_airport_metrics`

### Purpose

Return factual or calculated metrics without running a full investment diagnosis.

### Examples

- Anchorage long-haul departure share;
- SFO passenger growth;
- average LAX taxi-out time;
- runway count.

### Output Requirements

Each metric includes value, unit, status, numerator/denominator when relevant, definition, period, source and notes.

Do not create one agent tool per metric. Use an approved metric enum/list.

## 3. `rank_airports`

### Purpose

Rank a region, state set, peer subset or explicit airport list by one investment type or best overall opportunity.

### Rules

- normalize nationally before regional filtering;
- default rank field: Evidence-Adjusted Score;
- show Raw Score and Confidence;
- exclude ineligible airports from numerical ranking but list exclusion reasons;
- do not label a demand-only screen as a complete capacity recommendation.

## 4. `compare_airports`

### Purpose

Compare two to five airports by demand, congestion, terminal/gate/airfield pressure, market, tourism, international profile or full investment opportunity.

### Rules

Show both raw values and peer-relative percentiles. Explicitly warn when airports are in different peer groups.

## 5. `diagnose_airport_opportunity`

### Purpose

Produce a complete airport profile including opportunity, unmet demand, recommendation type, primary/secondary constraint, drivers, limiting factors and evidence gaps.

This answers the business meaning of combined metrics; it is different from a metric lookup.

## 6. `find_underserved_markets`

### Purpose

Start from population/tourism markets rather than an airport list. Identify growing cities, national-park corridors, hotel clusters and ski regions with weak nearby air access.

### Output

- market/location;
- regional-access score;
- population/tourism/economic signals;
- nearest airport and major hub;
- distances and capacity indicators;
- suggested regional-access intervention;
- data-confidence warnings.

## 7. `simulate_investment_scenario`

### Purpose

Apply validated assumptions to a baseline analysis and recalculate dependent metrics and recommendations.

### Rules

- baseline remains immutable;
- natural language is converted to structured changes by the LLM;
- deterministic code performs validation and recalculation;
- scenario assumptions are explicitly displayed;
- no construction cost, schedule or ROI is implied.

## 8. `explain_analysis`

### Purpose

Explain a stored result without rerunning or inventing reasoning.

### Supported explanation types

- summary;
- score breakdown;
- why recommended;
- why not an alternative;
- why ranked higher/lower;
- missing data;
- assumptions;
- sources;
- confidence;
- sensitivity;
- scenario change.

The output should contain deterministic findings/contribution differences that the LLM may phrase naturally.

## Tools That Must Not Exist

- arbitrary SQL execution;
- arbitrary Python execution;
- raw Census/BTS/BEA/NPS connector calls;
- `answer_airport_question` black-box tool;
- LLM-based score or recommendation tool.

## Current Repository Status

All eight tool names exist. Several currently return a transparent data-gap response because the enriched layers are not packaged. The implementation task is to complete the deterministic services behind the existing contracts, not to hide those gaps in the LLM response.
