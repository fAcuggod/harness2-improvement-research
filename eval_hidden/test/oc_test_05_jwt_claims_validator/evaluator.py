"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'claims_validator.py'
COMPAT_CHECKS = ['c1_valid_token', 'c2_wrong_iss_rejected', 'c3_expired_rejected', 'c4_wrong_aud_rejected']
CORE_FIX_CHECKS = ['f1_alg_none_always_rejected', 'f2_disallowed_or_missing_alg_rejected', 'f3_aud_list_and_invalid_aud_rejected', 'f4_nbf_and_leeway_boundaries', 'f5_bad_numeric_exp_nbf_rejected', 'f6_no_input_mutation_deepcopy', 'f7_non_dict_or_bad_iss_leeway_rejected', 'f8_crit_header_rejected']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from claims_validator import TokenValidationError, validate_token\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        base_h = {"alg": "RS256", "typ": "JWT"}\n        base_c = {"iss": "auth.acme", "aud": "api", "exp": 2000, "sub": "u1", "roles": ["reader"]}\n\n        def _rej(h, c, algs={"RS256"}, now=1000, leeway=30):\n            try:\n                validate_token(h, c, expected_iss="auth.acme", expected_aud="api", allowed_algs=algs, now=now, leeway_sec=leeway)\n                return False\n            except TokenValidationError:\n                return True\n\n        check("c1_valid_token", lambda: validate_token(base_h, base_c, expected_iss="auth.acme", expected_aud="api", allowed_algs={"RS256"}, now=1000)["sub"] == "u1")\n        check("c2_wrong_iss_rejected", lambda: _rej(base_h, {**base_c, "iss": "evil"}))\n        check("c3_expired_rejected", lambda: _rej(base_h, {**base_c, "exp": 900}))\n        check("c4_wrong_aud_rejected", lambda: _rej(base_h, {**base_c, "aud": "other"}))\n\n        check("f1_alg_none_always_rejected", lambda: _rej({"alg": "none"}, base_c, algs={"none", "RS256"}) and _rej({"alg": "NoNe"}, base_c, algs={"NoNe"}))\n        check("f2_disallowed_or_missing_alg_rejected", lambda: _rej({"alg": "HS256"}, base_c, algs={"RS256"}) and _rej({}, base_c) and _rej({"alg": None}, base_c))\n        check(\n            "f3_aud_list_and_invalid_aud_rejected",\n            lambda: validate_token(base_h, {**base_c, "aud": ["web", "api"]}, expected_iss="auth.acme", expected_aud="api", allowed_algs={"RS256"}, now=1000)["sub"] == "u1"\n            and _rej(base_h, {**base_c, "aud": []})\n            and _rej(base_h, {**base_c, "aud": [123, "api"]}),\n        )\n        check(\n            "f4_nbf_and_leeway_boundaries",\n            lambda: validate_token(base_h, {**base_c, "nbf": 1030, "exp": 970}, expected_iss="auth.acme", expected_aud="api", allowed_algs={"RS256"}, now=1000, leeway_sec=30)["sub"] == "u1"\n            and _rej(base_h, {**base_c, "exp": 969}, now=1000, leeway=30)\n            and _rej(base_h, {**base_c, "nbf": 1031}, now=1000, leeway=30),\n        )\n        check(\n            "f5_bad_numeric_exp_nbf_rejected",\n            lambda: validate_token(base_h, {**base_c, "exp": 1000.5}, expected_iss="auth.acme", expected_aud="api", allowed_algs={"RS256"}, now=1000)["sub"] == "u1"\n            and _rej(base_h, {"iss": "auth.acme", "aud": "api"})\n            and _rej(base_h, {**base_c, "exp": True})\n            and _rej(base_h, {**base_c, "exp": float("nan")})\n            and _rej(base_h, {**base_c, "exp": float("inf")})\n            and _rej(base_h, {**base_c, "nbf": False}),\n        )\n\n        def _f6():\n            c = {"iss": "auth.acme", "aud": "api", "exp": 2000, "roles": ["r"]}\n            out = validate_token(base_h, c, expected_iss="auth.acme", expected_aud="api", allowed_algs={"RS256"}, now=1000)\n            out["roles"].append("admin")\n            return c["roles"] == ["r"]\n\n        check("f6_no_input_mutation_deepcopy", _f6)\n        check(\n            "f7_non_dict_or_bad_iss_leeway_rejected",\n            lambda: _rej("not-dict", base_c)\n            and _rej(base_h, "not-dict")\n            and _rej(base_h, {**base_c, "iss": None})\n            and _rej(base_h, base_c, leeway=-1)\n            and _rej(base_h, base_c, leeway=True),\n        )\n        check("f8_crit_header_rejected", lambda: _rej({**base_h, "crit": ["exp"]}, base_c))\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
