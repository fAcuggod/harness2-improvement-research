# Research Project Architecture (`research Harness²`)

This document defines the project's software architecture, **CPT (Cost Per Token)** workflow discipline, subagent routing policy, **Inviolability Rules**, and **Autonomous Execution Queue** to ensure scientific rigor and reproducibility under a controlled budget.

---

## 1. Target Directory Structure

```text
research Harness²/
├── 2610.14224v1.pdf                 # Source paper (read-only)
├── protocol.md                      # Pre-registered experimental protocol (algorithms, prompts, H1-H3)
├── ARCHITECTURE.md                  # This document (workflow, CPT, guardrails, subagents)
├── queue.json                       # Autonomous execution queue with states, budgets, and checkpoints
├── upstream/
│   └── harness2/                    # Clean clone of github.com/google-research/harness2 (DO NOT edit directly)
├── src/
│   ├── selector/
│   │   ├── delta_precommit.py       # Stage 1: Δ(q_t, S_t) with physical isolation of candidates/
│   │   ├── eval_multicriteria.py    # Stage 2: Blind structured evaluator (scores_matrix.json)
│   │   └── aggregator.py            # Stage 3: Deterministic S1 / S2 rules (0 tokens) + Prompt 5 formatter
│   ├── pool/
│   │   ├── extract_shared_constraints.py  # Deterministic diff over ΔH (0 tokens)
│   │   ├── skep_prompts.py          # SKEP-PROPOSE, SKEP-COMPOSE, and Quarantine Gate (Prompt 6) prompts
│   │   └── patch_hooks.py           # Clean adapters over upstream/harness2 without polluting base repo
│   ├── guards/
│   │   ├── anti_leakage_guard.py    # Automatic pre-flight verification before every LLM session
│   │   └── token_ledger.py          # Strict per-stage accounting (T_base..T_reflect) and hard caps
│   └── eval/
│       ├── offline_selector_bench.py # Offline S0/S1/S2 ablation over frozen pools
│       ├── stream_runner.py         # 2x2 / 3x2 runner with shuffled streams and fixed seeds
│       └── stats_pareto.py          # Paired bootstrap, CVaR-10%, Regret, CollapseRate, N1-N4, Pareto
├── config/
│   ├── frozen_selector_params.json  # Frozen hyperparameters after dev split (+ sha256)
│   └── streams_manifest.json        # Task permutations and fixed seeds
├── benchmarks/
│   └── mvp/
│       ├── dev/                     # 8-9 tasks (3 per stratum) — sole calibration set
│       └── test/                    # 16-21 tasks (5-7 per stratum) — final blind evaluation
├── runs/
│   ├── frozen_pools/                # Pools C_t and P0/P1 traces saved on disk for CPT reuse
│   └── experiments/                 # Append-only logs (JSONL) with git commit, config hash, and tokens
└── results/                         # Tables, Pareto plots, and final reports
```

---

## 2. Inviolability Rules (Hard Guardrails)

These rules take absolute precedence over any speed or convenience optimization. Violating any rule invalidates the run and halts the queue automatically.

1. **Inviolability 1 — Anti-Leakage Guard (Physical + Programmatic):**
   - **Evaluation isolation:** Rubric files, hidden tests, and scoring scripts (`eval_hidden/`) reside **outside** the agent context directory and are never mounted into any session workspace (`Propose`, `Probe`, `Compose`, `Delta`, `Selector`, `Reflect`).
   - **Stage-1** ($\Delta$) **isolation:** The $\Delta(q_t, S_t)$ runner creates a temporary directory mounting **only** `context/task.md` and `context/source/`; `context/candidates/` does not exist on that filesystem.
   - **Pre-flight assertion (`anti_leakage_guard.py`):** Before every LLM invocation, a deterministic check inspects the mounted file tree and aborts with `LeakageViolationError` if it detects evaluation paths, candidates in Stage 1, or forbidden strings (`rubric`, `answer_key`, `ground_truth`, `hidden_tests`).

2. **Inviolability 2 — Strict Dev / Test Hygiene:**
   - All prompt calibration, `extract_shared_constraints.py` regex tuning, and weight tuning $(\mathbf{w}\sb{\text{strict}}, \mathbf{w}\sb{\text{open}}, \lambda_h, \gamma)$ occur **exclusively** on `benchmarks/mvp/dev/`.
   - Before running any task in `benchmarks/mvp/test/`, `config/frozen_selector_params.json` is frozen and its SHA-256 hash is recorded in `runs/experiments/manifest.jsonl`. Modifying parameters after observing `test/` results is strictly prohibited.

