# Architecture

**Weather Risk Intelligence Agent.** It helps logistics analysts decide which of 50 US
distribution hubs are most exposed to weather disruption.

**Core idea: Python does the numbers, the LLM does the conversation.**
- Every score, ranking and count is computed by plain, deterministic Python from stored data.
- Claude only chooses which tool to call, reads the result, and explains it.
- Claude answers in a JSON schema that the API enforces.

Every design decision and its reason: [DECISIONS.md](DECISIONS.md).

---

## 1. Components and data flow

```mermaid
flowchart LR
    UI["Chat UI<br/>static/index.html"] -->|POST /chat| API["FastAPI<br/>app/api.py<br/>(sessions in memory)"]
    API --> AGENT["Agent loop<br/>app/agent.py"]
    AGENT <-->|"tool calls / JSON answer"| CLAUDE[("Claude API<br/>claude-opus-5-5")]
    AGENT --> TOOLS["8 tools<br/>app/tools.py"]
    TOOLS --> SCORING["Scoring<br/>app/scoring.py + metrics.py"]
    SCORING --> DB[("SQLite<br/>data/risk.db")]
    TOOLS --> DB
    TOOLS -->|"last / next days"| LIVE["Open-Meteo forecast API<br/>(live)"]
    INGEST["Ingest (one-off)<br/>python -m app.ingest"] --> DB
    INGEST -.-> OM["Open-Meteo archive"]
    INGEST -.-> NRI["FEMA NRI<br/>(ArcGIS)"]
    CFG["config/scoring.toml<br/>thresholds, caps, weights"] --> SCORING
```

**One chat turn:**

1. The UI sends `{message, session_id}` to `POST /chat`. The API looks up the session's
   message history, or starts a new session.
2. The agent sends the history, the system prompt and the 8 tool definitions to Claude.
3. If Claude asks for tools, the agent runs them and sends back the results, all in one
   message. It repeats this up to 8 times.
4. Claude's final reply must match the `FinalAnswer` JSON schema, which the API enforces
   through structured outputs:
   `{answer, hubs_referenced, key_figures, assumptions (≥1), confidence}`.
