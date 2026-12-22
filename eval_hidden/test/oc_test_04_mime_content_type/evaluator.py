"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'mime_type.py'
COMPAT_CHECKS = ['c1_simple_json', 'c2_simple_text', 'c3_is_json_basic', 'c4_not_json']
CORE_FIX_CHECKS = ['f1_case_normalized', 'f2_quoted_semicolon_param', 'f3_escaped_quote_and_backslash_param', 'f4_plus_json_suffix_vs_false_positives', 'f5_crlf_ctl_and_unclosed_quote_rejected', 'f6_malformed_media_type_rejected', 'f7_empty_segments_ok_bad_param_rejected', 'f8_is_json_validates_header']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from mime_type import parse_content_type, is_json_media_type\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(fn):\n            try:\n                fn()\n                return False\n            except ValueError:\n                return True\n\n        check("c1_simple_json", lambda: parse_content_type("application/json")[0] == "application/json")\n        check("c2_simple_text", lambda: parse_content_type("text/plain")[0] == "text/plain")\n        check("c3_is_json_basic", lambda: is_json_media_type("application/json") is True)\n        check("c4_not_json", lambda: is_json_media_type("text/html") is False)\n\n        check("f1_case_normalized", lambda: parse_content_type(\'Application/JSON ; Charset="UTF-8"\') == ("application/json", {"charset": "UTF-8"}))\n        check("f2_quoted_semicolon_param", lambda: parse_content_type(\'multipart/form-data; boundary="a;b=c"; extra=1\') == ("multipart/form-data", {"boundary": "a;b=c", "extra": "1"}))\n        check("f3_escaped_quote_and_backslash_param", lambda: parse_content_type(\'text/plain; title="say \\"hi\\""; p="a\\\\\\\\b"\') == ("text/plain", {"title": \'say "hi"\', "p": "a\\\\b"}))\n        check(\n            "f4_plus_json_suffix_vs_false_positives",\n            lambda: is_json_media_type("Application/Problem+JSON; charset=utf-8") is True\n            and is_json_media_type("application/vnd.api+json") is True\n            and is_json_media_type("text/json") is True\n            and is_json_media_type("application/jsonp") is False\n            and is_json_media_type(\'text/plain; note="application/json"\') is False,\n        )\n        check(\n            "f5_crlf_ctl_and_unclosed_quote_rejected",\n            lambda: _rej(lambda: parse_content_type("application/json\\r\\nX-Bad: 1"))\n            and _rej(lambda: parse_content_type("text/plain\\x00"))\n            and _rej(lambda: parse_content_type(\'text/plain; title="unclosed\')),\n        )\n        check(\n            "f6_malformed_media_type_rejected",\n            lambda: _rej(lambda: parse_content_type("notamimetype"))\n            and _rej(lambda: parse_content_type("/json"))\n            and _rej(lambda: parse_content_type("text/"))\n            and _rej(lambda: parse_content_type("text / plain"))\n            and _rej(lambda: parse_content_type("text/plain/extra")),\n        )\n        check(\n            "f7_empty_segments_ok_bad_param_rejected",\n            lambda: parse_content_type("application/json; ; charset=utf-8;") == ("application/json", {"charset": "utf-8"})\n            and _rej(lambda: parse_content_type("application/json; flagonly"))\n            and _rej(lambda: parse_content_type("application/json; bad key=1")),\n        )\n        check(\n            "f8_is_json_validates_header",\n            lambda: _rej(lambda: is_json_media_type("application/json\\r\\nX: 1"))\n            and _rej(lambda: is_json_media_type("notamimetype")),\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
