# Weather Risk Intelligence Agent

A chat agent that helps logistics analysts decide which of 50 US distribution hubs are most
exposed to weather disruption, and why.

- **Deterministic scoring.** 0–100 exposure scores per hazard (winter, wind, flood, heat,
  storm) are computed in Python from 5 years of daily weather and FEMA's National Risk Index.
- **Claude for the conversation.** It picks tools, explains the numbers, and handles
  follow-ups. It answers in a JSON schema, with its assumptions and a confidence level.
- **Live weather.** Questions about the last or next days call the Open-Meteo API directly.

Example questions: *"Which Midwest hubs had the most snow disruption risk?"* ·
*"Compare Miami and Houston for hurricane exposure"* · *"What % of days had snowfall in
Denver in 2024?"* · *"Why is Dallas's risk high?"* → *"And how does that compare to Kansas
City?"*

**Read next:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (design, scoring, limitations) ·
[docs/DECISIONS.md](docs/DECISIONS.md) (every decision and its reason).

---

## Setup

You need **Python 3.12+**, **git**, and an **Anthropic API key**
([console.anthropic.com](https://console.anthropic.com)). The weather and FEMA data sources
need no keys.

```bash
git clone <repo-url> weather-risk-agent
cd weather-risk-agent
python -m venv .venv
```

Activate the virtual environment:

```bash
source .venv/bin/activate        # macOS / Linux
.venv\Scripts\activate           # Windows (PowerShell or cmd)
```

Then install the dependencies and add your key:

```bash
pip install -r requirements.txt
cp .env.example .env             # Windows: copy .env.example .env
```

Open `.env` and set `ANTHROPIC_API_KEY=sk-ant-...`. `.env` is gitignored.

## Data

The app reads `data/risk.db`, a SQLite file with the hubs, daily weather from 2021 onward,
and FEMA NRI data.

- **If `data/risk.db` is already in your clone, skip this step.**
- Otherwise build it (about 10 minutes, no keys needed):

```bash
python -m app.ingest
```

**What the ingest does**
- Seeds the 50 hubs.
- Finds each hub's county and its FEMA hazard data.
- Downloads the daily weather history, one Open-Meteo request per hub, 10 s apart to stay
  under the free rate limit.

**If it stops** (rate limit or network), just run it again: hubs that are already done are
skipped. Use `--hubs denver,miami` to load only a few hubs.

## Run

**Web chat UI**

```bash
uvicorn app.api:app
```

Open <http://127.0.0.1:8000/>. Answers take about 10 seconds. Each answer shows:
- the reply, a confidence badge and a key-figures table;
- the assumptions the AI made;
- a grey box of system data notes, written by code, not the AI;
- the tools that were called.

**Voice input (🎤 button):** click it, speak your question, and the text appears in the
message box for you to check and send. It uses the browser's built-in Web Speech API, so it
works in **Chrome and Edge** only. Other browsers don't show the button. The browser asks for
microphone access the first time. In Chrome, the audio is sent to Google's speech service
for recognition.

**Terminal chat** (same agent, no server):

```bash
python -m app.cli
```

**Score table** (no LLM, prints every hub's scores):

```bash
python -m app.scoring
```

**HTTP API** (interactive docs at <http://127.0.0.1:8000/docs>):

| Endpoint | Purpose |
|---|---|
| `POST /chat` `{"message": "...", "session_id": null}` | Ask a question. Send back the returned `session_id` for follow-ups. |
| `GET /hubs` | The 50 hubs |
| `GET /scores?hazard=composite&region=Midwest` | Ranked scores, no LLM |
| `GET /health` | Liveness check |

```bash
curl -X POST http://127.0.0.1:8000/chat -H "Content-Type: application/json" \
     -d '{"message": "Top 3 hubs for flood risk?"}'
```

## Tests and evals

```bash
pytest                                   # 79 tests: synthetic 3-hub DB, no network, no API key
python -m evals.run                      # agent eval: 21 cases, real Claude calls (uses API credit)
python -m evals.run --case why-dallas    # one case (comma-separated list for several)
python -m evals.run --repeats 3          # each case 3 times (LLM output varies)
python -m evals.run --live               # live-weather cases call the real API, not the recorded snapshot
```

The eval prints a pass/fail table per turn and saves a JSON report to `evals/reports/`. Each
turn is checked for:
- a valid JSON answer with assumptions;
- the expected tools and arguments;
- numbers matching the database;
- no made-up numbers;
- polite refusals of off-topic questions.

## Tuning the scores

Every threshold, cap and weight is in [config/scoring.toml](config/scoring.toml), and each
value is commented. Edit the file and restart: the scores change with no code edits.

Tests use a frozen copy of the config (`tests/fixtures/scoring_test.toml`), so tuning
doesn't break them.

## Project layout

```
app/            API, agent loop, tools, scoring, ingest      (see docs/ARCHITECTURE.md §2)
config/         scoring.toml: thresholds, caps, weights
data/           hubs.json (+ risk.db)
static/         chat UI (one HTML file)
tests/          pytest
evals/          agent eval cases + runner
docs/           ARCHITECTURE.md, DECISIONS.md, TASKS.md
```

**Optional environment variables:**
- `RISK_DB`: database path (default `data/risk.db`).
- `RISK_CONFIG`: scoring config path.
- `RISK_MODEL`: Claude model (default `claude-opus-5-5`).
