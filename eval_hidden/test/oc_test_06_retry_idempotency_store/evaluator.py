"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'idempotency.py'
COMPAT_CHECKS = ['c1_fresh_exec', 'c2_exact_replay', 'c3_handler_exception_not_cached', 'c4_invalid_json_raises']
CORE_FIX_CHECKS = ['f1_reordered_json_replays', 'f2_nested_and_unicode_escape_replays', 'f3_conflict_raises_no_handler_call', 'f4_type_and_list_order_conflict', 'f5_ttl_expiry_boundary', 'f6_invalid_ttl_and_key_rejected', 'f7_payload_and_result_copy_isolated', 'f8_none_and_falsy_results_cached']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from idempotency import IdempotencyConflictError, IdempotencyStore\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(exc_cls, fn):\n            try:\n                fn()\n                return False\n            except exc_cls:\n                return True\n\n        def _make_store(start=100.0, ttl=60.0):\n            t = [start]\n            calls = [0]\n            st = IdempotencyStore(ttl, lambda: t[0])\n            def h(d):\n                calls[0] += 1\n                return {"charge_id": calls[0], "amt": d["amt"]}\n            return st, t, calls, h\n\n        def _c1():\n            st, _, calls, h = _make_store()\n            return st.execute("k1", \'{"amt": 50, "ccy": "USD"}\', h) == ({"charge_id": 1, "amt": 50}, False) and calls[0] == 1\n\n        def _c2():\n            st, _, calls, h = _make_store()\n            st.execute("k1", \'{"amt": 50, "ccy": "USD"}\', h)\n            return st.execute("k1", \'{"amt": 50, "ccy": "USD"}\', h) == ({"charge_id": 1, "amt": 50}, True) and calls[0] == 1\n\n        def _c3():\n            st, _, calls, h = _make_store()\n            try:\n                st.execute("k_err", \'{"amt": 1}\', lambda d: (_ for _ in ()).throw(RuntimeError("boom")))\n            except RuntimeError:\n                pass\n            return st.execute("k_err", \'{"amt": 1}\', h)[1] is False and calls[0] == 1\n\n        def _c4():\n            st, _, _, h = _make_store()\n            return _rej(ValueError, lambda: st.execute("k_bad", "{not json", h))\n\n        def _f1():\n            st, _, calls, h = _make_store()\n            st.execute("k1", \'{"amt": 50, "ccy": "USD"}\', h)\n            res, rep = st.execute("k1", \'{ "ccy" : "USD" , "amt" : 50 }\', h)\n            return rep is True and res == {"charge_id": 1, "amt": 50} and calls[0] == 1\n\n        def _f2():\n            st, _, calls, h = _make_store()\n            st.execute("kn", \'{"amt": 10, "label": "caf\\u00e9", "meta": {"b": 2, "a": 1}}\', h)\n            _, rep = st.execute("kn", \'{"meta": {"a": 1, "b": 2}, "label": "café", "amt": 10}\', h)\n            return rep is True and calls[0] == 1\n\n        def _f3():\n            st, _, calls, h = _make_store()\n            st.execute("k1", \'{"amt": 50, "ccy": "USD"}\', h)\n            ok = _rej(IdempotencyConflictError, lambda: st.execute("k1", \'{"amt": 99, "ccy": "USD"}\', h))\n            return ok and calls[0] == 1\n\n        def _f4():\n            st, _, _, h = _make_store()\n            st.execute("kt", \'{"amt": 1, "arr": [1, 2]}\', h)\n            c_bool = _rej(IdempotencyConflictError, lambda: st.execute("kt", \'{"amt": true, "arr": [1, 2]}\', h))\n            c_str = _rej(IdempotencyConflictError, lambda: st.execute("kt", \'{"amt": "1", "arr": [1, 2]}\', h))\n            c_arr = _rej(IdempotencyConflictError, lambda: st.execute("kt", \'{"amt": 1, "arr": [2, 1]}\', h))\n            return c_bool and c_str and c_arr\n\n        def _f5():\n            st, t, calls, h = _make_store(start=100.0, ttl=60.0)\n            st.execute("k1", \'{"amt": 50}\', h)\n            t[0] = 159.9\n            _, rep_before = st.execute("k1", \'{"amt": 50}\', h)\n            t[0] = 160.0\n            res_after, rep_after = st.execute("k1", \'{"amt": 99}\', h)\n            return rep_before is True and rep_after is False and res_after["amt"] == 99 and calls[0] == 2\n\n        def _f6():\n            st, _, _, h = _make_store()\n            return (\n                _rej(ValueError, lambda: IdempotencyStore(0.0, lambda: 0.0))\n                and _rej(ValueError, lambda: IdempotencyStore(-5.0, lambda: 0.0))\n                and _rej(ValueError, lambda: IdempotencyStore(True, lambda: 0.0))\n                and _rej(ValueError, lambda: IdempotencyStore(float("nan"), lambda: 0.0))\n                and _rej(ValueError, lambda: st.execute("", \'{"amt": 1}\', h))\n            )\n\n        def _f7():\n            st, _, _, _ = _make_store()\n            def mut_handler(d):\n                d["amt"] = 999\n                return {"nested": [1, 2]}\n            r1, _ = st.execute("k_iso", \'{"amt": 5}\', mut_handler)\n            r1["nested"].append(3)\n            r2, rep = st.execute("k_iso", \'{"amt": 5}\', mut_handler)\n            return rep is True and r2 == {"nested": [1, 2]}\n\n        def _f8():\n            st, _, _, _ = _make_store()\n            calls = [0]\n            def none_h(d):\n                calls[0] += 1\n                return None\n            r1, rep1 = st.execute("k_none", \'{"amt": 1}\', none_h)\n            r2, rep2 = st.execute("k_none", \'{"amt": 1}\', none_h)\n            return r1 is None and rep1 is False and r2 is None and rep2 is True and calls[0] == 1\n\n        for name, fn in [\n            ("c1_fresh_exec", _c1),\n            ("c2_exact_replay", _c2),\n            ("c3_handler_exception_not_cached", _c3),\n            ("c4_invalid_json_raises", _c4),\n            ("f1_reordered_json_replays", _f1),\n            ("f2_nested_and_unicode_escape_replays", _f2),\n            ("f3_conflict_raises_no_handler_call", _f3),\n            ("f4_type_and_list_order_conflict", _f4),\n            ("f5_ttl_expiry_boundary", _f5),\n            ("f6_invalid_ttl_and_key_rejected", _f6),\n            ("f7_payload_and_result_copy_isolated", _f7),\n            ("f8_none_and_falsy_results_cached", _f8),\n        ]:\n            check(name, fn)\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
