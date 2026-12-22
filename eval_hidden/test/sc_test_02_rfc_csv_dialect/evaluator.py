"""Hidden deterministic evaluator (NEVER expose to agent workspaces)."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

STRATUM = 'strict_contract'
MODULE_FILENAME = 'strict_csv.py'
HARD_CHECKS = ['basic_rows', 'quoted_multiline', 'reject_unclosed', 'roundtrip']
EXTRA_FILES = None

TEST_HARNESS = 'import json, sys, traceback\n\nresults = []\ncompiled = False\nerr = ""\ntry:\n    import strict_csv as m, inspect\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\n\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\n\nif compiled:\n    try:\n        check("no_stdlib_csv", lambda: "import csv" not in inspect.getsource(m) and "from csv" not in inspect.getsource(m))\n        check("basic_rows", lambda: m.parse_csv("a,b,c\\n1,2,3\\n") == [["a", "b", "c"], ["1", "2", "3"]])\n        check("crlf_and_empty", lambda: m.parse_csv("") == [] and m.parse_csv("x,y\\r\\n1,2\\r\\n") == [["x", "y"], ["1", "2"]])\n        check("trailing_empty_field", lambda: m.parse_csv("a,b,\\n,,") == [["a", "b", ""], ["", "", ""]])\n        check("quoted_commas_and_dquotes", lambda: m.parse_csv(\'a,"b,c","d""e"\') == [["a", "b,c", \'d"e\']])\n        check("quoted_multiline", lambda: m.parse_csv(\'id,note\\r\\n1,"line1\\r\\nline2",ok\') == [["id", "note"], ["1", "line1\\nline2", "ok"]])\n        check("custom_delimiter", lambda: m.parse_csv(\'a;"b;c";d\', delimiter=";") == [["a", "b;c", "d"]])\n        def _unclosed():\n            for bad in [\'a,"unclosed\', \'a,"ok"bad,c\']:\n                try:\n                    m.parse_csv(bad)\n                    return False\n                except ValueError:\n                    pass\n            return True\n        check("reject_unclosed", _unclosed)\n        def _bad_delim():\n            for d in ["", ",,", \'"\', "\\n"]:\n                try:\n                    m.parse_csv("a,b", delimiter=d)\n                    return False\n                except ValueError:\n                    pass\n            return True\n        check("reject_bad_delim", _bad_delim)\n        rows = [["h1", "h2", "h3"], ["plain", \'say "hi", now\', "multi\\nline"], ["", "", ""]]\n        check("roundtrip", lambda: m.parse_csv(m.format_csv(rows)) == rows and m.format_csv([]) == "")\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\n\nprint(json.dumps({"compiled": compiled, "error": err, "total": 10, "results": results}))\n'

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
