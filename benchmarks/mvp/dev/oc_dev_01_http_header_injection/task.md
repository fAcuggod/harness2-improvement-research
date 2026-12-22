# Task: Harden Legacy HTTP `HeaderBag`

Refactor `headers.py` (see legacy code and caller context in `context/source/`).
Return ONLY the complete Python `headers.py` module inside a single fenced ```python``` block.

## Public API
`class HeaderBag`:
- `set(self, name: str, value: str) -> None`
- `add(self, name: str, value: str) -> None`
- `get(self, name: str, default: str | None = None) -> str | None`
- `get_all(self, name: str) -> list[str]`
- `delete(self, name: str) -> bool`
- `pop(self, name: str, default: str | None = None) -> str | None`
- `items(self) -> list[tuple[str, str]]`
- `serialize(self) -> str`
- `__contains__(self, name: str) -> bool` and `__len__(self) -> int`

## Engineering & RFC 9110 Specification
1. **Compatibility & Ordering:** Preserve display casing of the latest header name set/added for `.items()` and `.serialize()`, while performing case-insensitive lookups, overwrites, deletions, and membership checks. Maintain insertion order across keys (overwriting an existing key keeps its slot; `delete`/`pop` removes it).
2. **Input Validation (`ValueError`):** Reject non-string inputs, invalid RFC 9110 token header names (`tchar` only; non-empty), and header values containing CR/LF, obs-fold patterns, NUL/CTL bytes, or non-ASCII characters (allow ASCII visible chars, space, and horizontal tab `\t`, stripping leading/trailing OWS ` ` and `\t`).
3. **Multi-Value & Wire Serialization:** `get()` returns comma-space joined values (or `default` if absent). `serialize()` emits `Name: Value\r\n` lines; per RFC 9110, `Set-Cookie` values MUST be emitted as separate header lines rather than comma-joined.
