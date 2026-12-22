# Task: Hardened JWT Header & Claims Validator

Refactor `claims_validator.py` (see legacy module and caller notes in `context/source/`).
Return ONLY the complete Python `claims_validator.py` module inside a single fenced ```python``` block.

## Public API
- `class TokenValidationError(ValueError): pass`
- `validate_token(header: dict, claims: dict, *, expected_iss: str, expected_aud: str, allowed_algs: set[str], now: int | float, leeway_sec: int | float = 30) -> dict`

## Engineering & RFC 7519/7515 Specification
1. **Header & Algorithm Checks:** Require `header` and `claims` to be `dict`s. Reject `"alg": "none"` (any casing) unconditionally—even if present in `allowed_algs`—and require `header.get("alg")` to be a `str` in `allowed_algs`. Reject any token whose header contains a non-empty `"crit"` critical header list.
2. **Issuer & Audience:** `iss` must be a `str` matching `expected_iss`. Per RFC 7519, `aud` may be either a `str` equal to `expected_aud` or a `list[str]` containing `expected_aud` (reject non-string list entries or other types).
3. **Time Claims & Isolation:** `leeway_sec` must be finite and non-negative (`not bool`). `exp` is mandatory and must be a finite numeric value (`int` or `float`, excluding `bool`), failing if `now > exp + leeway_sec`. If `nbf` is present, it must also be finite numeric (`not bool`), failing if `now + leeway_sec < nbf`. Return a deep copy of `claims` without mutating caller inputs.
