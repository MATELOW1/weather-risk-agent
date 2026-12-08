"""Turn daily weather rows into counts ("disruption days") — deterministic, no LLM.

Owned by lane B. Contract (signatures + behaviour) fixed in Phase 0.
A "row" is a dict with keys: date, snowfall_cm, precip_mm, gust_max_kmh, tmin_c, tmax_c
(the same shape for archived rows from SQLite and live rows from app/openmeteo.py).
"""
import operator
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

# Comparison symbol -> function, so the threshold tables above stay plain data.
OPS = {">=": operator.ge, "<=": operator.le}


def describe(stat: str) -> str:
    """Human-readable definition, e.g. 'snowfall_cm >= 5.0'."""
    col, op, value = STAT_DEFS[stat]
    return f"{col} {op} {value}"


def matches(row: dict, stat: str) -> bool:
    """True if the row meets the stat's threshold. Missing value (None) -> False."""
    col, op, threshold = STAT_DEFS[stat]
    value = row.get(col)
    # A missing reading is "unknown", not "calm" and not "extreme": never count it.
    return value is not None and OPS[op](value, threshold)


def classify_day(row: dict) -> list[str]:
    """All disruption flags (keys of DISRUPTION_DEFS) this day triggers, e.g. ['heavy_snow']."""
    return [flag for flag in DISRUPTION_DEFS if matches(row, flag)]


def _rows(conn: sqlite3.Connection, hub_id: str, start: str, end: str) -> list[dict]:
    """Daily rows for one hub between two ISO dates (inclusive), as plain dicts."""
    cur = conn.execute(
        "SELECT date, snowfall_cm, precip_mm, gust_max_kmh, tmin_c, tmax_c FROM weather_daily "
        "WHERE hub_id = ? AND date BETWEEN ? AND ? ORDER BY date",
        (hub_id, start, end))
    return [dict(r) for r in cur]


def observed_metrics(conn: sqlite3.Connection, hub_id: str,
                     start_year: int = CFG["start_year"], end_year: int = CFG["end_year"]) -> dict:
    """Average disruption days per year over the window, for each METRIC_FLAGS metric.

    Returns {"snow_days": float, "cold_days": ..., "gust_days": ..., "rain_days": ...,
             "heat_days": ..., "years_covered": int}
    The average divides by the number of years that actually have data (years_covered),
    so a short history is not mistaken for a calm one. No data at all -> all 0, years_covered 0.
    """
    rows = _rows(conn, hub_id, f"{start_year}-01-01", f"{end_year}-12-31")
    # Python over rows (not SQL) so the archive uses exactly the same rules as live data.
    totals = {flag: 0 for flag in DISRUPTION_DEFS}
    for row in rows:
        for flag in classify_day(row):
            totals[flag] += 1
    years = len({row["date"][:4] for row in rows})
    result = {metric: totals[flag] / years if years else 0.0
              for metric, flag in METRIC_FLAGS.items()}
    result["years_covered"] = years
    return result


def nri_metrics(conn: sqlite3.Connection, county_fips: str) -> dict:
    """NRI annualized frequencies used in scoring: {"nri_WNTW": float, "nri_HRCN": ..., ...}.

    Keys = every nri_* input in config/scoring.toml. Missing row or NULL afreq -> 0.0
    (NRI uses NULL for 'not applicable', e.g. hurricanes in Denver).
    """
    afreq = {r["hazard"]: r["afreq"] for r in conn.execute(
        "SELECT hazard, afreq FROM nri WHERE county_fips = ?", (county_fips,))}
    # Which NRI codes we need comes from the config, so adding an input needs no code change.
    names = [name for inputs in CFG["hazards"].values() for name in inputs if name.startswith("nri_")]
    return {name: float(afreq.get(name[len("nri_"):]) or 0.0) for name in names}


def count_stat(conn: sqlite3.Connection, hub_id: str, stat: str, year: int) -> dict:
    """Days in `year` meeting `stat`.

    Returns {"days_meeting": int, "days_with_data": int, "percent": float (0-100, 1 decimal),
             "definition": describe(stat)}. No data -> days_with_data 0, percent 0.0.
    """
    rows = _rows(conn, hub_id, f"{year}-01-01", f"{year}-12-31")
    col = STAT_DEFS[stat][0]
    # Only days where this column was actually measured count towards the denominator.
    with_data = [r for r in rows if r[col] is not None]
    meeting = sum(matches(r, stat) for r in with_data)
    percent = round(meeting / len(with_data) * 100, 1) if with_data else 0.0
    return {"days_meeting": meeting, "days_with_data": len(with_data),
            "percent": percent, "definition": describe(stat)}
