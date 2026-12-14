"""Self-reviewing code agent: Define -> Plan -> Act -> Monitor -> Adapt.

Monitoring uses TWO signals, not one:
  1. an independent reviewer (separate prompt, optionally a separate model)
  2. executable unit tests run in a subprocess (the objective signal)
A run only succeeds when BOTH agree that every goal is met.
"""
import json, os, re, subprocess, sys, tempfile, time, uuid
from pathlib import Path

import store

BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "meta/llama-3.3-70b-instruct"


class LLM:
    def __init__(self, model=None, api_key=None):
        from openai import OpenAI
        key = api_key or os.getenv("NVIDIA_API_KEY")
        if not key:
            raise RuntimeError("NVIDIA_API_KEY is missing. Add it to .env or your environment.")
        self.client = OpenAI(base_url=BASE_URL, api_key=key)
        self.model = model or DEFAULT_MODEL

    def chat(self, system, user, model=None):
        last = None
        for _ in range(2):
            try:
                r = self.client.chat.completions.create(
                    model=model or self.model, temperature=0.2, max_tokens=2048,
                    messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
                used = r.usage.total_tokens if r.usage else 0
                return r.choices[0].message.content or "", used
            except Exception as e:  # retry once on transient errors
                last = e
                time.sleep(1.5)
        raise RuntimeError(f"LLM call failed: {last}")


def extract_code(text):
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.S)
    return (m.group(1) if m else text).strip()


def extract_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


GEN_SYS = ("You are a senior Python engineer. Reply with ONE complete Python module in a ```python block, "
           "no explanations. Keep the same public function name and signature when revising.")
TEST_SYS = ("You write Python unit tests. Reply with ONE ```python block containing plain functions named test_*, "
            "using assert only (no pytest). Start with `from solution import <function>`. "
            "Cover normal cases AND edge cases. Do not call input().")
REVIEW_SYS = ("You are a strict, independent code reviewer. You did not write this code. "
              "Reply with JSON only: {\"feedback\": str, \"goals\": {<goal text>: true|false}, \"all_goals_met\": bool}. "
              "Mark a goal true only if the code clearly satisfies it.")


def generate(llm, use_case, goals, last_code, feedback):
    prompt = f"Use case: {use_case}\nGoals:\n" + "\n".join(f"- {g}" for g in goals)
    if last_code:
        prompt += f"\n\nPrevious code:\n```python\n{last_code}\n```\n\nFeedback to address:\n{feedback}\n\nRevise the code."
    else:
        prompt += "\n\nWrite the code."
    text, tok = llm.chat(GEN_SYS, prompt)
    return extract_code(text), tok


def write_tests(llm, use_case, goals, code):
    prompt = (f"Use case: {use_case}\nGoals: {goals}\n\nCode under test:\n```python\n{code}\n```\n"
              "Write 6-10 tests from the use case (not from the code's quirks).")
    text, tok = llm.chat(TEST_SYS, prompt)
    return extract_code(text), tok


RUNNER = '''
import io, json, sys, contextlib
sys.path.insert(0, ".")
res = {"passed": 0, "total": 0, "errors": []}
try:
    with contextlib.redirect_stdout(io.StringIO()):
        import tests
except BaseException as e:
    print("@@RESULT@@" + json.dumps({"passed": 0, "total": 1, "errors": ["import error: " + repr(e)[:200]]}))
    sys.exit(0)
for name in dir(tests):
    fn = getattr(tests, name)
    if name.startswith("test_") and callable(fn):
        res["total"] += 1
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fn()
            res["passed"] += 1
        except BaseException as e:
            res["errors"].append(name + ": " + repr(e)[:200])
print("@@RESULT@@" + json.dumps(res))
'''


def run_tests(code, tests, timeout=15):
    """Executes generated code in a throwaway directory. See README: run in a container for untrusted models."""
    with tempfile.TemporaryDirectory() as d:
        Path(d, "solution.py").write_text(code)
        Path(d, "tests.py").write_text(tests)
        Path(d, "runner.py").write_text(RUNNER)
        try:
            p = subprocess.run([sys.executable, "runner.py"], cwd=d, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return {"passed": 0, "total": 1, "errors": ["timeout: code ran longer than %ss" % timeout]}
        m = re.search(r"@@RESULT@@(.*)", p.stdout)
        if not m:
            return {"passed": 0, "total": 1, "errors": ["crash: " + (p.stderr or p.stdout)[-300:]]}
        return json.loads(m.group(1))


def review(llm, goals, code, test_res, model=None):
    prompt = (f"Goals: {json.dumps(goals)}\n\nCode:\n```python\n{code}\n```\n\n"
              f"Test results: {test_res['passed']}/{test_res['total']} passed. Errors: {test_res['errors'][:5]}")
    text, tok = llm.chat(REVIEW_SYS, prompt, model=model)
    data = extract_json(text)
    verdict = data.get("all_goals_met")
    verdict = verdict is True or str(verdict).strip().lower() == "true"
    goals_flags = data.get("goals") if isinstance(data.get("goals"), dict) else {}
    return {"feedback": str(data.get("feedback", text))[:1500], "verdict": verdict,
            "goals": {g: bool(goals_flags.get(g, False)) for g in goals}}, tok


def run_agent(use_case, goals, max_iterations=5, token_budget=None, llm=None, reviewer_model=None, on_step=None):
    llm = llm or LLM()
    reviewer_model = reviewer_model or os.getenv("REVIEWER_MODEL")
    run_id, t_run = uuid.uuid4().hex[:8], time.time()
    code, feedback, tests, tokens, iters = "", "", None, 0, []
    success, goal_results = False, {g: False for g in goals}

    for i in range(1, max_iterations + 1):                       # cap = the "time-bound" in SMART
        t0 = time.time()
        if on_step: on_step(f"Iteration {i}/{max_iterations}: writing code")
        code, t1 = generate(llm, use_case, goals, code, feedback)                       # Act
        t2 = 0
        if tests is None:                                                                # Plan: fixed tests
            tests, t2 = write_tests(llm, use_case, goals, code)
        if on_step: on_step(f"Iteration {i}/{max_iterations}: running tests")
        test_res = run_tests(code, tests)                                                # Monitor (objective)
        if on_step: on_step(f"Iteration {i}/{max_iterations}: reviewing")
        rev, t3 = review(llm, goals, code, test_res, reviewer_model)                     # Monitor (judge)
        tests_ok = test_res["total"] > 0 and test_res["passed"] == test_res["total"]
        used = t1 + t2 + t3
        tokens += used
        goal_results = rev["goals"]
        iters.append({"i": i, "judge_verdict": rev["verdict"], "tests_ok": tests_ok,
                      "tests_passed": test_res["passed"], "tests_total": test_res["total"],
                      "tokens": used, "seconds": round(time.time() - t0, 1)})
        if rev["verdict"] and tests_ok:                                                  # both must agree
            success = True
            goal_results = {g: True for g in goals}
            break
        if token_budget and tokens >= token_budget:                                      # budget stop
            break
        feedback = rev["feedback"] + "\nFailing tests: " + "; ".join(test_res["errors"][:5])  # Adapt

    code_file = store.GEN / f"{run_id}.py"
    code_file.write_text(code)
    run = {"id": run_id, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "use_case": use_case,
           "goals": goals, "max_iterations": max_iterations, "success": success, "iteration_count": len(iters),
           "tokens": tokens, "seconds": round(time.time() - t_run, 1), "goal_results": goal_results,
           "iterations": iters, "simulated": False, "code_file": code_file.name}
    store.append(run)
    return run
