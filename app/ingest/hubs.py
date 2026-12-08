"""Seed the hubs table from data/hubs.json (the list of 50 distribution hubs)."""
import json
import sqlite3

from app.config import ROOT

HUBS_FILE = ROOT / "data" / "hubs.json"


def load_hubs() -> list[dict]:
    with open(HUBS_FILE, encoding="utf-8") as f:
        return json.load(f)


def seed_hubs(conn: sqlite3.Connection) -> int:
    """Insert or update every hub from the JSON file. Returns the number of hubs.

    The JSON has no county; county_fips/county_name are filled later by the NRI step,
    so on a re-run we keep what is already in the table instead of wiping it.
    """
    hubs = load_hubs()
    with conn:  # one transaction
        for h in hubs:
            conn.execute(
                """INSERT OR REPLACE INTO hubs (id, name, state, region, lat, lon, county_fips, county_name)
                   VALUES (?, ?, ?, ?, ?, ?,
                           (SELECT county_fips FROM hubs WHERE id = ?),
                           (SELECT county_name FROM hubs WHERE id = ?))""",
                (h["id"], h["name"], h["state"], h["region"], h["lat"], h["lon"], h["id"], h["id"]),
            )
    return len(hubs)
