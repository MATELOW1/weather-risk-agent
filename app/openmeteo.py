"""Live Open-Meteo client: the last N days + next N days of daily weather (not stored).

Owned by lane A. Contract fixed in Phase 0.
Uses the forecast API (https://api.open-meteo.com/v1/forecast) with past_days/forecast_days,
because the historical archive lags ~5 days behind today.

Replay mode (for repeatable evals/tests): if the env var OPENMETEO_REPLAY points to a JSON
file, fetch_daily() returns that file's content instead of calling the API. record() writes
such a file from a live call.
"""


def fetch_daily(hubs: list[dict], past_days: int = 7, forecast_days: int = 7) -> dict:
    """Daily weather for each hub (hub dicts need id, lat, lon).

    Returns {hub_id: [ {"date": "YYYY-MM-DD", "snowfall_cm": float|None, "precip_mm": ...,
                        "gust_max_kmh": ..., "tmin_c": ..., "tmax_c": ...,
                        "is_forecast": bool}, ... ]}
    is_forecast = date > today (UTC). One HTTP request for all hubs (multi-coordinate).
    Raises RuntimeError with a readable message on HTTP/network failure.
    """
    raise NotImplementedError


def record(hubs: list[dict], path: str, past_days: int = 7, forecast_days: int = 7) -> None:
    """Call fetch_daily live and save the result as a replay file."""
    raise NotImplementedError
