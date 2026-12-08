"""HTTP API: the chat endpoint the UI talks to, plus a few read-only data endpoints.

Run with:  uvicorn app.api:app --reload    then open http://127.0.0.1:8000/
FastAPI also serves interactive docs for every endpoint at /docs.
"""
import uuid

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app import agent, db, scoring  # module imports (not `from ... import run_turn`) so tests can monkeypatch
from app.config import HAZARDS, REGIONS, ROOT
from app.schemas import ChatRequest, ChatResponse

app = FastAPI(title="Weather Risk Intelligence Agent")

# session_id -> conversation history (list of LLM messages).
# In memory, no timeout (decision D6): sessions live as long as the server process.
SESSIONS: dict[str, list] = {}


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    """One user message in, one structured answer out. The session keeps the conversation."""
    if not req.message.strip():
        raise HTTPException(400, "Message must not be empty.")

    # Missing or unknown session id (e.g. after a server restart) -> start a fresh session.
    session_id = req.session_id if req.session_id in SESSIONS else str(uuid.uuid4())
    history = SESSIONS.get(session_id, [])

    try:
        result = agent.run_turn(history, req.message)
    except Exception as e:  # LLM/network failure: tell the UI instead of a bare 500
        raise HTTPException(502, f"The agent failed to answer: {e}")

    SESSIONS[session_id] = result.history  # the agent returns the full, extended history
    return ChatResponse(session_id=session_id, answer=result.answer,
                        data_caveats=result.data_caveats, tool_calls=result.tool_calls)


@app.get("/hubs")
def hubs() -> list[dict]:
    """All distribution hubs in the database."""
    conn = db.connect()
    try:
        rows = conn.execute("SELECT id, name, state, region, county_name FROM hubs ORDER BY id")
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/scores")
def scores(hazard: str = "composite", region: str | None = None, top_n: int = 50) -> list[dict]:
    """Deterministic risk ranking (no LLM), e.g. /scores?hazard=winter&region=Midwest&top_n=5."""
    region = region or None  # "?region=" (empty) means "all regions"
    if hazard not in HAZARDS + ["composite"]:
        raise HTTPException(400, f"Unknown hazard '{hazard}'. Use one of: composite, {', '.join(HAZARDS)}.")
    if region is not None and region not in REGIONS:
        raise HTTPException(400, f"Unknown region '{region}'. Use one of: {', '.join(REGIONS)}.")
    conn = db.connect()
    try:
        return scoring.rank(scoring.score_all(conn), hazard, region, top_n)
    finally:
        conn.close()


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def index() -> FileResponse:
    """The chat UI: a single static HTML file (decision D10, no build step)."""
    return FileResponse(ROOT / "static" / "index.html")
