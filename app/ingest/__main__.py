"""Command line entry point: python -m app.ingest [--hubs a,b] [--skip-weather] [--skip-nri]

Steps: create tables -> seed hubs -> NRI (+ county per hub) -> weather history -> summary.
Safe to re-run: every step inserts-or-replaces, and the weather step resumes.
"""
import argparse
import time

from app.config import DB_PATH
from app.db import connect, init_schema
from app.ingest.hubs import load_hubs, seed_hubs
from app.ingest.nri import ingest_nri
from app.ingest.weather import ingest_weather


def print_summary(conn) -> None:
    for table in ("hubs", "nri", "weather_daily"):
        print(f"  {table}: {conn.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]} rows")
    no_county = [r[0] for r in conn.execute("SELECT id FROM hubs WHERE county_fips IS NULL")]
    no_weather = [r[0] for r in conn.execute(
        "SELECT id FROM hubs WHERE id NOT IN (SELECT DISTINCT hub_id FROM weather_daily)")]
    first, last = conn.execute("SELECT MIN(date), MAX(date) FROM weather_daily").fetchone()
    print(f"  weather dates: {first} .. {last}")
    print(f"  hubs missing county: {no_county or 'none'}")
    print(f"  hubs missing weather: {no_weather or 'none'}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the risk database.")
    parser.add_argument("--hubs", help="comma-separated hub ids, e.g. denver,miami (default: all)")
    parser.add_argument("--skip-weather", action="store_true")
    parser.add_argument("--skip-nri", action="store_true")
    args = parser.parse_args()

    started = time.time()
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    init_schema(conn)
    print(f"Database: {DB_PATH}")
    print(f"Seeded {seed_hubs(conn)} hubs")

    hubs = load_hubs()
    if args.hubs:
        wanted = args.hubs.split(",")
        unknown = set(wanted) - {h["id"] for h in hubs}
        if unknown:
            parser.error(f"unknown hub ids: {sorted(unknown)}")
        hubs = [h for h in hubs if h["id"] in wanted]

    failed = []
    if not args.skip_nri:
        print("NRI:")
        failed += [f"nri:{x}" for x in ingest_nri(conn, hubs)]
    if not args.skip_weather:
        print("Weather history:")
        failed += [f"weather:{x}" for x in ingest_weather(conn, hubs)]

    print(f"Summary (took {time.time() - started:.0f}s):")
    print_summary(conn)
    print(f"  failures: {failed or 'none'}")


if __name__ == "__main__":
    main()
