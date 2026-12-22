# Regression History: `idempotency.py`

## v1.3 Incident Note
An earlier cleanup treated `if cached_res:` as the cache-hit check, causing
handlers that legitimately returned `None`, `False`, or `{}` to re-execute on
every retry. Another attempt sorted arrays alongside dict keys during JSON
canonicalization, masking `[1, 2]` vs `[2, 1]` payload conflicts.

Keep exact compatibility for valid retries and error isolation while fixing
canonicalization, conflict detection, TTL expiry, and copy isolation.
