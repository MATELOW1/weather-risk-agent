"""Daily weather history per hub from the Open-Meteo historical archive -> weather_daily.

One request per hub covers 2021-01-01 up to 6 days ago (the archive lags ~5 days).
The ingest is resumable: each hub starts the day after the latest date already stored,
and each hub is committed on its own, so an interrupted run can simply be started again.

Pacing: Open-Meteo counts a long multi-variable request as many "calls" (free tier:
600/min, 5000/hour, 10000/day), so we wait ~10 s between hubs. On HTTP 429 (rate limited)
we wait 60 s and retry up to 3 times, then stop; a re-run continues where we stopped.
"""
import sqlite3
import time
from datetime import date, timedelta

import httpx

from app.openmeteo import DAILY_VARS, parse_daily

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
HISTORY_START = date(2021, 1, 1)
PAUSE_BETWEEN_HUBS = 10  # seconds
RATE_LIMIT_WAIT = 60     # seconds
RATE_LIMIT_RETRIES = 3
NETWORK_RETRIES = 2      # extra tries after a dropped connection / timeout
NETWORK_RETRY_WAIT = 15  # seconds


def next_start(conn: sqlite3.Connection, hub_id: str) -> date:
    """First day still missing for this hub: the day after the latest stored date."""
    latest = conn.execute("SELECT MAX(date) FROM weather_daily WHERE hub_id = ?", (hub_id,)).fetchone()[0]
    return date.fromisoformat(latest) + timedelta(days=1) if latest else HISTORY_START


def get_with_network_retry(params: dict) -> httpx.Response:
    """GET the archive, retrying dropped connections/timeouts (seen often on long requests)."""
    for attempt in range(NETWORK_RETRIES):
        try:
            return httpx.get(ARCHIVE_URL, params=params, timeout=120)
        except httpx.TransportError as e:  # network-level failure, not an HTTP error status
            print(f"    network error ({e}), retrying in {NETWORK_RETRY_WAIT}s")
            time.sleep(NETWORK_RETRY_WAIT)
    return httpx.get(ARCHIVE_URL, params=params, timeout=120)  # last try: errors go to the caller


def fetch_history(lat: float, lon: float, start: date, end: date) -> dict | None:
    """One archive request. Returns the JSON, or None if still rate-limited after retries.

    Other HTTP/network errors are raised (httpx.HTTPError) for the caller to log.
    """
    params = {
        "latitude": lat, "longitude": lon,
        "start_date": start.isoformat(), "end_date": end.isoformat(),
        "daily": ",".join(DAILY_VARS),
        "timezone": "auto",  # days in the hub's local time
    }
    for attempt in range(RATE_LIMIT_RETRIES + 1):
        response = get_with_network_retry(params)
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        if attempt < RATE_LIMIT_RETRIES:
            print(f"    rate limited (429), waiting {RATE_LIMIT_WAIT}s (retry {attempt + 1}/{RATE_LIMIT_RETRIES})")
            time.sleep(RATE_LIMIT_WAIT)
    return None


def save_rows(conn: sqlite3.Connection, hub_id: str, rows: list[dict]) -> None:
    with conn:  # one transaction per hub
        conn.executemany(
            "INSERT OR REPLACE INTO weather_daily "
            "(hub_id, date, snowfall_cm, precip_mm, gust_max_kmh, tmin_c, tmax_c) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(hub_id, r["date"], r["snowfall_cm"], r["precip_mm"], r["gust_max_kmh"],
              r["tmin_c"], r["tmax_c"]) for r in rows],
        )


def ingest_weather(conn: sqlite3.Connection, hubs: list[dict]) -> list[str]:
    """Fetch + store missing history for each hub. Returns the ids of hubs that failed."""
    end = date.today() - timedelta(days=6)
    failed = []
    first_request = True
    for h in hubs:
        start = next_start(conn, h["id"])
        if start > end:
            print(f"  weather {h['id']}: up to date")
            continue
        if not first_request:
            time.sleep(PAUSE_BETWEEN_HUBS)
        first_request = False
        try:
            payload = fetch_history(h["lat"], h["lon"], start, end)
        except httpx.HTTPError as e:
            print(f"  weather {h['id']}: FAILED ({e})")
            failed.append(h["id"])
            continue
        if payload is None:
            print("  STOPPED: Open-Meteo is still rate-limiting us. Re-run later; it resumes where it stopped.")
            return failed + [x["id"] for x in hubs[hubs.index(h):]]
        rows = parse_daily(payload["daily"])
        save_rows(conn, h["id"], rows)
        print(f"  weather {h['id']}: {len(rows)} days ({start} .. {end})")
    return failed
