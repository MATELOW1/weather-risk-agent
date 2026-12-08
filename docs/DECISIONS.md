# Decision log

Every design decision, the alternatives considered, and why.
**Status:** `agreed` = decided together during planning · `made overnight — needs review` = taken autonomously, please review.

## Agreed during planning (2026-12-07)

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| D1 | LLM: Anthropic Claude (`claude-opus-5-5`), hand-written tool-use loop, no agent framework | OpenAI, Gemini; LangChain / SDK tool runner | Small loop (~80 lines) is fully explainable in the interview |
| D2 | Run locally first; deploy only if time remains | Deploy-first | Deploy is "preferred, not mandatory" |
| D3 | Weather data: Open-Meteo (archive for multi-year history; forecast API with `past_days`/`forecast_days` for the last/next 7 days). Hazard data: FEMA National Risk Index (NRI) | Google Weather API (only ~24h history, needs billing), NOAA CDO (station picking, gaps, token), Visual Crossing/OpenWeather (keys, paid history) | Free, key-less, long history, one schema for history & forecast |
| D4 | 50 hubs (real US metros, fictional company), seeded from `data/hubs.json` into a `hubs` table | 15 hubs; hard-coded map | Meaningful regional rankings; a table can be updated by jobs later |
| D5 | SQLite holds the dataset (hubs, daily weather, NRI). No cache layer: chat reads history from the DB; last/next 7 days are fetched live (API assumed stable) | Postgres; Redis cache; fetch everything live | Zero setup; data is small (~110k rows); WAL mode gives concurrent readers. Swap to Postgres if we run several server instances |
| D6 | Chat sessions in an in-memory dict, no timeout (live while the server runs); missing/unknown `session_id` starts a new session | DB-backed sessions; idle TTL | Simplest; TTL is a follow-up task |
| D7 | Two views: long-term **exposure score** (investment) vs. short-term **recent/forecast events** (operations) | One blended score | They answer different questions; forecast changes daily |
| D8 | Fixed disruption thresholds + fixed caps -> 0-100; hazard score = weighted inputs; composite = equal-weight mean of 4 hazards (winter, wind/hurricane, flood, heat). All numbers in `config/scoring.toml` | Percentile ranks across hubs; min-max | Absolute and stable: adding a hub doesn't move other hubs' scores (no false alerts); easy to tune |
| D9 | NRI used through **annualized frequency** (events/yr), not NRI's own risk score; all NRI hazards stored for a raw-data tool | NRI risk score / rating | NRI risk score is driven by county property value (big counties score high), not by how often the hazard happens |
| D10 | UI: one HTML file + vanilla JS, served by FastAPI; voice later via the browser's Web Speech API | React/Vite; Streamlit | No build toolchain; "UI calls the API" stays obvious |
| D11 | FastAPI + Pydantic; one set of models for tool schemas, LLM output schema, and HTTP API | Flask; Django | Single source of truth for JSON schemas; auto `/docs` |
| D12 | Assumptions: the LLM must fill `assumptions` + `confidence` (schema-enforced); tools return a simple `caveats` list that the code collects into a separate `data_caveats` field, shown in the UI as "System data notes (not AI-generated)" | LLM writes everything; code merges caveats into the text | Facts the code knows are deterministic; clear separation of what the AI said vs. what the system says |
| D13 | Parallel sub-agents in git worktrees after a shared "contracts" step | Sequential build | Speed without merge conflicts (each lane owns its files) |
| D14 | Tasks tracked in `docs/TASKS.md` + a minimal `docs/board.html` viewer | Trello (no connector), GitHub Projects (no `gh` CLI) | Zero setup |
| D15 | Code style: as simple and short as possible, commented for a reader | — | The code must be explained in the interview |
| D16 | Evals: pytest for deterministic code; ~20-case agent eval with per-turn checks (schema, tool+args, grounding, no made-up numbers, assumptions, follow-ups, refusals, tool errors); historical truth from DB, live cases in replay mode by default (`--live` optional) | LLM-as-judge only | Deterministic, repeatable checks; live data can't have fixed answers |
| D17 | Follow-ups (not tonight): financial-loss model, session TTL, ensemble forecast probabilities | — | User request / future work |

