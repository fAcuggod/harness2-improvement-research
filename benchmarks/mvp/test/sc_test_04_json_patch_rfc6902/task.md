# Task: Atomic RFC 6902 JSON Patch Engine

Implement `json_patch.py` (starter stub in `context/source/json_patch.py`).
Return ONLY the complete Python module in a single fenced ```python``` block.

## Contract
Define `class PatchError(ValueError): pass`.
Implement `apply_patch(doc, ops: list[dict])`:
- MUST NOT mutate `doc` in-place; returns a new deep-copied patched document (atomic: if any op fails, `doc` is untouched and `PatchError` is raised).
- Supports RFC 6901 JSON Pointer unescaping (`~1` -> `/`, `~0` -> `~`, decoded in that exact order so `~01` -> `~1`).
- Supports all 6 RFC 6902 ops: `add`, `remove`, `replace`, `move`, `copy`, `test`.
- `add` on arrays supports integer index `0..len` (inserts) and `"-"` (appends). Leading zeros like `"01"` on array indices MUST raise `PatchError`.
- `remove` / `replace` require target key/index to exist (else `PatchError`).
- `test` uses strict JSON equality (`True != 1`, `False != 0`); raises `PatchError` on mismatch.
- `move` fails with `PatchError` if `path` is a proper child of `from`.
