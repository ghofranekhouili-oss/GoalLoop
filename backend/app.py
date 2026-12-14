import os, threading
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

import agent, simulate, store  # noqa: E402

app = Flask(__name__, static_folder=str(ROOT / "frontend"), static_url_path="")
state = {"status": "idle", "message": "Ready"}


def _set(status, message):
    state.update(status=status, message=message)


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/kpis")
def kpis():
    return jsonify(store.compute(store.load(), request.args.get("use_case")))


@app.get("/api/status")
def status():
    return jsonify(state)


def _busy():
    return state["status"] == "running"


@app.post("/api/simulate")
def start_simulation():
    if _busy():
        return jsonify(error="A job is already running."), 409
    n = max(1, min(100, int((request.json or {}).get("runs", 40))))
    store.backup()                                   # keep the previous history
    store.save(simulate.synth_history(n))
    _set("done", f"Simulated {n} runs. Previous history saved as kpi_runs.backup.json.")
    return jsonify(state)


@app.post("/api/live")
def start_live():
    if _busy():
        return jsonify(error="A job is already running."), 409
    d = request.json or {}
    use_case = (d.get("use_case") or "").strip()
    goals = [g.strip() for g in (d.get("goals") or "").split(",") if g.strip()]
    if not use_case or not goals:
        return jsonify(error="Add a use case and at least one goal."), 400
    if not os.getenv("NVIDIA_API_KEY"):
        return jsonify(error="NVIDIA_API_KEY is not set. Add it to .env and restart."), 400
    cap = max(1, min(10, int(d.get("max_iterations") or 5)))
    budget = int(d["token_budget"]) if str(d.get("token_budget") or "").isdigit() else None

    def job():
        try:
            llm = agent.LLM(model=(d.get("model") or "").strip() or None)
            _set("running", "Starting live run")
            run = agent.run_agent(use_case, goals, cap, budget, llm, on_step=lambda m: _set("running", m))
            _set("done", ("Goals met" if run["success"] else "Goals not met") + f" after {run['iteration_count']} iteration(s).")
        except Exception as e:
            _set("error", str(e))

    _set("running", "Starting live run")
    threading.Thread(target=job, daemon=True).start()
    return jsonify(state)


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
