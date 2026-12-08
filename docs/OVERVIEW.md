# Weather Risk Intelligence Agent: Overview

## The problem
A logistics company with 50 US distribution hubs wants to know which hubs are most exposed
to weather disruption, so it can decide where to invest in resilience. Analysts should be
able to ask in plain English, for example:
- "Which Midwest hubs have the highest winter risk?"
- "Why is Dallas's risk high?"

They should get answers they can trust and check, and be able to ask follow-up questions.

## What we built
- **A chat agent** with a web UI (with voice input), an HTTP API, and a terminal version.
- **Claude (Opus 5.5)** reads the question, calls tools to get the data, and explains the
  result.
- **Plain Python computes every number.** The LLM never calculates or invents figures: it
  can only quote what the tools return.

**Data**
- 5 years of daily weather for each hub (Open-Meteo), stored in a local SQLite database.
- FEMA's National Risk Index for each hub's county.
- Live weather for the last 14 and next 16 days, fetched when a question needs it.

**Scoring**
- Each hub gets a 0–100 exposure score for five hazards: winter, wind (hurricane), flood,
  heat and storm (tornado, hail, strong wind).
- An overall score is the average of the five.
- Each score combines "disruption days" (days beyond fixed thresholds, e.g. ≥5 cm of snow)
  with FEMA event frequencies, scaled against fixed caps.
- All thresholds, caps and weights are in one commented config file, so analysts can tune
  them without touching code.

**Trustworthy answers**
- Claude must answer in a fixed JSON schema: the answer, the hubs it mentions, key figures,
  its assumptions (at least one) and a confidence level.
- Data notes (e.g. "model data, not weather-station data") are added by code and shown
  separately, marked as not AI-generated.

## How we know it works
- **79 automated tests** cover the scoring math, the tools, the agent loop (with a fake LLM)
  and the API. They need no network and no API key.
- **An agent evaluation of 21 cases and 24 turns** covers rankings, comparisons, "why"
  questions, follow-ups, forecasts, off-topic questions and an unknown hub.
  - Each answer is checked against values computed from the database, and every number in
    it must come from a tool.
  - Latest run: **142 of 142 checks passed.**

## Changes after hands-on testing
Testing the assignment's questions in the UI showed some gaps, which we fixed:
- **Missing hazard.** Dallas, the assignment's example of a high-risk hub, ranked only 11th:
  its biggest FEMA hazards, hail and tornado, weren't scored. We added a fifth **storm**
  hazard, and Dallas is now 2nd. We kept it separate from hurricane wind because the events
  and the investments that protect against them are different.
- **Unscored hazards are now mentioned.** For "why" questions, the agent also checks the
  hub's full FEMA profile and points out any large hazard that the score doesn't include.
- **Too many hubs at the cap.** 21 of 50 hubs were at the cap on FEMA inland flooding, so
  the score couldn't tell them apart. We raised that cap from the national 95th percentile
  to the 99th, and only 7 hubs are now at it.
- **Voice input.** A microphone button fills in the question (Chrome/Edge).

## Main limitations and next steps
- **Model data.** The weather history comes from a weather model, not stations, so it
  undercounts heavy snow and rain. Scores are best read relative to each other.
- **No cost data.** Thresholds and weights are reasonable assumptions, not the company's
  own disruption history. A **financial-loss model** (cost per disruption day per hub) is
  the most valuable next step.
- **Confidence** is the model's own judgment of how directly the answer came from data. It
  is not a measure of data reliability.
- **Other next steps:** questions over custom date ranges (e.g. "last 12 months"), alerts
  when scores change, and deployment.

More detail: [ARCHITECTURE.md](ARCHITECTURE.md) (design and limitations) ·
[DECISIONS.md](DECISIONS.md) (every decision and its reason) ·
[ai-session/](ai-session/) (full AI session).
