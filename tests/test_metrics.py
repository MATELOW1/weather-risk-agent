"""Metrics against the fixture DB (tests/fixtures/make_fixture_db.py), whose answers are known.

Fixture data covers 2024-2025 only, so inside the 2021-2025 window years_covered = 2,
and "days per year" = (days in 2024 + days in 2025) / 2 = the per-year count in the fixture.
"""
import pytest

from app import db
from app.metrics import classify_day, count_stat, matches, nri_metrics, observed_metrics


@pytest.fixture(scope="module")
def conn():
    return db.connect()


def test_matches_thresholds_are_inclusive_and_none_is_false():
    assert matches({"snowfall_cm": 5.0}, "heavy_snow")          # >= 5.0, boundary counts
    assert not matches({"snowfall_cm": 4.9}, "heavy_snow")
    assert matches({"tmin_c": -15.0}, "extreme_cold")           # <= -15.0
    assert not matches({"tmin_c": -14.9}, "extreme_cold")
    assert not matches({"snowfall_cm": None}, "heavy_snow")     # missing value
    assert not matches({}, "heavy_snow")                        # missing key


def test_classify_day_plain_dict():
    calm = {"snowfall_cm": 0, "precip_mm": 0, "gust_max_kmh": 30, "tmin_c": 5, "tmax_c": 20}
    assert classify_day(calm) == []
    storm = {**calm, "snowfall_cm": 6, "tmin_c": -20, "gust_max_kmh": 90}
    assert classify_day(storm) == ["heavy_snow", "extreme_cold", "damaging_gust"]
    assert classify_day({**calm, "precip_mm": 50, "tmax_c": 38}) == ["heavy_rain", "extreme_heat"]


def test_observed_metrics_denver(conn):
    # 10 days at 6 cm (heavy); the 2 days at 1 cm are below 5 cm and don't count.
    assert observed_metrics(conn, "denver") == {
        "snow_days": 10.0, "cold_days": 5.0, "gust_days": 0.0, "rain_days": 0.0,
        "heat_days": 0.0, "years_covered": 2}


def test_observed_metrics_chicago_and_miami(conn):
    chicago = observed_metrics(conn, "chicago")
    assert (chicago["snow_days"], chicago["cold_days"]) == (8.0, 12.0)
    miami = observed_metrics(conn, "miami")
    assert (miami["rain_days"], miami["gust_days"], miami["heat_days"]) == (6.0, 3.0, 2.0)
    assert miami["snow_days"] == miami["cold_days"] == 0.0


def test_observed_metrics_window_and_no_data(conn):
    # Only 2025 in the window: still 10 snow days per year, from 1 year.
    one_year = observed_metrics(conn, "denver", 2025, 2025)
    assert (one_year["snow_days"], one_year["years_covered"]) == (10.0, 1)
    # A window with no data: zeros, not a division by zero.
    empty = observed_metrics(conn, "denver", 2010, 2015)
    assert empty["years_covered"] == 0 and empty["snow_days"] == 0.0
    assert observed_metrics(conn, "nowhere")["years_covered"] == 0


def test_nri_metrics(conn):
    # Denver: HRCN and CFLD are NULL ("Not Applicable") -> 0.0. TRND is not a scoring input.
    assert nri_metrics(conn, "08031") == {
        "nri_WNTW": 12.0, "nri_HRCN": 0.0, "nri_IFLD": 0.8, "nri_CFLD": 0.0, "nri_HWAV": 3.0}
    assert nri_metrics(conn, "12086")["nri_HRCN"] == 0.2
    assert set(nri_metrics(conn, "99999").values()) == {0.0}    # unknown county


def test_count_stat(conn):
    # Denver 2025: 12 days with any snowfall (10 heavy + 2 light) of 365 -> 3.29% -> 3.3
    assert count_stat(conn, "denver", "snowfall", 2025) == {
        "days_meeting": 12, "days_with_data": 365, "percent": 3.3,
        "definition": "snowfall_cm >= 0.1"}
    # 2024 is a leap year: 10 heavy-snow days of 366 -> 2.73% -> 2.7
    heavy = count_stat(conn, "denver", "heavy_snow", 2024)
    assert (heavy["days_meeting"], heavy["days_with_data"], heavy["percent"]) == (10, 366, 2.7)
    # Miami 2025 wet days (>= 1 mm): the 6 heavy-rain days -> 6/365 = 1.64% -> 1.6
    assert count_stat(conn, "miami", "wet_day", 2025)["percent"] == 1.6


def test_count_stat_no_data(conn):
    assert count_stat(conn, "denver", "snowfall", 2019) == {
        "days_meeting": 0, "days_with_data": 0, "percent": 0.0,
        "definition": "snowfall_cm >= 0.1"}
