"""FEMA National Risk Index (NRI): find each hub's county and store its hazard data.

Source: FEMA's public ArcGIS FeatureServer for NRI counties (the hazards.fema.gov CSV
download is blocked from this machine). One "which county contains this point?" query per
hub returns the county FIPS code, county name and all hazard columns at once, so no
separate geocoder is needed.

Per hazard we keep the annualized frequency (AFREQ, events per year; None when the hazard
does not apply to the county) and NRI's rating (RISKR, e.g. 'Very High').
"""
import sqlite3

import httpx

NRI_URL = ("https://services.arcgis.com/XG15cJAlne2vxtgt/arcgis/rest/services/"
           "National_Risk_Index_Counties/FeatureServer/0/query")

NRI_VERSION = "December 2025"  # value of the NRI_VER field, checked when fetching

# The 18 NRI hazard codes. In the Dec 2025 version IFLD (inland flooding) replaced RFLD.
HAZARD_NAMES = {
    "AVLN": "Avalanche",
    "CFLD": "Coastal Flooding",
    "CWAV": "Cold Wave",
    "DRGT": "Drought",
    "ERQK": "Earthquake",
    "HAIL": "Hail",
    "HWAV": "Heat Wave",
    "HRCN": "Hurricane",
    "ISTM": "Ice Storm",
    "LNDS": "Landslide",
    "LTNG": "Lightning",
    "IFLD": "Inland Flooding",
    "SWND": "Strong Wind",
    "TRND": "Tornado",
    "TSUN": "Tsunami",
    "VLCN": "Volcanic Activity",
    "WFIR": "Wildfire",
    "WNTW": "Winter Weather",
}


def query_params(lat: float, lon: float) -> dict:
    """ArcGIS query: the county polygon that contains the point (lon, lat)."""
    fields = ["STCOFIPS", "COUNTY", "STATE", "NRI_VER"]
    for code in HAZARD_NAMES:
        fields += [f"{code}_AFREQ", f"{code}_RISKR"]
    return {
        "geometry": f"{lon},{lat}",  # ArcGIS wants x,y = lon,lat
        "geometryType": "esriGeometryPoint",
        "inSR": 4326,                # coordinates are plain GPS degrees
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": ",".join(fields),
        "returnGeometry": "false",   # we only need the attributes, not the polygon
        "f": "json",
    }


def parse_county(payload: dict) -> dict:
    """Pull county + hazard values out of the ArcGIS response.

    Returns {"fips", "county", "version", "hazards": {code: (afreq, rating)}}.
    Raises ValueError if the point is not inside any county or the API returned an error.
    """
    if "error" in payload:  # ArcGIS reports errors with HTTP 200 and an "error" key
        raise ValueError(f"ArcGIS error: {payload['error']}")
    if not payload.get("features"):
        raise ValueError("no county found at this point")
    a = payload["features"][0]["attributes"]
    hazards = {code: (a.get(f"{code}_AFREQ"), a.get(f"{code}_RISKR")) for code in HAZARD_NAMES}
    return {"fips": a["STCOFIPS"], "county": a["COUNTY"], "version": a["NRI_VER"], "hazards": hazards}


def fetch_county(lat: float, lon: float) -> dict:
    response = httpx.get(NRI_URL, params=query_params(lat, lon), timeout=60)
    response.raise_for_status()
    return parse_county(response.json())


def save_county(conn: sqlite3.Connection, hub_id: str, county: dict) -> None:
    """Link the hub to its county and store one nri row per hazard (one transaction)."""
    with conn:
        conn.execute("UPDATE hubs SET county_fips = ?, county_name = ? WHERE id = ?",
                     (county["fips"], county["county"], hub_id))
        for code, (afreq, rating) in county["hazards"].items():
            conn.execute("INSERT OR REPLACE INTO nri (county_fips, hazard, afreq, risk_rating) "
                         "VALUES (?, ?, ?, ?)", (county["fips"], code, afreq, rating))


def ingest_nri(conn: sqlite3.Connection, hubs: list[dict]) -> list[str]:
    """Fetch + store NRI data for each hub. Returns the ids of hubs that failed."""
    failed = []
    for h in hubs:
        try:
            county = fetch_county(h["lat"], h["lon"])
        except (httpx.HTTPError, ValueError) as e:
            print(f"  NRI {h['id']}: FAILED ({e})")
            failed.append(h["id"])
            continue
        if county["version"] != NRI_VERSION:  # warn only: data still usable
            print(f"  NRI {h['id']}: warning, NRI version is {county['version']!r}")
        save_county(conn, h["id"], county)
        print(f"  NRI {h['id']}: {county['county']} ({county['fips']})")
    return failed
