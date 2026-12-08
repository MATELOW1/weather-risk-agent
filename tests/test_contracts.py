"""Phase-0 sanity checks: config loads, schemas build, fixture DB has the expected rows."""
from app import db, schemas
from app.config import CFG, HAZARDS


def test_hazard_weights_sum_to_one():
    for hazard in HAZARDS:
        total = sum(inp["weight"] for inp in CFG["hazards"][hazard].values())
        assert abs(total - 1.0) < 1e-9, hazard
    assert abs(sum(CFG["composite"].values()) - 1.0) < 1e-9


def test_live_config_matches_schemas():
    """The real config/scoring.toml (other tests use a frozen copy): weights sum to 1,
    and its hazards are exactly the ones the LLM schemas allow."""
    import tomllib
    from typing import get_args
    from app.config import ROOT
    live = tomllib.loads((ROOT / "config" / "scoring.toml").read_text(encoding="utf-8"))
    assert set(live["composite"]) == set(get_args(schemas.Hazard))
    assert abs(sum(live["composite"].values()) - 1.0) < 1e-9
    for hazard in live["composite"]:
        total = sum(inp["weight"] for inp in live["hazards"][hazard].values())
        assert abs(total - 1.0) < 1e-9, hazard


def test_schemas_are_strict():
    schema = schemas.json_schema(schemas.RankHubsInput)
    assert schema["additionalProperties"] is False
    assert "title" not in schema


def test_fixture_db_rows():
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM hubs").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM weather_daily").fetchone()[0] == 3 * 731
