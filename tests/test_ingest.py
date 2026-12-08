"""Ingest tests with canned API responses (no network). Each test uses its own empty DB."""
from datetime import date

import pytest

from app.db import connect, init_schema
from app.ingest.hubs import seed_hubs
from app.ingest.nri import HAZARD_NAMES, parse_county, query_params, save_county
from app.ingest.weather import HISTORY_START, next_start, save_rows
from app.openmeteo import parse_daily


@pytest.fixture
def conn(tmp_path):
    c = connect(tmp_path / "test.db")
    init_schema(c)
    return c


# Shape of a real ArcGIS answer for Houston (only a few hazards filled in).
HARRIS = {"features": [{"attributes": {
    "STCOFIPS": "48201", "COUNTY": "Harris", "STATE": "Texas", "NRI_VER": "December 2025",
    "HRCN_AFREQ": 0.1836, "HRCN_RISKR": "Very High",
    "VLCN_AFREQ": None, "VLCN_RISKR": "Not Applicable",
}}]}


def test_seed_hubs_keeps_county(conn):
    assert seed_hubs(conn) == 50
    conn.execute("UPDATE hubs SET county_fips = '08031', county_name = 'Denver' WHERE id = 'denver'")
    conn.commit()
    seed_hubs(conn)  # re-run must not wipe the county
    row = conn.execute("SELECT county_fips, county_name, state FROM hubs WHERE id = 'denver'").fetchone()
    assert tuple(row) == ("08031", "Denver", "CO")


def test_query_params_has_all_hazards():
    p = query_params(29.76, -95.37)
    assert p["geometry"] == "-95.37,29.76"  # lon first
    assert len(HAZARD_NAMES) == 18
    assert "IFLD_AFREQ" in p["outFields"] and "WNTW_RISKR" in p["outFields"]


def test_parse_county():
    c = parse_county(HARRIS)
    assert (c["fips"], c["county"], c["version"]) == ("48201", "Harris", "December 2025")
    assert c["hazards"]["HRCN"] == (0.1836, "Very High")
    assert c["hazards"]["VLCN"] == (None, "Not Applicable")
    assert c["hazards"]["TRND"] == (None, None)  # missing field -> None


def test_parse_county_errors():
    with pytest.raises(ValueError):
        parse_county({"features": []})
    with pytest.raises(ValueError):
        parse_county({"error": {"code": 400, "message": "bad"}})


def test_save_county(conn):
    seed_hubs(conn)
    save_county(conn, "houston", parse_county(HARRIS))
    hub = conn.execute("SELECT county_fips, county_name FROM hubs WHERE id = 'houston'").fetchone()
    assert tuple(hub) == ("48201", "Harris")
    assert conn.execute("SELECT COUNT(*) FROM nri WHERE county_fips = '48201'").fetchone()[0] == 18
    afreq = conn.execute("SELECT afreq FROM nri WHERE county_fips = '48201' AND hazard = 'HRCN'").fetchone()[0]
    assert afreq == 0.1836


def test_parse_daily_skips_empty_days():
    daily = {
        "time": ["2025-01-01", "2025-01-02"],
        "snowfall_sum": [1.5, None], "precipitation_sum": [2.0, None],
        "wind_gusts_10m_max": [40.0, None], "temperature_2m_min": [-5.0, None],
        "temperature_2m_max": [1.0, None],
    }
    rows = parse_daily(daily)
    assert rows == [{"date": "2025-01-01", "snowfall_cm": 1.5, "precip_mm": 2.0,
                     "gust_max_kmh": 40.0, "tmin_c": -5.0, "tmax_c": 1.0}]


def test_resume_starts_after_latest_date(conn):
    seed_hubs(conn)
    assert next_start(conn, "denver") == HISTORY_START
    row = {"date": "2024-03-01", "snowfall_cm": 0, "precip_mm": 0, "gust_max_kmh": 10, "tmin_c": 0, "tmax_c": 5}
    save_rows(conn, "denver", [row])
    save_rows(conn, "denver", [row])  # INSERT OR REPLACE: no duplicate
    assert next_start(conn, "denver") == date(2024, 3, 2)
    assert conn.execute("SELECT COUNT(*) FROM weather_daily").fetchone()[0] == 1
