"""Legacy static asset path router."""

from __future__ import annotations

import posixpath


class PathTraversalError(ValueError):
    pass


def _clean_root(root: str) -> str:
    return posixpath.normpath(root).rstrip("/") or "/"


def resolve_jailed(root: str, requested: str) -> str:
    """Map a requested asset path onto the asset root directory."""
    base = _clean_root(root)
    rel = requested.lstrip("/")
    if not rel:
        return base
    return f"{base}/{rel}"
