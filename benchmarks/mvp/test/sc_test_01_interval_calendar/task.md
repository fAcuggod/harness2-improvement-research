# Task: Half-Open Interval Calendar Operations

Implement `calendar_ops.py` (starter stub in `context/source/calendar_ops.py`).
Return ONLY the complete Python module in a single fenced ```python``` block.

## Contract
All intervals are half-open integer minute pairs `(start, end)` with `start < end`. Any interval with `start >= end` MUST raise `ValueError`.
1. `merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]`
   - Merges overlapping AND touching/adjacent intervals (`(10, 20)` + `(20, 30)` -> `(10, 30)`). Sorted ascending.
2. `subtract_busy(working: list[tuple[int, int]], busy: list[tuple[int, int]]) -> list[tuple[int, int]]`
   - Returns sorted merged free intervals in `working` minus `busy`.
3. `find_common_slots(schedules: list[list[tuple[int, int]]], duration_min: int) -> list[tuple[int, int]]`
   - `schedules` is a non-empty list where each element is one person's free intervals (may be unsorted/overlapping).
   - `duration_min` must be `> 0` (else raise `ValueError`).
   - Returns all merged intersection intervals present in EVERY schedule whose length `end - start >= duration_min`.
   - Empty `schedules` raises `ValueError`.
