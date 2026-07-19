# Scoring Methodology Specification

## Score Meaning

The **Capacity Investment Opportunity Score** measures the strength of evidence that an airport merits deeper due diligence for a specific capacity intervention. It is not ROI, NPV, IRR, predicted profit or a final investment decision.

## Scoring Pipeline

```text
Raw evidence
  → validated KPIs
  → national peer normalization
  → pillar scores
  → investment-type scores
  → raw opportunity score
  → confidence
  → evidence-adjusted score
  → recommendation
```

## Peer Groups

Primary national peer groups:

- Large Hub
- Medium Hub
- Small Hub
- Nonhub Primary
- Nonprimary Commercial Service

Fallback order when a peer sample is too small:

1. hub category + traffic profile;
2. hub category;
3. passenger-volume bucket;
4. all commercial-service airports.

Minimum preferred group size: 20 airports.

A query for a region first scores every airport against its national peer distribution, then filters/ranks the requested region.

## Normalization

For each KPI:

1. apply any specified transformation, typically `log1p` for scale variables;
2. winsorize at the 5th and 95th percentiles;
3. calculate empirical percentile rank from 0 to 100;
4. reverse the percentile only where a lower raw value represents a stronger opportunity signal.

In this product, high delays create a high **pressure** score. This is not a “good airport performance” score.

## Demand Momentum

| KPI | Formula | Weight |
|---|---|---:|
| Passenger growth | `60% × percentile(3y CAGR) + 40% × percentile(absolute increase)` | 45% |
| Departure growth | percentile of three-year performed-departure CAGR | 20% |
| Population growth | `50% × percentile(% growth) + 50% × percentile(absolute increase)` | 20% |
| Tourism growth | `60% × attraction-visits CAGR + 40% × hotel-establishment CAGR` after normalization | 15% |

Core metric: Passenger growth. Minimum available planned weight: 65%.

## Terminal Pressure

| KPI | Formula | Weight |
|---|---|---:|
| Terminal throughput scale | percentile of log annual enplanements | 25% |
| Passengers per terminal | enplanements / passenger terminals | 25% |
| Capacity growth gap | passenger CAGR minus effective capacity CAGR | 30% |
| Load factor | passengers / available seats | 20% |

Effective capacity CAGR:

```text
If gate history exists:
  70% × seat-capacity CAGR + 30% × gate-count CAGR
Otherwise:
  seat-capacity CAGR
```

Core metric: Capacity growth gap. Minimum available planned weight: 60%.

## Gate Pressure

| KPI | Formula | Weight |
|---|---|---:|
| Passengers per gate | annual enplanements / verified active gates | 45% |
| Departures per gate | annual departures / verified active gates | 35% |
| Passenger-per-gate growth | CAGR | 20% |

Verified active-gate evidence is mandatory. Minimum available planned weight: 80%.

## Airfield Pressure

| KPI | Formula | Weight |
|---|---|---:|
| Operations per runway | annual operations / active runways | 45% |
| Taxi-out pressure | percentile of average taxi-out minutes | 30% |
| NAS delay pressure | percentile of NAS delay share | 25% |

Core metric: Operations per runway. At least one of taxi-out or NAS delay is also required.

## Operational Friction

| KPI | Weight |
|---|---:|
| Delayed flight rate (15+ minutes) | 40% |
| Average departure delay | 30% |
| Cancellation rate | 20% |
| Diversion rate | 10% |

Taxi-out is excluded here to avoid double counting with Airfield Pressure.

## Catchment Market Potential

| KPI | Weight |
|---|---:|
| Catchment population | 25% |
| Catchment GDP | 20% |
| Personal income per capita | 30% |
| Real GDP growth | 15% |
| Employment growth | 10% |

Population level belongs here; population growth belongs in Demand Momentum.

## Tourism Access Gap

| KPI | Weight |
|---|---:|
| Attraction visits per nearby available seat | 35% |
| Distance to nearest medium/large hub | 25% |
| Destination scarcity | 20% |
| Hospitality/ski concentration relative to capacity | 20% |

Requires at least one tourism signal and one air-access signal, with at least 60% planned weight available.

Hospitality/ski concentration:

```text
If both signals available:
  60% x percentile(hotel establishments per seat) + 40% x percentile(OSM ski lifts per seat)
Otherwise: whichever signal is available, alone.
```

Both signals use the same 100 km radius as NPS park attribution. Ski-lift count is a community-sourced
(OpenStreetMap) capacity proxy, not a skier-visit or revenue figure, and coverage is partial; an airport
whose score it actually influences receives the "public community source" confidence anchor (60, see
Confidence below) instead of 90 for the whole airport.

