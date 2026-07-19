# UI Specification

## Primary Experience

One wide Streamlit workspace with conversation on the left and an analytical workspace on the right.

```text
Header: product | data version | scoring version | reset
--------------------------------------------------------
Conversation (40%) | Analysis Workspace (60%)
                   | Overview | Drivers | Ranking/Compare
                   | Scenario Lab | Sources
```

## Header

Show:

- product name and short purpose;
- dataset version/as-of date;
- scoring-model version;
- system/offline status;
- reset-session control.

## Sidebar

Global settings:

- analysis period;
- Executive/Analyst detail level;
- spoken-summary toggle;
- long-haul threshold;
- investment focus;
- minimum confidence;
- Top 3/5/10;
- advanced scoring/sensitivity expander.

## Conversation Panel

Initial suggested questions:

- New England terminal-expansion ranking;
- LAX/SNA congestion comparison;
- Anchorage long-haul share;
- underserved ski markets.

Chat answers should be concise. Full analysis belongs in the right workspace.

### Voice

- microphone input;
- transcription status;
- editable transcript;
- interpreted airport codes/names;
- Analyze button;
- written result;
- optional short spoken summary.

## Analysis Workspace Tabs

### Overview

KPI cards:

- Opportunity Score;
- Recommendation Type;
- Confidence;
- Existing Unmet Demand or Regional Access Demand.

Also show:

- recommendation card;
- horizontal score interpretation bar;
- passenger-history line chart;
- coverage/partial-analysis warning.

### Drivers

- horizontal pillar chart;
- top positive drivers;
- factors limiting the score;
- raw values, peer percentile, weight and contribution;
- primary/secondary capacity diagnosis.

### Ranking

- horizontal Evidence-Adjusted Score chart;
- table with rank, airport, adjusted/raw score, confidence, recommendation and main driver;
- excluded airports and reasons;
- actions: open profile, compare, explain, run scenario.

### Comparison

- explicit warning when peer groups differ;
- raw metric table;
- peer-relative grouped bars;
- conclusion cards for absolute congestion, peer-relative pressure and preferred intervention.

### Scenario Lab

Two inputs:

1. natural-language scenario parsed into structured changes;
2. manual controls in a collapsed expander.

Display:

- parsed changes for confirmation;
- baseline/scenario/delta table;
- recommendation change;
- deterministic contribution waterfall;
- assumption log;
- reset baseline.

The current pillar-level methodology sandbox must remain clearly labeled until a real raw-feature scenario service is implemented.

### Underserved Markets

- map of airports and market signals;
- ranked market table;
- selected-market detail with population, tourism, nearest airport, distance, capacity and source confidence.

### Sources and Assumptions

- source table by metric group;
- data periods;
- preliminary/stale labels;
- assumptions;
- missing evidence;
- scoring formula and peer-group methodology expander.

## Loading State

Show high-level stages only:

- airports resolved;
- data loaded;
- peer normalization calculated;
- investment scores calculated.

Do not expose private reasoning or model chain-of-thought.

## Partial Analysis State

Show a visible warning explaining what can and cannot be concluded. Never render an unavailable KPI as zero.

## Dynamic Follow-Up Buttons

After ranking:

- Compare top two
- Explain #1
- Simulate demand growth

After diagnosis:

- Show score breakdown
- Run capacity scenario
- Compare to peer

After scenario:

- Explain recommendation change
- Apply to another airport
- Reset baseline
