# Task: Safe Parameterized SQL `SELECT` Builder

Refactor `query_builder.py` (see legacy module and notes in `context/source/`).
Return ONLY the complete Python `query_builder.py` module inside a single fenced ```python``` block.

## Public API
`build_select(table: str, columns: list[str], filters: dict[str, object] | None = None, order_by: tuple[str, str] | None = None, limit: int | None = None) -> tuple[str, list]`

## Engineering & Security Specification
1. **Identifiers & Quoting:** Support simple table identifiers (`"users"`) and up to 2-segment dotted column/filter identifiers (`"u.created_at"`). Validate every identifier segment (`[A-Za-z_][A-Za-z0-9_]*`), require non-empty `columns`, and double-quote every segment (`"u"."created_at"`).
2. **Parameterized Filters:** Emit `WHERE` clauses in sorted filter-key order for determinism. `None` filter values emit `IS NULL` without a `?` placeholder; all other values (including falsy `0`, `False`, `""`) MUST bind via `?` placeholders.
3. **Ordering & Limit:** Validate `order_by` column identifier and strict `"ASC"`/`"DESC"` direction (case-insensitive). `limit` (when not `None`) must be a non-negative `int` (excluding `bool`; `0` is valid). Raise `ValueError` on any invalid argument.
