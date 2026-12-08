"""All JSON shapes in one place (Pydantic models).

The same models serve three purposes:
  1. tool input schemas sent to the LLM (see tool_schema()),
  2. the LLM's final-answer schema (FinalAnswer, enforced by the API's structured outputs),
  3. the HTTP API request/response bodies (FastAPI reads them directly).
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict

# Must match the hazards in config/scoring.toml (checked by tests/test_contracts.py).
Hazard = Literal["winter", "wind", "flood", "heat", "storm"]
HazardOrComposite = Literal["composite", "winter", "wind", "flood", "heat", "storm"]
Region = Literal["Northeast", "Midwest", "South", "West"]
# Descriptive daily stats for weather_stat (definitions in app/metrics.py STAT_DEFS).
Stat = Literal["snowfall", "heavy_snow", "extreme_cold", "damaging_gust",
               "heavy_rain", "wet_day", "extreme_heat"]


class Strict(BaseModel):
    """Base: unknown fields are rejected (and the JSON schema says additionalProperties=false)."""
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- tool inputs
class ListHubsInput(Strict):
    region: Region | None = None


class RankHubsInput(Strict):
    hazard: HazardOrComposite
    region: Region | None = None
    top_n: int = 5


class GetHubRiskInput(Strict):
    hub: str  # hub id or name, e.g. "dallas" or "Dallas"


class CompareHubsInput(Strict):
    hubs: list[str]
    hazards: list[Hazard] | None = None  # None = all hazards


class WeatherStatInput(Strict):
    hub: str
    stat: Stat
    year: int


class GetHazardProfileInput(Strict):
    hub: str


class RecentEventsInput(Strict):
    hubs: list[str] | None = None    # either hubs ...
    region: Region | None = None     # ... or a region (neither = all hubs)
    days_back: int = 7


class ForecastRiskInput(Strict):
    hubs: list[str] | None = None
    region: Region | None = None
    days_ahead: int = 7


# ---------------------------------------------------------------- LLM final answer
class KeyFigure(Strict):
    label: str    # e.g. "Denver snowfall days 2025"
    value: float  # must come from a tool result, never invented
    unit: str     # e.g. "%", "days/yr", "score 0-100"


class FinalAnswer(Strict):
    answer: str                    # the reply shown to the analyst
    hubs_referenced: list[str]     # hub ids the answer talks about
    key_figures: list[KeyFigure]   # the numbers the answer relies on
    assumptions: list[str]         # how the question was interpreted (at least one)
    confidence: Literal["high", "medium", "low"]


# ---------------------------------------------------------------- HTTP API
class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None  # missing or unknown -> a new session is started


class ToolCall(BaseModel):
    name: str
    input: dict
    output: dict


class ChatResponse(BaseModel):
    session_id: str
    answer: FinalAnswer             # written by the LLM
    data_caveats: list[str]         # written by our code (collected from tool results), NOT by the LLM
    tool_calls: list[ToolCall]      # evidence: which tools ran and what they returned


# ---------------------------------------------------------------- helpers
def json_schema(model: type[BaseModel]) -> dict:
    """Pydantic JSON schema, minus decorative keys ('title', 'default') the API doesn't need."""
    def clean(node):
        if isinstance(node, dict):
            return {k: clean(v) for k, v in node.items() if k not in ("title", "default")}
        if isinstance(node, list):
            return [clean(v) for v in node]
        return node
    return clean(model.model_json_schema())
