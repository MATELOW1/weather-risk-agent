"""Deterministic risk scores (0-100) with a full breakdown. No LLM involved.

Owned by lane B. Contract fixed in Phase 0. Method (config/scoring.toml):
  normalised   = min(100, value / cap * 100)
  hazard score = sum(weight * normalised) over the hazard's inputs
  composite    = sum(composite_weight * hazard score)
Run `python -m app.scoring` to print the ranking table.
"""
import sqlite3

from app.config import CFG, HAZARDS


def normalise(value: float, cap: float) -> float:
    """Map a raw value onto 0-100 using a fixed cap. Negative -> 0, above cap -> 100."""
    raise NotImplementedError


def score_hub(metrics: dict) -> dict:
    """Score one hub from its metrics (observed_metrics() merged with nri_metrics()).

    Returns:
    {
      "composite": float,                       # rounded to 1 decimal
      "hazards": {
        "winter": {"score": float, "components": [
            {"metric": "snow_days", "raw": 11.2, "cap": 20.0, "normalised": 56.0,
             "weight": 0.5, "contribution": 28.0, "definition": "snowfall_cm >= 5.0 (days/yr)"},
            ...]},
        "wind": {...}, "flood": {...}, "heat": {...}
      },
      "top_drivers": ["winter", "flood"]        # hazards sorted by score, highest first (top 2)
    }
    Numbers rounded to 1 decimal (raw values to 2).
    """
    raise NotImplementedError


def score_all(conn: sqlite3.Connection) -> list[dict]:
    """Score every hub in the DB. Each item = hub fields (id, name, state, region, county_fips,
    county_name) + score_hub() output + "years_covered". Sorted by hub id."""
    raise NotImplementedError


def rank(scored: list[dict], hazard: str, region: str | None = None, top_n: int = 5) -> list[dict]:
    """Rank hubs by `hazard` ('composite' or one of HAZARDS), optionally within a region.

    Returns [{"rank": 1, "hub_id": ..., "name": ..., "region": ..., "score": float}, ...]
    (at most top_n items; ties broken by hub id for determinism).
    """
    raise NotImplementedError
