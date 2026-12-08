"""HTTP API tests (FastAPI TestClient, no real server, no LLM: the agent is the stub or a fake)."""
import pytest
from fastapi.testclient import TestClient

from app import api
from app.agent import TurnResult
from app.schemas import ChatResponse, FinalAnswer

client = TestClient(api.app)


def fake_run_turn(calls: list):
    """A fake agent that records the history length it receives and appends two messages."""
    def run_turn(history, message):
        calls.append(len(history))
        answer = FinalAnswer(answer="ok", hubs_referenced=[], key_figures=[],
                             assumptions=["test"], confidence="high")
        return TurnResult(answer=answer, data_caveats=[], tool_calls=[],
                          history=history + [{"role": "user", "content": message},
                                             {"role": "assistant", "content": "ok"}])
    return run_turn


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_index_serves_html():
    r = client.get("/")
    assert r.status_code == 200
    assert "text/html" in r.headers["content-type"]
    assert "Weather Risk Intelligence Agent" in r.text


def test_chat_new_session_and_valid_response(monkeypatch):
    monkeypatch.setattr(api.agent, "run_turn", fake_run_turn([]))  # never call the real LLM in tests
    r = client.post("/chat", json={"message": "Hello"})
    assert r.status_code == 200
    body = ChatResponse.model_validate(r.json())  # raises if the shape is wrong
    assert body.session_id in api.SESSIONS


def test_follow_up_reuses_session(monkeypatch):
    calls = []
    monkeypatch.setattr(api.agent, "run_turn", fake_run_turn(calls))
    sid = client.post("/chat", json={"message": "first"}).json()["session_id"]
    r = client.post("/chat", json={"message": "second", "session_id": sid})
    assert r.json()["session_id"] == sid
    assert calls == [0, 2]  # the second turn saw the first turn's history


def test_unknown_session_starts_new(monkeypatch):
    calls = []
    monkeypatch.setattr(api.agent, "run_turn", fake_run_turn(calls))
    r = client.post("/chat", json={"message": "hi", "session_id": "does-not-exist"})
    assert r.json()["session_id"] != "does-not-exist"
    assert calls == [0]


def test_agent_failure_returns_502(monkeypatch):
    def boom(history, message):
        raise RuntimeError("LLM unavailable")
    monkeypatch.setattr(api.agent, "run_turn", boom)
    r = client.post("/chat", json={"message": "hi"})
    assert r.status_code == 502
    assert "LLM unavailable" in r.json()["detail"]


@pytest.mark.parametrize("message", ["", "   "])
def test_blank_message_rejected(message):
    assert client.post("/chat", json={"message": message}).status_code == 400


def test_hubs_from_fixture_db():
    hubs = client.get("/hubs").json()
    assert [h["id"] for h in hubs] == ["chicago", "denver", "miami"]
    assert set(hubs[0]) == {"id", "name", "state", "region", "county_name"}


def test_scores_uses_scoring(monkeypatch):
    seen = {}
    monkeypatch.setattr(api.scoring, "score_all", lambda conn: ["scored"])
    def fake_rank(scored, hazard, region=None, top_n=5):
        seen.update(scored=scored, hazard=hazard, region=region, top_n=top_n)
        return [{"rank": 1, "hub_id": "chicago", "name": "Chicago", "region": "Midwest", "score": 70.0}]
    monkeypatch.setattr(api.scoring, "rank", fake_rank)
    r = client.get("/scores", params={"hazard": "winter", "region": "Midwest", "top_n": 3})
    assert r.status_code == 200
    assert r.json()[0]["hub_id"] == "chicago"
    assert seen == {"scored": ["scored"], "hazard": "winter", "region": "Midwest", "top_n": 3}


@pytest.mark.parametrize("params", [{"hazard": "tornado"}, {"region": "Europe"}])
def test_scores_invalid_params(params):
    assert client.get("/scores", params=params).status_code == 400
