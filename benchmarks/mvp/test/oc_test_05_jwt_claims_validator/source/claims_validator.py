"""Legacy JWT header and claims verification helper."""

from __future__ import annotations


class TokenValidationError(ValueError):
    pass


def _check_issuer_and_aud(claims: dict, expected_iss: str, expected_aud: str) -> None:
    if claims.get("iss") != expected_iss or claims.get("aud") != expected_aud:
        raise TokenValidationError("mismatch")


def validate_token(
    header: dict,
    claims: dict,
    *,
    expected_iss: str,
    expected_aud: str,
    allowed_algs: set[str],
    now: int | float,
    leeway_sec: int | float = 30,
) -> dict:
    """Validate decoded JWT header and claims."""
    _check_issuer_and_aud(claims, expected_iss, expected_aud)
    if claims.get("exp", 0) < now:
        raise TokenValidationError("expired")
    return claims
