"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'dag_planner.py'
HARD_CHECKS = ['diamond_waves', 'lex_order_heap', 'cycle_raises', 'unknown_dep_raises']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import dag_planner as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        diamond = [\n            {"id": "D", "duration_ms": 10, "deps": ["B", "C"]},\n            {"id": "B", "duration_ms": 30, "deps": ["A"]},\n            {"id": "C", "duration_ms": 15, "deps": ["A"]},\n            {"id": "A", "duration_ms": 20, "deps": []},\n        ]\n        res = m.plan_execution(diamond)\n        check("diamond_waves", lambda: res["waves"] == [["A"], ["B", "C"], ["D"]])\n        check("diamond_makespan", lambda: res["critical_path_ms"] == 60 and res["earliest_start"] == {"A": 0, "B": 20, "C": 20, "D": 50})\n        g2 = [\n            {"id": "z", "duration_ms": 5, "deps": []},\n            {"id": "b", "duration_ms": 5, "deps": ["z"]},\n            {"id": "a", "duration_ms": 5, "deps": ["z"]},\n            {"id": "c", "duration_ms": 5, "deps": []},\n        ]\n        r2 = m.plan_execution(g2)\n        check("lex_order_heap", lambda: r2["lex_order"] == ["c", "z", "a", "b"])\n        check("waves_multi_root", lambda: r2["waves"] == [["c", "z"], ["a", "b"]])\n        check("empty_dag", lambda: m.plan_execution([]) == {"waves": [], "lex_order": [], "earliest_start": {}, "critical_path_ms": 0})\n        check("duplicate_deps_dedup", lambda: m.plan_execution([{"id": "a", "duration_ms": 4, "deps": []}, {"id": "b", "duration_ms": 6, "deps": ["a", "a"]}])["critical_path_ms"] == 10)\n        def _cyc():\n            try:\n                m.plan_execution([{"id": "a", "duration_ms": 1, "deps": ["b"]}, {"id": "b", "duration_ms": 1, "deps": ["a"]}])\n                return False\n            except m.CycleError:\n                return True\n        check("cycle_raises", _cyc)\n        def _self_cyc():\n            try:\n                m.plan_execution([{"id": "a", "duration_ms": 1, "deps": ["a"]}])\n                return False\n            except m.CycleError:\n                return True\n        check("self_cycle_raises", _self_cyc)\n        def _unk():\n            try:\n                m.plan_execution([{"id": "a", "duration_ms": 1, "deps": ["missing"]}])\n                return False\n            except m.UnknownDependencyError:\n                return True\n        check("unknown_dep_raises", _unk)\n        def _bad_dur():\n            try:\n                m.plan_execution([{"id": "a", "duration_ms": -5, "deps": []}])\n                return False\n            except ValueError:\n                return True\n        check("neg_duration_raises", _bad_dur)\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
