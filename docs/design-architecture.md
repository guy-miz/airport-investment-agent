# Short Design / Architecture Document

## Scoring methodology

The system normalizes each KPI to a 0–100 percentile inside a national FAA hub peer group. Extreme values are winsorized, large scale variables are log transformed, and missing optional metrics cause weight renormalization. Missing core evidence makes the relevant pillar or investment type unavailable.

Investment scores require both demand and the appropriate capacity pressure through a geometric mean. Scores exist for terminal, gates, airfield, international facilities, regional/tourism access and operational optimization. Confidence is calculated separately from data coverage, freshness, source quality and rank stability, then used to shrink opportunity scores toward 50.

## Key tradeoffs

- **Snapshot over live API calls:** reproducible and resilient, but requires scheduled refreshes.
- **Direct Tool Calling over LangGraph:** lower complexity and clearer tracing for a single bounded agent, but fewer built-in durable-workflow features.
- **DuckDB over a server database:** strong analytical performance and easy packaging, but not designed for many concurrent writers.
- **Push-to-talk over realtime voice:** editable transcripts and lower demo risk, but less conversational than continuous audio.
- **Proxy-based unmet demand:** available from public evidence, but it is not directly observed rejected demand.
- **Nationwide partial coverage:** every airport remains discoverable, while unsupported scores become unavailable instead of being fabricated.

## Where and how AI is used

The LLM understands the user request, resolves conversational intent, selects from eight approved tools, converts scenario language into structured changes and explains structured evidence. All numerical calculations, normalization, ranking, confidence, recommendation rules and scenario recalculation are ordinary tested code.
