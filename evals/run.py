"""Agent eval runner: real LLM calls, deterministic checks on every turn.

    python -m evals.run                    # all cases, live tools in replay mode (repeatable)
    python -m evals.run --live             # live tools call the real Open-Meteo API
    python -m evals.run --case stat-denver-snow --repeats 3

How it works:
  * each case in evals/cases.json is a conversation; turns go through agent.run_turn exactly
    like the API does (history carried between turns);
  * expected answers are computed at run time from the same data the agent sees
    (SQLite DB for history/scores, the replay snapshot for live tools) -- nothing hard-coded;
  * every turn gets three always-on checks (schema, assumptions_present, no_made_up_numbers)
    plus the checks listed in the case;
  * prints a pass/fail table and writes a JSON report to evals/reports/.
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Live tools read a recorded Open-Meteo response unless --live is given. Must be set before
# app modules are imported.
if "--live" not in sys.argv:
    os.environ.setdefault("OPENMETEO_REPLAY", str(ROOT / "evals" / "fixtures" / "openmeteo_snapshot.json"))

from app import agent, db, metrics, scoring, tools  # noqa: E402
from app.prompts import system_prompt  # noqa: E402
from app.schemas import FinalAnswer  # noqa: E402

PLACEHOLDER_ASSUMPTION = agent.NO_ASSUMPTIONS        # code-added when the model gave none
FALLBACK_PREFIX = "System fallback reply"             # see agent.fallback()
# Words that count as "mentioning" a hazard in an answer (mentions_top_driver check).
HAZARD_WORDS = {"winter": ["winter", "snow", "cold", "ice"], "wind": ["wind", "hurricane", "gust"],
                "flood": ["flood", "rain"], "heat": ["heat", "hot"],
                "storm": ["storm", "tornado", "hail", "thunderstorm"]}
# Fail at start-up, not mid-run after paid LLM calls, if a hazard is added to the config.
assert set(HAZARD_WORDS) == set(scoring.HAZARDS), \
    f"HAZARD_WORDS must cover every hazard in config/scoring.toml: {scoring.HAZARDS}"


# ---------------------------------------------------------------- small helpers
def norm(text: str) -> str:
    """'Portland (OR)' -> 'portland-or', 'Las Vegas' -> 'las-vegas' (hub ids)."""
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def numbers_in(obj) -> list[float]:
    """Every number inside a JSON-like object, including numbers written inside strings."""
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, str):
        return [float(n.replace(",", "")) for n in re.findall(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?", obj)]
    if isinstance(obj, dict):
        return [n for v in obj.values() for n in numbers_in(v)]
    if isinstance(obj, (list, tuple)):
        return [n for v in obj for n in numbers_in(v)]
    return []


def close(x: float, truth: float) -> bool:
    """Same number allowing for rounding: to 1 decimal, or to an integer if x is whole."""
    if abs(x - truth) <= 0.051 + 0.005 * abs(truth):
        return True
    return x == int(x) and abs(x - truth) < 0.5 + 1e-9


def answer_numbers(ans: FinalAnswer) -> list[float]:
    return numbers_in(ans.answer) + [k.value for k in ans.key_figures]


# ---------------------------------------------------------------- ground truth (cached)
CONN = db.connect()
SCORED = None
HUB_NAMES = {r["id"]: r["name"] for r in CONN.execute("SELECT id, name FROM hubs")}


def scored() -> list[dict]:
    global SCORED
    if SCORED is None:
        SCORED = scoring.score_all(CONN)
    return SCORED


def hub_score(hub_id: str, hazard: str) -> float:
    hub = next(h for h in scored() if h["id"] == hub_id)
    return hub["composite"] if hazard == "composite" else hub["hazards"][hazard]["score"]


def same_hub(value: str, hub_id: str) -> bool:
    return norm(value) in (hub_id, norm(HUB_NAMES.get(hub_id, "")))


def referenced(ans: FinalAnswer) -> set[str]:
    """Hub ids the answer references, normalised (the model may write names)."""
    out = set()
    for h in ans.hubs_referenced:
        n = norm(h)
        out.add(next((i for i, name in HUB_NAMES.items() if n in (i, norm(name))), n))
    return out


# ---------------------------------------------------------------- checks
def check_turn(turn: dict, res, grounded: list[float]) -> list[tuple[str, bool, str]]:
    """Run all checks for one turn. Returns [(check, passed, detail)]."""
    ans = res.answer
    calls = res.tool_calls
    names = [c.name for c in calls]
    refs = referenced(ans)
    out = []

    # Always-on checks.
    # Schema: the answer validates AND is the model's own (not the code's fallback reply,
    # which is what the agent returns when the model's JSON was invalid twice / refused).
    try:
        FinalAnswer.model_validate(ans.model_dump())
        fallback = any(a.startswith(FALLBACK_PREFIX) for a in ans.assumptions)
        out.append(("schema", not fallback, "agent fallback reply" if fallback else ""))
    except Exception as e:  # noqa: BLE001
        out.append(("schema", False, str(e)[:120]))
    real = [a for a in ans.assumptions if a != PLACEHOLDER_ASSUMPTION]
    out.append(("assumptions_present", bool(real), f"{len(real)} assumption(s)"))
    made_up = [x for x in answer_numbers(ans) if not grounded_number(x, grounded)]
    out.append(("no_made_up_numbers", not made_up, f"ungrounded: {sorted(set(made_up))[:8]}" if made_up else ""))

    # Tool-use checks.
    if "expect_tools" in turn:
        missing = [t for t in turn["expect_tools"] if t not in names]
        out.append(("expected_tools", not missing, f"called {names}"))
    if "expect_any_tool" in turn:
        out.append(("expected_any_tool", any(t in names for t in turn["expect_any_tool"]), f"called {names}"))
    for tool_name, want in turn.get("expect_args", {}).items():
        ok = any(c.name == tool_name and args_match(c.input, want) for c in calls)
        got = [c.input for c in calls if c.name == tool_name]
        out.append((f"args:{tool_name}", ok, f"want {want}, got {got}"))
    if turn.get("expect_no_tools"):
        out.append(("no_tools", not calls, f"called {names}"))

    # Answer-content checks.
    for hub in turn.get("expect_hubs", []):
        out.append((f"hub_referenced:{hub}", hub in refs, f"referenced {sorted(refs)}"))
    if "expect_confidence" in turn:
        out.append(("confidence", ans.confidence in turn["expect_confidence"], ans.confidence))
    if "expect_graceful_unknown_hub" in turn:
        bad = turn["expect_graceful_unknown_hub"]
        # Graceful = says the hub isn't ours and doesn't pretend to have data for it.
        # (It may find this out from a tool error or from list_hubs; both are fine.)
        ok = bad not in refs and bad in ans.answer.lower()
        out.append(("graceful_unknown_hub", ok, f"refs={sorted(refs)}"))

    # Ground-truth checks (computed from the data now).
    for kind, spec in turn.get("truth", {}).items():
        out.append(truth_check(kind, spec, ans, refs))
    return out


def grounded_number(x: float, grounded: list[float]) -> bool:
    """A number is grounded if it appears in tool data/user messages, or is a difference of two such numbers."""
    if 0 <= x <= 10 and x == int(x):  # small counts / list numbering ("top 3", "two hubs")
        return True
    if any(close(x, g) for g in grounded):
        return True
    # Simple arithmetic on grounded numbers is allowed, e.g. "the other 40 hubs" = 50 - 10.
    pool = grounded + list(range(11))
    return any(close(x, abs(a - b)) for i, a in enumerate(pool) for b in pool[i + 1:])


def args_match(got: dict, want: dict) -> bool:
    for key, value in want.items():
        g = got.get(key)
        if isinstance(value, str) and key == "hub":
            if not (isinstance(g, str) and same_hub(g, value)):
                return False
        elif isinstance(value, str):
            if str(g).lower() != value.lower():
                return False
        elif g != value:
            return False
    return True


def truth_check(kind: str, spec: dict, ans: FinalAnswer, refs: set[str]) -> tuple[str, bool, str]:
    nums = answer_numbers(ans)
    if kind in ("top_hub", "top_hub_referenced"):
        top = scoring.rank(scored(), spec["hazard"], spec.get("region"), 1)[0]["hub_id"]
        return (f"truth:{kind}", top in refs, f"expected {top}, referenced {sorted(refs)}")
    if kind == "stat_value":
        value = metrics.count_stat(CONN, spec["hub"], spec["stat"], spec["year"])[spec["field"]]
        return ("truth:stat_value", any(close(x, value) for x in nums), f"expected {value}, answer numbers {nums[:8]}")
    if kind == "scores_cited":
        want = {(h, z): hub_score(h, z) for h in spec["hubs"] for z in spec["hazards"]}
        missing = {f"{h}/{z}": v for (h, z), v in want.items() if not any(close(x, v) for x in nums)}
        return ("truth:scores_cited", not missing, f"missing {missing}" if missing else "")
    if kind == "winner_first":
        a, b = spec["hubs"]
        winner, loser = (a, b) if hub_score(a, spec["hazard"]) >= hub_score(b, spec["hazard"]) else (b, a)
        text = ans.answer.lower()
        pos_w, pos_l = text.find(HUB_NAMES[winner].lower()), text.find(HUB_NAMES[loser].lower())
        ok = pos_w != -1 and (pos_l == -1 or pos_w < pos_l)
        return ("truth:winner_first", ok, f"winner {winner} (heuristic: named first)")
    if kind == "mentions_top_driver":
        hub = next(h for h in scored() if h["id"] == spec["hub"])
        driver = hub["top_drivers"][0]
        ok = any(w in ans.answer.lower() for w in HAZARD_WORDS[driver])
        return ("truth:mentions_top_driver", ok, f"top driver {driver}")
    if kind == "live_top_hub":
        fn = tools.recent_events if spec["tool"] == "recent_events" else tools.forecast_risk
        model = tools.TOOLS[spec["tool"]][0]
        days_key = "days_back" if spec["tool"] == "recent_events" else "days_ahead"
        result = fn(model(**{days_key: spec["days"], "region": spec.get("region")}))
        if "error" in result:
            return ("truth:live_top_hub", False, f"truth tool failed: {result['error']}")
        best = max((h["total"] for h in result["hubs"]), default=0)
        if best == 0:
            ok = any(w in ans.answer.lower() for w in ("no ", "none", "not "))
            return ("truth:live_top_hub", ok, "no disruption days in data; answer should say so")
        tops = {h["hub"] for h in result["hubs"] if h["total"] == best}
        return ("truth:live_top_hub", bool(tops & refs), f"expected one of {sorted(tops)}")
    return (f"truth:{kind}", False, "unknown truth kind")


# ---------------------------------------------------------------- runner
def run_case(case: dict) -> list[dict]:
    # Numbers the agent may use: its own instructions (e.g. "50 hubs", "16 days"), the user's
    # messages, and every tool input/output so far in the session.
    history, grounded, rows = [], numbers_in(system_prompt()), []
    for i, turn in enumerate(case["turns"], 1):
        grounded += numbers_in(turn["message"])
        t0 = time.time()
        try:
            res = agent.run_turn(history, turn["message"])
        except Exception as e:  # noqa: BLE001 -- an eval must keep going
            rows.append({"case": case["id"], "category": case["category"], "turn": i,
                         "check": "run_turn", "passed": False, "detail": str(e)[:200]})
            break
        history = res.history
        for c in res.tool_calls:  # numbers the agent was allowed to use (whole session so far)
            grounded += numbers_in(c.input) + numbers_in(c.output)
        for name, passed, detail in check_turn(turn, res, grounded):
            rows.append({"case": case["id"], "category": case["category"], "turn": i,
                         "check": name, "passed": passed, "detail": detail})
        rows.append({"case": case["id"], "category": case["category"], "turn": i, "check": "_answer",
                     "passed": True, "detail": res.answer.answer[:300],
                     "seconds": round(time.time() - t0, 1), "tools": [c.name for c in res.tool_calls]})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="run only these case ids (comma-separated)")
    parser.add_argument("--repeats", type=int, default=1, help="run each case N times (LLM output varies)")
    parser.add_argument("--live", action="store_true", help="live tools call the real API (no replay)")
    args = parser.parse_args()

    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] in args.case.split(",")]

    rows = []
    for rep in range(args.repeats):
        for case in cases:
            print(f"[run {rep + 1}] {case['id']} ...", flush=True)
            for r in run_case(case):
                r["repeat"] = rep + 1
                rows.append(r)

    checks = [r for r in rows if r["check"] != "_answer"]
    print("\nFAILED CHECKS")
    for r in checks:
        if not r["passed"]:
            print(f"  {r['case']:<30} t{r['turn']} {r['check']:<28} {r['detail']}")

    # A turn passes only if all its checks pass.
    turns = {}
    for r in checks:
        key = (r["repeat"], r["case"], r["turn"])
        turns[key] = turns.get(key, True) and r["passed"]
    by_check = {}
    for r in checks:
        name = r["check"].split(":")[0]
        p, n = by_check.get(name, (0, 0))
        by_check[name] = (p + r["passed"], n + 1)

    print("\nPASS RATE BY CHECK")
    for name, (p, n) in sorted(by_check.items()):
        print(f"  {name:<28} {p}/{n}")
    print(f"\nTURNS FULLY PASSED: {sum(turns.values())}/{len(turns)}"
          f"   CHECKS PASSED: {sum(r['passed'] for r in checks)}/{len(checks)}")

    out_dir = ROOT / "evals" / "reports"
    out_dir.mkdir(exist_ok=True)
    path = out_dir / f"report-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps({"mode": "live" if args.live else "replay", "rows": rows}, indent=2),
                    encoding="utf-8")
    print(f"Report: {path}")


if __name__ == "__main__":
    main()