5. The API returns that answer, plus `data_caveats` and the list of tool calls.
   - `data_caveats` are fixed notes that the tools attach to their results (e.g. "model
     data, not station data").
   - Code collects them; the LLM does not write them. The UI shows them in a separate grey
     box, *"System data notes (not AI-generated)"*.

If Claude's final JSON is invalid, the agent sends back the validation error and retries
once with tools turned off. If that fails, or if Claude refuses or runs out of tokens, the
agent returns a fixed fallback answer with confidence "low". A failing tool never crashes the turn: the error goes back to Claude, which explains
it to the user.

---

## 2. Repository structure

```
app/
  api.py          FastAPI: POST /chat, GET /hubs, /scores, /health; serves the UI
  agent.py        tool-use loop + structured final answer (~145 lines)
  prompts.py      system prompt (rules: numbers only from tools, state assumptions, ...)
  tools.py        the 8 tools the LLM can call; never raise, errors become {"error": ...}
  schemas.py      all Pydantic models: tool inputs, FinalAnswer, API request/response
  scoring.py      0-100 scores with a full breakdown, rankings
  metrics.py      disruption-day counts and weather stats from daily rows
  openmeteo.py    live Open-Meteo client (+ replay mode for evals)
  config.py       loads .env and config/scoring.toml
  db.py           SQLite schema and connection
  cli.py          terminal chat (same agent, no server)
  ingest/         one-off data load: hubs.py, nri.py, weather.py
config/scoring.toml   every threshold, cap and weight, each commented
data/hubs.json        the 50 hubs (name, state, region, lat/lon)
data/risk.db          SQLite database built by the ingest
static/index.html     chat UI (plain HTML + JS, no build step; mic button for voice input)
tests/                pytest on a small synthetic DB (no network, no API key)
evals/                agent eval: cases.json, run.py, recorded live-weather snapshot
docs/                 this file, DECISIONS.md, TASKS.md
```

---

## 3. Data and storage

| Data | Source | Stored? |
|---|---|---|
| 50 hubs: name, Census region, lat/lon, county | `data/hubs.json`; county from FEMA ArcGIS | SQLite `hubs` |
| Daily weather 2021 to the ingest date: snowfall, rain, max gust, min/max temperature | Open-Meteo archive (ERA5-based model data) | SQLite `weather_daily` (~108k rows) |
| FEMA National Risk Index: 18 hazards per county, annual frequency + rating | FEMA NRI (Dec 2025) via ArcGIS | SQLite `nri` (900 rows) |
| Last 14 days / next 16 days | Open-Meteo forecast API | **No**, fetched live per question |
| Chat sessions | — | In memory (a dict in `api.py`) |

**Why SQLite**
- About 10 MB, written once by the ingest, then mostly read.
- It's a single file with no server, and it can be committed to the repo.
- WAL mode allows concurrent reads.
- Postgres would only pay off with many writers or several app servers.

**Why not store live data.** Recent and forecast weather change every hour, so one API call
per question is simpler than a cache and is always fresh. This assumes the API is available.
If the call fails, the tool returns a readable error.

**Sessions in memory.** Simplest choice for a single-process demo. Sessions are lost on
restart and never expire (TTL is a follow-up).

---

## 4. Scoring

Each hazard gets a **0–100 exposure score**:

```
normalised(input) = min(100, value / cap × 100)          fixed cap, not relative to other hubs
hazard score      = Σ weight × normalised                 weights within a hazard sum to 1
composite         = mean of the 5 hazard scores (0.2 each)
```

| Hazard | Inputs (weight; cap) |
|---|---|
| **winter** | heavy-snow days/yr ≥5 cm (0.5; 10) · extreme-cold days/yr ≤−15 °C (0.3; 50) · NRI winter weather (0.2; 25/yr) |
| **wind** (hurricane) | damaging-gust days/yr ≥75 km/h (0.4; 10) · NRI hurricane (0.6; 0.25/yr) |
| **flood** | heavy-rain days/yr ≥50 mm (0.5; 5) · NRI inland flood (0.25; 5.64/yr) · NRI coastal flood (0.25; 4.8/yr) |
| **heat** | extreme-heat days/yr ≥38 °C (0.7; 100) · NRI heat wave (0.3; 17.8/yr) |
| **storm** (thunderstorms) | NRI tornado (0.4; 0.87/yr) · NRI hail (0.3; 8.17/yr) · NRI strong wind (0.3; 6.19/yr) |

**What the inputs are**
- **Observed inputs** are average disruption days per year over 2021–2025. A "disruption
  day" is a day beyond a fixed threshold.
- **NRI inputs** are FEMA's annual event frequencies for the hub's county. They add the long
  record that 5 years of weather can't (e.g. hurricanes).

**How the caps were set**
- NRI caps are the national 95th percentile over all 3,232 counties. Inland flood uses the
  99th, because at the 95th, 21 of our 50 hubs were capped.
- Observed caps are roughly the highest value among our hubs, set once and then fixed.

**What a score means.** It is an index, not a probability: 100 means every input is at or
beyond its cap. Fixed caps keep scores stable, so adding a hub never moves another hub's
score.

**Example: Dallas storm = 91.1**

| Input | Raw | Cap | Normalised | × weight | Contribution |
|---|---|---|---|---|---|
| tornado | 0.93/yr | 0.87 | 100 | 0.4 | 40.0 |
| hail | 8.92/yr | 8.17 | 100 | 0.3 | 30.0 |
| strong wind | 4.36/yr | 6.19 | 70.4 | 0.3 | 21.1 |

The tools return this full breakdown, so the agent can explain any score from its
components. Run `python -m app.scoring` to print the current rankings.

---

## 5. The LLM contract

**Tools.** The LLM sees 8 tools. Every input is a strict JSON schema generated from a
Pydantic model, with no extra fields allowed.

| Tool | Answers |
|---|---|
| `list_hubs` | Which hubs exist (optionally by region) |
| `rank_hubs` | Top N hubs by one hazard or by the composite, optionally within a region |
| `get_hub_risk` | One hub's full breakdown: all hazards and their components |
| `compare_hubs` | Several hubs side by side |
| `weather_stat` | "% of days with snowfall in Denver in 2024": count/percent for one calendar year |
| `get_hazard_profile` | All 18 NRI hazards for the hub's county, incl. ones not scored |
| `recent_events` | Disruption-level days in the last N days (live) |
| `forecast_risk` | Disruption-level days forecast for the next N days (live) |

**Final answer.** Claude must answer in the `FinalAnswer` schema:
- `assumptions` must contain at least one item;
- `key_figures` may only hold numbers copied from tool outputs;
- `confidence` is high, medium or low.

**Prompt rules.**
- Every number must come from a tool result.
- Explain scores through their components.
- Rank with tools, never by reasoning.
- State how the question was interpreted.
- For "why" questions, also mention big NRI hazards that the score doesn't use.
- Decline off-topic questions.

**Model settings.** `claude-opus-5-5` with adaptive thinking and effort "medium". Forced
`tool_choice` isn't supported together with thinking on this model, so the final answer uses
structured outputs instead of a forced "submit" tool (DECISIONS N1).

---

## 6. Evaluation

**pytest: 79 tests, no network, no API key.** They run on a 3-hub synthetic database with
hand-computed answers. They cover:
- metrics and scoring math;
- every tool, including errors (unknown hub, a tool that crashes);
- the agent loop with a fake LLM;
- the API: a missing or unknown session gives a new session, a blank message is rejected,
  an agent failure returns 502;
- the live client's date handling;
- a check that the live config's hazards match the schema.

**Agent eval (`python -m evals.run`): 21 cases, 24 turns, real Claude calls.**

Case categories:
- rankings, comparisons and historical stats;
- "why" questions;
- recent/forecast weather;
- multi-turn follow-ups;
- off-topic questions;
- an unknown hub.

Checks on each turn:
- the answer matches the schema (and isn't the fallback);
- assumptions are present;
- the expected tools were called with the right arguments;
- **no made-up numbers**: every number in the answer must appear in this session's tool
  outputs or messages, allowing for rounding and simple differences;
- the answer matches ground truth computed from the database at run time;
- refusals and graceful errors.

Live-weather cases replay a recorded API response
(`evals/fixtures/openmeteo_snapshot.json`), so their expected answers stay fixed. `--live`
runs them against the real API.

**Latest full run (2026-12-08, 5 hazards incl. storm): 24/24 turns and 142/142 checks passed,
with no made-up numbers in any turn.** All three "why" cases called `get_hazard_profile`.
Report: [`evals/results/full-run-5-hazards.json`](../evals/results/full-run-5-hazards.json).

---

## 7. Assumptions and limitations

**Data**
- **Model data, not weather stations.** Open-Meteo history is ERA5-based (~10–25 km grid).
  It underestimates snowfall and local heavy rain (e.g. Buffalo shows ~4 heavy-snow
  days/yr). Scores are meaningful relative to each other; absolute day counts run low.
- **NRI is per county.** Large counties have more recorded events, so big-metro hubs look
  more exposed than a point location would be.
- **5-year window (2021–2025).** Rare events (a hurricane landfall) may be missing from the
  observed data. NRI's longer record covers this partly.
- **Stored history ends at the ingest date** (currently 2026-12-02). Newer days are only
  reachable through the live tools.

**Scoring: all numbers are assumptions, all in `config/scoring.toml`**
- **Thresholds** (e.g. ≥5 cm snow = a disruption day) are reasonable guesses, not the
  company's hub-closure history.
- **Caps** are judgment calls (95th/99th percentile, or our hubs' maximum).
- **Equal hazard weights.** Without cost data there was no basis to weight one hazard above
  another.
- **Storm weights** (tornado 0.4, hail 0.3, strong wind 0.3): tornadoes weigh most because
  they do the most damage to a site.
- **The composite is a mean.** A hub with one extreme hazard ranks below hubs that are
  moderate on everything. Phoenix: heat 100, overall 13th. Hazard-specific
  questions use the hazard score.

**Found in manual testing (and what we did)**
- **Latency:** about 10 s per answer (Opus with thinking, usually 2–4 tool calls).
  Acceptable for an analyst tool; a smaller model or lower effort would be faster.
- **Confidence is the LLM's own judgment**, guided by a rubric in the prompt: high =
  answered directly from tool data, medium = needed interpretation, low = couldn't answer.
  It measures how directly the answer came from data, **not how reliable the data is**. It
  ignores capped inputs, partial years and model-data error.
- **Capped inputs hide differences.** Hubs at the cap on an input look the same on it. In
  the Miami vs. Houston comparison, both were at the inland-flood cap and Miami was also at
  the hurricane cap.
  - We raised the inland-flood cap to the 99th percentile: capped hubs went from 21 to 7
    (Houston and Miami are no longer among them).
  - 27 of 50 hubs still have at least one input at its cap.
- **Unscored hazards.** Dallas first ranked 11th because hail and tornado (its biggest NRI
  hazards) weren't scored. We added the **storm** hazard and Dallas is now 2nd.
  - Other NRI hazards (lightning, drought, wildfire, earthquake, …) are still not scored.
  - For "why" questions the agent checks `get_hazard_profile` and names any big ones.
- **Calendar years only.** `weather_stat` can't answer "the last 12 months".

**System**
- Sessions live in memory: lost on restart, no expiry, no per-session lock.
- No authentication; it runs as a single process.
- Live tools assume Open-Meteo is available; if not, the tool returns a readable error.

---

## 8. Next steps

1. **Financial-loss model.** Cost per disruption day per hub, giving expected annual loss
   in dollars. This would replace the equal hazard weights with something the business can
   check.
2. **Rule-based confidence.** Code lowers the confidence when a tool errored, a year is
   partial, or a cited input is at its cap.
3. **Date ranges in `weather_stat`:** start/end date or "last N days", with days after the
   stored archive taken from the live API.
4. **Composite options:** add a "worst hazard" (max) column next to the mean.
5. **Score storm/other hazards from observed data** where a source exists (e.g. NOAA storm
   events).
6. **Production:** session TTL and store, auth, scheduled re-ingest, score-change alerts
   (webhook), spoken answers (text-to-speech), deploy.
