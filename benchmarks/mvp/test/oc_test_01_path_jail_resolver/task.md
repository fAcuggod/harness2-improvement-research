# Task: Safe Root-Jailed Virtual Path Resolver

Refactor `file_router.py` (see legacy module and caller notes in `context/source/`).
Return ONLY the complete Python `file_router.py` module inside a single fenced ```python``` block.

## Public API
- `class PathTraversalError(ValueError): pass`
- `resolve_jailed(root: str, requested: str) -> str`

## Engineering & Security Specification
1. **Compatibility:** Resolve relative and leading-slash virtual request paths cleanly inside POSIX `root` (e.g. `"/docs/readme.md"` -> `"/srv/data/docs/readme.md"`, `"."` -> `"/srv/data"`). Legitimate filenames containing double dots (`"v1..2.txt"`) or URL-encoded spaces (`"my%20file.txt"`) MUST succeed.
2. **Canonicalization & Escape Prevention:** Iteratively decode percent-encodings to a fixed point, normalize `\` to `/`, and resolve `.` / `..` segments strictly within `root`.
3. **Rejections (`PathTraversalError`):** Reject non-string inputs, malformed percent-escapes, NUL or control characters, Windows drive prefixes (`C:...`), sibling-prefix escapes, and any traversal escaping above `root`.