3. **Inviolability 3 — Iso-Token Accounting & Zero Cherry-Picking:**
   - Every LLM call logs `(task_id, stage, model, input_tokens, output_tokens, cached_tokens, latency_ms)` in `token_ledger.py`.
   - Experiment logs are **append-only**: no failed run, timeout, or regression is deleted or filtered out. Delivery failures receive $V(y) = 0$ (or the evaluator's actual score) and are explicitly reported.
   - No intervention is declared superior if it only improves scores by spending more compute outside the Pareto frontier.

4. **Inviolability 4 — Upstream Purity:**
   - `upstream/harness2/` is kept clean (pinned and recorded commit). All experimental modifications are implemented as modules/adapters in `src/` or reproducible versioned patches—never by editing `upstream/` without traceability.

5. **Inviolability 5 — Human Control at High-Impact Checkpoints:**
   - The queue autonomously executes inspection, engineering, unit testing, and low-cost validation tasks, but **must stop** at checkpoints marked `requires_human_checkpoint: true` (before freezing the dev split, before launching paid API runs on the test split, or if a hypothesis changes).

---

## 3. Dual Token Discipline: Usage Quota (Antigravity) vs. Experimental Pareto Frontier (Harness²)

We explicitly separate two independent layers so that personal workflow optimization is never conflated with experimental scientific rigor:

### 3.1 Layer A — Personal Usage-Quota CPT (Antigravity Orchestration)
Objective: conserve quota on the heavy primary model without sacrificing scientific rigor or depth.
1. **Architect vs. Executor Separation:** The primary model (orchestrator) handles **only** contract/algorithm design, scientific analysis of results (H1–H3, N1–N4), adversarial diff audits, and checkpoint decisions.
2. **Mandatory Delegation to `flash` / `flash_lite`:** All experimental script execution (Q4/Q5), mechanical editing, JSONL log parsing, table assembly, and test runs are delegated to subagents with `Model: "flash"` (or `"flash_lite"` for mechanical inspections), requiring **concise responses of** $\le 15\text{–}20$ **lines** with metrics and paths (`file:line`), without dumping full files or long logs into the primary context.
3. **Surgical Reading & Persistent Map:** Consult `docs/upstream_map.md` instead of re-scanning `upstream/harness2/`; read only targeted line ranges.
4. **Incremental Tests & Milestone `/compact`:** Run tests with quiet flags (`unittest` / `pytest -q`) and persist all state in `queue.json` and disk reports so `/compact` can be executed after each phase.

### 3.2 Layer B — Scientific Experiment Iso-Token Budget (Pareto Frontier)
Objective: methodological validity when comparing `(S0, P0)` vs. `(S2, P1)` under a frozen model $M$ chosen on scientific grounds (independent of Antigravity quota).
1. **Pool Freezing (*Freeze-Once, Score-Many*):** In Phase 2 (`Q4`), we generate `P0` pools once in `runs/frozen_pools/` to evaluate `S0`, `S1`, `S2` (on `mixed` and the diagnostic `finals` slice) over the exact same candidates without stochastic variance.
2. **Deterministic Computation in Python (0 experimental LLM tokens):** `extract_shared_constraints.py`, $\tau$ calculation, and `S1`/`S2` aggregation from the same `scores_matrix.json`.
3. **Exact Accounting + Hard Caps (`token_ledger.py`):** Logs `input_tokens`, `output_tokens` (including `thoughtsTokenCount` on reasoning models), `cached_tokens`, and `cost_usd` in append-only JSONL with hard caps (`max_tokens_per_task`, `max_usd_per_run`).

---

## 4. Subagent Delegation & Routing Policy

| Task Type | Model / Agent | Output & Scope Rule |
| :--- | :--- | :--- |
| Mechanical searches, file counts, path/symbol inventory in `upstream/harness2/` | `research` with `Model: "flash_lite"` | Max 15–20 lines with `file:line`. Never dump entire files. |
| Module exploration in `upstream/harness2/`, log/trace inspection, duplicate checks, or schema linting | `research` / `self` with `Model: "flash"` | Brief structured replies; delegate only if >3 reads/commands are needed. |
| Targeted lookups (1–3 files or commands) | Primary agent directly (no subagent) | Batch in parallel in a single turn. |
| Algorithm design, critical integration (`patch_hooks.py`), root-cause analysis, statistical review, and final adversarial diff audit | Primary agent (`inherit`) or subagent with `Model: "inherit"` / `"pro"` | For adversarial review, pass only the `.patch` and inviolability contract. |

---

## 5. Autonomous Execution Queue Architecture (`queue.json`)

Project execution follows a state machine persisted in `queue.json`:

- **Possible per-item states:** `pending` → `in_progress` → `awaiting_checkpoint` → `done` | `blocked` | `failed`.
- **Auto-advance rule:** Upon user approval, the orchestrator picks the next `pending` item whose `depends_on` are all `done`, runs its subtasks chaining validations and tests, updates `queue.json` with produced artifacts and actual token cost, and continues automatically to the next item **until reaching an item with `requires_human_checkpoint: true` or a blocking error**.
- **Educational + Technical Checkpoint Rule:** Whenever the queue pauses at a checkpoint, the orchestrator presents:
  1. What was executed and what concrete evidence was produced (files, hashes, metrics).
  2. A clear explanation of the key technical/statistical patterns involved.
  3. Two short judgment-check questions to verify understanding and risk awareness before unlocking the next block.
