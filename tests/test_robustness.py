"""End-to-end robustness through the HTTP API (T19): real tools on the fixture DB,
fake LLM client (scripted responses, no network).

Covers: tool errors are handled (unknown hub, a tool crashing inside), missing session id,
and an unreachable LLM.
"""
import anthropic
import httpx
import pytest
from fastapi.testclient import TestClient

from app import agent, api, metrics
from tests.test_agent import FakeClient, answer_json, reply, text, tool_use

http = TestClient(api.app)


def use_fake_llm(monkeypatch, *responses) -> FakeClient:
    """Make agent.run_turn's `anthropic.Anthropic()` return our scripted fake."""
    fake = FakeClient(*responses)
    monkeypatch.setattr(agent.anthropic, "Anthropic", lambda: fake)
    return fake


def test_unknown_hub_tool_error_still_gives_valid_answer(monkeypatch):
    fake = use_fake_llm(
        monkeypatch,
        reply("tool_use", tool_use("t1", "get_hub_risk", {"hub": "springfield"})),
        reply("end_turn", text(answer_json(answer="Springfield is not one of our hubs.",
                                           hubs_referenced=[], key_figures=[], confidence="low"))))
    r = http.post("/chat", json={"message": "How risky is Springfield?"})  # no session_id at all

    assert r.status_code == 200
    body = r.json()
    assert body["session_id"]                                   # a new session was created
    assert "error" in body["tool_calls"][0]["output"]           # real tool reported the problem...
    sent_back = fake.calls[1]["messages"][-1]["content"][0]
    assert sent_back["is_error"] is True                        # ...and the LLM was told it failed
    assert body["answer"]["confidence"] == "low"


def test_tool_crash_is_contained(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("disk on fire")
    monkeypatch.setattr(metrics, "count_stat", boom)
    use_fake_llm(
        monkeypatch,
        reply("tool_use", tool_use("t1", "weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2025})),
        reply("end_turn", text(answer_json(key_figures=[], confidence="low"))))
    r = http.post("/chat", json={"message": "Denver snow 2025?", "session_id": None})

    assert r.status_code == 200
    assert "error" in r.json()["tool_calls"][0]["output"]


def test_llm_unreachable_gives_502(monkeypatch):
    class Down:
        messages = None
    down = Down()
    down.messages = down

    def create(**kwargs):
        raise anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com"))
    down.create = create
    monkeypatch.setattr(agent.anthropic, "Anthropic", lambda: down)

    r = http.post("/chat", json={"message": "hello"})
    assert r.status_code == 502
    assert "could not be reached" in r.json()["detail"]


@pytest.mark.parametrize("payload", [{}, {"session_id": "abc"}])
def test_missing_message_rejected(payload):
    assert http.post("/chat", json=payload).status_code == 422
