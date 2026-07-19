from __future__ import annotations

import json
import math
import re
import sys
import zipfile
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
RAW = ROOT / "data" / "raw" / "faa"
RAW_T100 = ROOT / "data" / "raw" / "bts" / "t100"
CURATED = ROOT / "data" / "curated"
DB_PATH = ROOT / "data" / "airport_intelligence.duckdb"

RAW_ONTIME = ROOT / "data" / "raw" / "bts" / "on_time"
ONTIME_REQUIRED_MONTHS = 12
ONTIME_USECOLS = [
    "Year",
    "Month",
    "Origin",
    "DepDel15",
    "DepDelayMinutes",
    "TaxiOut",
    "Cancelled",
    "Diverted",
    "CarrierDelay",
    "WeatherDelay",
    "NASDelay",
    "SecurityDelay",
    "LateAircraftDelay",
]

RAW_NASR = ROOT / "data" / "raw" / "faa_nasr" / "nasr_apt_csv.zip"
RAW_CENSUS_BEA = ROOT / "data" / "raw" / "census_bea"
CATCHMENT_RADIUS_KM = 50.0
CATCHMENT_DATASET_VERSION = "census-bea-catchment-50km-2026-07-v1"
RAW_TOURISM = ROOT / "data" / "raw" / "tourism"
TOURISM_RADIUS_KM = 100.0
TOURISM_DATASET_VERSION = "tourism-nps-cbp-osm-ski-2026-07-v2"
RAW_OSM_SKI = ROOT / "data" / "raw" / "osm_ski"
# Ski areas/lifts use the same 100 km radius as NPS park attribution, for consistency.
SKI_RADIUS_KM = TOURISM_RADIUS_KM

T100_YEARS = (2022, 2023, 2024, 2025)
T100_DATASET_VERSION = "bts-t100-segment-2022-2025-v1"
# BTS T-100 service classes: F scheduled, L non-scheduled civilian passenger service;
# G and P are all-cargo and are excluded from passenger-departure denominators.
T100_PASSENGER_CLASSES = {"F", "L"}
T100_REQUIRED_COLUMNS = {
    "YEAR",
    "MONTH",
    "ORIGIN",
    "ORIGIN_COUNTRY",
    "DEST",
    "DEST_COUNTRY",
    "DISTANCE",
    "DEPARTURES_PERFORMED",
    "SEATS",
    "PASSENGERS",
    "CLASS",
}

FILES = {
    2022: RAW / "faa_2022.xlsx",
    2023: RAW / "faa_2023.xlsx",
    2024: RAW / "faa_2024.xlsx",
    2025: RAW / "faa_2025_prelim.xlsx",
}

HUB_MAP = {
    "L": "large_hub",
    "M": "medium_hub",
    "S": "small_hub",
    "N": "nonhub_primary",
}
SERVICE_MAP = {"P": "primary", "CS": "nonprimary_commercial_service"}

REGIONS = {
    "New England": {"CT", "ME", "MA", "NH", "RI", "VT"},
    "Mid-Atlantic": {"NY", "NJ", "PA", "DE", "MD", "DC"},
    "Southeast": {"VA", "WV", "NC", "SC", "GA", "FL", "KY", "TN", "AL", "MS", "AR", "LA"},
    "Midwest": {"OH", "MI", "IN", "IL", "WI", "MN", "IA", "MO", "ND", "SD", "NE", "KS"},
    "Southwest": {"TX", "OK", "NM", "AZ"},
    "Mountain West": {"CO", "UT", "NV", "ID", "MT", "WY"},
    "Pacific": {"CA", "OR", "WA", "AK", "HI"},
}


def state_region(state: str | None) -> str:
    if not state:
        return "Other US"
    for region, states in REGIONS.items():
        if state in states:
            return region
    return "US Territories / Other"


def clean_sheet(path: Path, year: int) -> pd.DataFrame:
    df = pd.read_excel(path)
    current_col = next(c for c in df.columns if re.fullmatch(rf"CY\s*{str(year)[-2:]} Enplanements", str(c)))
    df = df.rename(
        columns={
            "Locid": "airport_code",
            "ST": "state_code",
            "City": "city",
            "Airport Name": "airport_name",
            "Hub": "hub_code",
            "S/L": "service_level_code",
            "Rank": "national_rank",
            current_col: "enplanements",
        }
    )
    df["airport_code"] = df["airport_code"].astype("string").str.strip().str.upper()
    df = df[df["airport_code"].str.fullmatch(r"[A-Z0-9]{2,5}", na=False)].copy()
    df["enplanements"] = pd.to_numeric(df["enplanements"], errors="coerce")
    df = df[df["enplanements"].notna() & (df["enplanements"] >= 0)].copy()
    df["year"] = year
    df["is_preliminary"] = year == 2025
    df["hub_category"] = df["hub_code"].map(HUB_MAP).fillna("nonprimary_commercial_service")
    df["service_level"] = df["service_level_code"].map(SERVICE_MAP).fillna("commercial_service")
    df["region"] = df["state_code"].map(state_region)
    return df[
        [
            "airport_code",
            "airport_name",
            "city",
            "state_code",
            "region",
            "hub_category",
            "service_level",
            "year",
            "enplanements",
            "national_rank",
            "is_preliminary",
        ]
    ]


def load_t100_year(path: Path, year: int) -> pd.DataFrame:
    with zipfile.ZipFile(path) as archive:
        df = pd.read_csv(archive.open("T_T100_SEGMENT_ALL_CARRIER.csv"))
    missing_columns = T100_REQUIRED_COLUMNS - set(df.columns)
    if missing_columns:
        raise ValueError(f"T-100 {year}: missing required columns {sorted(missing_columns)}")
    if set(df["YEAR"].unique()) != {year}:
        raise ValueError(f"T-100 {year}: file contains unexpected years {sorted(df['YEAR'].unique())}")
    months = set(df["MONTH"].unique())
    if months != set(range(1, 13)):
        raise ValueError(f"T-100 {year}: expected 12 months, found {sorted(months)}")
    for column in ("DISTANCE", "DEPARTURES_PERFORMED", "SEATS", "PASSENGERS"):
        if (pd.to_numeric(df[column], errors="coerce") < 0).any():
            raise ValueError(f"T-100 {year}: negative values in {column}")
    return df


def build_t100_tables() -> tuple[pd.DataFrame, pd.DataFrame] | None:
    files = {year: RAW_T100 / f"t100_segment_all_carrier_{year}.zip" for year in T100_YEARS}
    missing_files = [str(path) for path in files.values() if not path.exists()]
    if missing_files:
        print("T-100 layer skipped; missing raw files (run scripts/fetch_bts_t100.py):")
        for item in missing_files:
            print(f"  - {item}")
        return None

    seg = pd.concat([load_t100_year(path, year) for year, path in files.items()], ignore_index=True)
    seg = seg[(seg["DEPARTURES_PERFORMED"] > 0) & seg["ORIGIN"].notna() & seg["DEST"].notna()].copy()
    seg["ORIGIN"] = seg["ORIGIN"].astype("string").str.strip().str.upper()
    seg["DEST"] = seg["DEST"].astype("string").str.strip().str.upper()
    passenger = seg["CLASS"].isin(T100_PASSENGER_CLASSES) & (seg["SEATS"] > 0)
    seg["departures_passenger"] = np.where(passenger, seg["DEPARTURES_PERFORMED"], 0.0)
    seg["seats_passenger"] = np.where(passenger, seg["SEATS"], 0.0)
    seg["passengers_passenger"] = np.where(passenger, seg["PASSENGERS"], 0.0)

    routes = (
        seg.groupby(["ORIGIN", "DEST", "DEST_COUNTRY", "YEAR"], as_index=False)
        .agg(
            distance_miles=("DISTANCE", "median"),
            departures_total=("DEPARTURES_PERFORMED", "sum"),
            departures_passenger=("departures_passenger", "sum"),
            seats_passenger=("seats_passenger", "sum"),
            passengers_passenger=("passengers_passenger", "sum"),
        )
        .rename(columns={"ORIGIN": "airport_code", "DEST": "dest_code", "DEST_COUNTRY": "dest_country", "YEAR": "year"})
    )
    routes["is_international"] = routes["dest_country"] != "US"
    routes["dataset_version"] = T100_DATASET_VERSION

    passenger_routes = routes[routes["departures_passenger"] > 0]
    traffic = routes.groupby(["airport_code", "year"], as_index=False).agg(
        departures_total=("departures_total", "sum"),
        departures_passenger=("departures_passenger", "sum"),
        seats_passenger=("seats_passenger", "sum"),
        passengers_passenger=("passengers_passenger", "sum"),
    )
    intl = (
        passenger_routes[passenger_routes["is_international"]]
        .groupby(["airport_code", "year"], as_index=False)
        .agg(intl_departures_passenger=("departures_passenger", "sum"))
    )
    destinations = (
        passenger_routes.groupby(["airport_code", "year"], as_index=False)
        .agg(destinations_passenger=("dest_code", "nunique"))
    )
    traffic = traffic.merge(intl, on=["airport_code", "year"], how="left")
    traffic = traffic.merge(destinations, on=["airport_code", "year"], how="left")
    traffic["intl_departures_passenger"] = traffic["intl_departures_passenger"].fillna(0.0)
    traffic["destinations_passenger"] = traffic["destinations_passenger"].fillna(0).astype(int)
    traffic["intl_departure_share_pct"] = np.where(
        traffic["departures_passenger"] > 0,
        (100.0 * traffic["intl_departures_passenger"] / traffic["departures_passenger"]).round(2),
        np.nan,
    )
    traffic["dataset_version"] = T100_DATASET_VERSION
    return routes, traffic


