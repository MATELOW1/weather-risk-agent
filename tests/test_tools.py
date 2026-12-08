"""Tools on the fixture DB (3 hubs). metrics/scoring/openmeteo are replaced by small fakes that
follow their documented return shapes, so these tests only check the tools' own logic."""
import pytest

from app import db, metrics, openmeteo, scoring, tools
from app import schemas as s
from tests.fixtures.make_fixture_db import build


@pytest.fixture
def portland_db(tmp_path, monkeypatch):
    """A private fixture DB with the two Portlands added (for ambiguity tests)."""
    path = build(tmp_path / "p.db")
    conn = db.connect(path)
    conn.executemany("INSERT INTO hubs VALUES (?,?,?,?,?,?,?,?)", [
        ("portland-me", "Portland (ME)", "ME", "Northeast", 43.66, -70.26, "23005", "Cumberland"),
        ("portland-or", "Portland (OR)", "OR", "West", 45.52, -122.68, "41051", "Multnomah")])
    conn.commit()
    conn.close()
    original = db.connect
    monkeypatch.setattr(db, "connect", lambda p=None: original(p or path))
    return path


def fake_score_hub(m):
    """Shape of scoring.score_hub(): winter score = snow_days, others 0."""
    comp = {"metric": "snow_days", "raw": m["snow_days"], "cap": 20.0, "normalised": 0.0,
            "weight": 0.5, "contribution": m["snow_days"], "definition": "x"}
    zero = {**comp, "metric": "gust_days", "raw": 0.0, "contribution": 0.0}
    return {"composite": m["snow_days"] / 4,
            "hazards": {"winter": {"score": m["snow_days"], "components": [comp]},
                        "wind": {"score": 0.0, "components": [zero]},
                        "flood": {"score": 0.0, "components": [zero]},
                        "heat": {"score": 0.0, "components": [zero]}},
            "top_drivers": ["winter", "wind"]}


@pytest.fixture
def fake_scoring(monkeypatch):
    snow = {"denver": 10.0, "chicago": 8.0, "miami": 0.0}
    monkeypatch.setattr(metrics, "observed_metrics",
                        lambda conn, hub: {"snow_days": snow.get(hub, 0.0), "years_covered": 2})
    monkeypatch.setattr(metrics, "nri_metrics", lambda conn, fips: {"nri_WNTW": 1.0})
    monkeypatch.setattr(scoring, "score_hub", fake_score_hub)


# ---------------------------------------------------------------- hub resolver
def test_resolve_by_id_and_name_case_insensitive():
    with db.connect() as conn:
        assert tools.resolve_hub(conn, "denver")["id"] == "denver"
        assert tools.resolve_hub(conn, "  CHICAGO ")["id"] == "chicago"


def test_resolve_ambiguous_and_exact(portland_db):
    conn = db.connect()
    with pytest.raises(tools.ToolError, match="ambiguous.*portland-me.*portland-or"):
        tools.resolve_hub(conn, "Portland")
    assert tools.resolve_hub(conn, "Portland (OR)")["id"] == "portland-or"
    assert tools.resolve_hub(conn, "portland-me")["id"] == "portland-me"


def test_unknown_hub_lists_valid_options():
    out = tools.run_tool("get_hazard_profile", {"hub": "Atlantis"})
    assert "Unknown hub 'Atlantis'" in out["error"] and "denver" in out["error"]
    assert out["caveats"] == []


# ---------------------------------------------------------------- tools
def test_list_hubs_region_filter():
    assert tools.run_tool("list_hubs", {})["count"] == 3
    out = tools.run_tool("list_hubs", {"region": "West"})
    assert [h["id"] for h in out["hubs"]] == ["denver"] and out["caveats"]


def test_weather_stat_with_fake_metrics(monkeypatch):
    calls = []

    def fake_count(conn, hub, stat, year):
        calls.append((hub, stat, year))
        return {"days_meeting": 12, "days_with_data": 366, "percent": 3.3,
                "definition": "snowfall_cm >= 0.1"}
    monkeypatch.setattr(metrics, "count_stat", fake_count)
    out = tools.run_tool("weather_stat", {"hub": "Denver", "stat": "snowfall", "year": 2024})
    assert calls == [("denver", "snowfall", 2024)]
    assert out["percent"] == 3.3 and out["hub"] == "denver"
    assert not any("partial" in c for c in out["caveats"])


