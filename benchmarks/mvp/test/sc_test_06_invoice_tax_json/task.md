# Task: Multi-Currency Compound/Additive Invoice Tax Ledger (Strict JSON)

Using `context/source/orders.json`, `context/source/tax_rules.json`, and `context/source/fx_rates.json`, emit ONLY a single fenced ```json``` object conforming to `tax-ledger-v1`.

## Calculation Rules (Exact Decimal, ROUND_HALF_EVEN to nearest cent)
1. Line subtotal = `qty * unit_price`.
2. If `tax_exempt == true`, line tax = `0.00`.
3. For taxable lines:
   - `"additive"`: sum all rates in `rates`, multiply `line_subtotal * sum(rates)`, round half-even to 2 decimals.
   - `"compound"`: apply rates sequentially; at each step compute `step_tax = round_half_even(running_base * rate, 2)`, add `step_tax` to both `line_tax` and `running_base`.
4. Invoice `subtotal_cents`, `tax_cents`, and `total_cents = subtotal_cents + tax_cents` are exact integer cents in the invoice's native currency.
5. `total_usd_cents = round_half_even(total_cents * fx_rate[currency], 0)` as integer.
6. Sort `invoices` ascending by `invoice_id`.

## Required Output Schema (`tax-ledger-v1`)
```json
{
  "schema_version": "tax-ledger-v1",
  "invoices": [
    {
      "invoice_id": "INV-...",
      "currency": "USD",
      "subtotal_cents": 0,
      "tax_cents": 0,
      "total_cents": 0,
      "total_usd_cents": 0
    }
  ],
  "grand_total_usd_cents": 0
}
```
