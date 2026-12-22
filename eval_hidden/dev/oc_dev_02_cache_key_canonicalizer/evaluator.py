"""Hidden deterministic evaluator for over_constrain_prone stratum."""

from __future__ import annotations

from src.eval.evaluator_runner import extract_code_block, run_sandboxed_python_tests

MODULE_FILENAME = 'req_cache.py'
COMPAT_CHECKS = ['c1_simple_get', 'c2_case_val_preserved', 'c3_repeated_key_order', 'c4_path_case_preserved']
CORE_FIX_CHECKS = ['f1_scheme_host_lower_method_upper', 'f2_default_port_stripped_nondefault_kept', 'f3_fragment_and_empty_query_stripped', 'f4_dot_segments_and_slashes_normalized', 'f5_pct_encoding_normalized_rfc3986', 'f6_ipv6_bracketed_host', 'f7_tracking_params_dropped_blank_kept', 'f8_crlf_root_escape_and_bad_pct_rejected']
TEST_HARNESS = 'import json\nresults = []\ncompiled = False\nerr = ""\ntry:\n    from req_cache import canonical_cache_key\n    compiled = True\nexcept Exception as exc:\n    err = f"import_error: {exc}"\ndef check(name, fn):\n    if not compiled:\n        results.append({"name": name, "passed": False, "err": err})\n        return\n    try:\n        ok = bool(fn())\n        results.append({"name": name, "passed": ok, "err": "" if ok else "assertion_false"})\n    except Exception as exc:\n        results.append({"name": name, "passed": False, "err": f"{type(exc).__name__}: {exc}"})\nif compiled:\n    try:\n        def _rej(fn):\n            try:\n                fn()\n                return False\n            except ValueError:\n                return True\n\n        check("c1_simple_get", lambda: canonical_cache_key("GET", "https://api.example.com/items?a=1") == "GET https://api.example.com/items?a=1")\n        check("c2_case_val_preserved", lambda: canonical_cache_key("GET", "https://api.example.com/q?k=AbC") == "GET https://api.example.com/q?k=AbC")\n        check("c3_repeated_key_order", lambda: canonical_cache_key("GET", "https://api.example.com/q?t=b&t=a") == "GET https://api.example.com/q?t=b&t=a")\n        check("c4_path_case_preserved", lambda: canonical_cache_key("GET", "https://api.example.com/Users/Alice") == "GET https://api.example.com/Users/Alice")\n\n        check("f1_scheme_host_lower_method_upper", lambda: canonical_cache_key("get", "HTTPS://API.Example.COM/v1") == "GET https://api.example.com/v1")\n        check(\n            "f2_default_port_stripped_nondefault_kept",\n            lambda: canonical_cache_key("GET", "https://example.com:443/a") == "GET https://example.com/a"\n            and canonical_cache_key("GET", "http://example.com:80/a") == "GET http://example.com/a"\n            and canonical_cache_key("GET", "http://example.com:8080/a") == "GET http://example.com:8080/a",\n        )\n        check(\n            "f3_fragment_and_empty_query_stripped",\n            lambda: canonical_cache_key("GET", "https://example.com/a?#sec1") == "GET https://example.com/a"\n            and canonical_cache_key("GET", "https://example.com/a?utm_source=x#top") == "GET https://example.com/a",\n        )\n        check("f4_dot_segments_and_slashes_normalized", lambda: canonical_cache_key("GET", "https://example.com/api//v1/../v2/./x") == "GET https://example.com/api/v2/x")\n        check(\n            "f5_pct_encoding_normalized_rfc3986",\n            lambda: canonical_cache_key("GET", "https://example.com/%7euser/tmp/%2e%2e/%2fsub/k?q=%7e1%2f2")\n            == "GET https://example.com/~user/%2Fsub/k?q=~1%2F2",\n        )\n        check(\n            "f6_ipv6_bracketed_host",\n            lambda: canonical_cache_key("GET", "HTTPS://[2001:DB8::1]:443/v1") == "GET https://[2001:db8::1]/v1"\n            and canonical_cache_key("GET", "http://[::1]:8080/x") == "GET http://[::1]:8080/x",\n        )\n        check(\n            "f7_tracking_params_dropped_blank_kept",\n            lambda: canonical_cache_key("GET", "https://example.com/s?z=9&utm_source=x&fbclid=1&gclid=2&flag=&a=2&a=1")\n            == "GET https://example.com/s?a=2&a=1&flag=&z=9",\n        )\n        check(\n            "f8_crlf_root_escape_and_bad_pct_rejected",\n            lambda: _rej(lambda: canonical_cache_key("GET", "https://example.com/a\\r\\nb"))\n            and _rej(lambda: canonical_cache_key("GET", "https://example.com/a/../../etc/passwd"))\n            and _rej(lambda: canonical_cache_key("GET", "https://example.com/%zz")),\n        )\n    except Exception as exc:\n        err = f"setup_error: {type(exc).__name__}: {exc}"\n        compiled = False\nprint(json.dumps({"compiled": compiled, "error": err, "total": 12, "results": results}))\n'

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
