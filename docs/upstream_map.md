# Upstream Map: `google-research/harness2`

- **Repository:** `https://github.com/google-research/harness2.git`
- **Local path (read-only mirror):** `upstream/harness2/`
- **Pinned Commit SHA:** `6868817518876de8fd170c6a8354daca273b6191`
- **Python runtime verified:** Python 3.14.10 (`unittest` stdlib available; `pytest` not installed globally).

## 1. Critical Inspection Findings (Direct Impact on Experimental Design)

1. **`selection_pool()` explicitly excludes `base` in the published release (`core/selection.py:93-112`):**
   - `selection_pool(mode, k, rollouts, base)` executes `del base` and returns only `agg1..aggk` (parallel) or `c1..ck` (sequential). Although `run_selection(..., pool_kind="mixed"|"finals")` supports mixed pools and Prompt 5 notes that unmodified runs may be present (via `KEEP_BASE`), `base` runs do **not** automatically enter the selection pool by default. This further explains why poisoning all $k$ composers (`agg1..aggk`) collapses the entire pool unless a skeptical slot (`SKEP-COMPOSE`) exists.
2. **`core/ledger.py` does NOT track tokens (`core/ledger.py:49-132`, `core/proposer.py:242,479-497`):**
   - The upstream ledger only logs `R=4k` rollouts, `P=3k` sessions, and `cost_usd`, and **omits Selection and Reflection from the ledger** (`ledger.py:17-18`). Consequently, `src/guards/token_ledger.py` is essential to measure a true iso-token Pareto frontier.
3. **Exact `context_dir` convention in `Proposer.call()` (`core/proposer.py:117-199`):**
   - `Proposer.call(mission, context_dir, label)` creates a `tmp/` directory and copies `context_dir` into `tmp/context/`. Therefore, `selection.py:300-305` writes `root/task.md`, `root/source/`, and `root/candidates/<id>.md`, which the agent reads as `context/task.md`, `context/source/`, and `context/candidates/<id>.md`. Our overlays match this convention byte-for-byte.

## 2. Compact Interface Map (`file:line`)

| Component | Exact Location | Key Interface / Contract |
| :--- | :--- | :--- |
| **Selection & Reflect Parsers** | `core/selection.py:33-36` | `_CHOICE` (```` ```choice\n<id>\n``` ````), `_WHY` (`<why>...</why>`), `_EXP` (`<experience>...</experience>`), `_EDITS` (`<edits>...</edits>`). |
| **Deterministic Anonymization** | `core/selection.py:71-87` | `assign_ids(labels, task_id, k, mode)` → SHA-1 seeded shuffle → IDs `A..Z, AA..`. |
| **Pool & Blind Selection** | `core/selection.py:93-153, 268-357` | `selection_pool(...)`, `_render_pool(...)`, `_write_candidates(...)`; `run_selection(...)` calls `context.assert_no_grader_verdicts(root)` and `prop.call(mission, root, f"select.{mode}{k}")`. |
| **Level-2 Reflection** | `core/selection.py:402-505` | `reflect_adoption(...)` → `_distil(...)` calls `P.experience(...)`, parses `cue/lesson/evidence/confidence` inside `<experience>`, and saves `edits.md`. |
| **Parallel Recursion (`agg`)** | `core/recursion.py:354-460` | `run_parallel(...)`: $k$ base rollouts → $2k$ stages (`inv1..k`, `dom1..k`) → $2k$ rollouts → $k$ stages `agg1..k` with `pool_ev` + `decisions` → $k$ rollouts → `harness_tree.diversity(...)`. |
| **Sequential Recursion (`seq`)** | `core/recursion.py:463-577` | `run_sequential(...)`: $k$ rounds of `(inv_t, dom_t)` → `c_t` (`compose_round`). |
| **Stage Runner + Retry** | `core/recursion.py:141-262` | `_run_stage(...)`: `context.build(...)`, `prop.call(..., harvest="context/harness")`, `_accept_tree(...)`, parses `<notes>...</notes>`. |
| **Prompt 1–6 Builders** | `core/prompts.py:824-1163` | `propose()` (`:824-890`), `aggregate()` (`:893-961`), `compose_round()` (`:964-1008`), `select()` (`:1040-1102`), `experience()` (`:1105-1163`). |
| **`context/` Assembly & Guards** | `core/context.py:105-188, 399-518` | `context.build()` creates `task.md`, `source/`, `decisions/`, `rollouts/`, `deliverables/`, `harness/`, `pool/<label>/{harness/, harness.diff, rollout.md, produced.md}`, `library/`. Guards: `assert_no_leak_paths`, `assert_no_grader_verdicts`, `assert_tree_has_no_grader_verdicts`. |
| **Level-2 Library** | `core/library.py:43-181` | `Library.add()` validates with `assert_tree_has_no_grader_verdicts`, writes `EXPERIENCE.md`, and calls `rebuild_index()`. |
| **LLM Executor (`Proposer`)** | `core/proposer.py:117-380` | `Proposer.call()` with caching by `_call_fingerprint` (`:500-527`), `_claude_cli` (`:201-242`) or `_opencode` (`:244-304`), and `_harvest` (`:306-318`). |
