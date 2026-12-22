# Regression History: `config_merger.py`

## v1.4 Incident (2025-10-19)
An earlier refactor walked `base` and `override` recursively and ran string-to-type
coercion across all leaf strings. That silently converted `"007"` (service code)
and `"1.2.3"` (version) in `base` and `override` into wrong types or crashed, and
lowercased keys inside `base` unconditionally.

Another patch concatenated lists instead of replacing them, duplicating retry ports.
The team reverted to shallow `dict(base); out.update(override)` until a safe
implementation can be written.
