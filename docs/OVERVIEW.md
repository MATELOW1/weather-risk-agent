# Weather Risk Intelligence Agent: Overview

## The problem

A logistics company with 50 US distribution hubs needs to know which hubs are most exposed to weather disruption, to decide where to invest in resilience. Analysts ask in plain English ("Which Midwest hubs have the highest winter risk?", "Why is Dallas's risk high?"), get answers they can check, and can ask follow-up questions.

## What I built

- A chat agent with a web UI (including voice input), an HTTP API and a terminal version. Claude reads the question, calls tools and explains the result. Plain Python computes every number.
- Data: 5 years of daily weather per hub (Open-Meteo) and FEMA's National Risk Index per county, stored in SQLite. Live recent and forecast weather is fetched when a question needs it.
- Scoring: a 0–100 exposure score per hub for five hazards (winter, wind/hurricane, flood, heat, storm). Each combines days beyond fixed thresholds with FEMA event frequencies (storm uses FEMA data only), scaled against fixed caps, and the overall score is the average of the five. All thresholds, caps and weights are in one commented config file.
- Structured output: Claude must answer in a fixed JSON schema (answer, hubs, key figures, assumptions, confidence), which code validates. Data notes are added by code and shown separately as not AI-generated.

## How I know it works

79 automated tests (scoring, tools, the agent loop with a fake LLM, the API; no network needed), plus an agent evaluation of 21 cases and 24 turns. The evaluation checks tool choice, values against the database, and that every number comes from a tool. Latest run: 142 of 142 checks passed.

## Changes after hands-on testing

- Dallas ranked only 11th because hail and tornado weren't scored. I added a storm hazard, kept separate from hurricanes because they're different events that need different investments. Dallas is now 2nd.
- For "why" questions, the agent now also points out large hazards the score doesn't include.
- 21 of 50 hubs were at the FEMA inland-flood cap, so the score couldn't tell them apart. I raised that cap from the 95th to the 99th national percentile, and now 7 hubs are at it.

## Limitations and next steps

- The weather history is model data, not station data, so it undercounts heavy snow and rain. Scores are best read relative to each other.
- Thresholds and weights are assumptions, not the company's own disruption history. A financial-loss model (cost per disruption day) is the most valuable next step.
- Confidence reflects how directly an answer came from data, not how reliable the data is.
- Also next: custom date ranges ("last 12 months"), alerts when scores change, and deployment.

In the repo: README (setup), docs/ARCHITECTURE.md, docs/DECISIONS.md, and docs/ai-session/ (the full Claude Code session the project was built with).
