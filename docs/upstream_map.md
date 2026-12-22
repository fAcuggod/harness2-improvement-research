# Upstream Map: `google-research/harness2`

- **Repository:** `https://github.com/google-research/harness2.git`
- **Local path (read-only mirror):** `upstream/harness2/`
- **Pinned Commit SHA:** `6868817518876de8fd170c6a8354daca273b6191`
- **Python runtime verified:** Python 3.14.10 (`unittest` stdlib disponible; `pytest` no instalado globalmente).

## 1. Hallazgos Críticos de Inspección (impactan directamente el diseño experimental)

1. **`selection_pool()` excluye explícitamente `base` en la release publicada (`core/selection.py:93-112`):**
   - `selection_pool(mode, k, rollouts, base)` hace `del base` y devuelve solo `agg1..aggk` (paralelo) o `c1..ck` (secuencial). Aunque `run_selection(..., pool_kind="mixed"|"finals")` soporta pools mixtos y Prompt 5 avisa que puede haber corridas sin modificar (vía `KEEP_BASE`), las corridas `base` **no** entran automáticamente al pool de selección por defecto. Esto refuerza aún más por qué el envenenamiento de los $k$ compositores (`agg1..aggk`) colapsa el pool completo si no existe un slot escéptico `SKEP-COMPOSE`.
2. **`core/ledger.py` NO trackea tokens (`core/ledger.py:49-132`, `core/proposer.py:242,479-497`):**
   - El ledger upstream solo registra `R=4k` rollouts, `P=3k` sesiones y `cost_usd`, y **deja Selection y Reflection fuera del ledger** (`ledger.py:17-18`). Por tanto, `src/guards/token_ledger.py` es imprescindible para medir una frontera de Pareto iso-tokens real.
3. **Convención exacta de `context_dir` en `Proposer.call()` (`core/proposer.py:117-199`):**
   - `Proposer.call(mission, context_dir, label)` crea un `tmp/` y copia `context_dir` dentro de `tmp/context/`. Por eso `selection.py:300-305` escribe `root/task.md`, `root/source/`, `root/candidates/<id>.md`, que el agente lee como `context/task.md`, `context/source/`, `context/candidates/<id>.md`. Nuestros overlays respetan esta convención byte a byte.

## 2. Mapa Compacto de Interfaces (`archivo:línea`)

| Componente | Ubicación exacta | Interfaz / Contrato clave |
| :--- | :--- | :--- |
| **Parsers de Selection & Reflect** | `core/selection.py:33-36` | `_CHOICE` (```` ```choice\n<id>\n``` ````), `_WHY` (`<why>...</why>`), `_EXP` (`<experience>...</experience>`), `_EDITS` (`<edits>...</edits>`). |
| **Anonimización determinista** | `core/selection.py:71-87` | `assign_ids(labels, task_id, k, mode)` → SHA-1 seed shuffle → IDs `A..Z, AA..`. |
| **Pool y Selección ciega** | `core/selection.py:93-153, 268-357` | `selection_pool(...)`, `_render_pool(...)`, `_write_candidates(...)`, `run_selection(...)` llama `context.assert_no_grader_verdicts(root)` y `prop.call(mission, root, f"select.{mode}{k}")`. |
| **Reflexión Nivel 2** | `core/selection.py:402-505` | `reflect_adoption(...)` → `_distil(...)` llama `P.experience(...)`, parsea `cue/lesson/evidence/confidence` en `<experience>` y guarda `edits.md`. |
| **Recursión Paralela (`agg`)** | `core/recursion.py:354-460` | `run_parallel(...)`: $k$ base rollouts → $2k$ stages (`inv1..k`, `dom1..k`) → $2k$ rollouts → $k$ stages `agg1..k` con `pool_ev` + `decisions` → $k$ rollouts → `harness_tree.diversity(...)`. |
| **Recursión Secuencial (`seq`)** | `core/recursion.py:463-577` | `run_sequential(...)`: $k$ rondas de `(inv_t, dom_t)` → `c_t` (`compose_round`). |
| **Stage Runner + Reintento** | `core/recursion.py:141-262` | `_run_stage(...)`: `context.build(...)`, `prop.call(..., harvest="context/harness")`, `_accept_tree(...)`, parsea `<notes>...</notes>`. |
| **Builders de Prompts 1–6** | `core/prompts.py:824-1163` | `propose()` (`:824-890`), `aggregate()` (`:893-961`), `compose_round()` (`:964-1008`), `select()` (`:1040-1102`), `experience()` (`:1105-1163`). |
| **Ensamblado de `context/` y Guards** | `core/context.py:105-188, 399-518` | `context.build()` crea `task.md`, `source/`, `decisions/`, `rollouts/`, `deliverables/`, `harness/`, `pool/<label>/{harness/, harness.diff, rollout.md, produced.md}`, `library/`. Guards: `assert_no_leak_paths`, `assert_no_grader_verdicts`, `assert_tree_has_no_grader_verdicts`. |
| **Biblioteca Nivel 2** | `core/library.py:43-181` | `Library.add()` valida con `assert_tree_has_no_grader_verdicts`, escribe `EXPERIENCE.md` y llama `rebuild_index()`. |
| **Ejecutor LLM (`Proposer`)** | `core/proposer.py:117-380` | `Proposer.call()` con caché por `_call_fingerprint` (`:500-527`), `_claude_cli` (`:201-242`) o `_opencode` (`:244-304`), y `_harvest` (`:306-318`). |
