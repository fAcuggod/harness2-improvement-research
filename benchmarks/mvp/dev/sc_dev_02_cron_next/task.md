# Task: Deterministic 5-Field Cron Next-Run Calculator

Implement `cron_sched.py` (starter stub in `context/source/cron_sched.py`).
Return ONLY the complete Python module inside a single fenced ```python``` block.

## Required Public API
`next_runs(expr: str, start_iso: str, count: int) -> list[str]`
- `expr`: standard 5-field cron `MINUTE HOUR DOM MONTH DOW` separated by whitespace.
  - Valid bounds: minute `0..59`, hour `0..23`, dom `1..31`, month `1..12`, dow `0..7` (both `0` and `7` mean Sunday; Monday=`1`, ..., Saturday=`6`).
  - Supports `*`, `*/step`, `a`, `a-b`, `a-b/step`, and comma-separated lists. Step must be positive integer (`>= 1`).
  - Classic Vixie-cron DOM/DOW rule: if BOTH `dom` and `dow` are restricted (neither is `*`), a date matches if EITHER `dom` OR `dow` matches; if only one is restricted, that one must match.
- `start_iso`: UTC ISO-8601 timestamp like `"2026-03-15T10:30:00Z"` (must be strictly after `start_iso` — if `start_iso` itself matches `expr`, the first returned run is the NEXT matching minute).
- `count`: non-negative integer (`count == 0` returns `[]`; negative raises `ValueError`).
- Returns UTC timestamps formatted strictly as `"YYYY-MM-DDTHH:MM:00Z"`.
- Raises `ValueError` on malformed `expr`, out-of-range fields, invalid step `<= 0`, or invalid `start_iso`.
