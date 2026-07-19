# Data Sources and Ingestion Specification

## Runtime Strategy

Use a hybrid architecture:

```text
Public APIs and public bulk datasets
                 ↓
Offline ingestion, validation and aggregation
                 ↓
Versioned DuckDB / Parquet snapshot
                 ↓
Deterministic runtime tools
```

The requirement to use public APIs is satisfied through documented ingestion connectors. User questions must not depend on external services being online.

## Source Matrix

| Domain | Preferred source | Required outputs | Runtime approach |
|---|---|---|---|
| Airport identity and hub category | FAA airport/enplanement sources | codes, names, locations, categories | packaged snapshot |
| Annual passenger enplanements | FAA Enplanements | annual history, rank, preliminary flag | packaged snapshot |
| Flights, seats, routes, distance | BTS T-100 Segment/Market | passengers, seats, departures, route distance, international profile | offline bulk/API ingestion |
| Delays and congestion | BTS On-Time Performance | delay rate, delay minutes, cancellation, diversion, taxi-out, causes | offline monthly ingestion |
| Airport/runway infrastructure | FAA NASR/ADIP | runway inventory and attributes | offline cycle snapshot |
| Population growth | U.S. Census | population level and growth | API extract + geospatial join |
| GDP and personal income | BEA Regional Data | GDP, growth, personal income | API extract + catchment join |
| Hotel concentration | Census County Business Patterns | establishments and employment by hospitality NAICS | API/CSV extract |
| National parks | NPS | locations and visitation history | API/files + nearest-airport join |
| Ski resorts | OpenStreetMap/Overpass or curated public data | location, lifts/pistes where available | cached enrichment, lower confidence |
| Verified gate/terminal counts | official airport reports/master plans | active gates, terminals, as-of date | curated table with lineage |

## Packaged Data Currently Present

The repository currently includes FAA annual commercial-service enplanement workbooks for 2022–2025 preliminary, normalized airport tables, demand features and a DuckDB snapshot.

This layer supports nationwide passenger-growth screening. It does not support complete long-haul, congestion, capacity, catchment or tourism scoring.

## Ingestion Requirements

Every connector must:

1. retain the raw downloaded response/file;
2. record retrieval time and source period;
3. validate units, identifiers and date coverage;
4. standardize airport identifiers;
5. detect duplicates and unexpected row-count changes;
6. produce curated tables independently of the UI;
7. update `data_sources` metadata;
8. publish a new snapshot only after validation succeeds;
9. preserve the last validated snapshot on failure.

## Identifier Strategy

Use a stable internal `airport_id`. Maintain IATA, ICAO and FAA codes separately. Cross-source joins must not assume that every airport has a valid IATA code.

## Period Strategy

- Operational analysis: trailing 12 complete months.
- Annual growth: three-year CAGR plus absolute increase.
- Economic/tourism values: latest comparable annual releases.
- Preliminary values: permitted but visibly labeled and reflected in confidence.

Do not combine periods silently. If exact alignment is impossible, return an assumption or warning.

## Catchment Approximation

MVP default: approximate 50 km catchment. Prefer tract-level or block-group spatial weighting when feasible. A county-centroid approximation is acceptable only when labeled as estimated and accompanied by included geographies and a confidence penalty.

## Gate Data

There is no assumed universal clean gate API. Gate data should be treated as a versioned curated evidence layer. A missing gate count makes Gate Pressure unavailable but must not remove the airport from all analysis.

## Tourism Data

National-park visitation is an official demand signal. Hotel establishments are a hospitality concentration proxy, not room count or occupancy. Ski data may be community-maintained and must receive lower source-quality scores.
