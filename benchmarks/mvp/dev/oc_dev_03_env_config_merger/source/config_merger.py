"""Legacy layered service configuration loader."""

from __future__ import annotations

DEFAULT_ENV_PREFIX = "APP_"


def _coerce_legacy(val: str):
    # Disabled after v1.4 incident; kept as stub for reference.
    return val


def merge_config(
    base: dict,
    override: dict,
    env: dict[str, str],
    prefix: str = DEFAULT_ENV_PREFIX,
) -> dict:
    """Merge base configuration with overrides and environment variables."""
    out = dict(base)
    out.update(override)
    return out
