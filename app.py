from __future__ import annotations

import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

# Load .env before anything reads OPENAI_API_KEY. Resolve it relative to this file rather than
# the working directory, which Streamlit does not guarantee. Real environment variables win.
load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

from airport_agent.agent import AgentOrchestrator
from airport_agent.config import long_haul_threshold_miles as config_long_haul_threshold
from airport_agent.repository import AirportRepository
from airport_agent.models import AirportPillars, ScenarioChange, ScenarioInput
from airport_agent.scenario import simulate_pillar_scenario
from airport_agent.tools import AirportTools
from airport_agent.voice import synthesize_summary, transcribe_audio

st.set_page_config(page_title="Airport Investment Intelligence Agent", layout="wide", page_icon="✈️")

# The agent answers in whatever language the user asked in (e.g. Hebrew), and those answers mix
# RTL prose with LTR airport codes and numbers. Streamlit's markdown containers have no `dir`
# attribute, so the browser's bidi algorithm defaults to LTR base direction and visually reorders
# punctuation/tokens (e.g. "23.5-לעומת ב-EWR" instead of the intended reading order).
# `unicode-bidi: plaintext` makes each paragraph/list item pick its own base direction from its
# content, like `dir="auto"`, without affecting purely English text elsewhere in the app.
st.markdown(
    """
    <style>
    [data-testid="stMarkdownContainer"] p,
    [data-testid="stMarkdownContainer"] li,
    [data-testid="stMarkdownContainer"] span {
        unicode-bidi: plaintext;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_resource
def services():
    repo = AirportRepository()
    tools = AirportTools(repo)
    return repo, tools, AgentOrchestrator(tools)


repo, tools, agent = services()

for key, default in {
    "messages": [],
    "last_response": None,
    "transcript": "",
    "detail_level": "Analyst",
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

st.title("✈️ Airport Investment Intelligence Agent")
st.caption("Nationwide U.S. passenger-demand screening, deterministic scoring engine, scenario framework and direct tool calling.")

with st.sidebar:
    st.subheader("Analysis settings")
    st.session_state.detail_level = st.radio("Detail level", ["Executive", "Analyst"], horizontal=True)
    voice_enabled = st.toggle("Read summary aloud", value=False)
    long_haul = st.slider("Long-haul threshold (miles)", 1500, 4000, config_long_haul_threshold(), 100)
    top_k = st.select_slider("Ranking size", options=[3, 5, 10, 15], value=5)
    st.divider()
    with st.expander("Data sources & scope"):
        st.caption(
            "Packaged scope: 535 U.S. commercial-service airports (FAA 2022–2025, 2025 preliminary), BTS T-100 routes "
            "2022–2025, BTS On-Time congestion (trailing 12 months, 346 airports), FAA NASR runways, and estimated 50 km "
            "Census/BEA catchments powering real pillar-based investment rankings."
        )
    if not os.getenv("OPENAI_API_KEY"):
        st.warning("Offline tool mode: add OPENAI_API_KEY for LLM orchestration and voice.")
    if st.button("Reset session", use_container_width=True):
        st.session_state.messages = []
        st.session_state.last_response = None
        st.session_state.transcript = ""
        agent.reset_session()
        st.rerun()

chat_col, work_col = st.columns([0.4, 0.6], gap="large")

with chat_col:
    chat_panel = st.container(border=True)
    with chat_panel:
        st.subheader("Conversation")
        message_area = st.container(height=460)
        with message_area:
            if not st.session_state.messages:
                st.write("Try a verified demand question:")
                examples = [
                    "Rank New England airports for terminal expansion",
                    "Compare LAX and SNA congestion",
                    "Show passenger growth for ANC",
                    "What is the unmet demand in SFO and why?",
                ]
                for example in examples:
                    if st.button(example, use_container_width=True, key=f"ex_{example}"):
                        st.session_state.pending_prompt = example
                        st.rerun()

            for message in st.session_state.messages:
                with st.chat_message(message["role"]):
                    st.markdown(message["content"])

        st.divider()
        audio = st.audio_input("Ask by voice")
        if audio is not None and os.getenv("OPENAI_API_KEY"):
            try:
                st.session_state.transcript = transcribe_audio(audio.getvalue(), audio.name, audio.type)
            except Exception as exc:
                st.error(f"Transcription failed: {exc}")
        if st.session_state.transcript:
            st.session_state.transcript = st.text_area("Editable transcript", st.session_state.transcript)

        typed = st.chat_input("Ask about an airport, region or scenario...")
        prompt = st.session_state.pop("pending_prompt", None) or typed
        if st.session_state.transcript and st.button("Analyze transcript", type="primary"):
            prompt = st.session_state.transcript
            st.session_state.transcript = ""

    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.spinner("Resolving scope and running deterministic tools..."):
            response = agent.handle_message(
                prompt,
                context={
                    "last_analysis_id": (
                        st.session_state.last_response.get("tool_results", [{}])[-1].get("output", {}).get("analysis_id")
                        if st.session_state.last_response and st.session_state.last_response.get("tool_results")
                        else None
                    ),
                    "long_haul_threshold_miles": long_haul,
                    "top_k": top_k,
                },
            )
        st.session_state.last_response = response
        st.session_state.messages.append({"role": "assistant", "content": response["text"]})
        if voice_enabled and os.getenv("OPENAI_API_KEY"):
            try:
                st.session_state.voice_bytes = synthesize_summary(response["text"])
            except Exception as exc:
                st.warning(f"Voice summary unavailable: {exc}")
        st.rerun()

with work_col:
    workspace_panel = st.container(border=True)
    with workspace_panel:
        st.subheader("Analysis workspace")
        response = st.session_state.last_response
        if not response or not response.get("tool_results"):
            st.info("Run a question to populate the workspace.")
        else:
            tool_call = response["tool_results"][-1]
            output = tool_call["output"]
            result = output.get("result", {})
            # Each turn can swap in a completely different result shape (a 15-column ranking table
            # one turn, a 4-row scenario table the next). Canvas-based widgets like st.dataframe/
            # st.plotly_chart default to an "auto"/"content" height that is only computed *after*
            # first paint; when that late resize lands next to another canvas-backed widget, the
            # browser can leave stale pixels behind instead of clearing them, which looks like
            # tables rendering on top of each other. Explicit fixed heights below (plus a turn-
            # unique key) avoid that late reflow and force a clean remount each turn.
            gen = f"{len(st.session_state.messages)}_{tool_call['name']}"
            tabs = st.tabs(["Overview", "Data", "Sources & limitations"], key=f"tabs_{gen}")

            with tabs[0]:
                st.caption(f"Tool: `{tool_call['name']}` · Mode: `{response.get('mode')}`")
                if "ranking" in result:
                    ranking = pd.DataFrame(result["ranking"])
                    if not ranking.empty:
                        a, b, c = st.columns(3)
                        a.metric("Airports ranked", len(ranking))
                        b.metric("Top airport", ranking.iloc[0]["airport_code"])
                        c.metric("Top demand screen", f"{ranking.iloc[0]['evidence_adjusted_score']:.1f}/100")
                        hover_columns = [
                            c for c in ("airport_name", "passenger_cagr_3y_pct", "confidence", "hub_category", "peer_group", "recommendation")
                            if c in ranking.columns
                        ]
                        fig = px.bar(
                            ranking.sort_values("evidence_adjusted_score"),
                            x="evidence_adjusted_score",
                            y="airport_code",
                            orientation="h",
                            hover_data=hover_columns,
                            title=result.get("ranking_type", "Evidence-adjusted ranking"),
                        )
                        st.divider()
                        st.plotly_chart(fig, use_container_width=True, height=420, key=f"rank_chart_{gen}")
                        st.dataframe(ranking, use_container_width=True, hide_index=True, height=360, key=f"rank_df_{gen}")
                        if result.get("excluded_airports"):
                            with st.expander(f"Excluded airports ({len(result['excluded_airports'])})"):
                                st.dataframe(pd.DataFrame(result["excluded_airports"]), use_container_width=True, hide_index=True, height=200, key=f"excluded_df_{gen}")
                elif "explanation" in result:
                    explanation = result["explanation"]
                    st.markdown(f"**{explanation.get('headline', '')}**")
                    st.caption(f"Explanation type: `{explanation.get('explanation_type')}` · Source analysis: `{result.get('explained_analysis_type')}`")
                    findings = explanation.get("findings", [])
                    if findings:
                        st.divider()
                        st.dataframe(
                            pd.DataFrame([{"factor": f["label"], "finding": f["detail"]} for f in findings]),
                            use_container_width=True,
                            hide_index=True,
                            height=240,
                            key=f"explain_df_{gen}",
                        )
                    if explanation.get("supported"):
                        st.caption("Supported explanation types: " + ", ".join(explanation["supported"]))
                elif "markets" in result:
                    markets = result["markets"]
                    if not markets:
                        st.info("No underserved-market candidates matched the requested scope.")
                    else:
                        frame = pd.DataFrame(markets)
                        a, b, c = st.columns(3)
                        a.metric("Markets found", len(frame))
                        b.metric("Top market", frame.iloc[0]["market_anchor_airport"])
                        c.metric("Top access-demand index", f"{frame.iloc[0]['regional_access_demand_index']:.1f}/100")
                        fig = px.bar(
                            frame.sort_values("regional_access_demand_index"),
                            x="regional_access_demand_index",
                            y="market_anchor_airport",
                            orientation="h",
                            hover_data=["city", "state_code", "nearest_hub_code", "nearest_hub_distance_km", "parks_within_100km", "ski_lift_count_within_100km"],
                            title="Regional Access Demand (underserved-market candidates)",
                        )
                        st.divider()
                        st.plotly_chart(fig, use_container_width=True, height=420, key=f"markets_chart_{gen}")
                        mappable = frame.dropna(subset=["lat", "lon"]) if {"lat", "lon"}.issubset(frame.columns) else pd.DataFrame()
                        if not mappable.empty:
                            geo = px.scatter_geo(
                                mappable,
                                lat="lat",
                                lon="lon",
                                scope="usa",
                                size="regional_access_demand_index",
                                color="regional_access_demand_index",
                                hover_name="market_anchor_airport",
                                hover_data=["city", "state_code", "nearest_hub_code", "nearest_hub_distance_km"],
                                title="Underserved-market candidates",
                            )
                            st.plotly_chart(geo, use_container_width=True, height=450, key=f"markets_geo_{gen}")
                        st.dataframe(frame, use_container_width=True, hide_index=True, height=360, key=f"markets_df_{gen}")
                    st.caption(result.get("methodology", ""))
                elif "score_delta" in result and result.get("baseline"):
                    st.markdown(f"### Scenario — {result['airport_code']}")
                    s1, s2, s3, s4 = st.columns(4)
                    s1.metric("Baseline score", result["baseline"]["raw_opportunity_score"])
                    s2.metric("Scenario score", result["scenario"]["raw_opportunity_score"], result["score_delta"])
                    s3.metric("Recommendation", result["recommendation_after"],
                              None if not result["recommendation_changed"] else f"was {result['recommendation_before']}")
                    s4.metric("Scenario confidence", f"{result['scenario']['confidence']['score']:.0f}")
                    if result.get("changed_pillars"):
                        st.divider()
                        st.markdown("**Changed pillars**")
                        st.dataframe(
                            pd.DataFrame([{"pillar": k, "delta": v} for k, v in result["changed_pillars"].items()]),
                            use_container_width=True,
                            hide_index=True,
                            height=180,
                            key=f"scenario_pillars_df_{gen}",
                        )
                    st.markdown("**Assumption log**")
                    for item in result.get("assumption_log", []):
                        st.write(f"- {item}")
                elif "unmet_demand_index" in result and result.get("pillars"):
                    st.markdown(f"### {result['airport_code']} — {result.get('airport_name', '')}")
                    k1, k2, k3, k4 = st.columns(4)
                    opportunity = result.get("full_opportunity_score")
                    k1.metric("Opportunity score", "n/a" if opportunity is None else f"{opportunity:.1f}")
                    unmet = result.get("unmet_demand_index")
                    k2.metric("Unmet-demand proxy", "n/a" if unmet is None else f"{unmet:.1f}", help="Proxy index, not observed rejected demand.")
                    k3.metric("Recommendation", result.get("recommendation_type", "n/a"))
                    confidence_info = result.get("confidence", {})
                    k4.metric("Confidence", f"{confidence_info.get('score', 0):.0f} ({confidence_info.get('label', '')})")
                    pillar_rows = [
                        {"pillar": name, "score": value}
                        for name, value in result["pillars"].items()
                        if value is not None
                    ]
                    if pillar_rows:
                        fig = px.bar(
                            pd.DataFrame(pillar_rows).sort_values("score"),
                            x="score",
                            y="pillar",
                            orientation="h",
                            title="Pillar scores (national peer percentile basis)",
                        )
                        st.divider()
                        st.plotly_chart(fig, use_container_width=True, height=380, key=f"diag_pillar_chart_{gen}")
                    unavailable = [name for name, value in result["pillars"].items() if value is None]
                    if unavailable:
                        st.caption("Unavailable pillars (never shown as zero): " + ", ".join(unavailable))
                    st.divider()
                    st.markdown("**Investment-type scores**")
                    st.dataframe(
                        pd.DataFrame(
                            [
                                {
                                    "investment_type": s["investment_type"],
                                    "score": s["score"],
                                    "eligible": s["eligible"],
                                    "missing_requirements": ", ".join(s["missing_requirements"]),
                                }
                                for s in result.get("investment_scores", [])
                            ]
                        ),
                        use_container_width=True,
                        hide_index=True,
                        height=220,
                        key=f"diag_scores_df_{gen}",
                    )
                    st.divider()
                    d1, d2 = st.columns(2)
                    with d1:
                        st.markdown("**Top positive drivers**")
                        for driver in result.get("top_positive_drivers", []):
                            st.write(f"- {driver}")
                    with d2:
                        st.markdown("**Limiting factors**")
                        for factor in result.get("limiting_factors", []):
                            st.write(f"- {factor}")
                    sensitivity = result.get("sensitivity")
                    if sensitivity:
                        rng = sensitivity.get("score_range", {})
                        label = "⚠️ Sensitive" if sensitivity.get("is_sensitive") else "✅ Stable"
                        st.divider()
                        st.markdown(
                            f"**Sensitivity ({sensitivity.get('iterations')} weight perturbations, ±20%):** {label} — "
                            f"recommendation held in {sensitivity.get('recommendation_stability', 0) * 100:.0f}% of runs; "
                            f"raw score varied {rng.get('min')}–{rng.get('max')} (std {rng.get('std')})."
                        )
                elif "comparison_focus" in result:
                    comparison = result["airports"]
                    st.markdown(f"**Comparison focus:** `{result['comparison_focus']}`")
                    congestion_rows = []
                    percentile_rows = []
                    for airport in comparison:
                        congestion = airport.get("congestion")
                        if congestion:
                            congestion_rows.append(
                                {"airport_code": airport["airport_code"], "peer_group": congestion["peer_group"], **congestion["raw"]}
                            )
                            for metric_name, metric_value in congestion["peer_percentiles"].items():
                                percentile_rows.append(
                                    {
                                        "airport_code": airport["airport_code"],
                                        "metric": metric_name.removesuffix("_percentile"),
                                        "peer_percentile": metric_value,
                                    }
                                )
                    if congestion_rows:
                        period = output.get("data_period", {})
                        st.caption(f"BTS On-Time trailing 12 reported months: {period.get('start')} – {period.get('end')}")
                        st.markdown("**Raw congestion values**")
                        st.dataframe(pd.DataFrame(congestion_rows), use_container_width=True, hide_index=True, height=220, key=f"compare_congestion_df_{gen}")
                        fig = px.bar(
                            pd.DataFrame(percentile_rows),
                            x="metric",
                            y="peer_percentile",
                            color="airport_code",
                            barmode="group",
                            title="Peer-relative congestion pressure (national percentile within hub category)",
                        )
                        st.divider()
                        st.plotly_chart(fig, use_container_width=True, height=420, key=f"compare_pct_chart_{gen}")
                    st.divider()
                    st.markdown("**Verified demand context**")
                    st.dataframe(
                        pd.DataFrame([{k: v for k, v in airport.items() if k != "congestion"} for airport in comparison]),
                        use_container_width=True,
                        hide_index=True,
                        height=220,
                        key=f"compare_airports_df_{gen}",
                    )
                elif "airports" in result:
                    airports = result["airports"]
                    for airport in airports:
                        st.markdown(f"### {airport.get('airport_code')} — {airport.get('airport_name', '')}")
                        metric_cards = []
                        lh = airport.get("metrics", {}).get("long_haul_departure_share")
                        if lh and lh.get("value") is not None:
                            metric_cards.append(
                                (
                                    f"Long-haul share ({lh['year']}, ≥{lh['threshold_miles']:,} mi)",
                                    f"{lh['value']:.2f}%",
                                    f"{lh['numerator_departures']:,} of {lh['denominator_departures']:,} passenger-service departures. {lh['definition']}",
                                )
                            )
                        intl = airport.get("metrics", {}).get("international_departure_share")
                        if intl and intl.get("value") is not None:
                            metric_cards.append(
                                (
                                    f"International share ({intl['year']})",
                                    f"{intl['value']:.2f}%",
                                    intl["definition"],
                                )
                            )
                        if metric_cards:
                            for column, (label, value, help_text) in zip(st.columns(max(len(metric_cards), 2)), metric_cards):
                                column.metric(label, value, help=help_text)
                        if airport.get("history"):
                            history = pd.DataFrame(airport["history"])
                            fig = px.line(history, x="year", y="enplanements", markers=True, title="Annual enplanements")
                            st.divider()
                            st.plotly_chart(fig, use_container_width=True, height=380, key=f"metrics_hist_{gen}_{airport.get('airport_code')}")
                        st.json(airport.get("metrics", airport), expanded=st.session_state.detail_level == "Analyst")
                        st.divider()
                else:
                    st.json(result, expanded=True)

            with tabs[1]:
                st.json(output, expanded=st.session_state.detail_level == "Analyst")

            with tabs[2]:
                if output.get("warnings"):
                    for warning in output["warnings"]:
                        st.warning(warning)
                if output.get("missing_data"):
                    st.markdown("**Missing data**")
                    for item in output["missing_data"]:
                        st.write(f"- {item}")
                if output.get("assumptions"):
                    st.markdown("**Assumptions**")
                    for item in output["assumptions"]:
                        st.write(f"- {item}")
                st.divider()
                st.dataframe(repo.sources(), use_container_width=True, hide_index=True, height=280, key=f"sources_df_{gen}")

            tool_name = tool_call["name"]
            follow_ups: list[str] = []
            if tool_name == "rank_airports" and result.get("ranking"):
                follow_ups = ["Compare the top two", "Simulate demand growth for the top airport"]
            elif tool_name == "diagnose_airport_opportunity" and result.get("pillars"):
                follow_ups = ["Why not runway expansion?", "Why was it recommended?"]
            elif tool_name == "simulate_investment_scenario" and result.get("baseline"):
                follow_ups = ["Explain the recommendation change"]
            elif tool_name == "find_underserved_markets" and result.get("markets"):
                follow_ups = ["Diagnose the top market airport"]
            if follow_ups:
                st.divider()
                st.markdown("**Follow-ups**")
                cols = st.columns(len(follow_ups))
                order = response.get("session_state", {}).get("last_ranking_order", [])
                for col, label in zip(cols, follow_ups):
                    if col.button(label, key=f"follow_{label}", use_container_width=True):
                        prompt = label
                        if label == "Simulate demand growth for the top airport" and order:
                            prompt = f"What if passenger demand at {order[0]} grows by 15%?"
                        if label == "Diagnose the top market airport" and result.get("markets"):
                            prompt = f"What is the unmet demand in {result['markets'][0]['market_anchor_airport']} and why?"
                        st.session_state.pending_prompt = prompt
                        st.rerun()

        if st.session_state.get("voice_bytes"):
            st.divider()
            st.audio(st.session_state.voice_bytes, format="audio/mp3")
            st.caption("AI-generated voice summary.")

        st.divider()
        with st.expander("🧪 Scenario Lab — deterministic methodology sandbox", expanded=False):
            st.caption("The values below are explicit analyst assumptions, not observed airport data. They demonstrate the scenario and Recommendation Type engines while nationwide capacity enrichment is pending.")
            preset = st.selectbox(
                "Baseline profile",
                ["Terminal and gate pressure", "Operational friction", "Tourism access gap", "International growth"],
            )
            presets = {
                "Terminal and gate pressure": dict(demand_momentum=88, terminal_pressure=90, gate_pressure=86, airfield_pressure=55, operational_friction=65, market_potential=82, tourism_access_gap=25, international_potential=70, external_demand=50, traffic_scale=80),
                "Operational friction": dict(demand_momentum=35, terminal_pressure=30, gate_pressure=25, airfield_pressure=88, operational_friction=92, market_potential=65, tourism_access_gap=25, international_potential=30, external_demand=30, traffic_scale=85),
                "Tourism access gap": dict(demand_momentum=58, terminal_pressure=25, gate_pressure=None, airfield_pressure=30, operational_friction=20, market_potential=72, tourism_access_gap=92, international_potential=25, external_demand=90, traffic_scale=20),
                "International growth": dict(demand_momentum=82, terminal_pressure=70, gate_pressure=68, airfield_pressure=55, operational_friction=60, market_potential=88, tourism_access_gap=25, international_potential=92, external_demand=55, traffic_scale=75),
            }
            base = presets[preset]
            c1, c2, c3 = st.columns(3)
            terminal_after = c1.slider("Scenario terminal pressure", 0, 100, int(base["terminal_pressure"]))
            gate_default = int(base["gate_pressure"] or 0)
            gate_after = c2.slider("Scenario gate pressure", 0, 100, gate_default)
            friction_after = c3.slider("Scenario operational friction", 0, 100, int(base["operational_friction"]))
            if st.button("Run deterministic scenario", type="primary", key="run_scenario_lab"):
                st.session_state["scenario_lab_runs"] = st.session_state.get("scenario_lab_runs", 0) + 1
                scenario_gen = st.session_state["scenario_lab_runs"]
                pillars = AirportPillars(airport_code="SCN", airport_name=preset, peer_group="methodology_sandbox", **base)
                changes = [
                    ScenarioChange(metric="terminal_pressure", operation="set", value=terminal_after),
                    ScenarioChange(metric="operational_friction", operation="set", value=friction_after),
                ]
                if base["gate_pressure"] is not None:
                    changes.append(ScenarioChange(metric="gate_pressure", operation="set", value=gate_after))
                scenario_result = simulate_pillar_scenario(
                    pillars,
                    ScenarioInput(airport_code="SCN", changes=changes, assumptions=["Manual methodology sandbox values"]),
                )
                b1, b2, b3 = st.columns(3)
                b1.metric("Baseline score", scenario_result.baseline.raw_opportunity_score)
                b2.metric("Scenario score", scenario_result.scenario.raw_opportunity_score, scenario_result.score_delta)
                b3.metric("Recommendation changed", "Yes" if scenario_result.recommendation_changed else "No")
                st.write(
                    f"**Before:** {scenario_result.baseline.recommendation.primary.value}  →  "
                    f"**After:** {scenario_result.scenario.recommendation.primary.value}"
                )
                rows = []
                for before in scenario_result.baseline.investment_scores:
                    after = next(x for x in scenario_result.scenario.investment_scores if x.investment_type == before.investment_type)
                    rows.append({"investment_type": before.investment_type.value, "baseline": before.score, "scenario": after.score})
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True, height=220, key=f"scenario_lab_df_{scenario_gen}")
                for item in scenario_result.assumption_log:
                    st.write(f"- {item}")
