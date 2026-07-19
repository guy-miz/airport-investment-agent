# Core Invariants

These rules override convenience, UI polish and model fluency.

## Evidence and Calculations

1. The LLM never calculates a KPI, score, percentile, rank, confidence value or recommendation.
2. A numerical claim must be observed, deterministically calculated or explicitly scenario-based.
3. Missing data is represented as `null`/`unavailable`, never as zero.
4. The application never invents gate counts or maximum terminal capacity.
5. Every curated manual value includes a source, an as-of date and a note.
6. The same data snapshot, scoring version and inputs produce the same result.

## Score Meaning

7. The Capacity Investment Opportunity Score is a screening signal, not profitability.
8. Unmet Demand is a proxy index, not directly observed rejected passengers or flights.
9. High market wealth alone cannot create a strong structural-expansion recommendation.
10. High delays alone cannot create a terminal-expansion recommendation.
11. Strong demand plus matching capacity growth should not create strong unmet demand.
12. Regional/tourism access is separate from existing-airport congestion.

## Normalization

13. KPI normalization is national and peer-relative.
14. Regional filtering occurs after peer normalization.
15. Extreme values are winsorized before percentile ranking.
16. Scale variables use a documented log transform where specified.
17. The scenario engine uses baseline peer distributions; it does not renormalize the national market for one hypothetical change.

## Missing Data and Confidence

18. Optional missing metrics cause documented weight renormalization.
19. Missing core metrics make the relevant pillar unavailable.
20. Missing gate data makes Gate Pressure and Gate Expansion unavailable.
21. Missing evidence reduces confidence; it does not automatically imply low opportunity.
22. Raw Score, Confidence and Evidence-Adjusted Score remain separate.

## Agent Boundaries

23. The runtime LLM may select approved tools and explain their output.
24. The runtime LLM may not execute arbitrary SQL or arbitrary Python.
25. Public data connectors are not exposed as LLM tools.
26. Tool output is the numerical source of truth even when the result appears unintuitive.
27. The model must not add causal explanations absent from the deterministic evidence or qualitative source layer.

## Scenarios

28. Scenario values are analyst assumptions and are labeled as such.
29. Scenario calculation does not mutate baseline records or stored analyses.
30. Raw-feature changes must recalculate all dependent KPIs and pillars.
31. A request such as “add five gates” must not be converted into an arbitrary capacity percentage without a documented assumption.

## Data Operations

32. The chat path must not depend on public APIs being available.
33. Failed ingestion must not overwrite the last validated snapshot.
34. Source periods and units are validated before merging datasets.
35. Preliminary data is visibly labeled.
