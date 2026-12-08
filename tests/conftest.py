"""Test setup: every test runs against the small synthetic fixture DB, never the real one.

RISK_DB must be set BEFORE any app module is imported (app.config reads it at import time),
which is why this happens at module level here: pytest imports conftest.py first.
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FIXTURE_DB = Path(tempfile.mkdtemp()) / "fixture.db"
os.environ["RISK_DB"] = str(FIXTURE_DB)
# Frozen scoring config: expected numbers in tests are computed from it.
# Dummy API key: any accidental real LLM call in a test fails fast instead of spending credit.
# (load_dotenv in app.config does not override variables that are already set.)
os.environ["ANTHROPIC_API_KEY"] = "test-dummy-key"
os.environ["RISK_CONFIG"] = str(ROOT / "tests" / "fixtures" / "scoring_test.toml")

from tests.fixtures.make_fixture_db import build  # noqa: E402

build(FIXTURE_DB)