## Agreed after UI testing (2026-12-08)

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| D18 | New 5th hazard **storm** = severe convective storms: NRI tornado (TRND, weight 0.4, cap 0.87/yr), hail (HAIL, 0.3, cap 8.17/yr), strong wind (SWND, 0.3, cap 6.19/yr). Caps = national 95th percentile over all 3,232 NRI counties (same rule as the other NRI caps). Composite = equal weights, 0.2 per hazard. NRI-only (Open-Meteo has no hail/tornado variable) | Put tornado/strong wind under "wind"; leave unscored and only mention them | Dallas ("why is Dallas's risk high?") ranked 11th because its biggest NRI hazards (hail #2, tornado #6 of our hubs) were not scored. Separate from "wind" because hurricanes and thunderstorms are different events with different seasons, warning times and investments (hurricane hardening vs. tornado shelters / hail-proof roofs and fleet cover). Effect: Dallas 11th -> 2nd (30.9 -> 43.0); Oklahoma City, Kansas City, Des Moines enter the top 10; Phoenix, Boston, New York, Jacksonville leave it. Weights inside storm (tornado highest: most destructive to a site) are an assumption (agreed 2026-12-08), documented in ARCHITECTURE.md |
| D19 | For "why" questions the agent also calls `get_hazard_profile` and mentions any High/Very High NRI hazard that is not in the score (`used_in_score = false`), saying it is not scored. The 3 "why" eval cases now expect that call | Rely on the score only | Analysts should learn about large hazards the model leaves out (e.g. lightning, drought, earthquake) instead of reading a score as complete |
| D20 | Inland-flood NRI cap (IFLD) raised from the national 95th percentile (3.5/yr) to the 99th (5.64/yr). Other NRI caps stay at the 95th | Keep 95th; cap = national max (12.96); cap relative to our hubs | At the 95th, 21 of 50 hubs sat at the cap (our hubs are large metro counties, many in the US top 5%), so flood could not tell them apart. At the 99th: 7 hubs still capped (Chicago, Las Vegas, Philadelphia, Phoenix, Pittsburgh, San Antonio, San Diego = US top 1%); hubs with any capped input 34 -> 27. Flood top 3 unchanged (Houston, New Orleans, Dallas); Memphis and Boston enter the flood top 10, Hartford and Jacksonville leave. Composite top 2 unchanged (Houston, Dallas) |
| D21 | Confidence stays LLM-judged (rubric in the prompt); documented that it measures how directly the answer came from data, not data reliability | Rule-based confidence in code | Simple; rule-based version listed under next steps (T29), as is `weather_stat` date ranges (T30) |
| D22 | Commit `data/risk.db` (~10 MB, data through 2026-12-02) to the repo (`!data/risk.db` in .gitignore) | Reviewers run the ingest themselves | Reviewers skip the ~10-min ingest and Open-Meteo rate limits, and get exactly the data the eval results and documented scores came from. Cost: each re-ingest adds ~10 MB to git history |

## Made overnight (2026-12-07 night) — needs review

| # | Decision | Alternatives considered | Reason | Status |
|---|---|---|---|---|
| N1 | Final answer enforced with **structured outputs** (`output_config.format` = `FinalAnswer` JSON schema, sent together with the tools on every call) instead of a forced `submit_answer` tool | Forced `submit_answer` (planned); prompt-only JSON | Claude Opus 5.5 returns HTTP 400 for forced `tool_choice`. Structured outputs guarantee the shape without forcing; verified with a live call | made overnight — needs review |
| N2 | NRI fetched from FEMA's public **ArcGIS FeatureServer** (`National_Risk_Index_Counties`) with a point-in-county query, which also gives the county FIPS -> replaces the Census geocoder | NRI CSV download from hazards.fema.gov; Census geocoder for FIPS | The FEMA download site refused connections from this machine; the ArcGIS service works and one call gives county + hazards | made overnight — needs review |
| N3 | NRI (Dec 2025) renamed riverine flooding `RFLD` -> `IFLD` (inland flooding). Flood score uses heavy-rain days (0.5) + NRI inland flooding (0.25) + NRI coastal flooding (0.25) | Inland flooding only | Coastal flooding matters for the "Miami vs Houston hurricane & flood" question | made overnight — needs review |
| N4 | NRI caps = national 95th percentile across all 3,232 counties (WNTW 25, HRCN 0.25, IFLD 3.5, CFLD 4.8, HWAV 17.8) | Max of our 50 hubs; national max | Independent of our hub list (keeps scores stable), outliers don't squash everyone else | made overnight — needs review |
| N5 | Observed-weather caps (days/yr = 100): heavy snow 20, extreme cold 20, damaging gust 10, heavy rain 8, extreme heat 60 | Data-driven caps | Domain guesses; will sanity-check after real ingest and adjust if a hazard saturates | made overnight — needs review |
| N6 | "Snowfall day" = >= 0.1 cm; "wet day" = >= 1 mm (for descriptive stats like "% of days with snowfall") | > 0 | Gridded model data contains tiny trace amounts that would overcount | made overnight — needs review |
| N7 | Hub ids are slugs (`denver`, `portland-or`); tools accept id or name, case-insensitive; the two Portlands are named "Portland (ME)" / "Portland (OR)" | Numeric ids | Readable in tool calls and logs | made overnight — needs review |
| N8 | Score window = full years 2021-2025; 2026 year-to-date is stored too (for "this year" stats) but not scored; averages divide by years that actually have data | Rolling last 5×365 days | Calendar years are easy to explain; partial years would bias averages | made overnight — needs review |
| N9 | Refusals (`stop_reason == "refusal"`) handled with a polite fallback answer; the API's beta server-side fallback models are not enabled | Enable `fallbacks` beta | Very unlikely for weather questions; keeps the loop simple. Easy to enable later | made overnight — needs review |
| N10 | Observed-weather caps recalibrated after seeing real data: heavy snow 20->10, extreme cold 20->50, heavy rain 8->5, extreme heat 60->100 (gust stays 10). Rule: roughly the highest value among our metros in 2021-2025, set once and then fixed | Keep the initial guesses; national percentiles (no national daily data) | Initial caps saturated (Fargo/Minneapolis cold, Phoenix/Las Vegas heat) or compressed (snow max ~8/yr, rain max ~4/yr: gridded model data underestimates both). Fixed afterwards, so adding hubs still doesn't move scores | made overnight — needs review |
| N11 | Tests use a frozen copy of the scoring config (`tests/fixtures/scoring_test.toml`, via `RISK_CONFIG`) | Tests read the live config | Analysts can tune `config/scoring.toml` without breaking hand-computed test values | made overnight — needs review |

### Made overnight by sub-agents — needs review

**Lane D (API + UI)**

| # | Decision | Alternatives considered | Reason | Status |
|---|---|---|---|---|
| D-1 | Blank/whitespace message -> HTTP 400 (checked in the endpoint) | Pydantic `min_length` (422) | Whitespace-only needs a strip check anyway | made overnight — needs review |
| D-2 | Any agent exception -> HTTP 502 "The agent failed to answer: ..." | Catch RuntimeError only | UI always gets a readable error, never a bare 500 | made overnight — needs review |
| D-3 | New SQLite connection per request for /hubs and /scores | Shared connection; FastAPI dependency | Simplest to explain | made overnight — needs review |
| D-4 | `/scores?region=` (empty) = all regions; unknown hazard/region -> 400 | Reject empty | The spec example used an empty `region=` | made overnight — needs review |
| D-5 | UI renders model output with `textContent`, never `innerHTML` | innerHTML | Model/tool text can't inject HTML into the page | made overnight — needs review |
| D-6 | Example questions send immediately on click; Send disabled while a request runs | Fill input only; queue messages | One click demos the flow; avoids session races | made overnight — needs review |
| D-7 | In-memory sessions are not locked: two simultaneous requests on the SAME session could race | Per-session lock | One analyst per session; acceptable for the demo | made overnight — needs review |

**Lane B (metrics + scoring)**

| # | Decision | Alternatives considered | Reason | Status |
|---|---|---|---|---|
| B-1 | Observed metrics counted in Python with `classify_day` (same code as live data) | SQL `SUM(CASE ...)` | One definition of thresholds for history and live data | made overnight — needs review |
| B-2 | `years_covered` = distinct calendar years in the window with any data | Full years only; days/365 | Simple; window years are full in practice (a partial year inside the window would lower averages) | made overnight — needs review |
| B-3 | `count_stat` divides by days where that column is not NULL | All rows of the year | Missing reading is unknown, not "no snow" | made overnight — needs review |
| B-4 | Thresholds are inclusive (>= / <=) | Strict | Config says "at (or beyond)" | made overnight — needs review |
| B-5 | Scores summed from unrounded parts, rounded once (shown contributions may differ by ~0.1) | Sum rounded parts | Avoids accumulated rounding error | made overnight — needs review |
| B-6 | `top_drivers` = top 2 hazards (stable order on ties); missing metric = 0; hub without county FIPS still scored on weather only | Exclude | Robust and simple | made overnight — needs review |
| B-7 | `rank` region filter is exact/case-sensitive (tools must pass the enum value) | Case-insensitive | Region is a fixed enum in the schema | made overnight — needs review |

**Lane C (tools + agent loop)**

| # | Decision | Alternatives considered | Reason | Status |
|---|---|---|---|---|
| C-1 | Hub resolver matches id, slugified name, or name without "(ST)"; several matches -> "ambiguous" error with options; unknown -> error listing 8 hub ids + "call list_hubs" | Fuzzy matching | Predictable and explainable | made overnight — needs review |
| C-2 | Live tools: `hubs` wins over `region`; neither = all hubs. Recent window includes today; forecast = the next N days after today | Error on both | Simplest reading of "either/or" | made overnight — needs review |
| C-3 | Live outputs list only non-zero flags per hub plus a `definitions` map (flag -> threshold) | All flags with zeros | Smaller tool output for 50 hubs | made overnight — needs review |
| C-4 | `compare_hubs.top_component` = largest contribution | First component | Explains most of the score | made overnight — needs review |
| C-5 | Extra caveat when a hub's score rests on < 5 years of data | None | Data-quality fact code knows | made overnight — needs review |
| C-6 | Local `HAZARD_NAMES` map in tools.py | Import from ingest | No cross-lane dependency | made overnight — needs review |
| C-7 | History keeps SDK content objects as received (thinking blocks must go back unchanged) | Convert to dicts | Verified live; sessions are in memory so no JSON needed | made overnight — needs review |
| C-8 | JSON-retry and step-limit calls use `tool_choice: none`; notes are appended to the pending user message | auto; separate message | Only an answer is wanted then; avoids two consecutive user messages | made overnight — needs review |
| C-9 | Fallback answer: confidence low, assumption "System fallback reply: ..."; not added to history | Add to history | History stays the exact API exchange; evals detect fallbacks by that prefix | made overnight — needs review |
| C-10 | No prompt caching; system prompt contains today's date | cache_control | Simplicity; small prompt | made overnight — needs review |
| C-11 | Effort `medium` on every call | low / high | Balanced cost/quality for multi-step tool use (Opus 5.5 default is medium anyway) | made overnight — needs review |

**Lane A (data ingest)**

| # | Decision | Alternatives considered | Reason | Status |
|---|---|---|---|---|
| A-1 | Retry dropped connections/timeouts twice (15 s apart) during the history ingest | Log and continue only | ~40% of long archive requests were cut off by the server on the first run; the retry fixed all of them (final run: 0 failures, no HTTP 429 seen) | made overnight — needs review |
| A-2 | `parse_daily()` in `app/openmeteo.py` shared by the history ingest and the live client | Two parsers | Both APIs return the same "daily" block | made overnight — needs review |
| A-3 | `fetch_live()` (real call) beside `fetch_daily()` (replay-aware); `record()` always calls live | Toggle env var in record | No global state changes | made overnight — needs review |
| A-4 | Unexpected NRI version = warning, not error | Hard fail | Data still usable | made overnight — needs review |
| A-5 | Archive end date = local today - 6 days; days are local (`timezone=auto`) | UTC days | Matches the spec | made overnight — needs review |
| A-6 | Final HTTP 429 stops the ingest and lists remaining hubs as failed (re-run resumes) | Raise | Simple CLI summary | made overnight — needs review |
| A-7 | (fixed by main session) `is_forecast` compares against each hub's **local** date, not UTC | UTC date (original contract) | On a US evening UTC is already tomorrow, so tomorrow's forecast was labelled as past weather. Snapshot re-recorded | made overnight — needs review |
| A-8 | Note: Baltimore, St. Louis and Richmond map to their independent *cities* (NRI counties 24510, 29510, 51760); NULL NRI frequency can mean "Not Applicable" **or** "Insufficient Data" (check the rating) | — | Correct for NRI; worth knowing when reading county names | made overnight — needs review |
