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
from app import schemas as s


def list_hubs(inp: s.ListHubsInput) -> dict:
    """All hubs (optionally in one region): {"hubs": [{id, name, state, region}], "count", "caveats"}."""
    raise NotImplementedError


def rank_hubs(inp: s.RankHubsInput) -> dict:
    """Top-N hubs for a hazard (or composite), optionally within a region.
    {"hazard", "region", "ranking": scoring.rank(...), "hubs_considered": int, "caveats"}"""
    raise NotImplementedError


def get_hub_risk(inp: s.GetHubRiskInput) -> dict:
    """Full score breakdown for one hub: hub fields + scoring.score_hub() output + "caveats"."""
    raise NotImplementedError


def compare_hubs(inp: s.CompareHubsInput) -> dict:
    """Side-by-side hazard scores.
    {"comparison": [{"hub": id, "name", "<hazard>": {"score", "top_component": "<metric> <raw>"}}],
     "higher_by_hazard": {"<hazard>": hub_id}, "caveats"}"""
    raise NotImplementedError


def weather_stat(inp: s.WeatherStatInput) -> dict:
    """Share of days in a calendar year meeting a stat, from stored history.
    {"hub", "stat", "year", **metrics.count_stat(...), "caveats"}  (caveat if the year is partial)"""
    raise NotImplementedError


def get_hazard_profile(inp: s.GetHazardProfileInput) -> dict:
    """Raw FEMA NRI data for the hub's county, all hazards (incl. ones not in our score, e.g. tornado).
    {"hub", "county_fips", "county_name", "hazards": [{"code", "name", "annual_frequency", "risk_rating",
     "used_in_score": bool}], "caveats"}"""
    raise NotImplementedError


def recent_events(inp: s.RecentEventsInput) -> dict:
    """Disruption days in the last N days (live Open-Meteo, not stored).
    {"days_back", "hubs": [{"hub", "name", "disruption_days": {flag: count}, "total": int,
     "events": [{"date", "flags": [...]}]}] sorted by total desc, "caveats"}"""
    raise NotImplementedError


def forecast_risk(inp: s.ForecastRiskInput) -> dict:
    """Expected disruption days in the next N days (live forecast). Same shape as recent_events
    with "days_ahead" instead of "days_back"."""
    raise NotImplementedError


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
                           "Raw FEMA National Risk Index data (all 18 hazards) for a hub's county."),
    "recent_events": (s.RecentEventsInput, recent_events,
                      "Disruption-level weather days at hubs over the last N days (live data)."),
    "forecast_risk": (s.ForecastRiskInput, forecast_risk,
                      "Disruption-level weather days forecast at hubs for the next N days (live data)."),
}


def run_tool(name: str, raw_input: dict) -> dict:
    """Validate input with the tool's model and run it. Never raises: errors become {"error", "caveats"}."""
    raise NotImplementedError
