# Product Requirements

## Product Name

Airport Investment Intelligence Agent

## Business Context

The user is an analyst at a firm investing in U.S. airport-modernization projects. The system should help identify airports and markets where added airport capacity may warrant deeper investment due diligence.

## Product Goal

Provide a conversational, explainable and data-grounded screening system that:

- covers all relevant U.S. commercial-service airports;
- ranks or compares airports using deterministic KPI logic;
- identifies demand/capacity mismatch;
- recommends an appropriate investment type;
- supports deterministic what-if scenarios;
- finds underserved population and tourism markets;
- supports text and push-to-talk voice interaction;
- communicates assumptions, uncertainty, scoping and missing data.

## What the Product Is Not

The system is not:

- project-level ROI, NPV or IRR analysis;
- a construction-cost estimator;
- a final investment recommendation;
- an airline schedule optimizer;
- proof of directly rejected passenger demand;
- a replacement for engineering, environmental or regulatory due diligence.

## Required User Questions

The final product must support the assignment examples:

1. `Which airports in New England are strong candidates for terminal expansion?`
2. `Compare LAX and SNA congestion levels.`
3. `What is the percentage of long-haul flights out of Anchorage airport?`
4. `What is the unmet flight demand in SFO airport and why?`

## Additional Required Capabilities

### Recommendation Type

Return one primary intervention, an optional secondary intervention, and a hybrid recommendation when scores are close:

- Terminal Expansion
- Gate Expansion
- Runway / Airfield Capacity
- International Facilities
- Regional Airport / Tourism Access
- Operational Optimization
- Watchlist
- Insufficient Evidence

### Investment Scenario Simulator

Support natural-language and manual scenarios such as:

- passenger demand grows by 15%;
- five gates are added;
- seat capacity grows by 20%;
- delays decline by 20%;
- long-haul share increases;
- tourism demand grows.

The simulator must display baseline, scenario, delta, changed pillars, recommendation change and explicit assumptions. It must not mutate baseline data.

### Underserved-Market Discovery

Identify areas with external demand but weak air access, using combinations of:

- population growth;
- catchment population and economic strength;
- hotel/hospitality concentration;
- national-park visitation;
- ski-resort concentration;
- distance from a medium/large hub;
- weak nearby seat or destination capacity.

### Voice

Voice is part of the product, not merely an optional mockup:

1. push-to-talk recording;
2. speech-to-text;
3. editable transcript;
4. normal agent analysis;
5. written answer;
6. short AI-generated spoken summary;
7. voice follow-up in the same session.

## Nationwide Scope

The analytical universe is all relevant U.S. commercial-service airports present in official FAA data. Airports may have:

- **Full coverage:** sufficient evidence for all relevant scores;
- **Partial coverage:** some opportunity scores available with lower confidence;
- **Discovery only:** searchable and mappable, but not eligible for a full ranking.

No airport should receive fabricated capacity values merely to force full coverage.

## Required Intents

- Metric lookup
- Airport profile
- Airport ranking
- Airport comparison
- Unmet-demand diagnosis
- Investment-type recommendation
- Underserved-market search
- Scenario simulation
- Explanation of a prior result
- Conversational follow-up
- Out-of-scope response

## Required Result Qualities

Every analytical answer must expose:

- direct conclusion;
- raw values where relevant;
- normalized peer context;
- score and score interpretation;
- recommendation type;
- confidence;
- top positive drivers;
- factors limiting the score;
- assumptions;
- missing evidence;
- data period;
- sources;
- dataset and scoring-model version.

## Conversational Follow-Ups

The system must support references such as:

- `Compare the top two.`
- `Why did the second airport rank lower?`
- `Apply the same scenario to BOS.`
- `Why not runway expansion?`
- `Which assumption affects the answer most?`
- `Show the analyst view.`

Business state must be structured; chat history alone is not the source of truth.