def load_ontime_month(path: Path) -> pd.DataFrame:
    """Aggregate one monthly BTS On-Time file to per-origin-airport sums."""
    with zipfile.ZipFile(path) as archive:
        csv_members = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(csv_members) != 1:
            raise ValueError(f"On-Time {path.name}: expected one CSV member, found {csv_members}")
        df = pd.read_csv(archive.open(csv_members[0]), usecols=ONTIME_USECOLS, low_memory=False)
    if df["Year"].nunique() != 1 or df["Month"].nunique() != 1:
        raise ValueError(f"On-Time {path.name}: file mixes multiple months")
    cause_minutes = df[["CarrierDelay", "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"]].fillna(0.0)
    df = df.assign(
        departed=df["DepDel15"].notna(),
        delayed_15=df["DepDel15"].fillna(0.0),
        dep_delay_minutes=df["DepDelayMinutes"].where(df["DepDel15"].notna(), 0.0).fillna(0.0),
        taxi_out_minutes=df["TaxiOut"].fillna(0.0),
        taxi_out_reported=df["TaxiOut"].notna(),
        nas_delay_minutes=cause_minutes["NASDelay"],
        cause_delay_minutes=cause_minutes.sum(axis=1),
    )
    grouped = df.groupby("Origin", as_index=False).agg(
        flights_scheduled=("Origin", "size"),
        departures=("departed", "sum"),
        delayed_15=("delayed_15", "sum"),
        dep_delay_minutes=("dep_delay_minutes", "sum"),
        taxi_out_minutes=("taxi_out_minutes", "sum"),
        taxi_out_reported=("taxi_out_reported", "sum"),
        cancelled=("Cancelled", "sum"),
        diverted=("Diverted", "sum"),
        nas_delay_minutes=("nas_delay_minutes", "sum"),
        cause_delay_minutes=("cause_delay_minutes", "sum"),
    )
    grouped.insert(0, "airport_code", grouped.pop("Origin").astype("string").str.strip().str.upper())
    grouped.insert(1, "year", int(df["Year"].iloc[0]))
    grouped.insert(2, "month", int(df["Month"].iloc[0]))
    return grouped


def build_ontime_tables(airports: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, str, str, str] | None:
    files = sorted(RAW_ONTIME.glob("on_time_*.zip"))
    if len(files) < ONTIME_REQUIRED_MONTHS:
        print(
            f"On-Time layer skipped; found {len(files)} monthly files under {RAW_ONTIME}, "
            f"need {ONTIME_REQUIRED_MONTHS} (run scripts/fetch_bts_ontime.py)."
        )
        return None
    monthly = pd.concat([load_ontime_month(path) for path in files], ignore_index=True)
    months = sorted(set(zip(monthly["year"], monthly["month"])))
    latest_12 = months[-ONTIME_REQUIRED_MONTHS:]
    expected = set(latest_12)
    running = latest_12[0]
    for _ in range(ONTIME_REQUIRED_MONTHS - 1):
        year, month = running
        running = (year, month + 1) if month < 12 else (year + 1, 1)
        if running not in expected:
            raise ValueError(f"On-Time months are not consecutive: {latest_12}")
    monthly = monthly[monthly[["year", "month"]].apply(tuple, axis=1).isin(expected)].copy()

    ttm = monthly.groupby("airport_code", as_index=False).agg(
        months_covered=("month", "size"),
        flights_scheduled=("flights_scheduled", "sum"),
        departures=("departures", "sum"),
        delayed_15=("delayed_15", "sum"),
        dep_delay_minutes=("dep_delay_minutes", "sum"),
        taxi_out_minutes=("taxi_out_minutes", "sum"),
        taxi_out_reported=("taxi_out_reported", "sum"),
        cancelled=("cancelled", "sum"),
        diverted=("diverted", "sum"),
        nas_delay_minutes=("nas_delay_minutes", "sum"),
        cause_delay_minutes=("cause_delay_minutes", "sum"),
    )
    ttm["delayed_flight_rate_pct"] = np.where(ttm["departures"] > 0, (100.0 * ttm["delayed_15"] / ttm["departures"]).round(2), np.nan)
    ttm["avg_departure_delay_min"] = np.where(ttm["departures"] > 0, (ttm["dep_delay_minutes"] / ttm["departures"]).round(2), np.nan)
    ttm["avg_taxi_out_min"] = np.where(ttm["taxi_out_reported"] > 0, (ttm["taxi_out_minutes"] / ttm["taxi_out_reported"]).round(2), np.nan)
    ttm["cancellation_rate_pct"] = np.where(ttm["flights_scheduled"] > 0, (100.0 * ttm["cancelled"] / ttm["flights_scheduled"]).round(2), np.nan)
    ttm["diversion_rate_pct"] = np.where(ttm["flights_scheduled"] > 0, (100.0 * ttm["diverted"] / ttm["flights_scheduled"]).round(2), np.nan)
    ttm["nas_delay_share_pct"] = np.where(ttm["cause_delay_minutes"] > 0, (100.0 * ttm["nas_delay_minutes"] / ttm["cause_delay_minutes"]).round(2), np.nan)

    ttm = ttm.merge(airports[["airport_code", "hub_category"]], on="airport_code", how="inner")
    # National peer-group percentiles (higher raw value = higher congestion pressure).
    for metric, column in {
        "delayed_flight_rate_pct": "delayed_rate_percentile",
        "avg_departure_delay_min": "avg_delay_percentile",
        "avg_taxi_out_min": "taxi_out_percentile",
        "cancellation_rate_pct": "cancellation_percentile",
        "diversion_rate_pct": "diversion_percentile",
        "nas_delay_share_pct": "nas_share_percentile",
    }.items():
        ttm[column] = ttm.groupby("hub_category", dropna=False)[metric].transform(percentile).round(2)

    (start_year, start_month), (end_year, end_month) = latest_12[0], latest_12[-1]
    period_start = f"{start_year:04d}-{start_month:02d}-01"
    end_day = pd.Period(f"{end_year:04d}-{end_month:02d}").days_in_month
    period_end = f"{end_year:04d}-{end_month:02d}-{end_day:02d}"
    dataset_version = f"bts-ontime-{start_year:04d}{start_month:02d}-{end_year:04d}{end_month:02d}-v1"
    ttm["period_start"] = period_start
    ttm["period_end"] = period_end
    ttm["dataset_version"] = dataset_version
    monthly["dataset_version"] = dataset_version
    return monthly, ttm, period_start, period_end, dataset_version


def summarize_runways(runways: pd.DataFrame, *, effective_date: str, dataset_version: str) -> pd.DataFrame:
    """Per-airport runway summary. Water lanes (runway id containing 'W') are counted separately."""
    runways = runways.copy()
    runways["is_water"] = runways["rwy_id"].astype("string").str.upper().str.contains("W", na=False)
    land = runways[~runways["is_water"]]
    summary = (
        runways.groupby("airport_code", as_index=False)
        .agg(total_runway_records=("rwy_id", "size"), water_runway_count=("is_water", "sum"))
        .merge(
            land.groupby("airport_code", as_index=False).agg(
                runway_count=("rwy_id", "size"),
                longest_runway_ft=("length_ft", "max"),
            ),
            on="airport_code",
            how="left",
        )
    )
    summary["runway_count"] = summary["runway_count"].fillna(0).astype(int)
    summary["water_runway_count"] = summary["water_runway_count"].astype(int)
    summary["effective_date"] = effective_date
    summary["dataset_version"] = dataset_version
    return summary


