"""Small synthetic database (3 hubs, 2024-2025) with KNOWN answers, for tests and offline dev.

Per year, every year (all other days are calm: no snow/rain, gust 30, tmin 5, tmax 20):
  denver : 10 heavy-snow days (Jan 1-10, 6 cm), 2 light-snow days (Jan 11-12, 1 cm),
           5 extreme-cold days (Feb 1-5, tmin -16)
  chicago: 8 heavy-snow days (Jan 1-8), 12 extreme-cold days (Dec 1-12, tmin -18)
  miami  : 6 heavy-rain days (Jun 1-6, 60 mm), 3 damaging-gust days (Sep 1-3, 80 km/h),
           2 extreme-heat days (Jul 1-2, 39 °C); base tmin 22, tmax 30
NRI values are made up (not real FEMA data).

Usage: python tests/fixtures/make_fixture_db.py [path]   (default data/fixture.db)
"""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.db import connect, init_schema  # noqa: E402

HUBS = [
    ("denver", "Denver", "CO", "West", 39.74, -104.99, "08031", "Denver"),
    ("chicago", "Chicago", "IL", "Midwest", 41.88, -87.63, "17031", "Cook"),
    ("miami", "Miami", "FL", "South", 25.76, -80.19, "12086", "Miami-Dade"),
]

# (county_fips, hazard, afreq, rating). None afreq = 'Not Applicable'.
NRI = [
    ("08031", "WNTW", 12.0, "Relatively High"), ("08031", "HRCN", None, "Not Applicable"),
    ("08031", "IFLD", 0.8, "Relatively Low"), ("08031", "CFLD", None, "Not Applicable"),
    ("08031", "HWAV", 3.0, "Relatively Low"), ("08031", "TRND", 0.5, "Relatively Moderate"),
    ("17031", "WNTW", 20.0, "Very High"), ("17031", "HRCN", None, "Not Applicable"),
    ("17031", "IFLD", 2.5, "Very High"), ("17031", "CFLD", None, "Not Applicable"),
    ("17031", "HWAV", 6.0, "Relatively High"), ("17031", "TRND", 1.0, "Very High"),
    ("12086", "WNTW", 0.1, "Very Low"), ("12086", "HRCN", 0.2, "Very High"),
    ("12086", "IFLD", 2.0, "Relatively High"), ("12086", "CFLD", 4.0, "Very High"),
    ("12086", "HWAV", 10.0, "Relatively High"), ("12086", "TRND", 0.3, "Relatively Low"),
]


def day_values(hub: str, d: date) -> tuple:
    """(snowfall_cm, precip_mm, gust_max_kmh, tmin_c, tmax_c) for one synthetic day."""
    snow, rain, gust, tmin, tmax = 0.0, 0.0, 30.0, 5.0, 20.0
    m, dd = d.month, d.day
    if hub == "denver":
        if m == 1 and dd <= 10: snow = 6.0
        elif m == 1 and dd <= 12: snow = 1.0
        if m == 2 and dd <= 5: tmin = -16.0
    elif hub == "chicago":
        if m == 1 and dd <= 8: snow = 6.0
        if m == 12 and dd <= 12: tmin = -18.0
    elif hub == "miami":
        tmin, tmax = 22.0, 30.0
        if m == 6 and dd <= 6: rain = 60.0
        if m == 9 and dd <= 3: gust = 80.0
        if m == 7 and dd <= 2: tmax = 39.0
    return snow, rain, gust, tmin, tmax


def build(path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    conn = connect(path)
    init_schema(conn)
    conn.executemany("INSERT INTO hubs VALUES (?,?,?,?,?,?,?,?)", HUBS)
    conn.executemany("INSERT INTO nri VALUES (?,?,?,?)", NRI)
    rows = []
    for hub in ("denver", "chicago", "miami"):
        d = date(2024, 1, 1)
        while d <= date(2025, 12, 31):
            rows.append((hub, d.isoformat(), *day_values(hub, d)))
            d += timedelta(days=1)
    conn.executemany("INSERT INTO weather_daily VALUES (?,?,?,?,?,?,?)", rows)
    conn.commit()
    conn.close()
    return path


if __name__ == "__main__":
    out = build(sys.argv[1] if len(sys.argv) > 1 else "data/fixture.db")
    print(f"Fixture DB written to {out}")
