# Task: Deterministic Bank-to-ERP Ledger Reconciliation (Strict JSON)

Reconcile `context/source/bank_txns.csv` against `context/source/erp_entries.json` and output ONLY a single fenced ```json``` object strictly conforming to `reconcile-v1`.

## Matching Rules (Deterministic)
1. Same `counterparty` (exact string match).
2. Settlement lag rule: `0 <= (bank.date - erp.date).days <= 3` (bank date cannot precede ERP date and cannot exceed 3 calendar days after ERP date).
3. Amount match types (integer cents):
   - `"exact"`: `bank.amount_cents == erp.amount_cents`, `fee_cents = 0`.
   - `"fee_adjusted"`: `erp.amount_cents > 0` and `0 < (erp.amount_cents - bank.amount_cents) <= 5000` (wire fee up to $50.00 deducted by bank), `fee_cents = erp.amount_cents - bank.amount_cents`.
4. One-to-one matching. Entries failing rule 1, 2, or 3 go into `unmatched_bank` / `unmatched_erp`.

## Required Output Schema (`reconcile-v1`)
```json
{
  "schema_version": "reconcile-v1",
  "matched": [
    {"bank_id": "BK-...", "erp_id": "ERP-...", "match_type": "exact|fee_adjusted", "fee_cents": 0}
  ],
  "unmatched_bank": ["BK-..."],
  "unmatched_erp": ["ERP-..."],
  "summary": {
    "matched_count": 0,
    "total_fee_cents": 0,
    "net_bank_cents": 0,
    "net_erp_cents": 0
  }
}
```
Sort `matched` ascending by `bank_id`, and sort `unmatched_bank` and `unmatched_erp` lexicographically ascending.
