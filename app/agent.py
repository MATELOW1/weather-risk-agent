"""The agent loop: Claude + our tools -> a schema-valid FinalAnswer.

Owned by lane C. Contract fixed in Phase 0. This stub returns a canned answer so the API/UI
(lane D) can be built before the real loop exists.

Design (see docs/DECISIONS.md):
  * every request sends the tools (strict schemas) AND output_config.format = FinalAnswer schema;
  * the model calls tools as needed (tool_choice auto); when it stops, its text IS the
    FinalAnswer JSON (structured outputs guarantee the shape); we validate with Pydantic;
  * forced tool_choice is not used (Claude Opus 5.5 rejects it).
"""
from dataclasses import dataclass, field

from app.schemas import FinalAnswer, ToolCall


@dataclass
class TurnResult:
    answer: FinalAnswer
    data_caveats: list[str]           # collected from tool outputs, de-duplicated, in order
    tool_calls: list[ToolCall]
    history: list = field(default_factory=list)  # full message list to pass into the next turn


def run_turn(history: list, message: str, client=None) -> TurnResult:
    """Answer one user message given the prior conversation `history` (list of API messages).

    `client` = an anthropic.Anthropic instance (tests pass a fake). Never raises for tool
    errors; raises RuntimeError only if the LLM call itself fails after retries.
    """
    # STUB (Phase 0): canned answer so lanes can work in parallel.
    answer = FinalAnswer(answer=f"(stub agent) You asked: {message}", hubs_referenced=[],
                         key_figures=[], assumptions=["Stub agent: no data was consulted."],
                         confidence="low")
    new_history = history + [{"role": "user", "content": message},
                             {"role": "assistant", "content": answer.model_dump_json()}]
    return TurnResult(answer=answer, data_caveats=["Stub agent in use."], tool_calls=[],
                      history=new_history)
