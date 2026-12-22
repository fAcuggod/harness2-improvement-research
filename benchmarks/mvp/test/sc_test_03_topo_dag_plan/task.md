# Task: Deterministic DAG Wave Planner & Critical Path Calculator

Implement `dag_planner.py` (starter stub in `context/source/dag_planner.py`).
Return ONLY the complete Python module inside a single fenced ```python``` block.

## Contract
Define `class CycleError(ValueError): pass` and `class UnknownDependencyError(ValueError): pass`.
Implement `plan_execution(tasks: list[dict]) -> dict`:
- Each task dict has `{"id": str, "duration_ms": int, "deps": list[str]}`.
- Validate: unique non-empty `id`, `duration_ms >= 0`, every dep exists (else raise `UnknownDependencyError`), graph is acyclic (else raise `CycleError`).
- Return dict with exact keys:
  - `"waves"`: list of parallel execution waves (each wave is a sorted list of task IDs whose deps all finished in strictly earlier waves).
  - `"lex_order"`: lexicographically smallest valid topological ordering (Kahn's algorithm with min-heap).
  - `"earliest_start"`: `{task_id: int}` earliest possible start time in ms assuming infinite parallelism.
  - `"critical_path_ms"`: total minimum makespan `max(earliest_start[u] + duration_ms[u])` (0 if `tasks` is empty).
