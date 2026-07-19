"""Structured session state — the business source of truth for conversational follow-ups.

Chat history alone is not authoritative; this object records the last ranking order, the last
diagnosis, the last scenario changes and the active analysis id so references like "compare the
top two" or "apply the same scenario to BOS" resolve deterministically.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SessionState:
    last_analysis_id: str | None = None
    last_analysis_type: str | None = None
    active_airports: list[str] = field(default_factory=list)
    last_ranking_id: str | None = None
    last_ranking_order: list[str] = field(default_factory=list)
    last_diagnosis_id: str | None = None
    last_diagnosis_airport: str | None = None
    last_scenario_airport: str | None = None
    last_scenario_changes: list[dict[str, Any]] = field(default_factory=list)

    def reset(self) -> None:
        self.__dict__.update(SessionState().__dict__)

    def update_from(self, name: str, output: dict[str, Any]) -> None:
        if not isinstance(output, dict):
            return
        analysis_id = output.get("analysis_id")
        result = output.get("result", {})
        if analysis_id:
            self.last_analysis_id = analysis_id
            self.last_analysis_type = name
        if name == "rank_airports":
            order = [row.get("airport_code") for row in result.get("ranking", []) if row.get("airport_code")]
            if order:
                self.last_ranking_id = analysis_id
                self.last_ranking_order = order
                self.active_airports = order
        elif name == "diagnose_airport_opportunity" and result.get("airport_code"):
            self.last_diagnosis_id = analysis_id
            self.last_diagnosis_airport = result["airport_code"]
            self.active_airports = [result["airport_code"]]
        elif name == "simulate_investment_scenario" and result.get("airport_code"):
            self.last_scenario_airport = result["airport_code"]
            if result.get("changes"):
                self.last_scenario_changes = result["changes"]
        elif name == "compare_airports":
            codes = [a.get("airport_code") for a in result.get("airports", []) if a.get("airport_code")]
            if codes:
                self.active_airports = codes

    def snapshot(self) -> dict[str, Any]:
        return {
            "last_analysis_id": self.last_analysis_id,
            "last_analysis_type": self.last_analysis_type,
            "active_airports": self.active_airports,
            "last_ranking_order": self.last_ranking_order,
            "last_diagnosis_airport": self.last_diagnosis_airport,
            "last_scenario_airport": self.last_scenario_airport,
        }
