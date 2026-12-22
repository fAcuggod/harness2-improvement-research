# Task: RFC 9110 MIME `Content-Type` Parser & Matcher

Refactor `mime_type.py` (see legacy module and regression history in `context/source/`).
Return ONLY the complete Python `mime_type.py` module inside a single fenced ```python``` block.

## Public API
- `parse_content_type(header: str) -> tuple[str, dict[str, str]]`
- `is_json_media_type(header: str) -> bool`

## Engineering & RFC 9110 Specification
1. **Media Type & Parameters:** Normalize `type/subtype` and parameter names to lowercase; preserve parameter values' exact casing after unquoting and unescaping quoted-pair escapes (`\"`, `\\`). Handle semicolons inside quoted parameter values and ignore empty `;` segments.
2. **Validation (`ValueError`):** Reject non-string inputs, control/CR/LF/NUL characters, unclosed quotes, malformed `type/subtype` tokens (including whitespace around `/`), or invalid/valueless parameters.
3. **JSON Matching:** `is_json_media_type(header)` validates the header via `parse_content_type` and returns `True` only when the media type is `application/json`, `text/json`, or uses the `+json` structured syntax suffix.
