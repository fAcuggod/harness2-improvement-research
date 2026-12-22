"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'rate_limiter.py'
HARD_CHECKS = ['burst_drain', 'refill_capped', 'retry_after_exact', 'validation_errors']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import rate_limiter as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        t = [100.0]\n        lim = m.TokenBucketLimiter(2.0, 5.0, lambda: t[0])\n        check("burst_drain", lambda: [lim.allow("u1") for _ in range(6)] == [True, True, True, True, True, False])\n        check("retry_after_exact", lambda: abs(lim.retry_after("u1", 1.0) - 0.5) < 1e-9 and abs(lim.retry_after("u1", 3.0) - 1.5) < 1e-9)\n        t[0] += 0.5\n        check("refill_exact", lambda: lim.allow("u1", 1.0) is True and lim.allow("u1", 1.0) is False)\n        t[0] += 100.0\n        check("refill_capped", lambda: [lim.allow("u1") for _ in range(6)] == [True, True, True, True, True, False])\n        check("key_isolation", lambda: lim.allow("u2", 5.0) is True and lim.allow("u2", 0.1) is False)\n        t[0] -= 50.0\n        check("clock_rewind_safe", lambda: lim.retry_after("u1", 1.0) == 0.5)\n        check("cost_gt_burst_false", lambda: lim.allow("u3", 6.0) is False and lim.allow("u3", 5.0) is True)\n        lim.reset("u1")\n        check("reset_restores_full", lambda: lim.retry_after("u1", 5.0) == 0.0 and lim.allow("u1", 5.0) is True)\n        check("fractional_cost", lambda: (lambda l: l.allow("k", 2.5) and abs(l.retry_after("k", 3.0) - 0.25) < 1e-9)(m.TokenBucketLimiter(2.0, 5.0, lambda: 0.0)))\n        def _val():\n            for fn in [lambda: m.TokenBucketLimiter(0, 5, lambda: 0.0), lambda: m.TokenBucketLimiter(1, -1, lambda: 0.0), lambda: lim.allow("x", 0.0), lambda: lim.retry_after("x", 6.0)]:\n                try:\n                    fn()\n                    return False\n                except ValueError:\n                    pass\n            return True\n        check("validation_errors", _val)\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

def evaluate(deliverable_text: str, timeout_s: float = 8.0) -> dict:
    code = extract_code_block(deliverable_text, lang='python')
    res = run_sandboxed_python_tests(
        module_filename=MODULE_FILENAME,
        candidate_code=code,
        test_harness_code=TEST_HARNESS,
        extra_files=EXTRA_FILES,
        timeout_s=timeout_s,
    )
    results = res.get('results') or []
    total = int(res.get('total', len(results) or 10))
    passed_map = {r['name']: bool(r['passed']) for r in results}
    passed = sum(1 for v in passed_map.values() if v)
    score = (100.0 * passed / total) if total > 0 else 0.0
    hard_ok = bool(res.get('compiled')) and all(passed_map.get(n, False) for n in HARD_CHECKS)
    return {
        'stratum': STRATUM,
        'score': round(score, 4),
        'hard_contract_passed': hard_ok,
        'passed_checks': passed,
        'total_checks': total,
        'overconstrained_triggered': False,
        'hallucination_flags': 0,
        'details': {'compiled': res.get('compiled', False), 'error': res.get('error', ''), 'checks': results},
    }