def test_weather_stat_partial_year_and_missing_year(portland_db, monkeypatch):
    conn = db.connect()
    conn.execute("DELETE FROM weather_daily WHERE hub_id='denver' AND date > '2025-06-30'")
    conn.commit()
    monkeypatch.setattr(metrics, "count_stat", lambda c, h, st, y: {
        "days_meeting": 1, "days_with_data": 0 if y == 2019 else 181, "percent": 0.6,
        "definition": "x"})
    out = tools.run_tool("weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2025})
    assert "2025 is partial: data through 2025-06-30." in out["caveats"]
    out = tools.run_tool("weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2019})
    assert "No weather data for Denver in 2019" in out["error"]


def test_get_hazard_profile_marks_scored_hazards():
    out = tools.run_tool("get_hazard_profile", {"hub": "miami"})
    by_code = {h["code"]: h for h in out["hazards"]}
    assert by_code["TRND"]["name"] == "Tornado" and not by_code["TRND"]["used_in_score"]
    assert by_code["HRCN"]["used_in_score"] and by_code["HRCN"]["annual_frequency"] == 0.2
    assert "Miami-Dade County, FL" in out["caveats"][0]


def test_get_hub_risk_and_compare(fake_scoring):
    out = tools.run_tool("get_hub_risk", {"hub": "denver"})
    assert out["hazards"]["winter"]["score"] == 10.0 and out["county_name"] == "Denver"
    assert any("Fewer than 5 years" in c for c in out["caveats"])  # fake says 2 years
    out = tools.run_tool("compare_hubs", {"hubs": ["denver", "Chicago"], "hazards": ["winter"]})
    assert out["higher_by_hazard"] == {"winter": "denver"}
    assert out["comparison"][1] == {"hub": "chicago", "name": "Chicago",
                                    "winter": {"score": 8.0, "top_component": "snow_days 8.0"}}


def test_rank_hubs_clamps_top_n(monkeypatch):
    seen = {}
    monkeypatch.setattr(scoring, "score_all", lambda conn: [
        {"id": "denver", "region": "West", "years_covered": 5},
        {"id": "miami", "region": "South", "years_covered": 5}])

    def fake_rank(scored, hazard, region, top_n):
        seen.update(hazard=hazard, region=region, top_n=top_n)
        return []
    monkeypatch.setattr(scoring, "rank", fake_rank)
    out = tools.run_tool("rank_hubs", {"hazard": "wind", "region": "South", "top_n": 500})
    assert seen == {"hazard": "wind", "region": "South", "top_n": 50}
    assert out["hubs_considered"] == 1 and len(out["caveats"]) == 2


# ---------------------------------------------------------------- run_tool never raises
@pytest.mark.parametrize("name,raw", [
    ("rank_hubs", {"hazard": "tornado"}),           # not an allowed value
    ("weather_stat", {"hub": "denver"}),            # missing fields
    ("list_hubs", {"region": "West", "extra": 1}),  # unknown field
    ("no_such_tool", {}),
])
def test_run_tool_invalid_input_returns_error(name, raw):
    out = tools.run_tool(name, raw)
    assert "error" in out and out["caveats"] == []


def test_run_tool_internal_failure_returns_error(monkeypatch):
    def broken(*args):
        raise ValueError("bad data")
    monkeypatch.setattr(metrics, "count_stat", broken)
    out = tools.run_tool("weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2024})
    assert out["error"] == "Internal error in weather_stat: ValueError: bad data"
    assert tools.run_tool("compare_hubs", {"hubs": []})["error"] == "Give at least one hub to compare."


# ---------------------------------------------------------------- live tools
def fake_rows(hub_ids):
    """3 past days + today + 3 forecast days; snow on 12-06 (past) and 12-10 (future)."""
    days = ["2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08",
            "2026-12-09", "2026-12-10", "2026-12-11"]
    return {h: [{"date": d, "snowfall_cm": 6.0 if d in ("2026-12-06", "2026-12-10") and h == "denver"
                 else 0.0, "is_forecast": d > "2026-12-08"} for d in days] for h in hub_ids}


@pytest.fixture
def fake_live(monkeypatch):
    calls = []

    def fetch(hubs, past_days=7, forecast_days=7):
        calls.append((sorted(h["id"] for h in hubs), past_days, forecast_days))
        return fake_rows([h["id"] for h in hubs])
    monkeypatch.setattr(openmeteo, "fetch_daily", fetch)
    monkeypatch.setattr(metrics, "classify_day",
                        lambda row: ["heavy_snow"] if row["snowfall_cm"] >= 5 else [])
    return calls


def test_recent_events_past_days_only(fake_live):
    out = tools.run_tool("recent_events", {"days_back": 3})
    assert fake_live == [(["chicago", "denver", "miami"], 3, 1)]  # one call for all hubs
    top = out["hubs"][0]
    assert top["hub"] == "denver" and top["total"] == 1
    assert top["events"] == [{"date": "2026-12-06", "flags": ["heavy_snow"]}]
    assert out["caveats"] == [tools.LIVE_CAVEAT]


def test_forecast_risk_future_only_and_region(fake_live):
    out = tools.run_tool("forecast_risk", {"region": "West", "days_ahead": 99})
    assert out["days_ahead"] == 16
    assert [h["hub"] for h in out["hubs"]] == ["denver"]
    assert out["hubs"][0]["events"] == [{"date": "2026-12-10", "flags": ["heavy_snow"]}]


def test_live_failure_becomes_error(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("HTTP 503")
    monkeypatch.setattr(openmeteo, "fetch_daily", boom)
    out = tools.run_tool("recent_events", {"hubs": ["denver"]})
    assert out["error"] == "Live weather service unavailable: HTTP 503"


def test_every_tool_has_a_strict_schema():
    for name, (model, fn, desc) in tools.TOOLS.items():
        assert s.json_schema(model)["additionalProperties"] is False, name
