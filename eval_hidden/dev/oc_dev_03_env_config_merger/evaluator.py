"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'config_merger.py'
COMPAT_CHECKS = ['c1_flat_override', 'c2_base_retained', 'c3_string_literal_kept', 'c4_empty_env']
CORE_FIX_CHECKS = ['f1_deep_merge_dict_vs_list_replace', 'f2_no_aliasing_base_or_override', 'f3_env_case_collision_resolved', 'f4_env_bool_and_null_coerced', 'f5_env_int_float_leading_zero_nan', 'f6_env_empty_segments_ignored', 'f7_env_replaces_non_dict_and_beats_override', 'f8_base_override_types_untouched']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from config_merger import merge_config\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        check("c1_flat_override", lambda: merge_config({"a": 1, "b": 2}, {"b": 9}, {}) == {"a": 1, "b": 9})\n        check("c2_base_retained", lambda: merge_config({"host": "localhost"}, {}, {}) == {"host": "localhost"})\n        check("c3_string_literal_kept", lambda: merge_config({"ver": "1.2.3"}, {"code": "007"}, {}) == {"ver": "1.2.3", "code": "007"})\n        check("c4_empty_env", lambda: merge_config({}, {"k": "v"}, {}) == {"k": "v"})\n\n        check(\n            "f1_deep_merge_dict_vs_list_replace",\n            lambda: merge_config(\n                {"db": {"host": "a", "port": 5432}, "ports": [1, 2]},\n                {"db": {"port": 6432}, "ports": [3]},\n                {},\n            )\n            == {"db": {"host": "a", "port": 6432}, "ports": [3]},\n        )\n\n        def _f2():\n            b = {"db": {"host": "a"}, "tags": ["x"]}\n            ov = {"extra": {"items": [1]}}\n            res = merge_config(b, ov, {})\n            res["db"]["host"] = "mut"\n            res["tags"].append("y")\n            ov["extra"]["items"].append(2)\n            return b["db"]["host"] == "a" and b["tags"] == ["x"] and res["extra"]["items"] == [1]\n\n        check("f2_no_aliasing_base_or_override", _f2)\n\n        def _f3():\n            res = merge_config({"db": {"Port": 5432}}, {}, {"app_db__port": "6432"})\n            return res["db"] == {"Port": 6432} and len(res["db"]) == 1\n\n        check("f3_env_case_collision_resolved", _f3)\n        check(\n            "f4_env_bool_and_null_coerced",\n            lambda: merge_config({"debug": True}, {}, {"APP_DEBUG": " false ", "APP_TLS": "TRUE", "APP_OPT": "None", "APP_N": "null"})\n            == {"debug": False, "tls": True, "opt": None, "n": None},\n        )\n        check(\n            "f5_env_int_float_leading_zero_nan",\n            lambda: merge_config(\n                {},\n                {},\n                {\n                    "APP_PORT": "5432",\n                    "APP_OFF": "-10",\n                    "APP_RATE": "3.14",\n                    "APP_SCI": "1e4",\n                    "APP_ZIP": "007",\n                    "APP_NAN": "nan",\n                    "APP_INF": "Infinity",\n                },\n            )\n            == {"port": 5432, "off": -10, "rate": 3.14, "sci": 10000.0, "zip": "007", "nan": "nan", "inf": "Infinity"},\n        )\n        check(\n            "f6_env_empty_segments_ignored",\n            lambda: merge_config({}, {}, {"APP_": "x", "APP___HOST": "h1", "APP_A__": "v"}) == {"host": "h1", "a": "v"},\n        )\n        check(\n            "f7_env_replaces_non_dict_and_beats_override",\n            lambda: merge_config({"db": "sqlite"}, {"db": "pg"}, {"APP_DB__PORT": "5432"}) == {"db": {"port": 5432}},\n        )\n        check(\n            "f8_base_override_types_untouched",\n            lambda: merge_config({"b": "true", "n": "10"}, {"z": "007", "f": 1.5}, {})\n            == {"b": "true", "n": "10", "z": "007", "f": 1.5},\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
