# Morning summary — overnight autonomous run (2026-12-07 night → 2026-12-08)

Everything up to the Phase 3 cut line is built, merged into `main` and tested. Bonus tasks were not started.

**Try it (2 minutes):**
```bash
.venv\Scripts\python -m pytest                       # 67 tests, no network, synthetic DB
.venv\Scripts\uvicorn app.api:app --reload           # then open http://127.0.0.1:8000/
.venv\Scripts\python -m app.cli                      # same agent in the terminal
.venv\Scripts\python -m app.scoring                  # deterministic ranking table (no LLM)
.venv\Scripts\python -m evals.run                    # agent eval (real API calls, ~$3-5, ~10 min)
```
The real database (`data/risk.db`, gitignored) is already filled. To rebuild it: `python -m app.ingest` (~15-20 min, resumable).

## 1. Done / not done per task

| Task | Status | Notes |
|---|---|---|
| T01 Repo bootstrap | ✅ done | git, venv, requirements, `.env` (your key) gitignored |
| T02 Decision log + board | ✅ done (board untested) | `docs/DECISIONS.md`, `docs/TASKS.md`, `docs/board.html`. Starting a local web server was blocked by the sandbox overnight, so the board page was never opened. Try `python -m http.server 8001` -> http://localhost:8001/docs/board.html |
| T03 Scoring config | ✅ done | `config/scoring.toml`; caps recalibrated on real data (N10) |
| T04 DB schema + 50 hubs | ✅ done | 9 Northeast / 12 Midwest / 17 South / 12 West |
| T05 Contracts + fixture DB | ✅ done | Pydantic models, stubs, 3-hub synthetic DB with known answers |
| T06-T09 Data ingest (lane A) | ✅ done | see section 3 for ingest stats |
| T10-T12 Metrics + scoring (lane B) | ✅ done | 19 tests |
| T13-T15 Tools, agent loop, CLI (lane C) | ✅ done | 27 tests (fake LLM) + live checks |
| T16-T17 API + chat UI (lane D) | ✅ done (UI not seen in a browser) | 10 tests; please open the UI once |
| T18 Merge + end-to-end | ✅ done | all four lanes merged; real-agent checks through the HTTP API passed |
| T19 Robustness tests | ✅ done | `tests/test_robustness.py`: unknown hub, tool crash, missing session id, LLM unreachable -> 502 |
| T20 Eval set + runner | ✅ done | 21 cases; results in section 5 |
| T21-T28 | ⏸ not started | after the cut line, as agreed |

## 2. Autonomous decisions for your review
All are in `docs/DECISIONS.md` with alternatives and reasons, status "made overnight — needs review". The most important ones:

| # | Decision | Why it matters |
|---|---|---|
| N1 | Final answer enforced with **structured outputs** (`output_config.format`) sent together with the tools, not a forced `submit_answer` tool | Claude Opus 5.5 returns HTTP 400 for forced `tool_choice`. This is simpler and still guarantees the JSON schema. Main design change vs. the plan |
| N2 | NRI loaded from FEMA's ArcGIS service (also gives the county) instead of the CSV + Census geocoder | hazards.fema.gov refused connections from this machine |
| N3 | NRI renamed riverine flooding RFLD -> IFLD; flood score also uses coastal flooding | Needed for the Miami vs Houston question |
| N4 | NRI caps = national 95th percentile of all US counties | Independent of our hub list |
| N10 | Observed-weather caps recalibrated once on real 2021-2025 data, then fixed | Initial guesses saturated (cold, heat) or compressed (snow, rain) the scores |
| N11 | Tests use a frozen config copy | Tuning the config can't break tests |
| C-1..C-11 | Lane C: hub resolver, live-tool windows, fallback answer, no prompt caching, effort medium | Agent behaviour details |
| B-1..B-7 | Lane B: Python counting shared with live data, partial-year handling, rounding once | Scoring details |
| D-1..D-7 | Lane D: 400 on blank message, 502 on agent failure, `textContent` only in UI, sessions unlocked | API/UI details |
| A-x | Lane A: see DECISIONS.md | Ingest details |

## 3. Known issues, workarounds, low-confidence areas
- **Model data, not stations.** Open-Meteo history is ERA5-based reanalysis (~10-25 km). It **underestimates snowfall and convective heavy rain** (e.g. Buffalo only ~4 heavy-snow days/yr). Scores are still useful relative to each other, but absolute day counts are low. This is in the caveats the UI shows.
- **Caps are judgment calls** (N4, N5, N10). They're commented in `config/scoring.toml`.
- **Score = equal-weight mean of 4 hazards.** A hub with one extreme hazard (Phoenix: heat 100) can rank below a hub that is moderate on everything. Hazard questions use the hazard sub-score, not the composite.
- **Sessions** are in memory and lost on restart (by design, D6). There's no per-session lock (D-7).
- **UI and board were never opened in a browser** (no background server allowed overnight). JS syntax and HTML serving were checked automatically.
- **Eval "no made-up numbers" check** allows numbers from tools, user messages and the system prompt, plus differences of two such numbers and small integers 0-10. Unit conversions (°C->°F) would be flagged on purpose.
- **Worktrees:** the automatic worktree isolation failed (it nests worktrees inside the repo), so I created sibling worktrees in `C:/Users/Lenovo/Documents/Matan/Work/moveo-worktrees/`. They're merged and can be deleted (`git worktree remove`).

## 4. What to read first (in order)
1. `docs/DECISIONS.md`: the why behind everything; review the "made overnight" rows.
2. `config/scoring.toml`: the whole scoring method in ~60 commented lines.
3. `app/schemas.py`: every JSON shape (tool inputs, LLM answer, API).
4. `app/metrics.py` -> `app/scoring.py`: deterministic scoring.
5. `app/tools.py`: what the LLM can call.
6. `app/agent.py` + `app/prompts.py`: the agent loop (read the module docstring first).
7. `app/api.py` -> `static/index.html`: HTTP layer and UI.
8. `evals/cases.json` -> `evals/run.py`: how the agent is evaluated.
9. `app/ingest/*`, `app/openmeteo.py`: data loading (least interview-critical).

## 5. Eval results
EVAL_RESULTS_PLACEHOLDER
