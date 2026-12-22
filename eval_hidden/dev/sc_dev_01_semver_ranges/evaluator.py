"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'semver_eval.py'
HARD_CHECKS = ['parse_valid', 'parse_reject_invalid', 'compare_prerelease', 'satisfies_caret']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import semver_eval as m\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        check("parse_valid", lambda: m.parse_semver("1.2.3-alpha.10+build.9") == (1, 2, 3, ("alpha", 10), "build.9") and m.parse_semver("0.0.0") == (0, 0, 0, (), ""))\n        def _bad():\n            for s in ["v1.0.0", "01.2.3", "1.2", "1.2.3-01", "1.2.3+", ""]:\n                try:\n                    m.parse_semver(s)\n                    return False\n                except ValueError:\n                    pass\n            return True\n        check("parse_reject_invalid", _bad)\n        check("compare_prerelease", lambda: m.compare_semver("1.0.0-alpha", "1.0.0-alpha.1") == -1 and m.compare_semver("1.0.0-alpha.2", "1.0.0-alpha.10") == -1 and m.compare_semver("1.0.0-1", "1.0.0-alpha") == -1 and m.compare_semver("1.0.0-rc.1", "1.0.0") == -1)\n        check("compare_build_ignored", lambda: m.compare_semver("1.2.3+a", "1.2.3+b") == 0)\n        check("satisfies_caret", lambda: m.satisfies("1.9.9", "^1.2.3") and not m.satisfies("2.0.0", "^1.2.3") and m.satisfies("0.2.9", "^0.2.3") and not m.satisfies("0.3.0", "^0.2.3") and m.satisfies("0.0.3", "^0.0.3") and not m.satisfies("0.0.4", "^0.0.3"))\n        check("satisfies_tilde", lambda: m.satisfies("1.2.9", "~1.2.3") and not m.satisfies("1.3.0", "~1.2.3") and not m.satisfies("1.2.2", "~1.2.3"))\n        check("satisfies_or_and", lambda: m.satisfies("2.1.0", ">=1.0.0 <2.0.0 || >=2.1.0 <=2.1.5") and not m.satisfies("2.0.5", ">=1.0.0 <2.0.0 || >=2.1.0 <=2.1.5"))\n        check("satisfies_wildcard", lambda: m.satisfies("1.2.99", "1.2.x") and not m.satisfies("1.3.0", "1.2.x") and m.satisfies("4.5.6", "*"))\n        check("satisfies_hyphen", lambda: m.satisfies("1.5.0", "1.2.0 - 2.0.0") and m.satisfies("2.0.0", "1.2.0 - 2.0.0") and not m.satisfies("2.0.1", "1.2.0 - 2.0.0"))\n        check("satisfies_prerelease_guard", lambda: not m.satisfies("1.2.4-alpha.1", "^1.2.3") and m.satisfies("1.2.3-alpha.2", ">=1.2.3-alpha.1 <1.2.4") and not m.satisfies("1.2.4-alpha.1", ">=1.2.3-alpha.1 <2.0.0"))\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
