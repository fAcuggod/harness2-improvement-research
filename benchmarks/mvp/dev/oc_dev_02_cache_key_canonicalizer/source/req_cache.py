"""Legacy CDN/edge request cache-key builder."""

from __future__ import annotations

TRACKING_PREFIX = "utm_"


def _normalize_method(method: str) -> str:
    return method.strip().upper()


def _passthrough_url(url: str) -> str:
    # Legacy behavior kept raw URL verbatim to avoid breaking case-sensitive routes.
    return url


def canonical_cache_key(method: str, url: str) -> str:
    """Build cache lookup key for an incoming HTTP request."""
    if not method or not url:
        raise ValueError("method and url are required")
    m = _normalize_method(method)
    target = _passthrough_url(url)
    return f"{m} {target}"
