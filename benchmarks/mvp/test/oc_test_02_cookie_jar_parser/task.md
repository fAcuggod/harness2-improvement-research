# Task: RFC 6265 `Set-Cookie` Parser & Safe Serializer

Refactor `cookie_parser.py` (see legacy code and regression notes in `context/source/`).
Return ONLY the complete Python `cookie_parser.py` module inside a single fenced ```python``` block.

## Public API
- `parse_set_cookie(header: str) -> dict` returning `{"name": str, "value": str, "attrs": dict}`
- `format_set_cookie(name: str, value: str, attrs: dict | None = None) -> str`

## Engineering & RFC 6265 Specification
1. **Parsing:** Preserve exact cookie `name` and `value` casing, strip optional whitespace around `=` and matching surrounding `"` quotes on `value` (empty values like `sid=` or `sid=""` are valid; unbalanced quotes or missing `=` raise `ValueError`). Normalize attribute keys in `attrs` to lowercase while preserving attribute values (including `Expires=` dates containing commas) and mapping boolean flags (`HttpOnly`, `Secure`, `Partitioned`) to `True`. Ignore empty `;` segments.
2. **Formatting:** Emit `name=value` followed by `; Key=Val` for attributes (`True` emits `; Key`, `False`/`None` are omitted).
3. **Validation (`ValueError`):** Reject non-string inputs, invalid RFC 6265 token cookie names (empty, whitespace, delimiters), control/CR/LF/NUL bytes anywhere in header/name/value/attributes, and `;` inside cookie values or attribute names/values.