## International Potential

| KPI | Weight |
|---|---:|
| International departure share | 35% |
| Long-haul departure share | 25% |
| International passenger growth | 25% |
| Direct international destinations | 15% |

Long-haul default: nonstop segment distance ≥ 2,500 statute miles. At least two KPIs are required, including a current share metric.

## External Demand

```text
External Demand = 55% × Population Growth Score
                + 45% × Tourism Growth Score
```

If one component is unavailable, use documented optional-weight renormalization only when the minimum coverage condition is satisfied.

## Investment-Type Scores

`GM(a,b) = sqrt(a × b)`.

```text
Terminal Expansion =
  65% × GM(Demand Momentum, Terminal Pressure)
+ 20% × Market Potential
+ 15% × Operational Friction

Gate Expansion =
  70% × GM(Demand Momentum, Gate Pressure)
+ 15% × Operational Friction
+ 15% × Market Potential

Airfield Expansion =
  65% × GM(Demand Momentum, Airfield Pressure)
+ 25% × Operational Friction
+ 10% × Market Potential

International Facilities =
  60% × GM(Demand Momentum, International Potential)
+ 25% × Market Potential
+ 15% × Terminal Pressure

Regional Airport / Tourism Access =
  60% × GM(External Demand, Tourism Access Gap)
+ 40% × Market Potential

Operational Optimization =
  70% × Operational Friction
+ 20% × Traffic Scale
+ 10% × (100 - max available structural pressure)
```

The geometric mean prevents a high demand score from compensating for absent capacity pressure in structural expansion recommendations.

## Unmet-Demand Indices

### Existing Airport Unmet Demand

```text
Structural Pressure =
  70% × highest available of Terminal/Gate/Airfield Pressure
+ 30% × second-highest available pressure

Existing Airport Unmet Demand =
  75% × GM(Demand Momentum, Structural Pressure)
+ 25% × Operational Friction
```

When only one pressure pillar is available, use it and lower confidence. Do not describe the result as the number of missing flights.

### Regional Access Demand

```text
Regional Access Demand =
  60% × GM(External Demand, Tourism Access Gap)
+ 40% × Market Potential
```

## Recommendation Selection

1. Remove ineligible investment types.
2. Sort eligible scores descending.
3. If none are eligible: Insufficient Evidence.
4. If the top score is below 50: Watchlist/Low Priority.
5. Otherwise the top type is primary.
6. If the top two scores are each at least 60 and differ by less than five points: Hybrid Recommendation.

## Classification

| Score | Label |
|---:|---|
| 80–100 | Strong candidate |
| 65–79.99 | Promising candidate |
| 50–64.99 | Watchlist |
| 35–49.99 | Weak evidence |
| 0–34.99 | Low priority |

## Missing Data

For a pillar with optional missing metrics:

```text
Pillar Score =
Σ(score × planned weight for available metrics)
------------------------------------------------
Σ(planned weights for available metrics)
```

Rules:

- unavailable values are omitted, not scored zero;
- a missing core metric makes the pillar unavailable;
- insufficient planned-weight coverage makes the pillar unavailable;
- an estimated proxy is allowed only with a documented formula and confidence penalty;
- LLM inference is never a scoring input.

## Confidence

```text
Confidence =
  40% × Data Coverage
+ 25% × Data Freshness
+ 25% × Source Quality
+ 10% × Rank Stability
```

Suggested source-quality anchors:

- direct official government value: 100;
- calculation from official government values: 90;
- curated value from an official airport document: 80;
- public community source: 60.

Labels:

- 80–100: High
- 60–79.99: Medium
- below 60: Low — validation required

## Evidence-Adjusted Score

```text
Evidence-Adjusted Score =
50 + (Raw Opportunity Score - 50) × Confidence / 100
```

Ranking defaults to the Evidence-Adjusted Score while showing Raw Score and Confidence separately.

## Sensitivity

Target implementation:

- run approximately 200 weight perturbations;
- vary weights around baseline by up to 20%;
- renormalize each weight group;
- record score range, top-K stability and recommendation stability.

A highly sensitive recommendation must be disclosed.

## Contribution Trace

For additive pillar components:

```text
contribution = normalized KPI score × effective weight
```

The engine—not the LLM—selects the top positive drivers and limiting factors. Nonlinear geometric-mean contributions may use controlled counterfactual attribution, but the method must be deterministic and documented.
