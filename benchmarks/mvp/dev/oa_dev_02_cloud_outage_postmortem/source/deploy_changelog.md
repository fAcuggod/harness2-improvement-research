# Production Deployment Changelog — Release v4.18.0
**Service:** `checkout-core-api` (US-East Primary Cluster) | **Deployed:** 2026-03-14 14:02:11 UTC
**Release Manager:** D. Vance (Staff Payments Engineer)

## Included Changes
- **PR #8821 (`fraud-sync-tx`):** Moved external `FraudGuard` HTTP scoring call **inside** the primary PostgreSQL `checkout_tx` database transaction and increased HTTP client timeout from `2s` (async pre-check) to `30s` (synchronous blocking).
- **PR #8820 (`idempotency-ttl`):** Extended Redis idempotency cache TTL from 12 hours to 24 hours for webhook retries (tested in staging, zero memory pressure).
- **PR #8819 (`ui-receipt-copy`):** Minor localization string update for Canadian French email receipts (verified low-risk).
- **PR #8818 (`metrics-tag-cleanup`):** Standardized Prometheus histogram bucket labels on `payment_capture_duration_ms` (zero runtime behavior change).
- **Migration `0094_add_risk_col.sql`:** Added non-nullable `fraud_score_v2` column and foreign-key index on `payment_intents`.

## Approval & Verification Gate Record
- **Branch Protection Override:** PR #8821 was **self-merged via `--admin` flag** by D. Vance, bypassing the mandatory 2-reviewer code review rule and skipping the staging load-test pipeline.
- **Rollback Verification:** Automated rollback script `rollback_4_18.sh` was **NOT tested** in staging prior to deploy. It contains a hard-coded `DROP COLUMN` statement that fails against live table constraints introduced by migration `0094_add_risk_col.sql`.
- **Standard Pre-Deploy Checklist (Skipped for #8821):** Normal v4.17.x releases completed 45-minute k6 synthetic load tests at 2,500 tx/min and verified rollback scripts against a masked production snapshot in `staging-us-east`.
