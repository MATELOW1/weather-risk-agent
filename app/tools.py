"""The agent's tools: plain Python functions over our data and scores.

Owned by lane C. Contract fixed in Phase 0.
Rules every tool follows:
  * input = one of the *Input models in app/schemas.py (validated before the call),
  * output = a JSON-serialisable dict that ALWAYS has a "caveats": [str] list
    (short facts about data limits, written by code — shown to users as system notes),
  * on bad input (unknown hub, etc.) or an internal failure, return
    {"error": "<readable message>", "caveats": [...]} instead of raising.
Hub arguments accept an id ("portland-or") or a name ("Portland (OR)", "dallas"), case-insensitive.
"""
import re
from contextlib import closing

from pydantic import ValidationError

from app import db, metrics, openmeteo, scoring
from app import schemas as s
from app.config import CFG, HAZARDS

# ---------------------------------------------------------------- caveats (written by code, not the LLM)
WEATHER_CAVEAT = ("Weather data is Open-Meteo gridded model estimates (~10 km), "
                  "not weather-station readings.")
SCORE_CAVEATS = [
    f"Long-term scores use Open-Meteo {CFG['start_year']}-{CFG['end_year']} data: gridded model "
    "estimates (~10 km), not weather-station readings.",
    "Scores are on fixed 0-100 scales; thresholds and caps are assumptions in config/scoring.toml.",
]
LIVE_CAVEAT = "Live Open-Meteo data; recent days may be revised and forecasts change daily."
NRI_VERSION = "December 2025"

# FEMA NRI hazard codes -> readable names (the 18 NRI hazards).
# Kept local so this module does not depend on the ingest code.
HAZARD_NAMES = {
    "AVLN": "Avalanche", "CFLD": "Coastal Flooding", "CWAV": "Cold Wave", "DRGT": "Drought",
    "ERQK": "Earthquake", "HAIL": "Hail", "HWAV": "Heat Wave", "HRCN": "Hurricane",
    "ISTM": "Ice Storm", "LNDS": "Landslide", "LTNG": "Lightning", "IFLD": "Inland Flooding",
    "SWND": "Strong Wind", "TRND": "Tornado", "TSUN": "Tsunami", "VLCN": "Volcanic Activity",
    "WFIR": "Wildfire", "WNTW": "Winter Weather",
}
# NRI codes that feed our scores, read from config (e.g. "nri_HRCN" -> "HRCN").
SCORED_NRI = {name[4:] for h in HAZARDS for name in CFG["hazards"][h] if name.startswith("nri_")}


class ToolError(Exception):
    """Bad input the LLM can fix (unknown hub, year without data...). Becomes {"error": ...}."""


def clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


# ---------------------------------------------------------------- hub lookup
def all_hubs(conn) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM hubs ORDER BY id")]