def build_nasr_tables(airports: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, str, str] | None:
    if not RAW_NASR.exists():
        print(f"NASR layer skipped; missing {RAW_NASR} (run scripts/fetch_faa_nasr.py).")
        return None
    manifest_path = RAW_NASR.with_suffix(".meta.json")
    if not manifest_path.exists():
        raise ValueError(f"NASR manifest missing: {manifest_path}; re-run scripts/fetch_faa_nasr.py")
    effective_date = json.loads(manifest_path.read_text())["effective_date"]
    with zipfile.ZipFile(RAW_NASR) as archive:
        base = pd.read_csv(archive.open("APT_BASE.csv"), usecols=["ARPT_ID", "SITE_TYPE_CODE", "ARPT_STATUS"], low_memory=False)
        rwy = pd.read_csv(
            archive.open("APT_RWY.csv"),
            usecols=["ARPT_ID", "SITE_TYPE_CODE", "RWY_ID", "RWY_LEN", "RWY_WIDTH", "SURFACE_TYPE_CODE"],
            low_memory=False,
        )
    operational_airports = set(
        base[(base["SITE_TYPE_CODE"] == "A") & (base["ARPT_STATUS"] == "O")]["ARPT_ID"].astype("string").str.strip().str.upper()
    )
    rwy["airport_code"] = rwy["ARPT_ID"].astype("string").str.strip().str.upper()
    universe = set(airports["airport_code"])
    rwy = rwy[(rwy["SITE_TYPE_CODE"] == "A") & rwy["airport_code"].isin(operational_airports & universe)].copy()
    if rwy.empty:
        raise ValueError("NASR runway extraction produced no rows for the packaged airport universe")
    rwy = rwy.rename(columns={"RWY_ID": "rwy_id", "RWY_LEN": "length_ft", "RWY_WIDTH": "width_ft", "SURFACE_TYPE_CODE": "surface_type"})
    # NASR marks closed/decommissioned runways with an 'X' suffix (e.g. '20X'); they carry zero length.
    closed = rwy["rwy_id"].astype("string").str.upper().str.contains("X", na=False)
    rwy = rwy[~closed]
    if (pd.to_numeric(rwy["length_ft"], errors="coerce") <= 0).any():
        raise ValueError("NASR runway lengths contain non-positive values after excluding closed runways")
    dataset_version = f"faa-nasr-apt-{effective_date}-v1"
    runways = rwy[["airport_code", "rwy_id", "length_ft", "width_ft", "surface_type"]].copy()
    runways["effective_date"] = effective_date
    runways["dataset_version"] = dataset_version
    summary = summarize_runways(runways, effective_date=effective_date, dataset_version=dataset_version)
    return runways, summary, effective_date, dataset_version


def _haversine_km(lat1: float, lon1: float, lat2: np.ndarray, lon2: np.ndarray) -> np.ndarray:
    radius_earth_km = 6371.0088
    p1, p2 = math.radians(lat1), np.radians(lat2)
    dphi = np.radians(lat2 - lat1)
    dlambda = np.radians(lon2 - lon1)
    a = np.sin(dphi / 2.0) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dlambda / 2.0) ** 2
    return 2.0 * radius_earth_km * np.arcsin(np.sqrt(a))


FALLBACK_MAX_KM = 300.0


def aggregate_catchments(coords: pd.DataFrame, counties: pd.DataFrame, *, radius_km: float = CATCHMENT_RADIUS_KM) -> pd.DataFrame:
    """Aggregate county evidence into per-airport catchments.

    Counties whose internal point lies within radius_km are included; an airport with no county
    inside the radius falls back to its nearest county within FALLBACK_MAX_KM and is flagged
    (`nearest_county_fallback`). Beyond that (e.g. territories absent from the county reference)
    the catchment is unavailable rather than borrowed from a distant mainland county.
    County-centroid membership is itself an approximation and all outputs are labeled estimated.
    """
    county_lat = counties["lat"].to_numpy(dtype=float)
    county_lon = counties["lon"].to_numpy(dtype=float)
    rows = []
    for airport in coords.itertuples(index=False):
        distances = _haversine_km(airport.lat, airport.lon, county_lat, county_lon)
        mask = distances <= radius_km
        method = "counties_within_50km"
        if not mask.any():
            nearest = float(distances.min())
            if nearest > FALLBACK_MAX_KM:
                rows.append(
                    {
                        "airport_code": airport.airport_code,
                        "counties_included": 0,
                        "catchment_method": "no_county_reference_in_range",
                        "catchment_population_2025": None,
                        "population_growth_3y_pct": None,
                        "population_growth_abs_3y": None,
                        "catchment_real_gdp_2024_k": None,
                        "real_gdp_growth_3y_pct": None,
                        "income_per_capita_2024": None,
                        "hotels_2020": None,
                        "hotels_2023": None,
                        "hotel_growth_3y_pct": None,
                    }
                )
                continue
            mask = distances == distances.min()
            method = "nearest_county_fallback"
        subset = counties.loc[mask]
        pop_latest = subset["pop_2025"].sum(min_count=1)
        pop_start = subset["pop_2022"].sum(min_count=1)
        gdp_latest = subset["real_gdp_2024"].sum(min_count=1)
        gdp_start = subset["real_gdp_2021"].sum(min_count=1)
        weights = subset["pop_2024"].where(subset["pcpi_2024"].notna())
        weighted_income = (
            (subset["pcpi_2024"] * weights).sum(min_count=1) / weights.sum(min_count=1)
            if weights.notna().any()
            else np.nan
        )
        hotels_start = subset["hotels_2020"].sum(min_count=1) if "hotels_2020" in subset else np.nan
        hotels_latest = subset["hotels_2023"].sum(min_count=1) if "hotels_2023" in subset else np.nan
        hotel_growth = np.nan
        if pd.notna(hotels_start) and hotels_start > 0 and pd.notna(hotels_latest):
            hotel_growth = (hotels_latest / hotels_start) ** (1 / 3) - 1
        pop_growth = np.nan
        if pd.notna(pop_start) and pop_start > 0 and pd.notna(pop_latest):
            pop_growth = (pop_latest / pop_start) ** (1 / 3) - 1
        gdp_growth = np.nan
        if pd.notna(gdp_start) and gdp_start > 0 and pd.notna(gdp_latest):
            gdp_growth = (gdp_latest / gdp_start) ** (1 / 3) - 1
        rows.append(
            {
                "airport_code": airport.airport_code,
                "counties_included": int(mask.sum()),
                "catchment_method": method,
                "catchment_population_2025": None if pd.isna(pop_latest) else float(pop_latest),
                "population_growth_3y_pct": None if pd.isna(pop_growth) else float(pop_growth),
                "population_growth_abs_3y": None if pd.isna(pop_latest) or pd.isna(pop_start) else float(pop_latest - pop_start),
                "catchment_real_gdp_2024_k": None if pd.isna(gdp_latest) else float(gdp_latest),
                "real_gdp_growth_3y_pct": None if pd.isna(gdp_growth) else float(gdp_growth),
                "income_per_capita_2024": None if pd.isna(weighted_income) else float(weighted_income),
                "hotels_2020": None if pd.isna(hotels_start) else float(hotels_start),
                "hotels_2023": None if pd.isna(hotels_latest) else float(hotels_latest),
                "hotel_growth_3y_pct": None if pd.isna(hotel_growth) else float(hotel_growth),
            }
        )
    result = pd.DataFrame(rows)
    result["radius_km"] = radius_km
    result["dataset_version"] = CATCHMENT_DATASET_VERSION
    return result


def airport_coordinates(airports: pd.DataFrame) -> pd.DataFrame:
    """Airport lat/lon for the packaged universe, from the NASR APT base file."""
    with zipfile.ZipFile(RAW_NASR) as archive:
        base = pd.read_csv(
            archive.open("APT_BASE.csv"),
            usecols=["ARPT_ID", "SITE_TYPE_CODE", "ARPT_STATUS", "LAT_DECIMAL", "LONG_DECIMAL"],
            low_memory=False,
        )
    base["airport_code"] = base["ARPT_ID"].astype("string").str.strip().str.upper()
    return (
        base[(base["SITE_TYPE_CODE"] == "A") & (base["ARPT_STATUS"] == "O") & base["airport_code"].isin(set(airports["airport_code"]))]
        .dropna(subset=["LAT_DECIMAL", "LONG_DECIMAL"])
        .drop_duplicates("airport_code")
        .rename(columns={"LAT_DECIMAL": "lat", "LONG_DECIMAL": "lon"})[["airport_code", "lat", "lon"]]
    )


