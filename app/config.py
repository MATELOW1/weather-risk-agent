"""Central settings: scoring config (from TOML), paths, and the LLM model name."""
import os
import tomllib
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")  # puts ANTHROPIC_API_KEY into the environment

# Scoring thresholds, caps and weights (see config/scoring.toml). Tests point RISK_CONFIG at a
# frozen copy (tests/fixtures/scoring_test.toml) so tuning the real config never breaks them.
CONFIG_PATH = Path(os.getenv("RISK_CONFIG", ROOT / "config" / "scoring.toml"))
with open(CONFIG_PATH, "rb") as f:
    CFG = tomllib.load(f)

# SQLite file. Tests point RISK_DB at a small fixture database instead.
DB_PATH = Path(os.getenv("RISK_DB", ROOT / "data" / "risk.db"))

MODEL = os.getenv("RISK_MODEL", "claude-opus-5-5")

HAZARDS = list(CFG["composite"])        # ["winter", "wind", "flood", "heat", "storm"]
REGIONS = ["Northeast", "Midwest", "South", "West"]  # US Census regions
