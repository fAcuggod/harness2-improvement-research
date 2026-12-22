"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'json_patch.py'
HARD_CHECKS = ['add_replace_remove', 'pointer_escaping', 'test_strict_bool', 'atomic_no_mutation']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import json_patch as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        doc = {"a": [1, 2], "b": {"x": 10}, "k/1": {"~0": "v"}}\n        r1 = m.apply_patch(doc, [\n            {"op": "add", "path": "/a/-", "value": 3},\n            {"op": "add", "path": "/a/1", "value": 99},\n            {"op": "replace", "path": "/b/x", "value": 20},\n            {"op": "remove", "path": "/a/0"},\n        ])\n        check("add_replace_remove", lambda: r1["a"] == [99, 2, 3] and r1["b"]["x"] == 20)\n        check("pointer_escaping", lambda: m.apply_patch(doc, [{"op": "replace", "path": "/k~11/~00", "value": "ok"}])["k/1"]["~0"] == "ok")\n        check("pointer_order_01", lambda: m.apply_patch({"~1": 1}, [{"op": "replace", "path": "/~01", "value": 2}])["~1"] == 2)\n        check("copy_and_move", lambda: (lambda out: out["c"] == {"x": 10} and "b" not in out and out["d"] == {"x": 10})(m.apply_patch(doc, [{"op": "copy", "from": "/b", "path": "/c"}, {"op": "move", "from": "/b", "path": "/d"}])))\n        check("test_pass", lambda: m.apply_patch({"flag": True, "n": 1}, [{"op": "test", "path": "/flag", "value": True}]) == {"flag": True, "n": 1})\n        def _bool_strict():\n            try:\n                m.apply_patch({"flag": True}, [{"op": "test", "path": "/flag", "value": 1}])\n                return False\n            except m.PatchError:\n                return True\n        check("test_strict_bool", _bool_strict)\n        def _atomic():\n            orig = {"x": 1, "arr": [10]}\n            try:\n                m.apply_patch(orig, [{"op": "replace", "path": "/x", "value": 2}, {"op": "remove", "path": "/missing"}])\n                return False\n            except m.PatchError:\n                return orig == {"x": 1, "arr": [10]}\n        check("atomic_no_mutation", _atomic)\n        def _leading_zero():\n            try:\n                m.apply_patch({"a": [1, 2]}, [{"op": "replace", "path": "/a/01", "value": 9}])\n                return False\n            except m.PatchError:\n                return True\n        check("reject_leading_zero_idx", _leading_zero)\n        def _move_child():\n            try:\n                m.apply_patch({"a": {"b": 1}}, [{"op": "move", "from": "/a", "path": "/a/b/c"}])\n                return False\n            except m.PatchError:\n                return True\n        check("reject_move_into_child", _move_child)\n        check("root_replace", lambda: m.apply_patch({"a": 1}, [{"op": "replace", "path": "", "value": [1, 2]}]) == [1, 2])\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
