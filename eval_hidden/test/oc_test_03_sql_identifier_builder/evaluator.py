"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'query_builder.py'
COMPAT_CHECKS = ['c1_basic_select', 'c2_filter_params', 'c3_order_limit', 'c4_dotted_col']
CORE_FIX_CHECKS = ['f1_identifiers_quoted', 'f2_table_injection_blocked', 'f3_column_and_filter_injection_blocked', 'f4_order_injection_blocked', 'f5_null_vs_falsy_filter_values', 'f6_limit_zero_ok_bool_neg_rejected', 'f7_filter_value_sqli_bound', 'f8_bad_ident_shape_rejected']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from query_builder import build_select\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(fn):\n            try:\n                fn()\n                return False\n            except ValueError:\n                return True\n\n        check("c1_basic_select", lambda: build_select("users", ["id", "name"])[1] == [] and "SELECT" in build_select("users", ["id", "name"])[0])\n        check("c2_filter_params", lambda: build_select("users", ["id"], {"status": "active", "age": 30})[1] == [30, "active"])\n        check("c3_order_limit", lambda: "ORDER BY" in build_select("users", ["id"], None, ("id", "desc"), 10)[0] and "LIMIT 10" in build_select("users", ["id"], None, ("id", "desc"), 10)[0])\n        check("c4_dotted_col", lambda: "created_at" in build_select("users", ["u.created_at"])[0])\n\n        check("f1_identifiers_quoted", lambda: build_select("users", ["u.id", "email"])[0] == \'SELECT "u"."id", "email" FROM "users"\')\n        check("f2_table_injection_blocked", lambda: _rej(lambda: build_select("users; DROP TABLE users--", ["id"])) and _rej(lambda: build_select("public.users", ["id"])))\n        check("f3_column_and_filter_injection_blocked", lambda: _rej(lambda: build_select("users", [])) and _rej(lambda: build_select("users", ["id", "1; DELETE FROM x"])) and _rej(lambda: build_select("users", ["id"], {"id=1--": 1})))\n        check("f4_order_injection_blocked", lambda: _rej(lambda: build_select("users", ["id"], None, ("id", "ASC; DROP TABLE x"))) and _rej(lambda: build_select("users", ["id"], None, ("id--", "ASC"))))\n\n        def _f5():\n            sql, params = build_select("users", ["id"], {"deleted_at": None, "active": False, "count": 0, "tag": ""})\n            return \'"deleted_at" IS NULL\' in sql and params == [False, 0, ""]\n\n        check("f5_null_vs_falsy_filter_values", _f5)\n        check(\n            "f6_limit_zero_ok_bool_neg_rejected",\n            lambda: build_select("users", ["id"], limit=0)[0].endswith("LIMIT 0")\n            and _rej(lambda: build_select("users", ["id"], limit=-1))\n            and _rej(lambda: build_select("users", ["id"], limit=True))\n            and _rej(lambda: build_select("users", ["id"], limit="10")),\n        )\n\n        def _f7():\n            payload = "\'; DROP TABLE users; --"\n            sql, params = build_select("users", ["id"], {"name": payload})\n            return payload not in sql and sql.endswith(\'"name" = ?\') and params == [payload]\n\n        check("f7_filter_value_sqli_bound", _f7)\n        check(\n            "f8_bad_ident_shape_rejected",\n            lambda: _rej(lambda: build_select("1users", ["id"]))\n            and _rej(lambda: build_select("users", ["a.b.c"]))\n            and _rej(lambda: build_select("users", ["a..b"]))\n            and _rej(lambda: build_select("users", [""])),\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
