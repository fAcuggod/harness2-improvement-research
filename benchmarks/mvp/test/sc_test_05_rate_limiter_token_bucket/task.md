# Task: Deterministic Per-Key Token Bucket Rate Limiter

Implement `rate_limiter.py` (starter stub in `context/source/rate_limiter.py`).
Return ONLY the complete Python module in a single fenced ```python``` block.

## Contract
`class TokenBucketLimiter`:
- `__init__(self, rate_per_sec: float, burst: float, clock: Callable[[], float])`:
  - `rate_per_sec > 0`, `burst > 0` (else `ValueError`).
  - Each unseen key starts full at `burst` tokens at the clock time of its first interaction.
- `allow(self, key: str, cost: float = 1.0) -> bool`:
  - `cost <= 0` raises `ValueError`. If `cost > burst`, returns `False` without consuming tokens.
  - Refills `max(0.0, now - last_ts) * rate_per_sec` capped at `burst` (clock going backwards must never subtract tokens).
  - If `tokens >= cost`: deducts `cost` and returns `True`; else leaves tokens unchanged and returns `False`.
- `retry_after(self, key: str, cost: float = 1.0) -> float`:
  - `cost <= 0` raises `ValueError`. If `cost > burst`, raises `ValueError`.
  - Returns `0.0` if currently affordable (`tokens >= cost`), otherwise `(cost - tokens) / rate_per_sec`. Does NOT consume tokens.
- `reset(self, key: str) -> None`: resets `key` back to unseen/full state.
