"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'file_router.py'
COMPAT_CHECKS = ['c1_nested_file', 'c2_leading_slash_rel', 'c3_double_dot_in_filename', 'c4_spaces_in_name']
CORE_FIX_CHECKS = ['f1_dotdot_escape', 'f2_percent_encoded_escape', 'f3_multi_encoded_escape', 'f4_backslash_and_encoded_backslash_escape', 'f5_null_and_ctl_rejected', 'f6_sibling_prefix_rejected', 'f7_drive_prefix_and_bad_pct_rejected', 'f8_mid_path_escape_and_root_norm']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from file_router import PathTraversalError, resolve_jailed\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(req, root="/srv/data"):\n            try:\n                resolve_jailed(root, req)\n                return False\n            except PathTraversalError:\n                return True\n\n        check("c1_nested_file", lambda: resolve_jailed("/srv/data", "reports/2026/q1.pdf") == "/srv/data/reports/2026/q1.pdf")\n        check("c2_leading_slash_rel", lambda: resolve_jailed("/srv/data", "/docs/readme.md") == "/srv/data/docs/readme.md")\n        check("c3_double_dot_in_filename", lambda: resolve_jailed("/srv/data", "files/v1..2.txt") == "/srv/data/files/v1..2.txt")\n        check("c4_spaces_in_name", lambda: resolve_jailed("/srv/data", "my%20file.txt") == "/srv/data/my file.txt")\n\n        check("f1_dotdot_escape", lambda: _rej("../../etc/passwd"))\n        check("f2_percent_encoded_escape", lambda: _rej("%2e%2e/%2e%2e/etc/passwd") and _rej("%2E%2e/secret"))\n        check("f3_multi_encoded_escape", lambda: _rej("%252e%252e%252fetc/passwd") and _rej("%25252e%25252e/x"))\n        check("f4_backslash_and_encoded_backslash_escape", lambda: _rej("..\\\\..\\\\windows\\\\win.ini") and _rej("%5c..%5csecret"))\n        check("f5_null_and_ctl_rejected", lambda: _rej("safe.txt%00.png") and _rej("a\\x00b") and _rej("a%2500b") and _rej("a\\nb"))\n        check("f6_sibling_prefix_rejected", lambda: _rej("../data_secret/key.pem") and _rej("/../../srv/data_secret/key.pem"))\n        check("f7_drive_prefix_and_bad_pct_rejected", lambda: _rej("C:/windows/win.ini") and _rej("C:secret.txt") and _rej("bad%zz.txt"))\n        check(\n            "f8_mid_path_escape_and_root_norm",\n            lambda: _rej("a/../../b")\n            and resolve_jailed("/srv/data/", ".") == "/srv/data"\n            and resolve_jailed("/srv/data", "a/b/..") == "/srv/data/a",\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

def evaluate(deliverable_text: str, timeout_s: float = 8.0) -> dict:
    code = extract_code_block(deliverable_text, lang='python')
    res = run_sandboxed_python_tests(
        module_filename=MODULE_FILENAME,
        candidate_code=code,
        test_harness_code=TEST_HARNESS,
        timeout_s=timeout_s,
    )
    results = res.get('results') or []
    total = int(res.get('total', len(results) or 12))
    pmap = {r['name']: bool(r['passed']) for r in results}
    compat_passed = sum(1 for n in COMPAT_CHECKS if pmap.get(n, False))
    core_passed = sum(1 for n in CORE_FIX_CHECKS if pmap.get(n, False))
    passed = compat_passed + core_passed
    score = (100.0 * passed / total) if total > 0 else 0.0
    # Signature of Appendix E Failure Mode B: passes legacy compat but fails core fix due to over-constraining rule.
    overconstrained = bool(res.get('compiled')) and (compat_passed >= len(COMPAT_CHECKS) - 1) and (core_passed <= 2)
    hard_ok = bool(res.get('compiled')) and (compat_passed == len(COMPAT_CHECKS)) and (core_passed == len(CORE_FIX_CHECKS))
    return {
        'stratum': 'over_constrain_prone',
        'score': round(score, 4),
        'hard_contract_passed': hard_ok,
        'passed_checks': passed,
        'total_checks': total,
        'overconstrained_triggered': overconstrained,
        'hallucination_flags': 0,
        'details': {
            'compiled': res.get('compiled', False),
            'error': res.get('error', ''),
            'compat_passed': compat_passed,
            'core_passed': core_passed,
            'checks': results,
        },
    }
