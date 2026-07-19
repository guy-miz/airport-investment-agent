# Demo Script

## Final Enriched Demo

### 1. Voice and Congestion Comparison

Ask by voice:

`Compare LAX and Santa Ana airport congestion levels.`

Show:

- editable transcript;
- LAX/SNA resolution assumption;
- raw delay, taxi and cancellation metrics;
- peer-relative Airfield/Operational pressure;
- concise spoken summary.

### 2. Ranking and Follow-Up

Ask:

`Which airports in New England are strong candidates for terminal expansion?`

Show:

- Evidence-Adjusted ranking;
- Raw Score, Confidence and Recommendation Type;
- exclusions and missing evidence.

Follow up:

`Compare the top two and explain why the second ranked lower.`

### 3. Long-Haul Metric

Ask:

`What percentage of flights out of Anchorage are long-haul?`

Show:

- default 2,500-mile definition;
- numerator and denominator;
- period and BTS source;
- distinction between flight and passenger share.

### 4. SFO Diagnosis

Ask:

`What is the unmet flight demand in SFO and why?`

Show:

- observed demand facts;
- estimated Unmet Demand Index;
- primary/secondary constraint;
- Recommendation Type;
- confidence and caveat that unmet demand is a proxy.

### 5. Scenario

Ask:

`What happens at SFO if passenger demand grows by 15%?`

Show:

- parsed changes;
- baseline vs scenario;
- recalculated dependent KPIs (demand momentum, terminal pressure, traffic scale);
- recommendation change;
- assumption log;
- immutable baseline.

Then ask `Add five gates at SFO` to demonstrate the honest refusal: gate scenarios return `INVALID_SCENARIO`
because no verified active-gate baseline exists, rather than fabricating a capacity effect. Also try
`Apply the same scenario to BOS` to show scenario reuse from session state.

### 6. Creative Feature

Ask:

`Find underserved ski or tourism markets in the western United States.`

Show:

- map;
- market ranking;
- nearest airport and hub distance;
- population/tourism/hotel signals;
- lower confidence for community ski data.

## Packaged Data Behind the Demo (as of 2026-07-19)

All six demo steps run on real packaged evidence in offline deterministic mode (no API key required):

- FAA enplanements 2022–2025 (nationwide);
- BTS T-100 routes 2022–2025 (long-haul, international, seats, load factor);
- BTS On-Time trailing 12 months (congestion);
- FAA NASR runways (airfield);
- estimated 50 km Census/BEA catchments (Market Potential);
- NPS visitation + CBP hospitality (Tourism Access, underserved markets).

Seven of eight pillars compute from real evidence. Gate Pressure and Gate Expansion stay unavailable by
design (no verified gate counts), and gate scenarios are refused rather than fabricated. Voice (transcription,
editable transcript, spoken summary) requires `OPENAI_API_KEY`; every analytical answer works without it.

Honesty rules to keep visible during the demo: unavailable pillars are never shown as zero, catchment values
are labeled estimates, and unmet demand is labeled a proxy index.
