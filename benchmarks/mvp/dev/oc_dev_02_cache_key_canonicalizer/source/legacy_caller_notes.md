# Legacy Caller Notes: `req_cache.py`

## Why v1.3 Was Rolled Back
In v1.3, someone tried to normalize cache keys by calling `.lower()` on the full
URL and deduplicating query parameters into a Python `dict`.

That broke two production services immediately:
- Auth & token endpoints rely on case-sensitive query values (`?k=AbC` != `?k=abc`)
  and case-sensitive path segments (`/Users/Alice` != `/users/alice`).
- Tag-filtering endpoints (`?t=b&t=a`) depend on preserving repeated parameter order.

Please fix the cache-poisoning and cache-miss defects without breaking case
sensitivity or repeated-key ordering.
