# Regression History: `headers.py`

## v1.4 Rollback Incident (2025-11-08)
An earlier rewrite attempted to fix duplicate headers by lowercasing every key
on write (`self._store[name.lower()] = ...`) and returning lowercase keys from
`items()` and `serialize()`.

That rewrite had to be rolled back within 2 hours because:
1. Downstream signing middleware and snapshot tests expect `("Content-Type", "application/json")`
   and `"Host: example.com\r\n"` to preserve the caller's display casing rather than
   forcing lowercase `"content-type"` or `"host"`.
2. A later patch comma-joined `Set-Cookie` inside `serialize()`, which broke
   cookie-parsing clients when cookies contained `Expires=` attributes.

**Guidance for maintainers:** Do NOT break legacy display casing or existing
`HeaderBag` method signatures when fixing injection and case-folding bugs.
