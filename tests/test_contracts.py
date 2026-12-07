"""Phase-0 sanity checks: config loads, schemas build, fixture DB has the expected rows."""
from app import db, schemas
from app.config import CFG, HAZARDS


def test_hazard_weights_sum_to_one():
    for hazard in HAZARDS:
        total = sum(inp["weight"] for inp in CFG["hazards"][hazard].values())
        assert abs(total - 1.0) < 1e-9, hazard
    assert abs(sum(CFG["composite"].values()) - 1.0) < 1e-9


def test_schemas_are_strict():
    schema = schemas.json_schema(schemas.RankHubsInput)
    assert schema["additionalProperties"] is False
    assert "title" not in schema


def test_fixture_db_rows():
    conn = db.connect()
    assert conn.execute("SELECT COUNT(*) FROM hubs").fetchone()[0] == 3
    assert conn.execute("SELECT COUNT(*) FROM weather_daily").fetchone()[0] == 3 * 731
