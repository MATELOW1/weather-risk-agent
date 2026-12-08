"""Open-Meteo client tests: response parsing, replay mode, error handling (no network)."""
from pathlib import Path

import httpx
import pytest

from app import openmeteo

SAMPLE = Path(__file__).parent / "fixtures" / "openmeteo_sample.json"
DENVER = {"id": "denver", "lat": 39.74, "lon": -104.99}
MIAMI = {"id": "miami", "lat": 25.76, "lon": -80.19}


def location(dates, snow):
    """A minimal API location object with the given dates and snowfall."""
    n = len(dates)
    return {"daily": {"time": dates, "snowfall_sum": snow, "precipitation_sum": [0.0] * n,
                      "wind_gusts_10m_max": [10.0] * n, "temperature_2m_min": [0.0] * n,
                      "temperature_2m_max": [5.0] * n}}


def test_parse_forecast_list_and_is_forecast():
    payload = [location(["2026-12-08", "2026-12-09"], [1.0, 2.0]), location(["2026-12-08"], [0.0])]
    result = openmeteo.parse_forecast([DENVER, MIAMI], payload, today="2026-12-08")
    assert [r["is_forecast"] for r in result["denver"]] == [False, True]  # today is not forecast
    assert result["denver"][1]["snowfall_cm"] == 2.0
    assert result["miami"][0]["precip_mm"] == 0.0


def test_parse_forecast_single_location():
    # One location -> the API returns a dict, not a list.
    result = openmeteo.parse_forecast([DENVER], location(["2026-12-01"], [3.0]), today="2026-12-08")
    assert result == {"denver": [{"date": "2026-12-01", "snowfall_cm": 3.0, "precip_mm": 0.0,
                                  "gust_max_kmh": 10.0, "tmin_c": 0.0, "tmax_c": 5.0,
                                  "is_forecast": False}]}


def test_replay_returns_only_requested_hubs(monkeypatch):
    monkeypatch.setenv("OPENMETEO_REPLAY", str(SAMPLE))
    result = openmeteo.fetch_daily([DENVER])
    assert list(result) == ["denver"]
    assert result["denver"][0]["snowfall_cm"] == 2.5


def test_network_error_becomes_runtime_error(monkeypatch):
    monkeypatch.delenv("OPENMETEO_REPLAY", raising=False)

    def broken_get(*args, **kwargs):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(openmeteo.httpx, "get", broken_get)
    with pytest.raises(RuntimeError, match="Open-Meteo"):
        openmeteo.fetch_daily([DENVER])
