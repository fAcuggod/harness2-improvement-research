"""Legacy retry idempotency store for payment webhooks."""

from __future__ import annotations

import json
from typing import Any, Callable


class IdempotencyConflictError(ValueError):
    pass


class IdempotencyStore:
    """Stores raw JSON payload strings for retry deduplication."""

    def __init__(self, ttl_sec: float, clock: Callable[[], float]) -> None:
        self.ttl_sec = ttl_sec
        self.clock = clock
        self._cache: dict[str, tuple[str, Any]] = {}

    def execute(
        self,
        key: str,
        raw_payload_json: str,
        handler: Callable[[Any], Any],
    ) -> tuple[Any, bool]:
        """Execute handler once per key or replay cached response."""
        parsed = json.loads(raw_payload_json)
        if key in self._cache and self._cache[key][0] == raw_payload_json:
            return self._cache[key][1], True
        res = handler(parsed)
        self._cache[key] = (raw_payload_json, res)
        return res, False