def _osm_element_latlon(element: dict) -> tuple[float, float] | None:
    """Nodes carry lat/lon directly; ways/relations carry it under 'center' (Overpass 'out center')."""
    if "lat" in element and "lon" in element:
        return float(element["lat"]), float(element["lon"])
    center = element.get("center")
    if center and "lat" in center and "lon" in center:
        return float(center["lat"]), float(center["lon"])
    return None


def load_osm_ski() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    """OSM/Overpass ski-area and aerialway-lift locations (community-maintained, lower confidence).

    Returns (ski_areas, lifts), each None if the raw files are absent so callers can distinguish
    "layer not ingested" (unavailable) from "ingested but nothing nearby" (a real zero).
    """
    areas_path = RAW_OSM_SKI / "osm_ski_areas.json"
    lifts_path = RAW_OSM_SKI / "osm_aerialways.json"
    if not areas_path.exists() or not lifts_path.exists():
        print("OSM ski layer skipped; missing raw files (run scripts/fetch_osm_ski.py).")
        return None, None

    areas_raw = json.loads(areas_path.read_text(encoding="utf-8"))["elements"]
    area_rows = []
    for element in areas_raw:
        latlon = _osm_element_latlon(element)
        if latlon is None:
            continue
        area_rows.append({"osm_id": f"{element['type']}/{element['id']}", "name": element["tags"].get("name"), "lat": latlon[0], "lon": latlon[1]})
    ski_areas = pd.DataFrame(area_rows).drop_duplicates("osm_id")
    if len(ski_areas) < 50:
        raise ValueError(f"OSM ski-area table looks incomplete: {len(ski_areas)} rows")

    lifts_raw = json.loads(lifts_path.read_text(encoding="utf-8"))["elements"]
    lift_rows = []
    for element in lifts_raw:
        latlon = _osm_element_latlon(element)
        if latlon is None:
            continue
        lift_rows.append({"osm_id": f"{element['type']}/{element['id']}", "aerialway": element["tags"].get("aerialway"), "lat": latlon[0], "lon": latlon[1]})
    lifts = pd.DataFrame(lift_rows).drop_duplicates("osm_id")
    if len(lifts) < 500:
        raise ValueError(f"OSM aerialway table looks incomplete: {len(lifts)} rows")
    return ski_areas, lifts


def build_tourism_tables(
    airports: pd.DataFrame,
    traffic: pd.DataFrame,
    ski_areas: pd.DataFrame | None = None,
    lifts: pd.DataFrame | None = None,
) -> pd.DataFrame | None:
    """Per-airport tourism access evidence: NPS visits within 100 km and nearest medium/large hub."""
    visitation_path = RAW_TOURISM / "nps_visitation.json"
    centroid_path = RAW_TOURISM / "nps_unit_centroids.json"
    if not visitation_path.exists() or not centroid_path.exists():
        print("Tourism layer skipped; missing raw files (run scripts/fetch_tourism.py).")
        return None
    visitation = pd.DataFrame(json.loads(visitation_path.read_text()))
    annual_visits = (
        visitation.groupby(["UnitCode", "Year"], as_index=False)["RecreationVisitors"].sum()
        .pivot_table(index="UnitCode", columns="Year", values="RecreationVisitors")
    )
    centroids = pd.DataFrame(
        [
            {
                "unit_code": f["attributes"]["UNIT_CODE"],
                "unit_name": f["attributes"]["UNIT_NAME"],
                "lat": f["geometry"]["y"],
                "lon": f["geometry"]["x"],
            }
            for f in json.loads(centroid_path.read_text())["features"]
            if f.get("geometry")
        ]
    ).drop_duplicates("unit_code")
    parks = centroids.merge(
        annual_visits.reset_index().rename(columns={"UnitCode": "unit_code", 2022: "visits_2022", 2025: "visits_2025"}),
        on="unit_code",
        how="inner",
    )
    parks = parks.dropna(subset=["visits_2025"])
    if len(parks) < 200:
        raise ValueError(f"Tourism park table looks incomplete: {len(parks)} units")

    coords = airport_coordinates(airports)
    hubs = airports[airports["hub_category"].isin(["large_hub", "medium_hub"])][["airport_code"]].merge(coords, on="airport_code")
    seats_2025 = traffic[traffic["year"] == 2025].set_index("airport_code")["seats_passenger"]
    destinations_2025 = traffic[traffic["year"] == 2025].set_index("airport_code")["destinations_passenger"]

    park_lat = parks["lat"].to_numpy(dtype=float)
    park_lon = parks["lon"].to_numpy(dtype=float)
    hub_lat = hubs["lat"].to_numpy(dtype=float)
    hub_lon = hubs["lon"].to_numpy(dtype=float)
    ski_lat = ski_areas["lat"].to_numpy(dtype=float) if ski_areas is not None else None
    ski_lon = ski_areas["lon"].to_numpy(dtype=float) if ski_areas is not None else None
    lift_lat = lifts["lat"].to_numpy(dtype=float) if lifts is not None else None
    lift_lon = lifts["lon"].to_numpy(dtype=float) if lifts is not None else None
    rows = []
    for airport in coords.itertuples(index=False):
        park_distances = _haversine_km(airport.lat, airport.lon, park_lat, park_lon)
        nearby = park_distances <= TOURISM_RADIUS_KM
        visits_2025 = float(parks.loc[nearby, "visits_2025"].sum())
        visits_2022 = float(parks.loc[nearby, "visits_2022"].sum(min_count=1)) if nearby.any() else np.nan
        visits_growth = np.nan
        if pd.notna(visits_2022) and visits_2022 > 0:
            visits_growth = (visits_2025 / visits_2022) ** (1 / 3) - 1
        hub_distances = _haversine_km(airport.lat, airport.lon, hub_lat, hub_lon)
        hub_mask = hubs["airport_code"] != airport.airport_code
        masked = np.where(hub_mask.to_numpy(), hub_distances, np.inf)
        nearest_index = int(np.argmin(masked))
        seats = seats_2025.get(airport.airport_code)
        destinations = destinations_2025.get(airport.airport_code)
        # OSM layer not ingested -> unavailable (None); ingested but nothing nearby -> a real 0.
        ski_areas_nearby = None
        ski_lift_count_nearby = None
        if ski_lat is not None:
            ski_distances = _haversine_km(airport.lat, airport.lon, ski_lat, ski_lon)
            ski_areas_nearby = int((ski_distances <= SKI_RADIUS_KM).sum())
        if lift_lat is not None:
            lift_distances = _haversine_km(airport.lat, airport.lon, lift_lat, lift_lon)
            ski_lift_count_nearby = int((lift_distances <= SKI_RADIUS_KM).sum())
        rows.append(
            {
                "airport_code": airport.airport_code,
                "parks_within_100km": int(nearby.sum()),
                "park_visits_2025": visits_2025,
                "park_visits_2022": None if pd.isna(visits_2022) else visits_2022,
                "park_visits_cagr_3y": None if pd.isna(visits_growth) else float(visits_growth),
                "nearest_hub_code": hubs.iloc[nearest_index]["airport_code"],
                "nearest_hub_distance_km": round(float(masked[nearest_index]), 1),
                "seats_2025": None if seats is None or pd.isna(seats) else float(seats),
                "destinations_2025": None if destinations is None or pd.isna(destinations) else int(destinations),
                "ski_areas_within_100km": ski_areas_nearby,
                "ski_lift_count_within_100km": ski_lift_count_nearby,
            }
        )
    tourism = pd.DataFrame(rows)
    tourism["dataset_version"] = TOURISM_DATASET_VERSION
    return tourism


