# Weather Risk Intelligence Agent

An AI agent that helps logistics analysts decide which US distribution hubs are most exposed to
weather disruption. Deterministic scoring (Python) + Claude for conversation and explanation.

> Work in progress — full instructions come with task T22. Design decisions: [docs/DECISIONS.md](docs/DECISIONS.md).

## Quick start (Windows, Python 3.12)
```bash
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env          # then put your ANTHROPIC_API_KEY in .env
.venv\Scripts\python -m pytest  # tests run on a small synthetic DB
```
