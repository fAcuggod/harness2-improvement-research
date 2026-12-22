"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'calendar_ops.py'
HARD_CHECKS = ['merge_basic', 'subtract_split', 'common_multi', 'invalid_interval']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import calendar_ops as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        check("merge_basic", lambda: m.merge_intervals([(20, 30), (10, 20), (25, 40), (50, 60)]) == [(10, 40), (50, 60)])\n        check("merge_empty", lambda: m.merge_intervals([]) == [])\n        check("subtract_split", lambda: m.subtract_busy([(0, 100)], [(20, 30), (50, 70)]) == [(0, 20), (30, 50), (70, 100)])\n        check("subtract_full_cover", lambda: m.subtract_busy([(10, 30)], [(0, 40)]) == [])\n        check("subtract_unsorted_busy", lambda: m.subtract_busy([(0, 60), (80, 120)], [(50, 90), (10, 20)]) == [(0, 10), (20, 50), (90, 120)])\n        check("common_multi", lambda: m.find_common_slots([[(0, 60), (90, 150)], [(20, 120)], [(10, 55), (95, 130)]], 25) == [(20, 55), (95, 120)])\n        check("common_duration_filter", lambda: m.find_common_slots([[(0, 40)], [(15, 35)]], 21) == [] and m.find_common_slots([[(0, 40)], [(15, 35)]], 20) == [(15, 35)])\n        check("common_unsorted_input", lambda: m.find_common_slots([[(50, 80), (10, 50)], [(20, 70)]], 30) == [(20, 70)])\n        def _inv():\n            for fn in [lambda: m.merge_intervals([(10, 10)]), lambda: m.merge_intervals([(20, 10)]), lambda: m.find_common_slots([], 10), lambda: m.find_common_slots([[(0, 30)]], 0)]:\n                try:\n                    fn()\n                    return False\n                except ValueError:\n                    pass\n            return True\n        check("invalid_interval", _inv)\n        check("no_input_mutation", lambda: (lambda a: (m.merge_intervals(a), a == [(30, 40), (10, 20)])[1])([(30, 40), (10, 20)]))\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
