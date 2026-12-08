"""The agent loop: Claude + our tools -> a schema-valid FinalAnswer.

Owned by lane C. Design (see docs/DECISIONS.md):
  * every request sends the tools (strict schemas) AND output_config.format = FinalAnswer schema;
  * the model calls tools as needed (tool_choice auto); when it stops, its text IS the
    FinalAnswer JSON (structured outputs guarantee the shape); we validate with Pydantic;
  * forced tool_choice is not used (Claude Opus 5.5 rejects it).

One turn, top to bottom:
  1. add the user's message to the conversation;
  2. call Claude; if it asks for tools, run them all and send all results back in one message;
     repeat (at most MAX_STEPS calls);
  3. if the step limit is hit, ask once more with tools switched off (tool_choice "none");
  4. parse the final text as FinalAnswer; if invalid, show Claude the error and retry once;
     if still invalid (or refused / cut off), use a polite fallback answer.
"""
import json
from dataclasses import dataclass, field

import anthropic
from pydantic import ValidationError

from app.config import MODEL
from app.prompts import system_prompt
from app.schemas import FinalAnswer, ToolCall, json_schema
from app.tools import TOOLS, run_tool

MAX_STEPS = 8          # LLM calls that may use tools, per turn
MAX_TOKENS = 16000     # includes adaptive thinking tokens

# Sent on every call: strict tool schemas, and the FinalAnswer schema for the final text.
TOOL_SPECS = [{"name": name, "description": desc, "strict": True, "input_schema": json_schema(model)}
              for name, (model, _fn, desc) in TOOLS.items()]
OUTPUT_CONFIG = {"effort": "medium",
                 "format": {"type": "json_schema", "schema": json_schema(FinalAnswer)}}

STEP_LIMIT_NOTE = ("Tool step limit reached. Do not call more tools: give your final answer now "
                   "using only the tool results above.")
NO_ASSUMPTIONS = "No interpretation assumptions were stated by the model."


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
    client = client or anthropic.Anthropic()
    messages = history + [{"role": "user", "content": message}]
    tool_calls: list[ToolCall] = []

    # Step 2: let Claude call tools until it stops asking for them.
    for _ in range(MAX_STEPS):
        response = call_llm(client, messages)
        if response.stop_reason == "tool_use":
            messages.append({"role": "user", "content": run_tools(response.content, tool_calls)})
        elif response.stop_reason != "pause_turn":  # pause_turn: just call again to continue
            break
    else:
        # Step 3: still wanted tools after MAX_STEPS calls -> one last call with tools off.
        add_user_note(messages, STEP_LIMIT_NOTE)
        response = call_llm(client, messages, tool_choice={"type": "none"})

    # Step 4: turn the final response into a FinalAnswer.
    answer = parse_answer(client, messages, response)
    if not answer.assumptions:  # the schema allows an empty list; our contract does not
        answer.assumptions = [NO_ASSUMPTIONS]

    caveats = [c for call in tool_calls for c in call.output.get("caveats", [])]
    return TurnResult(answer=answer, data_caveats=list(dict.fromkeys(caveats)),  # de-dup, keep order
                      tool_calls=tool_calls, history=messages)


def call_llm(client, messages: list, **extra):
    """One Messages API call; appends Claude's full reply (incl. thinking blocks) to `messages`."""
    try:
        response = client.messages.create(
            model=MODEL, max_tokens=MAX_TOKENS, system=system_prompt(), tools=TOOL_SPECS,
            output_config=OUTPUT_CONFIG, messages=messages, **extra)
    except anthropic.APIError as e:  # the SDK has already retried 429/5xx
        raise RuntimeError(f"The language model could not be reached: {e}") from e
    # Thinking blocks must be passed back unchanged, so keep the content exactly as received.
    messages.append({"role": "assistant", "content": response.content})
    return response


def run_tools(content: list, tool_calls: list[ToolCall]) -> list[dict]:
    """Run every tool_use block of one response; return ALL results for ONE user message."""
    results = []
    for block in content:
        if block.type != "tool_use":
            continue
        output = run_tool(block.name, block.input)  # never raises
        tool_calls.append(ToolCall(name=block.name, input=block.input, output=output))
        results.append({"type": "tool_result", "tool_use_id": block.id,
                        "content": json.dumps(output, default=str),
                        "is_error": "error" in output})  # failed tools are reported, not dropped
    return results


def add_user_note(messages: list, text: str) -> None:
    """Add a text note as the next user input (inside the pending tool-results message if any,
    because two user messages in a row are not allowed to be split)."""
    if messages[-1]["role"] == "user":
        messages[-1]["content"].append({"type": "text", "text": text})
    else:
        messages.append({"role": "user", "content": [{"type": "text", "text": text}]})


def parse_answer(client, messages: list, response) -> FinalAnswer:
    """Validate the final text as FinalAnswer; one retry with the error, then a fallback."""
    if response.stop_reason == "refusal":
        return fallback("I can't help with that request. I can answer questions about weather "
                        "risk at our distribution hubs.")
    if response.stop_reason == "max_tokens":
        return fallback("My answer was cut off because it got too long. Please ask a narrower question.")
    try:
        return FinalAnswer.model_validate_json(final_text(response))
    except ValidationError as e:
        add_user_note(messages, f"Your final answer was not valid JSON for the required schema: "
                                f"{e}. Reply again with the corrected JSON only.")
    retry = call_llm(client, messages, tool_choice={"type": "none"})
    try:
        return FinalAnswer.model_validate_json(final_text(retry))
    except ValidationError:
        return fallback("Sorry, I could not produce a valid answer. Please try rephrasing the question.")


def final_text(response) -> str:
    """The answer JSON = all text blocks of the response (thinking blocks are skipped)."""
    return "".join(block.text for block in response.content if block.type == "text")


def fallback(text: str) -> FinalAnswer:
    return FinalAnswer(answer=text, hubs_referenced=[], key_figures=[],
                       assumptions=["System fallback reply: the model gave no usable answer."],
                       confidence="low")
