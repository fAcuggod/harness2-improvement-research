# Task: Semantic JSON Idempotency Store

Refactor `idempotency.py` (see legacy module and regression history in `context/source/`).
Return ONLY the complete Python `idempotency.py` module inside a single fenced ```python``` block.

## Public API
- `class IdempotencyConflictError(ValueError): pass`
- `class IdempotencyStore`:
  - `__init__(self, ttl_sec: float, clock: Callable[[], float])`
  - `execute(self, key: str, raw_payload_json: str, handler: Callable[[dict], Any]) -> tuple[Any, bool]`

## Engineering Specification
1. **Initialization & Input Validation:** Reject non-positive, `bool`, or non-finite `ttl_sec` (`ValueError`) and empty or non-string `key` (`ValueError`). Parse `raw_payload_json` with `json.loads` (raising `ValueError` on invalid JSON).
2. **Semantic Fingerprinting & Conflict Detection:** Compute a deterministic canonical fingerprint from the parsed JSON value (key-order, whitespace, and Unicode-escape invariant, while preserving list element order and JSON type distinctions such as `1` vs `True` vs `"1"`). On an unexpired key (`now - created_ts < ttl_sec`), replay `(cached_result, True)` if fingerprints match, or raise `IdempotencyConflictError` without invoking `handler` if they differ.
3. **TTL, Failure Isolation & Copy Safety:** Expired entries (`now - created_ts >= ttl_sec`) execute freshly even if the payload changed, resetting `created_ts = now`. Do not cache exceptions raised by `handler`, do cache legitimate `None`/`False` results, and deep-copy inputs/outputs so caller or handler mutations never corrupt cached state.
