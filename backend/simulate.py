"""Synthetic runs so the dashboard works offline, without any API key."""
import random, time, uuid

USE_CASES = {
    "Find the BinaryGap of a positive integer": ["Simple to understand", "Functionally correct", "Handles edge cases", "Positive integer input only"],
    "Check if a string is a palindrome": ["Simple to understand", "Functionally correct", "Handles edge cases", "Ignores case and punctuation"],
    "Merge two sorted lists": ["Simple to understand", "Functionally correct", "Handles edge cases", "Runs in linear time"],
    "Validate an email address": ["Simple to understand", "Functionally correct", "Handles edge cases", "No external libraries"],
}


def synth_run(cap=5, rng=random, ts=None):
    use_case = rng.choice(list(USE_CASES))
    goals = USE_CASES[use_case]
    difficulty = rng.uniform(0.05, 0.35)           # chance a single iteration passes the tests
    iters, tokens, success = [], 0, False
    for i in range(1, cap + 1):
        p = min(0.95, difficulty + 0.09 * (i - 1))
        tests_ok = rng.random() < p
        total = 8
        passed = total if tests_ok else rng.randint(2, total - 1)
        # the judge is over-optimistic: it often says True even when tests fail
        judge = rng.random() < (0.93 if tests_ok else 0.35)
        t = rng.randint(1800, 3400)
        tokens += t
        iters.append({"i": i, "judge_verdict": judge, "tests_ok": tests_ok, "tests_passed": passed,
                      "tests_total": total, "tokens": t, "seconds": round(rng.uniform(4, 14), 1)})
        if judge and tests_ok:
            success = True
            break
    last_ok = iters[-1]["tests_ok"]
    goal_results = {g: (True if success else rng.random() < (0.85 if last_ok else 0.6)) for g in goals}
    return {
        "id": uuid.uuid4().hex[:8], "ts": ts or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "use_case": use_case, "goals": goals, "max_iterations": cap, "success": success,
        "iteration_count": len(iters), "tokens": tokens, "seconds": round(sum(i["seconds"] for i in iters), 1),
        "goal_results": goal_results, "iterations": iters, "simulated": True, "code_file": None,
    }


def synth_history(n, cap=5, seed=None):
    rng = random.Random(seed)
    now = time.time()
    out = []
    for k in range(n):
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - (n - k) * 90))
        out.append(synth_run(cap, rng, ts))
    return out
