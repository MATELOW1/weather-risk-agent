"""Turn daily weather rows into counts ("disruption days") — deterministic, no LLM.

Owned by lane B. Contract (signatures + behaviour) fixed in Phase 0.
A "row" is a dict with keys: date, snowfall_cm, precip_mm, gust_max_kmh, tmin_c, tmax_c
(the same shape for archived rows from SQLite and live rows from app/openmeteo.py).
"""
import sqlite3

from app.config import CFG

T = CFG["thresholds"]
S = CFG["stat_thresholds"]

# Disruption flags -> (column, comparison, threshold). Used by scoring AND live tools.
DISRUPTION_DEFS = {
    "heavy_snow":    ("snowfall_cm", ">=", T["heavy_snow_cm"]),
    "extreme_cold":  ("tmin_c", "<=", T["extreme_cold_c"]),
    "damaging_gust": ("gust_max_kmh", ">=", T["damaging_gust_kmh"]),
    "heavy_rain":    ("precip_mm", ">=", T["heavy_rain_mm"]),
    "extreme_heat":  ("tmax_c", ">=", T["extreme_heat_c"]),
}

# Descriptive stats for weather_stat: the disruption flags plus two "any amount" stats.
STAT_DEFS = {
    **DISRUPTION_DEFS,
    "snowfall": ("snowfall_cm", ">=", S["any_snowfall_cm"]),
    "wet_day":  ("precip_mm", ">=", S["any_precip_mm"]),
}

# Observed metric name (used in config/scoring.toml) -> disruption flag it counts.
METRIC_FLAGS = {
    "snow_days": "heavy_snow",
    "cold_days": "extreme_cold",
    "gust_days": "damaging_gust",
    "rain_days": "heavy_rain",
    "heat_days": "extreme_heat",
}


def describe(stat: str) -> str:
    """Human-readable definition, e.g. 'snowfall_cm >= 5.0'."""
    col, op, value = STAT_DEFS[stat]
    return f"{col} {op} {value}"


def matches(row: dict, stat: str) -> bool:
    """True if the row meets the stat's threshold. Missing value (None) -> False."""
    raise NotImplementedError


def classify_day(row: dict) -> list[str]:
    """All disruption flags (keys of DISRUPTION_DEFS) this day triggers, e.g. ['heavy_snow']."""
    raise NotImplementedError


def observed_metrics(conn: sqlite3.Connection, hub_id: str,
                     start_year: int = CFG["start_year"], end_year: int = CFG["end_year"]) -> dict:
    """Average disruption days per year over the window, for each METRIC_FLAGS metric.

    Returns {"snow_days": float, "cold_days": ..., "gust_days": ..., "rain_days": ...,
             "heat_days": ..., "years_covered": int}
    The average divides by the number of years that actually have data (years_covered),
    so a short history is not mistaken for a calm one. No data at all -> all 0, years_covered 0.
    """
    raise NotImplementedError


def nri_metrics(conn: sqlite3.Connection, county_fips: str) -> dict:
    """NRI annualized frequencies used in scoring: {"nri_WNTW": float, "nri_HRCN": ..., ...}.

    Keys = every nri_* input in config/scoring.toml. Missing row or NULL afreq -> 0.0
    (NRI uses NULL for 'not applicable', e.g. hurricanes in Denver).
    """
    raise NotImplementedError


def count_stat(conn: sqlite3.Connection, hub_id: str, stat: str, year: int) -> dict:
    """Days in `year` meeting `stat`.

    Returns {"days_meeting": int, "days_with_data": int, "percent": float (0-100, 1 decimal),
             "definition": describe(stat)}. No data -> days_with_data 0, percent 0.0.
    """
    raise NotImplementedError
