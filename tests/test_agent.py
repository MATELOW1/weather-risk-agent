"""The agent loop with a FAKE Claude client: scripted responses, no network.

Tools are replaced by small fakes too, so these tests only check the loop's own logic.
"""
import json
from types import SimpleNamespace as NS

import pytest

from app import agent, tools


def text(t):
    return NS(type="text", text=t)


def tool_use(id, name, input):
    return NS(type="tool_use", id=id, name=name, input=input)


def reply(stop_reason, *content):
    return NS(stop_reason=stop_reason, content=[NS(type="thinking", thinking="..."), *content])


def answer_json(**over):
    base = {"answer": "Denver had snow on 3.3% of days.", "hubs_referenced": ["denver"],
            "key_figures": [{"label": "Denver snowfall days 2025", "value": 3.3, "unit": "%"}],
            "assumptions": ["2025 = calendar year 2025"], "confidence": "high"}
    return json.dumps({**base, **over})


class FakeClient:
    """messages.create returns the scripted responses in order and records every call."""
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        # Copy the message list: the agent keeps appending to the same list object.
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def fake_tools(monkeypatch):
    """weather_stat succeeds with a caveat; get_hub_risk always fails."""
    def fake_run_tool(name, raw):
        if name == "weather_stat":
            return {"hub": raw["hub"], "percent": 3.3, "caveats": ["Gridded data.", "2026 is partial."]}
        return {"error": f"Unknown hub '{raw.get('hub')}'.", "caveats": []}
    monkeypatch.setattr(agent, "run_tool", fake_run_tool)


def test_one_tool_step_then_answer():
    client = FakeClient(
        reply("tool_use", tool_use("t1", "weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2025})),
        reply("end_turn", text(answer_json())))
    result = agent.run_turn([], "What % of days in Denver in 2025 had snowfall?", client)

    assert result.answer.key_figures[0].value == 3.3
    assert [c.name for c in result.tool_calls] == ["weather_stat"]
    assert result.tool_calls[0].output["percent"] == 3.3
    # Request shape: strict tools + FinalAnswer schema on every call, no forced tool_choice.
    first = client.calls[0]
    assert first["tools"][0]["strict"] is True and len(first["tools"]) == len(tools.TOOLS)
    assert first["output_config"]["format"]["type"] == "json_schema"
    assert "tool_choice" not in first
    # Second call carries the assistant's full content (incl. thinking) and the tool result.
    sent = client.calls[1]["messages"]
    assert sent[1]["content"][0].type == "thinking"
    assert sent[2]["content"][0]["tool_use_id"] == "t1" and sent[2]["content"][0]["is_error"] is False


def test_invalid_json_then_valid_retry():
    client = FakeClient(reply("end_turn", text("not json")),
                        reply("end_turn", text(answer_json())))
    result = agent.run_turn([], "hi", client)
    assert result.answer.confidence == "high"
    assert client.calls[1]["tool_choice"] == {"type": "none"}
    assert "not valid JSON" in client.calls[1]["messages"][-1]["content"][0]["text"]


def test_invalid_twice_gives_fallback():
    client = FakeClient(reply("end_turn", text("{}")), reply("end_turn", text("still bad")))
    result = agent.run_turn([], "hi", client)
    assert result.answer.confidence == "low" and result.answer.assumptions


def test_tool_errors_are_passed_back_together():
    client = FakeClient(
        reply("tool_use", tool_use("a", "get_hub_risk", {"hub": "atlantis"}),
              tool_use("b", "weather_stat", {"hub": "denver", "stat": "snowfall", "year": 2025})),
        reply("end_turn", text(answer_json(confidence="medium"))))
    agent.run_turn([], "q", client)
    results = client.calls[1]["messages"][-1]["content"]  # ONE user message with both results
    assert [(r["tool_use_id"], r["is_error"]) for r in results] == [("a", True), ("b", False)]
    assert "Unknown hub" in json.loads(results[0]["content"])["error"]


def test_refusal_gives_polite_fallback():
    client = FakeClient(reply("refusal"))
    result = agent.run_turn([], "something bad", client)
    assert result.answer.confidence == "low" and "can't help" in result.answer.answer
    assert len(client.calls) == 1


def test_step_limit_forces_final_call_without_tools():
    looping = [reply("tool_use", tool_use(f"t{i}", "weather_stat", {"hub": "denver"}))
               for i in range(agent.MAX_STEPS)]
    client = FakeClient(*looping, reply("end_turn", text(answer_json())))
    result = agent.run_turn([], "q", client)
    assert len(client.calls) == agent.MAX_STEPS + 1
    last = client.calls[-1]
    assert last["tool_choice"] == {"type": "none"}
    # The note rides in the same user message as the last tool results.
    assert last["messages"][-1]["content"][-1]["text"] == agent.STEP_LIMIT_NOTE
    assert len(result.tool_calls) == agent.MAX_STEPS


def test_caveats_collected_and_deduplicated():
    client = FakeClient(
        reply("tool_use", tool_use("a", "weather_stat", {"hub": "denver"}),
              tool_use("b", "weather_stat", {"hub": "chicago"})),
        reply("end_turn", text(answer_json())))
    result = agent.run_turn([], "q", client)
    assert result.data_caveats == ["Gridded data.", "2026 is partial."]


def test_empty_assumptions_are_filled_in():
    client = FakeClient(reply("end_turn", text(answer_json(assumptions=[]))))
    result = agent.run_turn([], "q", client)
    assert result.answer.assumptions == [agent.NO_ASSUMPTIONS]


def test_history_grows_across_turns():
    client = FakeClient(
        reply("tool_use", tool_use("a", "weather_stat", {"hub": "denver"})),
        reply("end_turn", text(answer_json())),
        reply("end_turn", text(answer_json(answer="Chicago: 2.0%"))))
    first = agent.run_turn([], "Denver?", client)
    assert len(first.history) == 4  # user, assistant(tool_use), user(tool_result), assistant(answer)
    second = agent.run_turn(first.history, "And Chicago?", client)
    assert len(second.history) == 6
    assert client.calls[2]["messages"][0]["content"] == "Denver?"  # earlier turn was sent again
    assert second.tool_calls == [] and second.data_caveats == []    # only THIS turn's tools


def test_llm_failure_raises_runtime_error():
    import anthropic

    class Broken(FakeClient):
        def create(self, **kwargs):
            raise anthropic.APIConnectionError(request=None)
    with pytest.raises(RuntimeError, match="could not be reached"):
        agent.run_turn([], "q", Broken())