def build_catchment_tables(airports: pd.DataFrame) -> pd.DataFrame | None:
    required = {
        "population": RAW_CENSUS_BEA / "co-est2025-alldata.csv",
        "gazetteer": RAW_CENSUS_BEA / "gaz_counties_national.zip",
        "gdp": RAW_CENSUS_BEA / "CAGDP1.zip",
        "income": RAW_CENSUS_BEA / "CAINC1.zip",
    }
    missing_files = [str(path) for path in required.values() if not path.exists()]
    if missing_files:
        print("Catchment layer skipped; missing raw files (run scripts/fetch_census_bea.py):")
        for item in missing_files:
            print(f"  - {item}")
        return None

    coords = airport_coordinates(airports)

    pop = pd.read_csv(required["population"], encoding="latin-1", low_memory=False)
    pop = pop[pop["SUMLEV"] == 50].copy()
    pop["geoid"] = pop["STATE"].astype(int).astype(str).str.zfill(2) + pop["COUNTY"].astype(int).astype(str).str.zfill(3)

    with zipfile.ZipFile(required["gazetteer"]) as archive:
        member = archive.namelist()[0]
        gaz = pd.read_csv(archive.open(member), sep="|", dtype={"GEOID": "string"})
    gaz.columns = [c.strip() for c in gaz.columns]
    gaz = gaz.rename(columns={"INTPTLAT": "lat", "INTPTLONG": "lon"})[["GEOID", "lat", "lon"]]
    gaz["geoid"] = gaz["GEOID"].astype("string").str.strip()

    def read_bea(zip_path: Path, member_hint: str, line_code: int, year_columns: list[str], value_names: list[str]) -> pd.DataFrame:
        with zipfile.ZipFile(zip_path) as archive:
            member = next(name for name in archive.namelist() if member_hint in name)
            df = pd.read_csv(archive.open(member), encoding="latin-1", low_memory=False)
        df = df[pd.to_numeric(df["LineCode"], errors="coerce") == line_code].copy()
        df["geoid"] = df["GeoFIPS"].astype("string").str.replace('"', "", regex=False).str.strip()
        df = df[df["geoid"].str.fullmatch(r"\d{5}") & (df["geoid"].str[2:] != "000")]
        out = df[["geoid"]].copy()
        for column, name in zip(year_columns, value_names):
            out[name] = pd.to_numeric(df[column], errors="coerce")
        return out

    gdp = read_bea(required["gdp"], "ALL_AREAS", 1, ["2021", "2024"], ["real_gdp_2021", "real_gdp_2024"])
    income = read_bea(required["income"], "ALL_AREAS", 3, ["2024"], ["pcpi_2024"])
    hotels = load_cbp_county_hotels()

    counties = (
        gaz.merge(
            pop[["geoid", "POPESTIMATE2022", "POPESTIMATE2024", "POPESTIMATE2025"]].rename(
                columns={"POPESTIMATE2022": "pop_2022", "POPESTIMATE2024": "pop_2024", "POPESTIMATE2025": "pop_2025"}
            ),
            on="geoid",
            how="inner",
        )
        .merge(gdp, on="geoid", how="left")
        .merge(income, on="geoid", how="left")
    )
    if hotels is not None:
        counties = counties.merge(hotels, on="geoid", how="left")
    if len(counties) < 3000:
        raise ValueError(f"County reference table looks incomplete: {len(counties)} rows after joins")
    return aggregate_catchments(coords, counties)


def load_cbp_county_hotels() -> pd.DataFrame | None:
    """County accommodation (NAICS 721) establishment counts from CBP 2020 and 2023."""
    files = {"hotels_2020": RAW_TOURISM / "cbp20co.zip", "hotels_2023": RAW_TOURISM / "cbp23co.zip"}
    if any(not path.exists() for path in files.values()):
        print("CBP hospitality skipped; missing raw files (run scripts/fetch_tourism.py).")
        return None
    merged: pd.DataFrame | None = None
    for column, path in files.items():
        with zipfile.ZipFile(path) as archive:
            member = next(name for name in archive.namelist() if name.endswith(".txt"))
            df = pd.read_csv(archive.open(member), usecols=["fipstate", "fipscty", "naics", "est"], dtype={"naics": "string"})
        df = df[df["naics"] == "721///"].copy()
        df["geoid"] = df["fipstate"].astype(int).astype(str).str.zfill(2) + df["fipscty"].astype(int).astype(str).str.zfill(3)
        part = df.groupby("geoid", as_index=False)["est"].sum().rename(columns={"est": column})
        merged = part if merged is None else merged.merge(part, on="geoid", how="outer")
    return merged


PILLARS_DATASET_VERSION = "pillars-faa-t100-ontime-nasr-census-bea-osm-ski-2026-07-19-v3"
SCORABLE_PILLARS = (
    "demand_momentum",
    "terminal_pressure",
    "gate_pressure",
    "airfield_pressure",
    "operational_friction",
    "market_potential",
    "tourism_access_gap",
    "international_potential",
)


def _year_cagr(pivot: pd.DataFrame, start_year: int, end_year: int) -> pd.Series:
    start = pivot.get(start_year)
    end = pivot.get(end_year)
    if start is None or end is None:
        return pd.Series(np.nan, index=pivot.index)
    years = end_year - start_year
    valid = (start > 0) & end.notna()
    return pd.Series(np.where(valid, (end / start) ** (1 / years) - 1, np.nan), index=pivot.index)


