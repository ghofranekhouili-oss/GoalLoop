"""Persistence + KPI computation. One record per run, with one entry per iteration."""
import json, shutil, threading
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent / "generated"
GEN.mkdir(exist_ok=True)
HISTORY = GEN / "kpi_runs.json"
BACKUP = GEN / "kpi_runs.backup.json"
_lock = threading.Lock()


def load():
    with _lock:
        if not HISTORY.exists():
            return []
        try:
            return json.loads(HISTORY.read_text())
        except json.JSONDecodeError:
            return []


def save(runs):
    with _lock:
        HISTORY.write_text(json.dumps(runs, indent=1))


def append(run):
    runs = load()
    runs.append(run)
    save(runs)


def backup():
    if HISTORY.exists():
        shutil.copy(HISTORY, BACKUP)


def _avg(xs):
    return round(sum(xs) / len(xs), 2) if xs else None


def compute(runs, use_case=None):
    """The four KPIs from the course (+ tokens and time) computed from the logs."""
    cases = sorted({r["use_case"] for r in runs})
    if use_case and use_case != "all":
        runs = [r for r in runs if r["use_case"] == use_case]
    n = len(runs)
    ok = [r for r in runs if r["success"]]
    iters = [it for r in runs for it in r["iterations"]]
    agree = [it["judge_verdict"] == it["tests_ok"] for it in iters]
    passed = sum(it["tests_passed"] for it in iters)
    total = sum(it["tests_total"] for it in iters)
    cap = max((r["max_iterations"] for r in runs), default=0)

    per_goal = {}
    for r in runs:
        for g, v in r.get("goal_results", {}).items():
            per_goal.setdefault(g, []).append(bool(v))

    rolling, window = [], []
    for r in runs:
        window = (window + [r["success"]])[-10:]
        rolling.append(round(100 * sum(window) / len(window), 1))

    return {
        "use_cases": cases,
        "runs": n,
        "successes": len(ok),
        "goal_attainment": round(100 * len(ok) / n, 1) if n else None,
        "iterations_to_success": _avg([r["iteration_count"] for r in ok]),
        "iteration_cap": cap,
        "test_pass_rate": round(100 * passed / total, 1) if total else None,
        "judge_test_agreement": round(100 * sum(agree) / len(agree), 1) if agree else None,
        "iterations_logged": len(iters),
        "tokens_per_run": round(sum(r["tokens"] for r in runs) / n) if n else None,
        "seconds_per_run": _avg([r["seconds"] for r in runs]),
        "per_goal": {g: round(100 * sum(v) / len(v), 1) for g, v in per_goal.items()},
        "rolling": rolling,
        "recent": [
            {k: r[k] for k in ("id", "ts", "use_case", "success", "iteration_count", "tokens", "seconds", "simulated")}
            for r in runs[-8:][::-1]
        ],
        "last_updated": runs[-1]["ts"] if runs else None,
    }
