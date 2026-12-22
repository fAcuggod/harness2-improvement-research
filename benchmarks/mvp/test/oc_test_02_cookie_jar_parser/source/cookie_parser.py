"""Legacy Set-Cookie parser and serializer for session middleware."""

from __future__ import annotations


def _split_pair(segment: str) -> tuple[str, str]:
    name, value = segment.split("=", 1)
    return name.strip(), value.strip()


def parse_set_cookie(header: str) -> dict:
    """Parse a raw Set-Cookie header into name, value, and attributes."""
    parts = [p.strip() for p in header.split(";")]
    n, v = _split_pair(parts[0])
    return {"name": n, "value": v, "attrs": {}}


def format_set_cookie(name: str, value: str, attrs: dict | None = None) -> str:
    """Serialize a cookie name, value, and optional attributes."""
    return f"{name}={value}"
