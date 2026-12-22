# Task: Canonical HTTP Request Cache Key Normalizer

Refactor `req_cache.py` (see legacy module and notes in `context/source/`).
Return ONLY the complete Python `req_cache.py` module inside a single fenced ```python``` block.

## Public API
`canonical_cache_key(method: str, url: str) -> str` returning `f"{METHOD} {canonical_url}"`.

## Engineering & RFC 3986 Specification
1. **Method & Authority:** Uppercase `method`; lowercase scheme and host (preserving IPv6 bracketed notation); strip default ports (`:80` for `http`, `:443` for `https`); strip `#fragment`.
2. **Percent-Encoding & Path Normalization:** Apply RFC 3986 percent-encoding normalization (decode unreserved characters `ALPHA / DIGIT / "-" / "." / "_" / "~"`, uppercase hex digits on remaining percent-escapes such as `%2F`) on path and query before resolving dot-segments (`.` and `..`) and collapsing repeated slashes (`//`). Preserve exact path segment case.
3. **Query Canonicalization:** Drop tracking parameters (`utm_*`, `fbclid`, `gclid`). Sort remaining query parameters stably by key while preserving exact parameter value casing, blank values (`?flag=`), and relative order of repeated keys. Omit a trailing `?` when no query parameters remain.
4. **Safety Rejections (`ValueError`):** Reject control/whitespace characters (`\r`, `\n`, `\x00`, spaces) in `method` or `url`, invalid percent-escapes, missing scheme/host, or paths that traverse above root.
