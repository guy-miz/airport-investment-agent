# Technology Stack Decisions

## Runtime Agent: Direct Tool Calling

Preferred over LangGraph/LangChain because the system uses one orchestrator, eight bounded tools and short workflows. Direct calling makes schemas, validation, tracing and failure behavior visible.

Framework reconsideration trigger: durable long-running workflows, human approval checkpoints, asynchronous research or multiple independent agents.

## UI: Streamlit

Chosen over a React/FastAPI split for one-day prototype speed and native support for chat, audio input, data tables, session state and Plotly. Keep modules layered so the UI can be replaced later.

## Analytical Database: DuckDB

Chosen over SQLite for read-heavy analytical joins, aggregations, percentile/window functions and Parquet compatibility. It is not intended for many concurrent writers.

## Schemas: Pydantic

Use for domain boundaries, tool inputs/outputs, validation and JSON schemas. Avoid untyped nested dictionaries for new interfaces.

## Visualization: Plotly

Use for interactive ranking bars, comparisons, time series, maps and scenario waterfalls. Prefer horizontal bars over radar charts.

## Voice

Use push-to-talk speech-to-text with an editable transcript and text-to-speech executive summary. Realtime continuous speech is not required for the MVP and increases demo risk.

## State

Use app-owned structured session state. Provider conversation history may supplement language continuity but must not be the business source of truth.

## Deployment

A packaged snapshot and Streamlit deployment are suitable for the assignment. Do not package massive raw BTS files; package curated aggregations and retain reproducible ingestion scripts.

## Runtime Provider

The current prototype uses an OpenAI Responses API adapter, but provider-specific code should remain behind the orchestrator/voice interfaces. Claude Code is used to implement the project and does not require changing the runtime provider unless explicitly decided.
