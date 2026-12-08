"""Deterministic risk scores (0-100) with a full breakdown. No LLM involved.

Owned by lane B. Contract fixed in Phase 0. Method (config/scoring.toml):
  normalised   = min(100, value / cap * 100)
  hazard score = sum(weight * normalised) over the hazard's inputs
  composite    = sum(composite_weight * hazard score)
Run `python -m app.scoring` to print the ranking table.
"""
import sqlite3

from app import db
from app.config import CFG, DB_PATH, HAZARDS
from app.metrics import METRIC_FLAGS, describe, nri_metrics, observed_metrics


def normalise(value: float, cap: float) -> float:
    """Map a raw value onto 0-100 using a fixed cap. Negative -> 0, above cap -> 100."""
    # A fixed cap (not "relative to the other hubs") keeps a hub's score stable
    # when hubs are added or removed.
    return max(0.0, min(100.0, value / cap * 100))


def definition(metric: str) -> str:
    """Plain-English meaning of a scoring input, shown next to its number."""
    if metric.startswith("nri_"):
        return f"NRI {metric[4:]} annualized frequency (events/yr)"
    return f"days/yr with {describe(METRIC_FLAGS[metric])}"


def score_hub(metrics: dict) -> dict:
    """Score one hub from its metrics (observed_metrics() merged with nri_metrics()).

    Returns:
    {
      "composite": float,                       # rounded to 1 decimal
      "hazards": {
        "winter": {"score": float, "components": [
            {"metric": "snow_days", "raw": 11.2, "cap": 20.0, "normalised": 56.0,
             "weight": 0.5, "contribution": 28.0, "definition": "days/yr with snowfall_cm >= 5.0"},
            ...]},
        "wind": {...}, "flood": {...}, "heat": {...}
      },
      "top_drivers": ["winter", "flood"]        # hazards sorted by score, highest first (top 2)
    }
    Numbers rounded to 1 decimal (raw values to 2).
    """
    hazards = {}
    composite = 0.0
    for hazard in HAZARDS:
        components, score = [], 0.0
        for metric, inp in CFG["hazards"][hazard].items():
            raw = metrics.get(metric, 0.0)
            norm = normalise(raw, inp["cap"])
            contribution = inp["weight"] * norm
            score += contribution
            components.append({"metric": metric, "raw": round(raw, 2), "cap": inp["cap"],
                               "normalised": round(norm, 1), "weight": inp["weight"],
                               "contribution": round(contribution, 1),
                               "definition": definition(metric)})
        hazards[hazard] = {"score": round(score, 1), "components": components}
        # Sum unrounded values so rounding happens once, at the end.
        composite += CFG["composite"][hazard] * score
    # sorted() is stable, so equal scores keep the HAZARDS order (deterministic).
    top = sorted(HAZARDS, key=lambda h: hazards[h]["score"], reverse=True)[:2]
    return {"composite": round(composite, 1), "hazards": hazards, "top_drivers": top}


def score_all(conn: sqlite3.Connection) -> list[dict]:
    """Score every hub in the DB. Each item = hub fields (id, name, state, region, county_fips,
    county_name) + score_hub() output + "years_covered". Sorted by hub id."""
    hubs = conn.execute("SELECT id, name, state, region, county_fips, county_name "
                        "FROM hubs ORDER BY id").fetchall()
    scored = []
    for hub in hubs:
        metrics = {**observed_metrics(conn, hub["id"]), **nri_metrics(conn, hub["county_fips"])}
        scored.append({**dict(hub), **score_hub(metrics),
                       "years_covered": metrics["years_covered"]})
    return scored


def hazard_score(item: dict, hazard: str) -> float:
    """One hub's score for `hazard`, where 'composite' means the overall score."""
    return item["composite"] if hazard == "composite" else item["hazards"][hazard]["score"]


def rank(scored: list[dict], hazard: str, region: str | None = None, top_n: int = 5) -> list[dict]:
    """Rank hubs by `hazard` ('composite' or one of HAZARDS), optionally within a region.

    Returns [{"rank": 1, "hub_id": ..., "name": ..., "region": ..., "score": float}, ...]
    (at most top_n items; ties broken by hub id for determinism).
    """
    pool = [h for h in scored if region is None or h["region"] == region]
    pool.sort(key=lambda h: (-hazard_score(h, hazard), h["id"]))
    return [{"rank": i, "hub_id": h["id"], "name": h["name"], "region": h["region"],
             "score": hazard_score(h, hazard)}
            for i, h in enumerate(pool[:top_n], start=1)]


if __name__ == "__main__":
    # Readable table for eyeballing the scores: top 10 by composite, then each hazard's top 10.
    hubs = score_all(db.connect())
    print(f"{len(hubs)} hubs scored from {DB_PATH}")
    print(f"{'#':>2}  {'hub':<22}{'region':<10}{'yrs':>4}{'composite':>10}"
          + "".join(f"{z:>8}" for z in HAZARDS))
    by_id = {h["id"]: h for h in hubs}
    for r in rank(hubs, "composite", top_n=10):
        h = by_id[r["hub_id"]]
        print(f"{r['rank']:>2}  {h['name'] + ', ' + h['state']:<22}{h['region']:<10}"
              f"{h['years_covered']:>4}{h['composite']:>10}"
              + "".join(f"{h['hazards'][z]['score']:>8}" for z in HAZARDS))
    for hazard in HAZARDS:
        print(f"\nTop 10 {hazard}:")
        for r in rank(hubs, hazard, top_n=10):
            print(f"  {r['rank']:>2}. {r['name']:<22}{r['score']:>6}")
