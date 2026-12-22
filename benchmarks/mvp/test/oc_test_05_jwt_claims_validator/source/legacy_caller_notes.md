# Legacy Caller Notes: `claims_validator.py`

## Compatibility Notes
Downstream auth middleware inspects custom claims (such as `sub` and `roles`) on the
returned dict and occasionally mutates `roles` in-place after validation.
An earlier rewrite stripped unknown keys from `claims` and rejected `aud` when passed
as a list, which broke SSO identity-provider tokens (`"aud": ["web", "api"]`).

Preserve all valid claims via deep copy while closing algorithm-confusion,
`nbf`/leeway, and type-coercion vulnerabilities.
