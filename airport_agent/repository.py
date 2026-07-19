from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
import pandas as pd


class AirportRepository:
    def __init__(self, db_path: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parents[1]
        self.db_path = Path(db_path) if db_path else root / "data" / "airport_intelligence.duckdb"
        if not self.db_path.exists():
            raise FileNotFoundError(f"Database not found: {self.db_path}. Run scripts/build_snapshot.py first.")

    def _query(self, sql: str, params: list[Any] | None = None) -> pd.DataFrame:
        with duckdb.connect(str(self.db_path), read_only=True) as con:
            return con.execute(sql, params or []).df()

    def list_airports(
        self,
        *,
        region: str | None = None,
        state_codes: list[str] | None = None,
        airport_codes: list[str] | None = None,
    ) -> pd.DataFrame:
        clauses = ["commercial_service = TRUE"]
        params: list[Any] = []
        if region:
            clauses.append("lower(region) = lower(?)")
            params.append(region)
        if state_codes:
            placeholders = ",".join("?" for _ in state_codes)
            clauses.append(f"state_code IN ({placeholders})")
            params.extend([s.upper() for s in state_codes])
        if airport_codes:
            placeholders = ",".join("?" for _ in airport_codes)
            clauses.append(f"airport_code IN ({placeholders})")
            params.extend([c.upper() for c in airport_codes])
        return self._query(
            f"SELECT * FROM airports WHERE {' AND '.join(clauses)} ORDER BY airport_code",
            params,
        )

    def resolve_airport(self, mention: str) -> pd.DataFrame:
        text = mention.strip()
        code = text.upper()
        exact = self._query(
            """
            SELECT *,
                   CASE
                     WHEN upper(airport_code) = ? THEN 1.0
                     WHEN lower(airport_name) = lower(?) THEN 0.98
                     WHEN lower(city) = lower(?) THEN 0.90
                     WHEN lower(airport_name) LIKE '%' || lower(?) || '%' THEN 0.82
                     WHEN lower(city) LIKE '%' || lower(?) || '%' THEN 0.78
                     ELSE 0.0
                   END AS resolution_confidence
            FROM airports
            WHERE upper(airport_code) = ?
               OR lower(airport_name) = lower(?)
               OR lower(city) = lower(?)
               OR lower(airport_name) LIKE '%' || lower(?) || '%'
               OR lower(city) LIKE '%' || lower(?) || '%'
            ORDER BY resolution_confidence DESC, latest_data_year DESC
            LIMIT 10
            """,
            [code, text, text, text, text, code, text, text, text, text],
        )
        return exact

    def airport_profile(self, airport_code: str) -> dict[str, Any] | None:
        df = self._query(
            """
            SELECT a.*, f.enplanements_2022, f.enplanements_2023, f.enplanements_2024,
                   f.enplanements_2025, f.passenger_cagr_3y, f.passenger_growth_abs_3y,
                   f.passenger_growth_pct_3y, f.passenger_cagr_percentile,
                   f.passenger_abs_growth_percentile, f.traffic_scale_percentile,
                   f.demand_momentum_score, f.demand_confidence_score,
                   f.demand_evidence_adjusted_score, f.dataset_version
            FROM airports a
            LEFT JOIN airport_demand_features f USING (airport_code)
            WHERE upper(a.airport_code) = upper(?)
            """,
            [airport_code],
        )
        return None if df.empty else df.iloc[0].where(pd.notna(df.iloc[0]), None).to_dict()

    def enplanement_history(self, airport_code: str) -> pd.DataFrame:
        return self._query(
            """
            SELECT year, enplanements, national_rank, is_preliminary
            FROM annual_enplanements
            WHERE upper(airport_code) = upper(?)
            ORDER BY year
            """,
            [airport_code],
        )

    def rank_demand(
        self,
        *,
        region: str | None = None,
        state_codes: list[str] | None = None,
        airport_codes: list[str] | None = None,
        top_k: int = 10,
        minimum_confidence: float = 0,
    ) -> pd.DataFrame:
        clauses = ["demand_momentum_score IS NOT NULL", "demand_confidence_score >= ?"]
        params: list[Any] = [minimum_confidence]
        if region:
            clauses.append("lower(region) = lower(?)")
            params.append(region)
        if state_codes:
            placeholders = ",".join("?" for _ in state_codes)
            clauses.append(f"state_code IN ({placeholders})")
            params.extend([s.upper() for s in state_codes])
        if airport_codes:
            placeholders = ",".join("?" for _ in airport_codes)
            clauses.append(f"airport_code IN ({placeholders})")
            params.extend([c.upper() for c in airport_codes])
        params.append(int(top_k))
        return self._query(
            f"""
            SELECT airport_code, airport_name, city, state_code, region, hub_category,
                   traffic_scale_raw AS latest_enplanements,
                   passenger_cagr_3y, passenger_growth_abs_3y,
                   demand_momentum_score, demand_confidence_score,
                   demand_evidence_adjusted_score, dataset_version
            FROM airport_demand_features
            WHERE {' AND '.join(clauses)}
            ORDER BY demand_evidence_adjusted_score DESC NULLS LAST,
                     demand_momentum_score DESC NULLS LAST
            LIMIT ?
            """,
            params,
        )

    def _table_exists(self, table_name: str) -> bool:
        df = self._query(
            "SELECT 1 FROM information_schema.tables WHERE table_name = ?",
            [table_name],
        )
        return not df.empty

    def long_haul_share(
        self,
        airport_code: str,
        *,
        threshold_miles: int = 2500,
        year: int | None = None,
    ) -> dict[str, Any] | None:
        """Long-haul share of performed passenger-service departures from the T-100 layer.

        Returns None when the layer, airport or requested year has no passenger departures;
        callers must surface that as unavailable, never as zero.
        """
        if not self._table_exists("airport_route_annual"):
            return None
        years = self._query(
            """
            SELECT year, SUM(departures_passenger) AS departures
            FROM airport_route_annual
            WHERE upper(airport_code) = upper(?)
            GROUP BY year
            HAVING SUM(departures_passenger) > 0
            ORDER BY year
            """,
            [airport_code],
        )
        if years.empty:
            return None
        available_years = [int(y) for y in years["year"]]
        selected_year = int(year) if year is not None else available_years[-1]
        if selected_year not in available_years:
            return None
        row = self._query(
            """
            SELECT SUM(departures_passenger) AS denominator,
                   SUM(CASE WHEN distance_miles >= ? THEN departures_passenger ELSE 0 END) AS numerator,
                   MAX(dataset_version) AS dataset_version
            FROM airport_route_annual
            WHERE upper(airport_code) = upper(?) AND year = ?
            """,
            [float(threshold_miles), airport_code, selected_year],
        ).iloc[0]
        denominator = float(row["denominator"] or 0)
        if denominator <= 0:
            return None
        numerator = float(row["numerator"] or 0)
        return {
            "year": selected_year,
            "available_years": available_years,
            "threshold_miles": int(threshold_miles),
            "numerator_departures": int(round(numerator)),
            "denominator_departures": int(round(denominator)),
            "share_pct": round(100.0 * numerator / denominator, 2),
            "basis": "Performed passenger-service departures (BTS T-100 classes F and L with seats); all-cargo segments excluded.",
            "dataset_version": row["dataset_version"],
        }

    def pillar_features(
        self,
        *,
        region: str | None = None,
        state_codes: list[str] | None = None,
        airport_codes: list[str] | None = None,
    ) -> pd.DataFrame:
        """Precomputed pillar scores joined with airport identity. Empty when the layer is absent.

        Percentiles/pillars were computed nationally at build time; region/state filters here
        only select which already-normalized airports are returned.
        """
        if not self._table_exists("airport_pillars"):
            return pd.DataFrame()
        clauses = ["a.commercial_service = TRUE"]
        params: list[Any] = []
        if region:
            clauses.append("lower(a.region) = lower(?)")
            params.append(region)
        if state_codes:
            placeholders = ",".join("?" for _ in state_codes)
            clauses.append(f"a.state_code IN ({placeholders})")
            params.extend([s.upper() for s in state_codes])
        if airport_codes:
            placeholders = ",".join("?" for _ in airport_codes)
            clauses.append(f"p.airport_code IN ({placeholders})")
            params.extend([c.upper() for c in airport_codes])
        return self._query(
            f"""
            SELECT p.*, a.airport_name, a.city, a.state_code, a.region, a.hub_category
            FROM airport_pillars p
            JOIN airports a USING (airport_code)
            WHERE {' AND '.join(clauses)}
            ORDER BY p.airport_code
            """,
            params,
        )

    def kpi_scores(self) -> pd.DataFrame:
        """Packaged KPI raw values and percentile scores joined with hub category (peer group)."""
        if not self._table_exists("airport_kpi_scores"):
            return pd.DataFrame()
        return self._query(
            """
            SELECT k.*, a.hub_category
            FROM airport_kpi_scores k
            JOIN airports a USING (airport_code)
            ORDER BY k.airport_code
            """
        )

    def demand_features(self) -> pd.DataFrame:
        return self._query(
            """
            SELECT f.airport_code, f.passenger_cagr_3y, f.passenger_growth_abs_3y, f.traffic_scale_raw, a.hub_category
            FROM airport_demand_features f
            JOIN airports a USING (airport_code)
            """
        )

    def congestion_table(self) -> pd.DataFrame:
        if not self._table_exists("airport_congestion_ttm"):
            return pd.DataFrame()
        return self._query("SELECT * FROM airport_congestion_ttm ORDER BY airport_code")

    def airport_location(self, airport_code: str) -> dict[str, float] | None:
        if not self._table_exists("airport_locations"):
            return None
        df = self._query(
            "SELECT lat, lon FROM airport_locations WHERE upper(airport_code) = upper(?)",
            [airport_code],
        )
        if df.empty:
            return None
        return {"lat": float(df.iloc[0]["lat"]), "lon": float(df.iloc[0]["lon"])}

    def tourism_profile(self, airport_code: str) -> dict[str, Any] | None:
        if not self._table_exists("airport_tourism"):
            return None
        df = self._query(
            "SELECT * FROM airport_tourism WHERE upper(airport_code) = upper(?)",
            [airport_code],
        )
        if df.empty:
            return None
        return df.iloc[0].where(pd.notna(df.iloc[0]), None).to_dict()

    def catchment_profile(self, airport_code: str) -> dict[str, Any] | None:
        """Estimated 50 km catchment aggregates (county-centroid approximation), or None."""
        if not self._table_exists("airport_catchment"):
            return None
        df = self._query(
            "SELECT * FROM airport_catchment WHERE upper(airport_code) = upper(?)",
            [airport_code],
        )
        if df.empty:
            return None
        return df.iloc[0].where(pd.notna(df.iloc[0]), None).to_dict()

    def congestion_profile(self, airport_code: str) -> dict[str, Any] | None:
        """Trailing-12-month congestion metrics from the BTS On-Time layer, or None when unavailable."""
        if not self._table_exists("airport_congestion_ttm"):
            return None
        df = self._query(
            "SELECT * FROM airport_congestion_ttm WHERE upper(airport_code) = upper(?)",
            [airport_code],
        )
        if df.empty:
            return None
        return df.iloc[0].where(pd.notna(df.iloc[0]), None).to_dict()

    def runway_profile(self, airport_code: str) -> dict[str, Any] | None:
        """Runway inventory summary from the FAA NASR layer, or None when unavailable."""
        if not self._table_exists("airport_runway_summary"):
            return None
        summary = self._query(
            "SELECT * FROM airport_runway_summary WHERE upper(airport_code) = upper(?)",
            [airport_code],
        )
        if summary.empty:
            return None
        profile = summary.iloc[0].where(pd.notna(summary.iloc[0]), None).to_dict()
        runways = self._query(
            """
            SELECT rwy_id, length_ft, width_ft, surface_type
            FROM airport_runways
            WHERE upper(airport_code) = upper(?)
            ORDER BY length_ft DESC NULLS LAST
            """,
            [airport_code],
        )
        profile["runways"] = runways.to_dict("records")
        return profile

    def traffic_profile(self, airport_code: str) -> pd.DataFrame:
        if not self._table_exists("airport_traffic_annual"):
            return pd.DataFrame()
        return self._query(
            """
            SELECT * FROM airport_traffic_annual
            WHERE upper(airport_code) = upper(?)
            ORDER BY year
            """,
            [airport_code],
        )

    def sources(self) -> pd.DataFrame:
        return self._query("SELECT * FROM data_sources ORDER BY source_name")
