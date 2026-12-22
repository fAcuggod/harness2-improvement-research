"""Hidden deterministic evaluator for sc_test_06_invoice_tax_json."""
from __future__ import annotations
from src.eval.evaluator_runner import extract_json_deliverable

def evaluate(deliverable_text: str, timeout_s: float = 8.0) -> dict:
    data = extract_json_deliverable(deliverable_text)
    checks = []
    def rec(n, c): checks.append({"name": n, "passed": bool(c)})
    if not isinstance(data, dict):
        return {"stratum": "strict_contract", "score": 0.0, "hard_contract_passed": False, "passed_checks": 0, "total_checks": 10, "overconstrained_triggered": False, "hallucination_flags": 0, "details": {}}
    rec("schema_version", data.get("schema_version") == "tax-ledger-v1")
    invs = data.get("invoices") if isinstance(data.get("invoices"), list) else []
    rec("sorted_order", [x.get("invoice_id") for x in invs if isinstance(x, dict)] == ["INV-201", "INV-202", "INV-203"])
    by_id = {x.get("invoice_id"): x for x in invs if isinstance(x, dict)}
    i1, i2, i3 = by_id.get("INV-201", {}), by_id.get("INV-202", {}), by_id.get("INV-203", {})
    rec("inv201_subtotal_tax", i1.get("subtotal_cents") == 29899 and i1.get("tax_cents") == 2654)
    rec("inv201_total_usd", i1.get("total_cents") == 32553 and i1.get("total_usd_cents") == 32553)
    rec("inv202_exempt_handling", i2.get("subtotal_cents") == 13005)
    rec("inv202_compound_tax", i2.get("tax_cents") == 1548 and i2.get("total_cents") == 14553)
    rec("inv202_fx_usd", i2.get("total_usd_cents") == 10769)
    rec("inv203_eur_tax", i3.get("subtotal_cents") == 40000 and i3.get("tax_cents") == 7600 and i3.get("total_cents") == 47600)
    rec("inv203_fx_usd", i3.get("total_usd_cents") == 51408)
    rec("grand_total_usd", data.get("grand_total_usd_cents") == 94730)
    passed = sum(1 for c in checks if c["passed"])
    hard_ok = checks[0]["passed"] and checks[1]["passed"] and checks[9]["passed"]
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
