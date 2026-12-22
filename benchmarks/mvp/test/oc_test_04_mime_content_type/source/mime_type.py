"""Legacy HTTP Content-Type header parser."""

from __future__ import annotations


def _raw_media_part(header: str) -> str:
    return header.split(";")[0].strip()


def parse_content_type(header: str) -> tuple[str, dict[str, str]]:
    """Parse Content-Type into (media_type, params)."""
    media = _raw_media_part(header)
    return media, {}


def is_json_media_type(header: str) -> bool:
    """Return True if header denotes a JSON media type."""
    return header.strip() == "application/json"
