# Tasks

Lanes: M = main session · A = data · B = scoring · C = agent · D = API/UI.
View as a board: `python -m http.server 8001` in the repo root, then open http://localhost:8001/docs/board.html

## Todo

## In progress

## Done
- T24 [M] Voice input (mic button, Web Speech API, speech-to-text only)
- T22 [M] README (fresh-clone run instructions)
- T21 [M] ARCHITECTURE.md
- T20 [M] Eval set + runner
- T19 [M] API & robustness tests
- T18 [M] Merge, real ingest, end-to-end check
- T15 [C] CLI REPL
- T14 [C] Agent loop + prompt
- T13 [C] 8 tools
- T09 [A] Live Open-Meteo client (+ replay mode)
- T08 [A] NRI load (ArcGIS)
- T07 [A] Open-Meteo archive ingest (resumable)
- T06 [A] Seed hubs + county FIPS
- T17 [D] Chat UI
- T16 [D] FastAPI endpoints
- T12 [B] Scoring tests
- T11 [B] Scores + breakdown
- T10 [B] Disruption-day metrics
- T01 [M] Repo bootstrap
- T02 [M] Decision log + task board
- T03 [M] Scoring config
- T04 [M] DB schema + 50 hubs
- T05 [M] Contracts, stubs, fixture DB

## Later (after the cut line, not tonight)
- T23 AI session export
- T25 Financial-loss model · T26 Risk-change alerts · T27 Session TTL · T28 Deploy
- T29 Rule-based confidence (code lowers it on tool errors, partial-year caveats, capped inputs) · T30 `weather_stat` date ranges (start/end date or last N days, e.g. "last 12 months")
