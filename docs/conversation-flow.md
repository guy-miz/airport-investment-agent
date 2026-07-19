# Conversation and Orchestration Flow

## Main Request Flow

```text
Text or audio
  → speech-to-text when needed
  → editable transcript
  → intent/entity/context extraction
  → approved tool plan
  → deterministic tool execution
  → result validation
  → structured state update
  → grounded written response
  → optional short spoken summary
```

## Closed Intent Set

- resolve scope
- get metric/profile
- rank
- compare
- diagnose
- find underserved market
- simulate
- explain prior analysis
- out of scope

Do not allow the model to invent new analytical capabilities.

## Entity Types

- IATA/ICAO/FAA code;
- official name;
- city/common alias;
- state/region;
- tourism attraction/market;
- prior ranking references (`top two`, `second airport`);
- prior scenario references (`same scenario`, `before`, `baseline`).

## Clarification Policy

- If one interpretation has confidence at or above 0.85, continue and disclose the assumption.
- If multiple plausible interpretations materially affect the result, ask for clarification.
- If a prior structured state resolves the reference unambiguously, do not ask again.

## Tool Planning Examples

### Metric

`What percentage of Anchorage departures are long-haul?`

```text
resolve_airport_scope → get_airport_metrics
```

### Ranking

`Rank New England airports for terminal expansion.`

```text
resolve_airport_scope → rank_airports
```

### Ranking and Comparison

`Rank New England airports and compare the top two.`

```text
resolve_airport_scope → rank_airports → compare_airports
```

### Diagnosis

`What is unmet demand at SFO and why?`

```text
resolve_airport_scope → diagnose_airport_opportunity
```

### Follow-Up Explanation

`Why did the second airport rank lower?`

```text
explain_analysis(previous ranking analysis ID)
```

Do not rerun a ranking when the original stored analysis contains the answer.

## Structured Session State

Target state fields:

- session ID;
- active airports;
- active region;
- active investment type;
- active analysis ID;
- last ranking and ordering;
- active scenario ID and parent analysis;
- analysis period;
- long-haul threshold;
- detail level;
- voice-response preference.

Chat history may support natural language continuity, but structured state is the business source of truth.

## Stored Analysis

Each analysis should retain:

- analysis ID and type;
- validated inputs;
- result;
- entity scope;
- dataset/scoring versions;
- parent analysis ID;
- creation time.

## Response Contract

Response order:

1. direct conclusion;
2. key scores/raw metrics;
3. deterministic drivers;
4. recommendation and alternatives;
5. assumptions and uncertainty;
6. period and sources.

The LLM must preserve tool values and must not add causal explanations outside the evidence trace.

## Detail Levels

### Executive

Short conclusion, score, recommendation, two drivers and one major caveat.

### Analyst

Pillars, raw values, percentiles, contribution trace, missing data, assumptions, sources and sensitivity.

## Voice

The written response remains authoritative. The spoken output is a short executive summary and must be labeled AI-generated.

## Error Handling

- Airport not found: show the closest candidate or error.
- Ambiguous airport: offer explicit choices.
- Insufficient data: return partial analysis and exact missing evidence.
- Unsupported question: explain product scope.
- Tool failure: disclose failure; never answer numerically from model memory.
