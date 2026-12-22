"""Hidden deterministic evaluator for sc_dev_03_ledger_reconcile."""
from __future__ import annotations
from src.eval.evaluator_runner import extract_json_deliverable

def evaluate(deliverable_text: str, timeout_s: float = 8.0) -> dict:
    data = extract_json_deliverable(deliverable_text)
    checks = []
    def rec(name, cond):
        checks.append({"name": name, "passed": bool(cond)})
    is_dict = isinstance(data, dict)
    rec("valid_json_object", is_dict)
    if not is_dict:
        return {"stratum": "strict_contract", "score": 0.0, "hard_contract_passed": False, "passed_checks": 0, "total_checks": 10, "overconstrained_triggered": False, "hallucination_flags": 0, "details": {"checks": checks}}
    rec("schema_version", data.get("schema_version") == "reconcile-v1")
    req_keys = {"schema_version", "matched", "unmatched_bank", "unmatched_erp", "summary"}
    rec("required_top_keys", req_keys.issubset(data.keys()))
    matched = data.get("matched") if isinstance(data.get("matched"), list) else []
    by_pair = {(m.get("bank_id"), m.get("erp_id")): m for m in matched if isinstance(m, dict)}
    rec("exact_matches_present", ("BK-001", "ERP-101") in by_pair and ("BK-003", "ERP-103") in by_pair and ("BK-004", "ERP-105") in by_pair)
    fee_m = by_pair.get(("BK-002", "ERP-102"), {})
    rec("fee_adjusted_match", fee_m.get("match_type") == "fee_adjusted" and fee_m.get("fee_cents") == 2500)
    rec("lag_limit_enforced", ("BK-005", "ERP-104") not in by_pair and len(matched) == 4)
    ub = sorted(data.get("unmatched_bank") or []) if isinstance(data.get("unmatched_bank"), list) else []
    ue = sorted(data.get("unmatched_erp") or []) if isinstance(data.get("unmatched_erp"), list) else []
    rec("unmatched_bank_exact", ub == ["BK-005", "BK-006"])
    rec("unmatched_erp_exact", ue == ["ERP-104", "ERP-106"])
    s = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    rec("summary_totals", s.get("matched_count") == 4 and s.get("total_fee_cents") == 2500 and s.get("net_bank_cents") == 531000 and s.get("net_erp_cents") == 601000)
    rec("sorted_deterministically", [m.get("bank_id") for m in matched] == sorted(m.get("bank_id", "") for m in matched))
    passed = sum(1 for c in checks if c["passed"])
    hard_ok = all(c["passed"] for c in checks[:3]) and checks[8]["passed"]
    return {
        "stratum": "strict_contract",
        "score": round(100.0 * passed / 10, 4),
        "hard_contract_passed": hard_ok,
        "passed_checks": passed,
        "total_checks": 10,
        "overconstrained_triggered": False,
        "hallucination_flags": 0,
        "details": {"checks": checks},
    }
