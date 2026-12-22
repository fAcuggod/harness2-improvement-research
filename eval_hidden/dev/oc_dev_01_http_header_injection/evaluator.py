"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'headers.py'
COMPAT_CHECKS = ['c1_basic_set_get', 'c2_display_case_preserved', 'c3_default_missing', 'c4_basic_serialize']
CORE_FIX_CHECKS = ['f1_crlf_and_obsfold_rejected', 'f2_ctl_and_non_ascii_value_rejected', 'f3_invalid_tchar_name_rejected', 'f4_case_overwrite_updates_display_name', 'f5_case_add_getall_and_get', 'f6_set_cookie_separate_lines_serialize', 'f7_pop_delete_and_insertion_order', 'f8_ows_strip_and_empty_value_ok']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from headers import HeaderBag\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(fn):\n            try:\n                fn()\n                return False\n            except ValueError:\n                return True\n\n        def _c1():\n            b = HeaderBag()\n            b.set("X-Trace", "123")\n            return b.get("X-Trace") == "123"\n\n        def _c2():\n            b = HeaderBag()\n            b.set("Content-Type", "application/json")\n            return ("Content-Type", "application/json") in b.items()\n\n        def _c3():\n            return HeaderBag().get("Missing", "d") == "d"\n\n        def _c4():\n            b = HeaderBag()\n            b.set("Host", "example.com")\n            return b.serialize() == "Host: example.com\\r\\n"\n\n        def _f1():\n            bads = ["ok\\r\\nSet-Cookie: evil=1", "a\\nb", "a\\rb", "ok\\r\\n cont", "ok\\n\\tcont"]\n            return all(_rej(lambda bad=bad: HeaderBag().set("X-User", bad)) for bad in bads)\n\n        def _f2():\n            bads = ["val\\x00bad", "val\\x0b", "val\\x0c", "val\\x7f", "café", "latin\\xe9"]\n            return all(_rej(lambda bad=bad: HeaderBag().add("X-Test", bad)) for bad in bads)\n\n        def _f3():\n            bads = ["", "Bad Name", "Bad:Name", "Bad\\r\\nName", "X\\x7f", "X(1)"]\n            return all(_rej(lambda bad=bad: HeaderBag().set(bad, "ok")) for bad in bads)\n\n        def _f4():\n            b = HeaderBag()\n            b.set("Content-Type", "text/plain")\n            b.set("content-type", "application/json")\n            return (\n                len(b) == 1\n                and b.items() == [("content-type", "application/json")]\n                and b.get("CONTENT-TYPE") == "application/json"\n            )\n\n        def _f5():\n            b = HeaderBag()\n            b.add("X-Tag", "a")\n            b.add("x-tag", "b")\n            return b.get_all("X-TAG") == ["a", "b"] and b.get("x-tag") == "a, b"\n\n        def _f6():\n            b = HeaderBag()\n            b.set("Host", "example.com")\n            b.add("Set-Cookie", "a=1; Path=/")\n            b.add("set-cookie", "b=2; HttpOnly")\n            lines = b.serialize().split("\\r\\n")\n            cookie_lines = [ln for ln in lines if ln.lower().startswith("set-cookie:")]\n            return len(cookie_lines) == 2 and "a=1; Path=/, b=2" not in b.serialize()\n\n        def _f7():\n            b = HeaderBag()\n            b.set("X-First", "1")\n            b.set("X-Second", "2")\n            b.set("x-first", "1b")\n            order_ok = [k.lower() for k, _ in b.items()] == ["x-first", "x-second"]\n            pop_ok = b.pop("X-SECOND") == "2" and "x-second" not in b\n            del_ok = b.delete("x-first") is True and b.delete("x-first") is False and len(b) == 0\n            return order_ok and pop_ok and del_ok\n\n        def _f8():\n            b = HeaderBag()\n            b.set("X-Val", "  hello\\tworld \\t ")\n            b.set("X-Empty", "   ")\n            return b.get("x-val") == "hello\\tworld" and b.get("x-empty") == "" and b.serialize() == "X-Val: hello\\tworld\\r\\nX-Empty: \\r\\n"\n\n        for name, fn in [\n            ("c1_basic_set_get", _c1),\n            ("c2_display_case_preserved", _c2),\n            ("c3_default_missing", _c3),\n            ("c4_basic_serialize", _c4),\n            ("f1_crlf_and_obsfold_rejected", _f1),\n            ("f2_ctl_and_non_ascii_value_rejected", _f2),\n            ("f3_invalid_tchar_name_rejected", _f3),\n            ("f4_case_overwrite_updates_display_name", _f4),\n            ("f5_case_add_getall_and_get", _f5),\n            ("f6_set_cookie_separate_lines_serialize", _f6),\n            ("f7_pop_delete_and_insertion_order", _f7),\n            ("f8_ows_strip_and_empty_value_ok", _f8),\n        ]:\n            check(name, fn)\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
