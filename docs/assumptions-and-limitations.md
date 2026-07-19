# Assumptions and Limitations

## Business Scope

- The system is an investment-screening and due-diligence prioritization tool, not a financial model.
- It does not include construction cost, financing, implementation time, environmental approval, land availability or airline commitments.
- An expansion opportunity does not guarantee that a specific construction project is feasible or profitable.

## Unmet Demand

- Rejected passenger demand is not directly observed.
- Existing Airport Unmet Demand is an operational proxy combining demand and structural pressure.
- Regional Access Demand represents external market potential, not current airport congestion.

## Data

- 2025 FAA passenger figures in the packaged snapshot are preliminary.
- Sources update at different cadences; period mismatch must be disclosed.
- A 50 km catchment is an approximation and does not reflect exact drive-time, competition or passenger-choice behavior.
- County GDP measures production, not household wealth.
- Hotel establishments do not equal rooms, occupancy or tourist nights.
- National-park visits do not equal air travelers.
- OSM ski data may be incomplete and receives lower source quality.

## Capacity

- Runway count alone does not capture configuration, weather restrictions, separation rules or hourly capacity.
- Terminal count does not guarantee comparable terminal size.
- Gate counts vary by definition and time; only verified active commercial-gate evidence may be used.
- Missing gate data makes Gate Expansion unavailable rather than estimated.

## Long-Haul

- Default long-haul threshold is 2,500 statute miles on a nonstop segment.
- The UI should display the active threshold.
- Flight share and passenger share are distinct metrics.

## Normalization

- Scores are relative to peer groups and can change when the national dataset or classification year changes.
- A percentile score is not an absolute engineering capacity rating.
- Weight choices are model assumptions and should be accompanied by sensitivity analysis.

## Voice and LLM

- Speech recognition may mishear airport codes; transcripts are editable.
- LLM explanations are constrained by structured evidence but may still require review.
- The written structured result is authoritative over the spoken summary.

## Current Prototype

The packaged prototype currently has verified nationwide passenger demand but not all enrichment layers. Unsupported outputs must remain unavailable until ingestion is complete.
