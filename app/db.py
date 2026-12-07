"""SQLite access: one file, three tables. All SQL in the app lives next to the code that uses it.

Run `python -m app.db --init` to create an empty database.
"""
import sqlite3
import sys
from pathlib import Path

from app.config import DB_PATH

SCHEMA = """
-- One row per distribution hub. county_* is filled in by the ingest step.
CREATE TABLE IF NOT EXISTS hubs (
    id          TEXT PRIMARY KEY,   -- slug, e.g. 'denver', 'portland-or'
    name        TEXT NOT NULL,      -- display name, e.g. 'Denver'
    state       TEXT NOT NULL,      -- 2-letter state code
    region      TEXT NOT NULL,      -- US Census region: Northeast / Midwest / South / West
    lat         REAL NOT NULL,
    lon         REAL NOT NULL,
    county_fips TEXT,               -- 5-digit county code, links the hub to its NRI row
    county_name TEXT
);

-- Observed daily weather per hub (Open-Meteo historical archive).
CREATE TABLE IF NOT EXISTS weather_daily (
    hub_id       TEXT NOT NULL REFERENCES hubs(id),
    date         TEXT NOT NULL,     -- 'YYYY-MM-DD'
    snowfall_cm  REAL,
    precip_mm    REAL,
    gust_max_kmh REAL,
    tmin_c       REAL,
    tmax_c       REAL,
    PRIMARY KEY (hub_id, date)
);

-- FEMA National Risk Index, one row per (county, hazard).
CREATE TABLE IF NOT EXISTS nri (
    county_fips TEXT NOT NULL,
    hazard      TEXT NOT NULL,      -- NRI code, e.g. 'HRCN' (hurricane)
    afreq       REAL,               -- annualized frequency (events per year); NULL = not applicable
    risk_rating TEXT,               -- e.g. 'Very High', 'Not Applicable'
    PRIMARY KEY (county_fips, hazard)
);
"""


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    """Open the database. Rows behave like dicts (row['name'])."""
    conn = sqlite3.connect(path or DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # many readers + one writer at a time
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


if __name__ == "__main__" and "--init" in sys.argv:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = connect()
    init_schema(c)
    tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    print(f"Initialised {DB_PATH}: {tables}")
