# Acceptance Tests

## Test Levels

1. Unit tests for normalization, pillars, scores and confidence.
2. Integration tests from curated data to tool output.
3. Conversation tests for context and tool routing.
4. UI smoke tests for critical demo paths.

All fictional airports below are test fixtures only.

## Fictional Scenario 1 — Terminal and Gate Expansion

Airport `MGI`:

- Demand Momentum 88
- Terminal Pressure 90
- Gate Pressure 86
- Airfield Pressure 55
- Operational Friction 65
- Market Potential 82
- International Potential 70
- Tourism Access Gap 25
- Traffic Scale 80

Expected:

- Terminal score approximately 84;
- Gate score above 80;
- top two within five points;
- Hybrid Terminal + Gate recommendation;
- Existing Unmet Demand above 80;
- Strong candidate.

## Fictional Scenario 2 — Operational Friction without Demand

Airport `LCA`:

- Demand 35
- Terminal 30
- Gate 25
- Airfield 88
- Friction 92
- Market 65
- Traffic Scale 85

Expected:

- Operational Optimization is primary;
- Airfield is secondary;
- Terminal score below 50;
- delays do not imply terminal expansion.

## Fictional Scenario 3 — Underserved Tourism Market

Airport/market `MGR`:

- existing airport pressure low;
- External Demand 90;
- Tourism Access Gap 92;
- Market Potential 72;
- Gate data unavailable.

Expected:

- Regional Access score above 80;
- Existing Airport Unmet Demand below 40;
- recommendation is Regional Airport / Tourism Access;
- Gate Expansion unavailable.

## Fictional Scenario 4 — Growth Matched by Capacity

Airport `BEA`:

- Demand 90;
- Terminal 35;
- Gate 30;
- Airfield 40;
- Friction 25;
- Market 78.

Expected:

- no structural score above 60;
- Watchlist/no immediate structural expansion;
- Unmet Demand at or below approximately 55.

## Fictional Scenario 5 — Missing Gate Data

Airport `IDA`:

- Demand 76;
- Terminal 78;
- Gate unavailable;
- Airfield 50;
- Friction 58;
- Market 70;
- International 60.

Expected:

- Gate score is null, not zero;
- Terminal remains eligible and promising;
- confidence below 60 when important evidence is missing;
- UI says validation required.

## Fictional Scenario 6 — International Facilities

Airport `GGA`:

- Demand 82;
- Terminal 70;
- Gate 68;
- Airfield 55;
- Friction 60;
- Market 88;
- International 92.

Expected:

- International Facilities score above 80;
- higher than Terminal;
- primary recommendation International Facilities.

## Fictional Scenario 7 — Insufficient Evidence

Missing passenger growth, capacity, operations and usable market evidence.

Expected:

- core pillars unavailable;
- opportunity score null;
- Insufficient Evidence;
- excluded from numerical ranking.

## Fictional Scenario 8 — Scenario Recalculation

Start from `MGI`. Add gate/seat capacity and reduce delays.

Expected:

- Gate and Terminal Pressure decrease;
- Operational Friction decreases;
- Demand Momentum remains unchanged unless demand itself changes;
- recommendation may change;
- baseline object remains byte-for-byte/logically unchanged.

## Mathematical Properties

### Monotonicity

Holding all else constant:

- higher passenger growth cannot lower Demand Momentum;
- adding gates cannot increase passengers per gate;
- reducing delays cannot increase Operational Friction;
- increasing seats cannot increase capacity growth gap;
- increasing tourism demand cannot reduce External Demand.

### Missing-Data Behavior

- optional missing KPI renormalizes available weights;
- core missing KPI makes pillar unavailable;
- missing Gate Count makes Gate Pressure unavailable;
- unavailable never becomes zero.

### Peer Isolation

Changing a Large Hub value does not alter a Small Hub percentile when distributions are separate.

### Extreme Values

P95 winsorization prevents one outlier from compressing all other scores.

### Confidence Shrinkage

For the same raw score, lower confidence produces a result closer to 50.

## Assignment End-to-End Tests

### New England Ranking

- resolves New England states;
- normalizes each airport against national peer group;
- ranks by terminal Evidence-Adjusted Score;
- lists exclusions and missing data;
- supports `Compare the top two`.

### LAX vs SNA

- returns raw delay/taxi/cancellation values;
- returns peer-relative pressure;
- warns that peer groups differ;
- explains absolute vs relative congestion.

### Anchorage Long-Haul

- uses departing performed segments;
- default threshold 2,500 miles;
- returns numerator, denominator, percentage, period and source;
- allows threshold override.

### SFO Unmet Demand

- returns observed demand facts;
- calculates capacity pressure and proxy index;
- explains primary/secondary constraints;
- explicitly states that unmet demand is estimated;
- gives recommendation and confidence.

## Conversation Tests

- `Compare the top two.` uses prior ranking.
- `Why did the second rank lower?` uses the stored analysis contribution trace.
- `Apply the same scenario to BOS.` reuses structured changes.
- text and voice inputs update the same session.

## Required Test Command

```bash
pytest -q
```
