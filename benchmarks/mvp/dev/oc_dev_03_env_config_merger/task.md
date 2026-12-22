# Task: Safe Layered Config & Env-Var Merger

Refactor `config_merger.py` (see legacy module and regression history in `context/source/`).
Return ONLY the complete Python `config_merger.py` module inside a single fenced ```python``` block.

## Public API
`merge_config(base: dict, override: dict, env: dict[str, str], prefix: str = "APP_") -> dict`

## Engineering Specification
1. **Deep Merge & Isolation:** `override` takes precedence over `base`. Nested `dict`s deep-merge; lists and scalar leaves replace wholesale. Neither `base`, `override`, nor the returned dictionary may share mutable nested state (before or after return).
2. **Environment Variable Mapping:** Entries in `env` whose key starts with `prefix` (case-insensitive) override `base`/`override`. Split the suffix after `prefix` on `__`, ignoring empty segments (skip entries with no non-empty segments). When descending/setting keys from `env`, match existing sibling dict keys case-insensitively to avoid duplicate keys (creating new keys in lowercase), replacing non-dict intermediates if deeper nesting is required.
3. **Typed Env Coercion (Env Only):** Never re-coerce values already present in `base` or `override`. For `env` string values (after stripping whitespace for scalar checks): `"true"`/`"false"` -> `bool`; `"null"`/`"none"` -> `None`; integer literals without spurious leading zeros -> `int`; finite decimal/scientific floats (excluding `nan`/`inf` and multi-digit leading-zero literals like `"007"`) -> `float`; otherwise keep the original `str`.
