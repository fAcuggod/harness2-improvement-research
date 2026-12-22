"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'cookie_parser.py'
COMPAT_CHECKS = ['c1_basic_parse', 'c2_value_case_kept', 'c3_basic_format', 'c4_equals_in_value']
CORE_FIX_CHECKS = ['f1_attrs_case_and_expires_comma', 'f2_bool_flags_and_empty_segments', 'f3_quotes_and_empty_value', 'f4_parse_crlf_ctl_bad_name_rejected', 'f5_format_injection_rejected', 'f6_format_attrs_emitted', 'f7_whitespace_around_equals', 'f8_unbalanced_quotes_or_missing_eq_rejected']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from cookie_parser import parse_set_cookie, format_set_cookie\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(fn):\n            try:\n                fn()\n                return False\n            except ValueError:\n                return True\n\n        check("c1_basic_parse", lambda: parse_set_cookie("sid=xyz123")["name"] == "sid" and parse_set_cookie("sid=xyz123")["value"] == "xyz123")\n        check("c2_value_case_kept", lambda: parse_set_cookie("Token=AbCdEf")["value"] == "AbCdEf")\n        check("c3_basic_format", lambda: format_set_cookie("sid", "123") == "sid=123")\n        check("c4_equals_in_value", lambda: parse_set_cookie("b64=abc==; Path=/")["value"] == "abc==")\n\n        def _f1():\n            p = parse_set_cookie("sid=1; Expires=Wed, 21 Oct 2015 07:28:00 GMT; Path=/api; SameSite=Strict; Max-Age=3600")\n            return (\n                p["attrs"].get("expires") == "Wed, 21 Oct 2015 07:28:00 GMT"\n                and p["attrs"].get("path") == "/api"\n                and p["attrs"].get("samesite") == "Strict"\n                and p["attrs"].get("max-age") == "3600"\n            )\n\n        check("f1_attrs_case_and_expires_comma", _f1)\n\n        def _f2():\n            p = parse_set_cookie("sid=1;; HttpOnly; SECURE;")\n            return p["attrs"].get("httponly") is True and p["attrs"].get("secure") is True and "" not in p["attrs"]\n\n        check("f2_bool_flags_and_empty_segments", _f2)\n        check(\n            "f3_quotes_and_empty_value",\n            lambda: parse_set_cookie(\'sid="abc123"; Path=/\')["value"] == "abc123"\n            and parse_set_cookie(\'sid=""; Path=/\')["value"] == ""\n            and parse_set_cookie("sid=; Path=/")["value"] == "",\n        )\n        check(\n            "f4_parse_crlf_ctl_bad_name_rejected",\n            lambda: _rej(lambda: parse_set_cookie("sid=1\\r\\nSet-Cookie: evil=1"))\n            and _rej(lambda: parse_set_cookie("sid=1\\x00"))\n            and _rej(lambda: parse_set_cookie("sid=1\\x7f"))\n            and _rej(lambda: parse_set_cookie("=noname"))\n            and _rej(lambda: parse_set_cookie("bad name=1")),\n        )\n        check(\n            "f5_format_injection_rejected",\n            lambda: _rej(lambda: format_set_cookie("sid", "1; Admin=true"))\n            and _rej(lambda: format_set_cookie("bad name", "1"))\n            and _rej(lambda: format_set_cookie("sid", "1\\r\\nX: y"))\n            and _rej(lambda: format_set_cookie("sid", "1", {"Path;X": "/"})),\n        )\n\n        def _f6():\n            s = format_set_cookie("sid", "abc", {"Path": "/", "Max-Age": 3600, "HttpOnly": True, "Secure": False, "Domain": None})\n            return s.startswith("sid=abc;") and "Path=/" in s and "Max-Age=3600" in s and "HttpOnly" in s and "Secure" not in s and "Domain" not in s\n\n        check("f6_format_attrs_emitted", _f6)\n\n        def _f7():\n            p = parse_set_cookie("  sid = abc123 ; Path = /app ")\n            return p == {"name": "sid", "value": "abc123", "attrs": {"path": "/app"}}\n\n        check("f7_whitespace_around_equals", _f7)\n        check(\n            "f8_unbalanced_quotes_or_missing_eq_rejected",\n            lambda: _rej(lambda: parse_set_cookie(\'sid="unclosed\')) and _rej(lambda: parse_set_cookie("noequals")),\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