def build_pillar_features(
    features: pd.DataFrame,
    routes: pd.DataFrame,
    traffic: pd.DataFrame,
    congestion_ttm: pd.DataFrame,
    runway_summary: pd.DataFrame,
    catchment: pd.DataFrame | None = None,
    tourism: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute KPI percentile scores and pillar scores from the packaged evidence layers.

    Percentiles are national within FAA hub categories (peer normalization before any
    regional filtering). Missing evidence stays NaN and flows into pillar coverage rules.
    """
    from airport_agent.pillars import PILLAR_SPECS, calculate_pillar_score

    kpi = features[
        ["airport_code", "hub_category", "passenger_cagr_3y", "passenger_cagr_percentile",
         "passenger_abs_growth_percentile", "traffic_scale_percentile"]
    ].copy()
    kpi["passenger_growth_score"] = (
        0.60 * kpi["passenger_cagr_percentile"] + 0.40 * kpi["passenger_abs_growth_percentile"]
    ).round(4)
    kpi["terminal_throughput_scale"] = kpi["traffic_scale_percentile"]

    def hub_pctl(series: pd.Series, *, log_transform: bool = False) -> pd.Series:
        aligned = series.reindex(kpi.index)
        if log_transform:
            aligned = np.log1p(aligned.clip(lower=0))
        return kpi.assign(_v=aligned).groupby("hub_category", dropna=False)["_v"].transform(percentile).round(4)

    # ---- T-100 derived KPIs (2022 -> 2025) ----
    dep = traffic.pivot_table(index="airport_code", columns="year", values="departures_passenger", aggfunc="sum")
    seats = traffic.pivot_table(index="airport_code", columns="year", values="seats_passenger", aggfunc="sum")
    pax = traffic.pivot_table(index="airport_code", columns="year", values="passengers_passenger", aggfunc="sum")
    kpi = kpi.set_index("airport_code")
    departure_cagr = _year_cagr(dep, 2022, 2025)
    seat_cagr = _year_cagr(seats, 2022, 2025)
    kpi["departure_growth_raw"] = departure_cagr.reindex(kpi.index)
    kpi["seat_capacity_cagr_raw"] = seat_cagr.reindex(kpi.index)
    # Effective capacity CAGR without gate history = seat-capacity CAGR (per methodology).
    kpi["capacity_growth_gap_raw"] = kpi["passenger_cagr_3y"] - kpi["seat_capacity_cagr_raw"]
    load_seats = seats.get(2025)
    load_pax = pax.get(2025)
    if load_seats is not None and load_pax is not None:
        load_factor = (load_pax / load_seats.where(load_seats > 0)).reindex(kpi.index)
    else:
        load_factor = pd.Series(np.nan, index=kpi.index)
    kpi["load_factor_raw"] = load_factor

    traffic_2025 = traffic[traffic["year"] == 2025].set_index("airport_code")
    kpi["intl_share_raw"] = traffic_2025["intl_departure_share_pct"].reindex(kpi.index)

    routes_2025 = routes[(routes["year"] == 2025) & (routes["departures_passenger"] > 0)]
    lh = routes_2025.groupby("airport_code").apply(
        lambda g: 100.0 * g.loc[g["distance_miles"] >= 2500, "departures_passenger"].sum() / g["departures_passenger"].sum(),
        include_groups=False,
    )
    kpi["long_haul_share_raw"] = lh.reindex(kpi.index)
    intl_dest = routes_2025[routes_2025["is_international"]].groupby("airport_code")["dest_code"].nunique()
    # Airports with 2025 T-100 coverage but no international routes have a true observed zero;
    # airports without T-100 coverage stay NaN (unavailable, never fabricated).
    has_t100_2025 = kpi["intl_share_raw"].notna()
    kpi["intl_destinations_raw"] = np.where(has_t100_2025, intl_dest.reindex(kpi.index).fillna(0.0), np.nan)
    intl_pax = (
        routes[routes["is_international"]]
        .groupby(["airport_code", "year"], as_index=False)["passengers_passenger"].sum()
        .pivot_table(index="airport_code", columns="year", values="passengers_passenger")
    )
    kpi["intl_pax_cagr_raw"] = _year_cagr(intl_pax, 2022, 2025).reindex(kpi.index)

    # ---- On-Time percentiles (already national within hub category) ----
    ttm = congestion_ttm.set_index("airport_code")
    for source_col, kpi_name in {
        "delayed_rate_percentile": "delayed_flight_rate",
        "avg_delay_percentile": "avg_departure_delay",
        "cancellation_percentile": "cancellation_rate",
        "diversion_percentile": "diversion_rate",
        "taxi_out_percentile": "taxi_out_pressure",
        "nas_share_percentile": "nas_delay_pressure",
    }.items():
        kpi[kpi_name] = ttm[source_col].reindex(kpi.index)

    # ---- NASR-derived operations per runway ----
    dep_total = traffic.pivot_table(index="airport_code", columns="year", values="departures_total", aggfunc="sum").get(2025)
    runway_counts = runway_summary.set_index("airport_code")["runway_count"].replace(0, np.nan)
    if dep_total is not None:
        # Operations estimated as 2 x performed departures (arrivals + departures); the x2 does not affect percentiles.
        kpi["operations_per_runway_raw"] = (2.0 * dep_total.reindex(kpi.index)) / runway_counts.reindex(kpi.index)
    else:
        kpi["operations_per_runway_raw"] = np.nan

    # ---- Census/BEA catchment KPIs (estimated: county-centroid 50 km approximation) ----
    if catchment is not None and not catchment.empty:
        catch = catchment.set_index("airport_code")
        for source_col, raw_name in {
            "catchment_population_2025": "catchment_population_raw",
            "population_growth_3y_pct": "population_growth_pct_raw",
            "population_growth_abs_3y": "population_growth_abs_raw",
            "catchment_real_gdp_2024_k": "catchment_gdp_raw",
            "real_gdp_growth_3y_pct": "real_gdp_growth_raw",
            "income_per_capita_2024": "income_per_capita_raw",
        }.items():
            kpi[raw_name] = pd.to_numeric(catch[source_col], errors="coerce").reindex(kpi.index)
    else:
        for raw_name in (
            "catchment_population_raw", "population_growth_pct_raw", "population_growth_abs_raw",
            "catchment_gdp_raw", "real_gdp_growth_raw", "income_per_capita_raw",
        ):
            kpi[raw_name] = np.nan

    # ---- Tourism KPIs (NPS within 100 km + CBP hospitality in the 50 km catchment) ----
    if tourism is not None and not tourism.empty:
        tour = tourism.set_index("airport_code")
        seats = pd.to_numeric(tour["seats_2025"], errors="coerce").reindex(kpi.index)
        kpi["visits_per_seat_raw"] = pd.to_numeric(tour["park_visits_2025"], errors="coerce").reindex(kpi.index) / seats.where(seats > 0)
        kpi["hub_distance_raw"] = pd.to_numeric(tour["nearest_hub_distance_km"], errors="coerce").reindex(kpi.index)
        kpi["destinations_raw"] = pd.to_numeric(tour["destinations_2025"], errors="coerce").reindex(kpi.index)
        kpi["park_visits_cagr_raw"] = pd.to_numeric(tour["park_visits_cagr_3y"], errors="coerce").reindex(kpi.index)
        if catchment is not None and "hotels_2023" in catchment.columns:
            catch_hotels = catchment.set_index("airport_code")
            kpi["hotels_per_seat_raw"] = pd.to_numeric(catch_hotels["hotels_2023"], errors="coerce").reindex(kpi.index) / seats.where(seats > 0)
            kpi["hotel_growth_raw"] = pd.to_numeric(catch_hotels["hotel_growth_3y_pct"], errors="coerce").reindex(kpi.index)
        else:
            kpi["hotels_per_seat_raw"] = np.nan
            kpi["hotel_growth_raw"] = np.nan
        # OSM ski lifts within radius, relative to seats -- same "capacity proxy, not a headcount"
        # framing as hotels_per_seat_raw. A 0-lift airport (layer ingested, nothing nearby) is
        # treated as no ski signal (NaN) rather than a real KPI value: ski concentration is only
        # meaningful where ski capacity actually exists, mirroring the only_visits/only_hotel
        # single-signal fallback below rather than diluting every airport's score with a wash 0.
        if "ski_lift_count_within_100km" in tour.columns:
            lift_count = pd.to_numeric(tour["ski_lift_count_within_100km"], errors="coerce").reindex(kpi.index)
            ski_per_seat = lift_count / seats.where(seats > 0)
            kpi["ski_lift_per_seat_raw"] = ski_per_seat.where(lift_count > 0)
        else:
            kpi["ski_lift_per_seat_raw"] = np.nan
    else:
        for raw_name in ("visits_per_seat_raw", "hub_distance_raw", "destinations_raw", "park_visits_cagr_raw", "hotels_per_seat_raw", "hotel_growth_raw", "ski_lift_per_seat_raw"):
            kpi[raw_name] = np.nan

    kpi = kpi.reset_index()
    kpi["departure_growth_score"] = hub_pctl(kpi["departure_growth_raw"])
    kpi["capacity_growth_gap"] = hub_pctl(kpi["capacity_growth_gap_raw"])
    kpi["load_factor_score"] = hub_pctl(kpi["load_factor_raw"])
    kpi["operations_per_runway"] = hub_pctl(kpi["operations_per_runway_raw"], log_transform=True)
    kpi["international_departure_share"] = hub_pctl(kpi["intl_share_raw"])
    kpi["long_haul_departure_share"] = hub_pctl(kpi["long_haul_share_raw"])
    kpi["international_passenger_growth"] = hub_pctl(kpi["intl_pax_cagr_raw"])
    kpi["direct_international_destinations"] = hub_pctl(kpi["intl_destinations_raw"], log_transform=True)
    kpi["catchment_population"] = hub_pctl(kpi["catchment_population_raw"], log_transform=True)
    kpi["catchment_gdp"] = hub_pctl(kpi["catchment_gdp_raw"], log_transform=True)
    kpi["personal_income_per_capita"] = hub_pctl(kpi["income_per_capita_raw"])
    kpi["real_gdp_growth"] = hub_pctl(kpi["real_gdp_growth_raw"])
    # Population growth (Demand Momentum KPI): 50% percent growth + 50% absolute increase.
    population_pct_pctl = hub_pctl(kpi["population_growth_pct_raw"])
    population_abs_pctl = hub_pctl(kpi["population_growth_abs_raw"])
    kpi["population_growth_score"] = (0.50 * population_pct_pctl + 0.50 * population_abs_pctl).round(4)
    # Tourism KPIs. Higher visits/hotels per seat, longer hub distance and fewer destinations
    # all signal a larger access gap.
    kpi["visits_per_available_seat"] = hub_pctl(kpi["visits_per_seat_raw"], log_transform=True)
    kpi["major_hub_distance"] = hub_pctl(kpi["hub_distance_raw"])
    kpi["destination_scarcity"] = (100.0 - hub_pctl(kpi["destinations_raw"], log_transform=True)).round(4)
    # Hospitality/ski concentration relative to capacity (docs/scoring-methodology.md "Tourism
    # Access Gap"): 60% hotel establishments-per-seat + 40% OSM ski-lifts-per-seat, each a
    # peer-normalized log percentile. An airport with only one signal available uses that signal
    # alone rather than being penalized for the other's absence (mirrors tourism_growth_score
    # below). Ski is community-sourced OSM data with partial U.S. coverage; airports where it
    # contributes are flagged via ski_evidence_used for a lower confidence source-quality weight.
    hospitality_pctl = hub_pctl(kpi["hotels_per_seat_raw"], log_transform=True)
    ski_pctl = hub_pctl(kpi["ski_lift_per_seat_raw"], log_transform=True)
    kpi["hospitality_ski_capacity_gap"] = (0.60 * hospitality_pctl + 0.40 * ski_pctl).round(4)
    only_hospitality = hospitality_pctl.notna() & ski_pctl.isna()
    kpi.loc[only_hospitality, "hospitality_ski_capacity_gap"] = hospitality_pctl[only_hospitality].round(4)
    only_ski = ski_pctl.notna() & hospitality_pctl.isna()
    kpi.loc[only_ski, "hospitality_ski_capacity_gap"] = ski_pctl[only_ski].round(4)
    kpi["ski_evidence_used"] = ski_pctl.notna()
    visits_growth_pctl = hub_pctl(kpi["park_visits_cagr_raw"])
    hotel_growth_pctl = hub_pctl(kpi["hotel_growth_raw"])
    kpi["tourism_growth_score"] = (0.60 * visits_growth_pctl + 0.40 * hotel_growth_pctl).round(4)
    only_visits = visits_growth_pctl.notna() & hotel_growth_pctl.isna()
    kpi.loc[only_visits, "tourism_growth_score"] = visits_growth_pctl[only_visits].round(4)
    # External Demand = 55% population growth + 45% tourism growth; population is required,
    # and a missing tourism component renormalizes to population alone (documented).
    both = kpi["population_growth_score"].notna() & kpi["tourism_growth_score"].notna()
    kpi["external_demand"] = np.where(
        both,
        0.55 * kpi["population_growth_score"] + 0.45 * kpi["tourism_growth_score"],
        np.where(kpi["population_growth_score"].notna(), kpi["population_growth_score"], np.nan),
    ).round(4)

    from airport_agent.kpi_map import PILLAR_METRIC_MAP as pillar_metric_map

    pillar_rows = []
    for row in kpi.itertuples(index=False):
        record: dict[str, object] = {
            "airport_code": row.airport_code,
            "peer_group": row.hub_category,
            "traffic_scale": None if pd.isna(row.traffic_scale_percentile) else round(float(row.traffic_scale_percentile), 2),
            "external_demand": None if pd.isna(row.external_demand) else round(float(row.external_demand), 2),
            "ski_evidence_used": bool(row.ski_evidence_used),
        }
        details = {}
        available = 0
        for pillar_name, metric_map in pillar_metric_map.items():
            metric_scores = {}
            for metric_name, column in metric_map.items():
                value = getattr(row, column) if column else None
                metric_scores[metric_name] = None if value is None or pd.isna(value) else float(value)
            pillar = calculate_pillar_score(PILLAR_SPECS[pillar_name], metric_scores)
            record[pillar_name] = pillar.score
            details[pillar_name] = pillar.model_dump()
            if pillar.score is not None:
                available += 1
        record["available_pillars"] = available
        record["coverage_score"] = round(100.0 * available / len(SCORABLE_PILLARS), 2)
        record["pillar_details"] = json.dumps(details)
        record["dataset_version"] = PILLARS_DATASET_VERSION
        pillar_rows.append(record)

    pillars_df = pd.DataFrame(pillar_rows)
    kpi_out = kpi.drop(columns=["hub_category"]).copy()
    kpi_out["dataset_version"] = PILLARS_DATASET_VERSION
    return pillars_df, kpi_out


def percentile(values: pd.Series) -> pd.Series:
    from airport_agent.config import winsorization_bounds

    lower, upper = winsorization_bounds()
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.notna().sum() == 0:
        return pd.Series(np.nan, index=values.index)
    lo, hi = numeric.quantile([lower, upper])
    clipped = numeric.clip(lo, hi)
    return clipped.rank(pct=True, method="average") * 100


def build() -> None:
    CURATED.mkdir(parents=True, exist_ok=True)
    annual = pd.concat([clean_sheet(path, year) for year, path in FILES.items()], ignore_index=True)
    annual = annual.sort_values(["airport_code", "year"]).drop_duplicates(["airport_code", "year"], keep="last")

    latest_meta = (
        annual.sort_values(["airport_code", "year"])
        .groupby("airport_code", as_index=False)
        .tail(1)
        .reset_index(drop=True)
    )
    airports = latest_meta[
        ["airport_code", "airport_name", "city", "state_code", "region", "hub_category", "service_level"]
    ].copy()
    airports["country_code"] = "US"
    airports["commercial_service"] = True
    airports["latest_data_year"] = latest_meta["year"].astype(int).values

    pivot = annual.pivot_table(index="airport_code", columns="year", values="enplanements", aggfunc="sum")
    for year in FILES:
        if year not in pivot.columns:
            pivot[year] = np.nan
    features = airports.merge(pivot.reset_index(), on="airport_code", how="left")
    features = features.rename(columns={year: f"enplanements_{year}" for year in FILES})
    start = features["enplanements_2022"]
    end = features["enplanements_2025"]
    valid = (start > 0) & end.notna()
    features["passenger_cagr_3y"] = np.where(valid, (end / start) ** (1 / 3) - 1, np.nan)
    features["passenger_growth_abs_3y"] = np.where(valid, end - start, np.nan)
    features["passenger_growth_pct_3y"] = np.where(valid, end / start - 1, np.nan)
    features["traffic_scale_raw"] = features["enplanements_2025"].fillna(features["enplanements_2024"])

    group_cols = ["hub_category"]
    features["passenger_cagr_percentile"] = features.groupby(group_cols, dropna=False)["passenger_cagr_3y"].transform(percentile)
    features["passenger_abs_growth_percentile"] = features.groupby(group_cols, dropna=False)["passenger_growth_abs_3y"].transform(percentile)
    features["traffic_scale_percentile"] = features.groupby(group_cols, dropna=False)["traffic_scale_raw"].transform(
        lambda s: percentile(np.log1p(s.clip(lower=0)))
    )
    features["demand_momentum_score"] = (
        0.60 * features["passenger_cagr_percentile"] + 0.40 * features["passenger_abs_growth_percentile"]
    ).round(2)
    features["data_coverage_pct"] = np.where(valid, 100.0, 55.0)
    features["data_freshness_score"] = 90.0  # latest packaged year is preliminary
    features["source_quality_score"] = 100.0
    features["demand_confidence_score"] = (
        0.40 * features["data_coverage_pct"]
        + 0.25 * features["data_freshness_score"]
        + 0.25 * features["source_quality_score"]
        + 0.10 * 80.0
    ).round(2)
    features["demand_evidence_adjusted_score"] = (
        50 + (features["demand_momentum_score"] - 50) * features["demand_confidence_score"] / 100
    ).round(2)
    features["analysis_scope"] = "nationwide_faa_enplanement_demand_screen"
    features["dataset_version"] = "faa-enplanements-2022-2025-prelim-v1"

    source_rows = [
        {
            "source_id": "FAA_ENPLANEMENTS_2022_2025",
            "source_name": "Federal Aviation Administration",
            "dataset_name": "Commercial Service Airport Enplanements",
            "source_type": "official_excel",
            "data_period_start": "2022-01-01",
            "data_period_end": "2025-12-31",
            "is_official": True,
            "notes": "2025 figures are preliminary; historical workbooks are packaged for reproducibility.",
        }
    ]

    ontime = build_ontime_tables(airports)
    if ontime is not None:
        ontime_monthly, congestion_ttm, ontime_start, ontime_end, ontime_version = ontime
        source_rows.append(
            {
                "source_id": "BTS_ONTIME_TTM",
                "source_name": "Bureau of Transportation Statistics",
                "dataset_name": "Reporting Carrier On-Time Performance, trailing 12 complete months",
                "source_type": "official_download",
                "data_period_start": ontime_start,
                "data_period_end": ontime_end,
                "is_official": True,
                "notes": "Departure delays (15+ min), average departure delay, taxi-out, cancellations, diversions and NAS delay share aggregated per origin airport; percentiles are national within FAA hub categories.",
            }
        )

    nasr = build_nasr_tables(airports)
    if nasr is not None:
        runways, runway_summary, nasr_effective, nasr_version = nasr
        source_rows.append(
            {
                "source_id": "FAA_NASR_APT",
                "source_name": "Federal Aviation Administration",
                "dataset_name": "NASR 28-day subscription, airport and runway inventory",
                "source_type": "official_download",
                "data_period_start": nasr_effective,
                "data_period_end": nasr_effective,
                "is_official": True,
                "notes": "Runway inventory for operational airports in the packaged universe; water lanes counted separately from land runways.",
            }
        )

    t100 = build_t100_tables()
    if t100 is not None:
        routes, traffic = t100
        source_rows.append(
            {
                "source_id": "BTS_T100_SEGMENT_2022_2025",
                "source_name": "Bureau of Transportation Statistics",
                "dataset_name": "T-100 Segment (All Carriers), domestic and international",
                "source_type": "official_download",
                "data_period_start": "2022-01-01",
                "data_period_end": "2025-12-31",
                "is_official": True,
                "notes": "Performed departures, seats, passengers and segment distance by origin/destination/year. Passenger basis: service classes F and L with seats > 0; all-cargo classes are excluded from passenger denominators.",
            }
        )
    catchment = build_catchment_tables(airports) if nasr is not None else None
    if catchment is not None:
        source_rows.extend(
            [
                {
                    "source_id": "CENSUS_POPEST_V2025",
                    "source_name": "U.S. Census Bureau",
                    "dataset_name": "Vintage 2025 county population estimates (2020-2025)",
                    "source_type": "official_download",
                    "data_period_start": "2020-04-01",
                    "data_period_end": "2025-07-01",
                    "is_official": True,
                    "notes": "County totals aggregated into estimated 50 km airport catchments via county internal points (Census 2025 Gazetteer).",
                },
                {
                    "source_id": "BEA_CAGDP1_CAINC1",
                    "source_name": "Bureau of Economic Analysis",
                    "dataset_name": "County real GDP (CAGDP1, 2017$) and per-capita personal income (CAINC1)",
                    "source_type": "official_download",
                    "data_period_start": "2021-01-01",
                    "data_period_end": "2024-12-31",
                    "is_official": True,
                    "notes": "Catchment GDP/income are estimated aggregates over the same 50 km county sets; BEA periods lag FAA passenger years and the mismatch is disclosed as an assumption.",
                },
            ]
        )

    locations = airport_coordinates(airports) if nasr is not None else None
    ski_areas, lifts = load_osm_ski()
    tourism = (
        build_tourism_tables(airports, traffic, ski_areas, lifts) if (nasr is not None and t100 is not None) else None
    )
    if tourism is not None:
        source_rows.extend(
            [
                {
                    "source_id": "NPS_VISITATION",
                    "source_name": "National Park Service",
                    "dataset_name": "IRMA monthly recreation visitation and unit boundary centroids",
                    "source_type": "official_api",
                    "data_period_start": "2022-01-01",
                    "data_period_end": "2025-12-31",
                    "is_official": True,
                    "notes": "Park visits are attributed to airports within 100 km of each unit centroid.",
                },
                {
                    "source_id": "CENSUS_CBP_HOSPITALITY",
                    "source_name": "U.S. Census Bureau",
                    "dataset_name": "County Business Patterns NAICS 721 accommodation establishments (2020, 2023)",
                    "source_type": "official_download",
                    "data_period_start": "2020-01-01",
                    "data_period_end": "2023-12-31",
                    "is_official": True,
                    "notes": "Hospitality concentration proxy (establishment counts, not rooms or occupancy), aggregated over the estimated 50 km catchments.",
                },
            ]
        )
        if ski_areas is not None:
            source_rows.append(
                {
                    "source_id": "OSM_OVERPASS_SKI",
                    "source_name": "OpenStreetMap contributors (via Overpass API)",
                    "dataset_name": "landuse=winter_sports ski areas and aerialway lift features (US)",
                    "source_type": "community_download",
                    "data_period_start": "2026-07-19",
                    "data_period_end": "2026-07-19",
                    "is_official": False,
                    "notes": (
                        "Community-maintained map data, not an official government source; receives a lower "
                        "source-quality weight in confidence. Ski areas and lifts attributed to airports within "
                        f"{SKI_RADIUS_KM:g} km. OSM tagging of U.S. ski areas is inconsistent, so coverage is "
                        "partial (large resorts are sometimes mapped without the tags this query filters on)."
                    ),
                }
            )

    pillars_result = None
    if t100 is not None and ontime is not None and nasr is not None:
        pillars_df, kpi_scores = build_pillar_features(features, routes, traffic, congestion_ttm, runway_summary, catchment, tourism)
        pillars_result = (pillars_df, kpi_scores)
    else:
        print("Pillar features skipped; they require the T-100, On-Time and NASR layers together.")
    sources = pd.DataFrame(source_rows)

    annual.to_csv(CURATED / "annual_enplanements.csv", index=False)
    airports.to_csv(CURATED / "airports.csv", index=False)
    features.to_csv(CURATED / "airport_demand_features.csv", index=False)
    sources.to_csv(CURATED / "data_sources.csv", index=False)
    if t100 is not None:
        routes.to_csv(CURATED / "airport_route_annual.csv", index=False)
        traffic.to_csv(CURATED / "airport_traffic_annual.csv", index=False)
    if ontime is not None:
        ontime_monthly.to_csv(CURATED / "airport_ontime_monthly.csv", index=False)
        congestion_ttm.to_csv(CURATED / "airport_congestion_ttm.csv", index=False)
    if nasr is not None:
        runways.to_csv(CURATED / "airport_runways.csv", index=False)
        runway_summary.to_csv(CURATED / "airport_runway_summary.csv", index=False)
    if catchment is not None:
        catchment.to_csv(CURATED / "airport_catchment.csv", index=False)
    if locations is not None:
        locations.to_csv(CURATED / "airport_locations.csv", index=False)
    if tourism is not None:
        tourism.to_csv(CURATED / "airport_tourism.csv", index=False)
    if pillars_result is not None:
        pillars_df, kpi_scores = pillars_result
        pillars_df.to_csv(CURATED / "airport_pillars.csv", index=False)
        kpi_scores.to_csv(CURATED / "airport_kpi_scores.csv", index=False)

    with duckdb.connect(str(DB_PATH)) as con:
        con.execute("CREATE OR REPLACE TABLE airports AS SELECT * FROM airports")
        con.execute("CREATE OR REPLACE TABLE annual_enplanements AS SELECT * FROM annual")
        con.execute("CREATE OR REPLACE TABLE airport_demand_features AS SELECT * FROM features")
        con.execute("CREATE OR REPLACE TABLE data_sources AS SELECT * FROM sources")
        if t100 is not None:
            con.execute("CREATE OR REPLACE TABLE airport_route_annual AS SELECT * FROM routes")
            con.execute("CREATE OR REPLACE TABLE airport_traffic_annual AS SELECT * FROM traffic")
        if ontime is not None:
            con.execute("CREATE OR REPLACE TABLE airport_ontime_monthly AS SELECT * FROM ontime_monthly")
            con.execute("CREATE OR REPLACE TABLE airport_congestion_ttm AS SELECT * FROM congestion_ttm")
        if nasr is not None:
            con.execute("CREATE OR REPLACE TABLE airport_runways AS SELECT * FROM runways")
            con.execute("CREATE OR REPLACE TABLE airport_runway_summary AS SELECT * FROM runway_summary")
        if catchment is not None:
            con.execute("CREATE OR REPLACE TABLE airport_catchment AS SELECT * FROM catchment")
        if locations is not None:
            con.execute("CREATE OR REPLACE TABLE airport_locations AS SELECT * FROM locations")
        if tourism is not None:
            con.execute("CREATE OR REPLACE TABLE airport_tourism AS SELECT * FROM tourism")
        if pillars_result is not None:
            con.execute("CREATE OR REPLACE TABLE airport_pillars AS SELECT * FROM pillars_df")
            con.execute("CREATE OR REPLACE TABLE airport_kpi_scores AS SELECT * FROM kpi_scores")
        con.execute(
            """
            CREATE OR REPLACE VIEW latest_airport_demand AS
            SELECT airport_code, airport_name, city, state_code, region, hub_category,
                   traffic_scale_raw AS latest_enplanements,
                   passenger_cagr_3y, passenger_growth_abs_3y, passenger_growth_pct_3y,
                   demand_momentum_score, demand_confidence_score,
                   demand_evidence_adjusted_score, dataset_version
            FROM airport_demand_features
            """
        )

    print(f"Built {DB_PATH}")
    print(f"Airports in latest nationwide snapshot: {len(airports):,}")
    print(f"Unique airports across 2022-2025: {annual['airport_code'].nunique():,}")
    print(f"Annual records: {len(annual):,}")
    if t100 is not None:
        routes, traffic = t100
        print(f"T-100 route-year records: {len(routes):,}")
        print(f"T-100 airport-year traffic records: {len(traffic):,}")
    if ontime is not None:
        print(f"On-Time TTM airports: {len(congestion_ttm):,} covering {ontime_start} – {ontime_end}")
    if nasr is not None:
        print(f"NASR runway records: {len(runways):,} across {len(runway_summary):,} airports (effective {nasr_effective})")
    if catchment is not None:
        fallback = int((catchment["catchment_method"] == "nearest_county_fallback").sum())
        print(f"Catchment airports: {len(catchment):,} ({fallback} using nearest-county fallback)")
    if tourism is not None:
        with_parks = int((tourism["parks_within_100km"] > 0).sum())
        print(f"Tourism airports: {len(tourism):,} ({with_parks} with NPS units within 100 km)")
        if "ski_lift_count_within_100km" in tourism.columns:
            with_ski = int((tourism["ski_lift_count_within_100km"].fillna(0) > 0).sum())
            print(f"OSM ski airports: {with_ski} with a mapped ski lift within {SKI_RADIUS_KM:g} km")
    if pillars_result is not None:
        pillars_df, _ = pillars_result
        counts = {p: int(pillars_df[p].notna().sum()) for p in SCORABLE_PILLARS}
        print(f"Pillar coverage across {len(pillars_df):,} airports: {counts}")


if __name__ == "__main__":
    build()
