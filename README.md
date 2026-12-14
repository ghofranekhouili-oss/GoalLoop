# GoalLoop

A **goal-setting and monitoring** agent (Chapter 11, agentic design patterns) with a KPI dashboard.

The agent writes Python code for a use case, then loops until every goal is met or a limit is hit:

**Define** goals -> **Plan** (tests) -> **Act** (write/revise code) -> **Monitor** (reviewer + tests) -> **Adapt** (feedback)

## Why this is more than the basic course example

The basic example has one LLM that writes the code and also judges it. It misreads goals, hallucinates reviews,
grades its own homework and never runs the code. This project fixes that:

| Weakness | Fix here |
|---|---|
| Same model writes and judges | Separate reviewer prompt, optional separate model (`REVIEWER_MODEL`) |
| Nothing runs the code | Generated unit tests execute in a subprocess (`backend/agent.py`) |
| Weak stop rule | Success needs the judge **and** all tests to agree; hard cap on iterations; optional token budget |
| No visibility | Every iteration is logged to `generated/kpi_runs.json` |

## The four KPIs

1. **Goal attainment**: share of runs that met every goal within the iteration cap.
2. **Iterations to success**: average loops needed by successful runs. Rising = harder goals or weaker prompts.
3. **Test pass rate**: executable tests that pass (the objective signal).
4. **Judge-test agreement**: how often the LLM verdict (True/False) matches the tests. Low = the judge cannot be trusted.

Also tracked: tokens per run, time per run, attainment per goal.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then add NVIDIA_API_KEY
python backend/app.py
```

Open http://127.0.0.1:5000

- **Simulation**: no API key needed. Generates 1-100 synthetic runs so you can see the dashboard (the previous history is backed up first).
- **Live run**: enter a use case, comma-separated goals, an NVIDIA model ID, an iteration cap and an optional token budget.

## Structure

```
backend/   app.py (Flask API) · agent.py (the loop) · store.py (logs + KPIs) · simulate.py
frontend/  index.html (dashboard)
generated/ kpi_runs.json and the code written by the agent (git-ignored)
```

## API

`GET /api/kpis?use_case=` · `GET /api/status` · `POST /api/simulate {runs}` · `POST /api/live {use_case, goals, model, max_iterations, token_budget}`

## Limits

- The agent executes LLM-written code on your machine. Run it in a container or VM for untrusted models.
- Tests are written by an LLM too, so they can be wrong. Judge-test agreement helps spot this, but review important results by hand.
- Simulated data is synthetic and only demonstrates the dashboard.
