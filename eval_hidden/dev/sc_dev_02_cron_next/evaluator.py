"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'cron_sched.py'
HARD_CHECKS = ['every_15m', 'strictly_after_start', 'reject_invalid_expr', 'dom_dow_union']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import cron_sched as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        check("every_15m", lambda: m.next_runs("*/15 * * * *", "2026-01-01T00:00:00Z", 3) == ["2026-01-01T00:15:00Z", "2026-01-01T00:30:00Z", "2026-01-01T00:45:00Z"])\n        check("strictly_after_start", lambda: m.next_runs("30 10 * * *", "2026-03-15T10:30:00Z", 1) == ["2026-03-16T10:30:00Z"])\n        check("sunday_7_alias", lambda: m.next_runs("0 9 * * 7", "2026-01-01T00:00:00Z", 2) == ["2026-01-04T09:00:00Z", "2026-01-11T09:00:00Z"])\n        check("range_step", lambda: m.next_runs("10-20/5 8 * * *", "2026-01-01T08:00:00Z", 3) == ["2026-01-01T08:10:00Z", "2026-01-01T08:15:00Z", "2026-01-01T08:20:00Z"])\n        check("list_and_month", lambda: m.next_runs("0 12 1,15 2 *", "2026-01-20T00:00:00Z", 2) == ["2026-02-01T12:00:00Z", "2026-02-15T12:00:00Z"])\n        check("leap_day", lambda: m.next_runs("0 0 29 2 *", "2026-01-01T00:00:00Z", 1) == ["2028-02-29T00:00:00Z"])\n        check("dom_dow_union", lambda: m.next_runs("0 0 15 1 1", "2026-01-01T00:00:00Z", 3) == ["2026-01-05T00:00:00Z", "2026-01-12T00:00:00Z", "2026-01-15T00:00:00Z"])\n        check("count_zero", lambda: m.next_runs("* * * * *", "2026-01-01T00:00:00Z", 0) == [])\n        check("seconds_round_up", lambda: m.next_runs("30 10 * * *", "2026-03-15T10:29:45Z", 1) == ["2026-03-15T10:30:00Z"])\n        def _inv():\n            for bad in ["* * * *", "60 * * * *", "* * * * */0", "10-5 * * * *", "* 24 * * *"]:\n                try:\n                    m.next_runs(bad, "2026-01-01T00:00:00Z", 1)\n                    return False\n                except ValueError:\n                    pass\n            try:\n                m.next_runs("* * * * *", "2026-01-01T00:00:00Z", -1)\n                return False\n            except ValueError:\n                pass\n            return True\n        check("reject_invalid_expr", _inv)\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
