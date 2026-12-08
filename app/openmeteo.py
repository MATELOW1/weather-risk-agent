"""Live Open-Meteo client: the last N days + next N days of daily weather (not stored).

Uses the forecast API (https://api.open-meteo.com/v1/forecast) with past_days/forecast_days,
because the historical archive lags ~5 days behind today.

Replay mode (for repeatable evals/tests): if the env var OPENMETEO_REPLAY points to a JSON
file, fetch_daily() returns that file's content instead of calling the API. record() writes
such a file from a live call.

parse_daily() is shared with the history ingest (app/ingest/weather.py): both APIs return
the same "daily" block, so one function turns it into rows.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import httpx

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# Open-Meteo variable name -> our column name. Default units: cm, mm, km/h, °C.
DAILY_VARS = {
    "snowfall_sum": "snowfall_cm",
    "precipitation_sum": "precip_mm",
    "wind_gusts_10m_max": "gust_max_kmh",
    "temperature_2m_min": "tmin_c",
    "temperature_2m_max": "tmax_c",
}


def parse_daily(daily: dict) -> list[dict]:
    """Turn Open-Meteo's column-wise "daily" block into one dict per day.

    Days where every value is null are dropped (no data for that day).
    """
    rows = []
    for i, day in enumerate(daily["time"]):
        row = {"date": day}
        for api_name, column in DAILY_VARS.items():
            row[column] = daily[api_name][i]
        if any(row[c] is not None for c in DAILY_VARS.values()):
            rows.append(row)
    return rows


def local_today(location: dict) -> str:
    """Today's date at the location (days from the API are local, timezone=auto)."""
    now = datetime.now(timezone.utc) + timedelta(seconds=location.get("utc_offset_seconds", 0))
    return now.date().isoformat()


def parse_forecast(hubs: list[dict], payload, today: str | None = None) -> dict:
    """Map the API response to {hub_id: rows}, adding is_forecast (date after today).

    `today` is for tests; normally each location's own local date is used, so a US evening
    (already "tomorrow" in UTC) doesn't mislabel tomorrow's forecast as past weather."""
    # With one location the API returns a single object, with several a list (same order).
    locations = payload if isinstance(payload, list) else [payload]
    result = {}
    for hub, location in zip(hubs, locations):
        rows = parse_daily(location["daily"])
        day = today or local_today(location)
        for row in rows:
            row["is_forecast"] = row["date"] > day  # ISO dates compare correctly as text
        result[hub["id"]] = rows
    return result


def fetch_daily(hubs: list[dict], past_days: int = 7, forecast_days: int = 7) -> dict:
    """Daily weather for each hub (hub dicts need id, lat, lon).

    Returns {hub_id: [ {"date": "YYYY-MM-DD", "snowfall_cm": float|None, "precip_mm": ...,
                        "gust_max_kmh": ..., "tmin_c": ..., "tmax_c": ...,
                        "is_forecast": bool}, ... ]}
    is_forecast = date > today (the hub's local date). One HTTP request for all hubs (multi-coordinate).
    Raises RuntimeError with a readable message on HTTP/network failure.
    """
    replay = os.getenv("OPENMETEO_REPLAY")
    if replay:
        with open(replay, encoding="utf-8") as f:
            saved = json.load(f)
        # Only the hubs that were asked for, like a live call would return.
        return {h["id"]: saved[h["id"]] for h in hubs if h["id"] in saved}
    return fetch_live(hubs, past_days, forecast_days)


def fetch_live(hubs: list[dict], past_days: int, forecast_days: int) -> dict:
    """The real API call behind fetch_daily (ignores replay mode)."""
    params = {
        # Comma-separated lists = many locations in one request.
        "latitude": ",".join(str(h["lat"]) for h in hubs),
        "longitude": ",".join(str(h["lon"]) for h in hubs),
        "daily": ",".join(DAILY_VARS),
        "past_days": past_days,
        "forecast_days": forecast_days,  # counts today as the first forecast day
        "timezone": "auto",  # each location's own local days
    }
    try:
        response = httpx.get(FORECAST_URL, params=params, timeout=30)
        response.raise_for_status()
    except httpx.HTTPError as e:
        raise RuntimeError(f"Open-Meteo forecast request failed: {e}") from e
    return parse_forecast(hubs, response.json())


def record(hubs: list[dict], path: str, past_days: int = 7, forecast_days: int = 7) -> None:
    """Call the API live and save the result as a replay file."""
    data = fetch_live(hubs, past_days, forecast_days)  # live even if replay mode is on
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