def slug(text: str) -> str:
    """'Portland (OR)' -> 'portland-or', so names and ids can be compared."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def resolve_hub(conn, query: str) -> dict:
    """Find one hub by id or name (case-insensitive). Raises ToolError if unknown or ambiguous."""
    hubs = all_hubs(conn)
    q = slug(query)
    exact = [h for h in hubs if q in (h["id"], slug(h["name"]))]
    if exact:
        return exact[0]
    # Compare against the name without its "(ST)" suffix: "Portland" matches both Portlands.
    partial = [h for h in hubs if slug(h["name"].split(" (")[0]) == q]
    if len(partial) == 1:
        return partial[0]
    if partial:
        options = ", ".join(f"{h['id']} ({h['name']}, {h['state']})" for h in partial)
        raise ToolError(f"Hub '{query}' is ambiguous; use one of: {options}.")
    examples = ", ".join(h["id"] for h in hubs[:8])
    raise ToolError(f"Unknown hub '{query}'. Valid hub ids include: {examples} "
                    "(call list_hubs for all).")


def select_hubs(conn, hubs: list[str] | None, region: str | None) -> list[dict]:
    """Hubs for the live tools: the named hubs, else a region, else all hubs."""
    if hubs:
        return [resolve_hub(conn, h) for h in hubs]
    return [h for h in all_hubs(conn) if region in (None, h["region"])]


def hub_score(conn, hub: dict) -> dict:
    """score_hub() output for one hub + years_covered (how many years of weather it rests on)."""
    observed = metrics.observed_metrics(conn, hub["id"])
    years = observed.pop("years_covered")
    scored = scoring.score_hub({**observed, **metrics.nri_metrics(conn, hub["county_fips"])})
    return {**scored, "years_covered": years}


def coverage_caveats(years_by_hub: dict) -> list[str]:
    """A note for hubs whose score rests on fewer years than the full window."""
    full = CFG["end_year"] - CFG["start_year"] + 1
    short = [f"{hub} ({years})" for hub, years in years_by_hub.items() if years < full]
    if not short:
        return []
    return [f"Fewer than {full} years of weather data behind the score for: {', '.join(short)}."]


def nri_caveat(hub: dict) -> str:
    return (f"NRI data is county-level ({hub['county_name']} County, {hub['state']}), "
            f"NRI version {NRI_VERSION}.")


# ---------------------------------------------------------------- tools
def list_hubs(inp: s.ListHubsInput) -> dict:
    """All hubs (optionally in one region): {"hubs": [{id, name, state, region}], "count", "caveats"}."""
    with closing(db.connect()) as conn:
        hubs = [{k: h[k] for k in ("id", "name", "state", "region")}
                for h in all_hubs(conn) if inp.region in (None, h["region"])]
    return {"hubs": hubs, "count": len(hubs), "caveats": ["Regions are US Census regions."]}


def rank_hubs(inp: s.RankHubsInput) -> dict:
    """Top-N hubs for a hazard (or composite), optionally within a region.
    {"hazard", "region", "ranking": scoring.rank(...), "hubs_considered": int, "caveats"}"""
    with closing(db.connect()) as conn:
        scored = scoring.score_all(conn)
    ranking = scoring.rank(scored, inp.hazard, inp.region, clamp(inp.top_n, 1, 50))
    considered = [h for h in scored if inp.region in (None, h["region"])]
    years = {h["id"]: h["years_covered"] for h in considered}
    return {"hazard": inp.hazard, "region": inp.region, "ranking": ranking,
            "hubs_considered": len(considered),
            "caveats": SCORE_CAVEATS + coverage_caveats(years)}


def get_hub_risk(inp: s.GetHubRiskInput) -> dict:
    """Full score breakdown for one hub: hub fields + scoring.score_hub() output + "caveats"."""
    with closing(db.connect()) as conn:
        hub = resolve_hub(conn, inp.hub)
        scored = hub_score(conn, hub)
    fields = {k: hub[k] for k in ("id", "name", "state", "region", "county_fips", "county_name")}
    caveats = SCORE_CAVEATS + [nri_caveat(hub)] + coverage_caveats({hub["id"]: scored["years_covered"]})
    return {**fields, **scored, "caveats": caveats}


def compare_hubs(inp: s.CompareHubsInput) -> dict:
    """Side-by-side hazard scores.
    {"comparison": [{"hub": id, "name", "<hazard>": {"score", "top_component": "<metric> <raw>"}}],
     "higher_by_hazard": {"<hazard>": hub_id}, "caveats"}"""
    if not inp.hubs:
        raise ToolError("Give at least one hub to compare.")
    hazards = inp.hazards or HAZARDS
    comparison, years = [], {}
    with closing(db.connect()) as conn:
        for query in inp.hubs:
            hub = resolve_hub(conn, query)
            scored = hub_score(conn, hub)
            years[hub["id"]] = scored["years_covered"]
            row = {"hub": hub["id"], "name": hub["name"]}
            for hz in hazards:
                detail = scored["hazards"][hz]
                # The component adding the most points explains most of the score.
                top = max(detail["components"], key=lambda c: c["contribution"])
                row[hz] = {"score": detail["score"], "top_component": f"{top['metric']} {top['raw']}"}
            comparison.append(row)
    higher = {hz: max(comparison, key=lambda r: r[hz]["score"])["hub"] for hz in hazards}
    return {"comparison": comparison, "higher_by_hazard": higher,
            "caveats": SCORE_CAVEATS + coverage_caveats(years)}


def weather_stat(inp: s.WeatherStatInput) -> dict:
    """Share of days in a calendar year meeting a stat, from stored history.
    {"hub", "stat", "year", **metrics.count_stat(...), "caveats"}  (caveat if the year is partial)"""
    with closing(db.connect()) as conn:
        hub = resolve_hub(conn, inp.hub)
        result = metrics.count_stat(conn, hub["id"], inp.stat, inp.year)
        first, last = conn.execute("SELECT MIN(date), MAX(date) FROM weather_daily WHERE hub_id = ?",
                                   (hub["id"],)).fetchone()
    if result["days_with_data"] == 0:
        raise ToolError(f"No weather data for {hub['name']} in {inp.year}; "
                        f"stored history covers {first} to {last}.")
    caveats = [WEATHER_CAVEAT]
    if inp.year == int(last[:4]) and last < f"{inp.year}-12-31":
        caveats.append(f"{inp.year} is partial: data through {last}.")
    return {"hub": hub["id"], "stat": inp.stat, "year": inp.year, **result, "caveats": caveats}


def get_hazard_profile(inp: s.GetHazardProfileInput) -> dict:
    """Raw FEMA NRI data for the hub's county, all hazards (incl. ones not in our score, e.g. tornado).
    {"hub", "county_fips", "county_name", "hazards": [{"code", "name", "annual_frequency", "risk_rating",
     "used_in_score": bool}], "caveats"}"""
    with closing(db.connect()) as conn:
        hub = resolve_hub(conn, inp.hub)
        rows = conn.execute("SELECT hazard, afreq, risk_rating FROM nri WHERE county_fips = ? "
                            "ORDER BY hazard", (hub["county_fips"],)).fetchall()
    if not rows:
        raise ToolError(f"No NRI data stored for {hub['name']} (county {hub['county_fips']}).")
    hazards = [{"code": r["hazard"], "name": HAZARD_NAMES.get(r["hazard"], r["hazard"]),
                "annual_frequency": r["afreq"], "risk_rating": r["risk_rating"],
                "used_in_score": r["hazard"] in SCORED_NRI} for r in rows]
    return {"hub": hub["id"], "county_fips": hub["county_fips"], "county_name": hub["county_name"],
            "hazards": hazards,
            "caveats": [nri_caveat(hub),
                        "annual_frequency = events per year; null = not applicable to this county."]}


def live_summary(hubs: list[dict], days: dict) -> list[dict]:
    """Count disruption days per hub from live daily rows, busiest hub first."""
    out = []
    for hub in hubs:
        counts, events = {}, []
        for row in days.get(hub["id"], []):
            flags = metrics.classify_day(row)
            if flags:
                events.append({"date": row["date"], "flags": flags})
            for f in flags:
                counts[f] = counts.get(f, 0) + 1
        out.append({"hub": hub["id"], "name": hub["name"], "disruption_days": counts,
                    "total": len(events), "events": events})
    return sorted(out, key=lambda h: (-h["total"], h["hub"]))


def fetch_live(hubs: list[dict], past_days: int, forecast_days: int) -> dict:
    try:
        return openmeteo.fetch_daily(hubs, past_days=past_days, forecast_days=forecast_days)
    except Exception as e:  # network/HTTP failure -> a readable error for the LLM
        raise ToolError(f"Live weather service unavailable: {e}") from e


def recent_events(inp: s.RecentEventsInput) -> dict:
    """Disruption days in the last N days (live Open-Meteo, not stored).
    {"days_back", "hubs": [{"hub", "name", "disruption_days": {flag: count}, "total": int,
     "events": [{"date", "flags": [...]}]}] sorted by total desc, "caveats"}"""
    days_back = clamp(inp.days_back, 1, 14)
    with closing(db.connect()) as conn:
        hubs = select_hubs(conn, inp.hubs, inp.region)
    live = fetch_live(hubs, past_days=days_back, forecast_days=1)
    # Observed days only (not forecast), the last N of them.
    past = {h: [r for r in rows if not r["is_forecast"]][-days_back:] for h, rows in live.items()}
    return {"days_back": days_back, "hubs": live_summary(hubs, past),
            "definitions": {f: metrics.describe(f) for f in metrics.DISRUPTION_DEFS},
            "caveats": [LIVE_CAVEAT]}


def forecast_risk(inp: s.ForecastRiskInput) -> dict:
    """Expected disruption days in the next N days (live forecast). Same shape as recent_events
    with "days_ahead" instead of "days_back"."""
    days_ahead = clamp(inp.days_ahead, 1, 16)
    with closing(db.connect()) as conn:
        hubs = select_hubs(conn, inp.hubs, inp.region)
    # Open-Meteo's forecast_days counts today too, and today is not a forecast day for us.
    live = fetch_live(hubs, past_days=0, forecast_days=min(days_ahead + 1, 16))
    future = {h: [r for r in rows if r["is_forecast"]][:days_ahead] for h, rows in live.items()}
    return {"days_ahead": days_ahead, "hubs": live_summary(hubs, future),
            "definitions": {f: metrics.describe(f) for f in metrics.DISRUPTION_DEFS},
            "caveats": [LIVE_CAVEAT]}


# name -> (input model, function, description shown to the LLM)
TOOLS = {
    "list_hubs": (s.ListHubsInput, list_hubs,
                  "List the company's distribution hubs, optionally filtered by US Census region."),
    "rank_hubs": (s.RankHubsInput, rank_hubs,
                  "Rank hubs by long-term exposure score (0-100) for one hazard or the composite."),
    "get_hub_risk": (s.GetHubRiskInput, get_hub_risk,
                     "Full long-term risk breakdown for one hub: each hazard score and the inputs behind it."),
    "compare_hubs": (s.CompareHubsInput, compare_hubs,
                     "Compare several hubs' long-term hazard scores side by side."),
    "weather_stat": (s.WeatherStatInput, weather_stat,
                     "Count/percentage of days in a calendar year meeting a weather condition at a hub."),
    "get_hazard_profile": (s.GetHazardProfileInput, get_hazard_profile,
                           "Raw FEMA National Risk Index data (all 18 hazards) for a hub's county, "
                           "incl. hazards our scores do not use (used_in_score=false)."),
    "recent_events": (s.RecentEventsInput, recent_events,
                      "Disruption-level weather days at hubs over the last N days (live data)."),
    "forecast_risk": (s.ForecastRiskInput, forecast_risk,
                      "Disruption-level weather days forecast at hubs for the next N days (live data)."),
}


def run_tool(name: str, raw_input: dict) -> dict:
    """Validate input with the tool's model and run it. Never raises: errors become {"error", "caveats"}."""
    if name not in TOOLS:
        return {"error": f"Unknown tool '{name}'. Available: {', '.join(TOOLS)}.", "caveats": []}
    model, fn, _ = TOOLS[name]
    try:
        return fn(model.model_validate(raw_input))
    except ValidationError as e:
        problems = "; ".join(f"{'.'.join(map(str, err['loc'])) or 'input'}: {err['msg']}"
                             for err in e.errors())
        return {"error": f"Invalid input for {name}: {problems}", "caveats": []}
    except ToolError as e:
        return {"error": str(e), "caveats": []}
    except Exception as e:  # a bug or data problem must not crash the conversation
        return {"error": f"Internal error in {name}: {type(e).__name__}: {e}", "caveats": []}
