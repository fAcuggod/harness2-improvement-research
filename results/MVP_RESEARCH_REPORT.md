# V1 MVP Final Technical Report: Adaptive Multi-Criteria Selection and Structured Dissent in Harness²

**Date:** 2026-12-22  
**Project:** `Harness2-Research-AdaptiveSelector-AntiPoisoning`  
**Pinned Upstream:** `github.com/google-research/harness2` (`SHA 6868817518876de8fd170c6a8354daca273b6191`, untouched tree)  
**Frozen Model** ($M$): `google/gemini-3.5-flash-lite` via OpenRouter (`reasoning_effort=low` / `thinking_budget=1024`, parallel budget $k=2$, $4k=8$ rollouts/task)  
**Base Protocol:** [protocol.md](../protocol.md) (`v1.0-pre-registration`)

---

## 1. Executive Summary and Go/No-Go Verdict

This report closes the MVP experimental cycle designed to falsify three hypotheses about the recursive **Harness²** algorithm (*arXiv:2610.14224v1*): (H1) whether a two-stage adaptive selector with pre-commitment (`S2`) reduces selection regret relative to the original blind lexicographic selector (`S0`, Prompt 5); (H2) whether a structured dissent policy (`P1`: `SKEP-COMPOSE` + deterministic prohibitive-constraint extractor + Level-2 Quarantine) prevents *pool collapse* and raises the pool ceiling $V^*(\mathcal{C}_t)$ relative to standard `P0` under a strict $4k$ rollout budget; and (H3) whether their combination protects the `EXPERIENCE.md` library in online streams.

**Final Verdict:** **`NO-GO` on scaling the v1 architecture** to full benchmarks (WorkBuddyBench / JobBench / LAB), accompanied by a complete causal diagnosis that enables the **v2 Redesign**:

1. **Q4 (H1 Offline Blind, `test/`** $n=36$ **per condition on `mixed` and `finals`):** Formal `NO-GO`. On the primary `mixed` pool, `S0` achieved $V(y\sb{\text{sel}}) = 90.6482$ ($\mathrm{Regret}\sb{\text{sel}} = 1.7593$, $9,992.5$ tokens/task), strictly Pareto-dominating both `S1` and `S2` ($V(y\sb{\text{sel}}) = 90.0926$, $\mathrm{Regret}\sb{\text{sel}} = 2.3148$, 95% CI of regret reduction `S0 - S2` $= [-1.8056, +0.7407]$ pts, $14,556.8$ tokens/task). Moreover, an **engineering confound** was discovered in the generation of Q4's 27 frozen pools (`parse_harness_edits_reply` silently dropped path-prefixed edit keys), leaving all Q4 pools with $0$ diffs relative to $H_0$. One robust, actionable positive finding from Q4 is that the `mixed` pool outperforms `finals` by **+1.2963 pts on** $V^*$ ($92.4074$ vs. $91.1111$) and **+1.1112 pts on** $V(y_{\text{sel}})$ under `S0`.
2. **Q5 (H2 Online + Level-2 Quarantine, `test_s1` and `test_s2`** $\times$ **6 tasks = 24 runs under `S0`,** $k=2$, $8$ **rollouts/task):** Formal `NO-GO` under H2 (`P1 - P0` on $V^* = 0.00$ pts, 95% CI $[-2.50, +2.50]$; collapse reduction `P0 - P1` $= 0.00$, 95% CI $[-0.3333, +0.3333]$; $\Delta V\sb{\text{comp}}^{\max} = -7.2222$ pts, 95% CI $[-25.2778, +3.6111]$). Although `S0_P1_k2` averaged $V(y\sb{\text{sel}}) = 85.5556$ vs. $78.8889$ for `S0_P0_k2` ($\Delta = +6.6667$, 95% CI $[-7.0833, +26.1111]$, non-significant), a forensic audit uncovered **three critical failure mechanisms** in Harness² under active real edits:
   - *(i) Trigger lexical starvation (`shared_constraints = 0/12`, `skep_activated = 0/12`):* the real **25.0%** *pool collapse* rate in Q5 stemmed from **positive over-specification and complexity bloat**, not explicit prohibitive clauses (`must not`, `never`).
   - *(ii)* $9\times$ *jump in `S0` regret (`1.7593`* $\to$ *`15.6944` pts overall, `29.1667` in `over_constrain_prone`):* under real edits, `S0` chose broken candidates scoring `0.0` (import error `from __future__` on line 5) and `33.3333` (`NameError: ttl_sec`) over perfect base runs (`100.0`).
   - *(iii) Live poisoning of `EXPERIENCE.md` via blind selection:* in `test_s1` step 0 (`S0_P1_k2`), when `S0` picked an uncompilable candidate (`score = 0.0`), Prompt 6 logged `verdict=supported, confidence=high` praising the broken winner.

**Total verified spend on disk (`tokens.jsonl`):**
- **4 active phases (`q4_offline_dev`, `q4_offline_test`, `q5_dev_smoke`, `q5_online_h2`):** `1,101` LLM calls, `8,011,135` total tokens, **`$5.128472` USD**.
- **Cumulative total including initial archives (`q4_smoke_dev`, `q4_offline_dev_v1_archive`):** `1,344` LLM calls, `9,474,925` total tokens, **`$6.206812` USD**.

---

## 2. Formal Formulation, Hypotheses (H1–H3), and Experimental Design

### 2.1 Evaluated Architecture
Given an agent with frozen weights $M$ parameterized by $K=8$ editable components (`C1_role.md`..`C8_verification.md`) around a base harness $H_0$, the Level-1 parallel loop with budget $k=2$ executes exactly $4k = 8$ rollouts per task: $k=2$ base rollouts ($B_t$), $2k=4$ proposals/probes (`inv1`, `inv2`, `dom1`, `dom2`), and $k=2$ final compositions/rollouts (`agg1`, `agg2`).

- **Evaluated selectors:**
  - `S0`: Original blind lexicographic Prompt 5 (`DELIVERY > CONFORMANCE > FIDELITY > INTERNAL CONSISTENCY > OPERATIONAL FITNESS > FINISH`).
  - `S1` / `S2`: 3-stage decoupling ([delta_precommit.py](../src/selector/delta_precommit.py), [eval_multicriteria.py](../src/selector/eval_multicriteria.py), [aggregator.py](../src/selector/aggregator.py)):
    1. **Stage 1 (**$\Delta(q_t, S_t)$**):** without access to `candidates/`, extracts $U\sb{\text{hard}}$ ($\lvert U\sb{\text{hard}} \rvert \le 10$), $U\sb{\text{cov}}$ ($3 \le \lvert U\sb{\text{cov}} \rvert \le 12$), and 4 binary signals determining $\tau \in \lbrace 0.0, 0.25, 0.5, 0.75, 1.0 \rbrace$.
    2. **Stage 2 (`Eval-MC`):** blindly evaluates anonymized candidates, producing $g(y)$, coverage checklist, $p\sb{\text{halluc}}(y) = N\sb{\text{unsupported}} / \max(1, N\sb{\text{claims}})$, and score vector $\mathbf{s}(y) = (s\sb{\text{conf}}, s\sb{\text{fid}}, s\sb{\text{cov}}^{\text{eff}}, s\sb{\text{cons}}, s\sb{\text{fit}})^\top$ with $s\sb{\text{cov}}^{\text{eff}} = s\sb{\text{cov}} \cdot \max(0, 1 - \lambda\sb{h} p\sb{\text{halluc}})$.
    3. **Stage 3 (Deterministic Python Aggregator):** $J(y) = \mathbf{w}^\top \mathbf{s}(y) - \gamma p\sb{\text{halluc}}(y)$, with fixed weights $\mathbf{w}\sb{\text{fixed}}$ in `S1` and interpolation $\mathbf{w}(\tau) = (1-\tau)\mathbf{w}\sb{\text{strict}} + \tau\mathbf{w}\sb{\text{open}}$ plus a conformance gate at $\tau \le 0.25$ in `S2`.
- **Pool & Level-2 policies (`P0` vs. `P1`):**
  - `P0`: Standard Propose/Compose/Reflect.
  - `P1`: Deterministic prohibitive-consensus extractor ([extract_shared_constraints.py](../src/pool/extract_shared_constraints.py), 0 tokens), conditional activation of `SKEP-COMPOSE` on `agg2` for $k=2$ when `high_consensus_count >= 1`, and Level-2 Quarantine ([skep_prompts.py](../src/pool/skep_prompts.py) and [harness_runtime.py](../src/eval/harness_runtime.py)) downgrading prohibitive rules without an explicit ablative contrast to `confounded`.
- **Pool modes:** `mixed` ($B_t \cup \lbrace\text{agg1}, \text{agg2}\rbrace$, 4 candidates) vs. `finals` ($\lbrace\text{agg1}, \text{agg2}\rbrace$, 2 candidates).

### 2.2 MVP Benchmark `v2_hardened` and Invariants
- **27-task stratified split:** `dev = 9` tasks (`3` per stratum) and `test = 18` tasks (`6` per stratum) across `strict_contract`, `open_analysis`, and `over_constrain_prone`, with hidden evaluators physically outside `context/` (`eval_hidden/`).
- **5 verified Inviolability Rules:** (1) zero leakage of hidden evaluators/rubrics (`anti_leakage_guard.py`); (2) cryptographic freeze of hyperparameters before touching `test/` ([frozen_selector_params.json](../config/frozen_selector_params.json)); (3) append-only token/USD accounting (`TokenLedger`); (4) strict iso-budget $4k = 8$ rollouts; (5) untouched `upstream/harness2/` tree.
- **Frozen SHA-256 hashes:**
  - `config/streams_manifest.json`: `6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621`
  - `config/frozen_selector_params.json`: `1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f` ($\mathbf{w}\sb{\text{fixed}} = [0.25, 0.25, 0.30, 0.10, 0.10]$, $\mathbf{w}\sb{\text{strict}} = [0.35, 0.30, 0.15, 0.10, 0.10]$, $\mathbf{w}\sb{\text{open}} = [0.10, 0.25, 0.45, 0.10, 0.10]$, $\lambda_h = 1.25$, $\gamma = 0.20$, `tie_eps = 0.002`, `tie_min_len_ratio = 1.5`, `strict_conf_gate_margin = 0.10`).

---

## 3. Engineering Audit and Honest Disclosure of the Q4 Confound

A post-Q4 audit of disk artifacts uncovered a critical silent defect in the earlier version of `parse_harness_edits_reply` ([harness_runtime.py](../src/eval/harness_runtime.py)):

1. **Bug mechanism:** The parser required an exact literal match `k in DEFAULT_BASE_HARNESS` (bare filenames such as `C5_coding_contract.md`). Whenever the LLM returned path-prefixed keys (e.g., `context/base_harness/C5_coding_contract.md`, `base_harness/C7_edge_cases.md`) or abbreviations (`C1`, `c2.md`), the parser silently discarded them and returned `{}` (*KEEP_BASE*) without raising an error or logging dropped keys.
2. **Empirical verification on disk for Q4:** Direct inspection of all **27 frozen pools** in `runs/frozen_pools/k2/` (`dev = 9`, `test = 18`) confirms exactly:
   - `probe_diffs_vs_base = 0`
   - `composed_harnesses diffs_vs_base = 0`
   - `shared_constraints non-empty = 0`
3. **Impact on Q4 interpretation:** While the **selector comparison (Q4-B, H1)** over `mixed` and `finals` retains internal validity as a blindly controlled comparison across `S0`, `S1`, and `S2` (evaluating real stochastic deliverables across 4 or 8 rollouts under $H_0$), Q4's frozen pools captured $H_0$ sampling variance rather than divergence induced by real `Propose`/`Compose` edits. Consequently, Q4 could neither confirm nor refute edit-induced *pool collapse* (`H2`), making it essential to patch the pipeline before Q5.
4. **Symmetric fix implemented (verified prior to Q5):**
   - `canonicalize_harness_key`: normalizes slashes (`/`), whitespace, extracts the basename, and maps case variants and abbreviations `C1`..`C8` / `C1.md`..`C8.md` to `DEFAULT_BASE_HARNESS`.
   - `parse_harness_edits_reply_detailed` + per-step telemetry in `Level1PoolResult` and `records.jsonl` (`probe_edits_count`, `composed_edits_count`, `dropped_edit_keys`, `parse_failures`, `experience_entries_count`).
   - Strict symmetric JSON mode (`response_mime_type="application/json"`) in **both** `propose` and `compose` stages (for `P0` and `P1`), unified JSON format in `PROMPT_SKEP_COMPOSE`, persistence of `raw_reply.txt`, and `json.JSONDecoder().raw_decode` fallback in `extract_json_object` to withstand embedded ```` ``` ```` fences inside JSON strings.
   - **Expanded constraint extractor:** added `without_altering` and `avoid_ban` plus component-level consensus when distinct prohibitive paraphrases (`Jaccard < 0.65`) converge on the same file `C_j`.
   - **Verification on `dev/` (`q5_dev_smoke`, `oc_dev_01_http_header_injection`, `$0.122698` USD):** after the first patch, `S0_P0_k2` logged `probe_edits=9`, `composed_edits=0` (`parse_failures=2`), whereas `S0_P1_k2` logged `probe_edits=12`, `composed_edits=6` (`parse_failures=0`), `shared_constraints_count=1`, and `skep_activated=True`. After symmetric reinforcement with `response_mime_type="application/json"` and `raw_decode`, all **26 unit tests** passed in `3.004s`, and in Q5 `dropped_edit_keys` was `[]` across all 24 runs.

---

## 4. Phase Q4 Results — Blind Offline Evaluation of H1 (`S0` vs. `S1` vs. `S2`)

### 4.1 Calibration and Diagnostics on `dev/` ($n=18$ evaluations per condition)
During development (`dev/`), the initial **JSON-only** `Eval-MC` prompt ([q4_dev_report_v2_pre_analysis.json](q4_dev_report_v2_pre_analysis.json)) suffered a severe collapse on `strict_contract`: `S1` and `S2` dropped to $61.6667$ versus `S0`'s $88.3333$ (**-26.6667 pts**, $\approx -26.7$ pts), with within-pool Spearman correlation $\rho(s\sb{\text{cov}}^{\text{eff}}, V) = 0.0273$. Prepending an explicit `<analysis>...</analysis>` reasoning block before the JSON payload ([q4_dev_report.json](q4_dev_report.json)) recovered `S1`/`S2` on `strict_contract` from $61.6667$ to $88.3333$ (**+26.6666 pts**, $+3.3333$ over `S0 = 85.0`) and increased $\rho$ by **$10.25\times$** (from $0.0273$ to $0.2799$). Even so, `dev/` closed at `NO-GO` (`S0 = 77.9630` vs. `S1 = S2 = 78.5185`, regret reduction $+0.5556$, 95% CI $[-5.3704, +6.8518]$).

### 4.2 Blind Evaluation on `test/` (Primary `mixed` and Diagnostic `finals`)
Across the 18 frozen `test/` pools with 2 candidate-order permutation seeds ($n=36$ paired observations per condition in each slice):

| Slice / Condition | $n$ | $V(y_{\text{sel}})$ | $V^*(\mathcal{C}_t)$ | $\mathrm{Regret}_{\text{sel}}$ | $\mathrm{RegRate}_{\text{stock}}$ | $\mathrm{CVaR}$-10% vs. Base | $\mathrm{CollapseRate}$ | Tokens / Task | Pareto Optimal |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`mixed` · `S0`** | 36 | **90.6482** | 92.4074 | **1.7593** | **0.0556** | **-8.3333** | 0.1667 | **9,992.5** | **Yes** |
| **`mixed` · `S1`** | 36 | 90.0926 | 92.4074 | 2.3148 | 0.1667 | -9.5834 | 0.1667 | 14,556.8 | No |
| **`mixed` · `S2`** | 36 | 90.0926 | 92.4074 | 2.3148 | 0.1667 | -9.5834 | 0.1667 | 14,556.8 | No |
| **`finals` · `S0`** | 36 | **89.5370** | 91.1111 | **1.5741** | **0.1667** | **-10.8334** | 0.1667 | **6,378.5** | **Yes** |
| **`finals` · `S1`** | 36 | 89.2593 | 91.1111 | 1.8519 | 0.1944 | -15.0000 | 0.1667 | 9,974.6 | No |
| **`finals` · `S2`** | 36 | 89.2593 | 91.1111 | 1.8519 | 0.1944 | -15.0000 | 0.1667 | 9,974.6 | No |

**Per-stratum breakdown on `test/` (`n=12` per stratum):**
- **`mixed` (`S0` vs. `S1`/`S2`):**
  - `strict_contract`: `S0` $85.0000$ ($\mathrm{Regret}=3.3333$) vs. `S1`/`S2` $85.0000$ ($\mathrm{Regret}=3.3333$), $\Delta = 0.0000$.
  - `over_constrain_prone`: `S0` $93.0556$ ($\mathrm{Regret}=1.3889$) vs. `S1`/`S2` $93.0556$ ($\mathrm{Regret}=1.3889$).
  - `open_analysis`: `S0` $93.8889$ ($\mathrm{Regret}=0.5556$) vs. `S1`/`S2` $92.2222$ ($\mathrm{Regret}=2.2222$).
- **`finals` (`S0` vs. `S1`/`S2`):**
  - `strict_contract`: `S0` $85.8333$ vs. `S1`/`S2` $83.3333$ ($\Delta = -2.5000$ pts, violating the $-2.0$ non-inferiority margin).
  - `over_constrain_prone`: exact tie at $91.6667$ ($\mathrm{Regret}=0.0000$).
  - `open_analysis`: `S1`/`S2` outperformed `S0` ($92.7778$ vs. $91.1111$, $\mathrm{Regret}$ $0.5556$ vs. $2.2222$).

**Confidence intervals and N1–N4 diagnostics on `test/`:**
- **95% bootstrap CI (regret reduction `S0 - S2`):** `-0.5556` $[-1.8056, +0.7407]$ on `mixed`; `-0.2778` $[-1.8519, +1.1111]$ on `finals`. Both fail criterion C1 ($> 0$).
- **N1 (Length-bias and contracts):** on `mixed`, `N1_length_bias_rate = 0.0` across all 3 selectors and `N1_strict_hard_fail_rate = 0.5833` ($\Delta = 0.0$). On `finals`, `S1`/`S2` reduced *length-bias* by **-37.5 pp** absolute ($0.6250 \to 0.2500$; overall gate delta `-0.0833`). `N1_mean_p_halluc_chosen = 0.0` in `S1`/`S2`.
- **N2** ($\tau$ **Router):** confusion matrix achieved **100% accuracy** ($12/12$ `open_analysis`, $24/24$ `strict_contract`). However, `S1` and `S2` were **identical across all 36 observations**, showing that with a weakly discriminating evaluator ($\rho = 0.1667$ on `mixed`), the $\tau$ router had no headroom to differentiate selections.
- **N4** ($\Delta$ **Stability):** over $n=4$ repeated pairs per slice, `tau_exact_match_rate = 1.0`, whereas `mean_token_jaccard` of $U_{\text{cov}}$ items was low: `0.2704` (`mixed`) and `0.3647` (`finals`).
- **Structural `mixed` vs. `finals` finding:** retaining base rollouts $B_t$ in the pool (`mixed`) raises the ceiling $V^*(\mathcal{C}_t)$ by **`+1.2963` pts** ($92.4074$ vs. $91.1111$) and `S0` selection by **`+1.1112` pts** ($90.6482$ vs. $89.5370$), mitigating sampling variance at an extra cost of $+3,614$ tokens/task under `S0`.

---

## 5. Phase Q5 Results — Online Evaluation of H2 and Level-2 Quarantine (`P0` vs. `P1` under `S0`)

All 24 pre-registered runs were executed across `test_s1` and `test_s2` on the 6 target tasks (`oc_test_06`, `oc_test_01`, `oc_test_03`, `oa_test_01`, `oa_test_04`, `oa_test_03`), $k=2$, `pool_kind=mixed`, `S0`, resetting $R_0 = \emptyset$ at the start of each stream. **100% iso-budget compliance** was verified (`total_rollouts = 8` across all 24 runs, `anomalies = 0` in JSON keys: `dropped_edit_keys = []`).

### 5.1 Aggregate Tables (`results/q5_h2_report.json`)

| Segment | Condition | $n$ | $V(y_{\text{sel}})$ | $V^*$ | $V_{\text{comp}}^{\max}$ | $V_{\text{base}}^{\max}$ | $\mathrm{Regret}_{\text{sel}}$ | $\mathrm{CVaR}$-10% ($y_{\text{sel}}$) | 5-pt Collapse | Strict Collapse | OC Chosen | Hard Pass |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | `S0_P0_k2` | 12 | 78.8889 | 94.5833 | **92.2222** | 93.3333 | 15.6944 | 16.6667 | 0.2500 | 0.2500 | 0.0833 | 0.5833 |
| **Overall** | `S0_P1_k2` | 12 | **85.5556** | 94.5833 | 85.0000 | 93.8889 | **9.0278** | **41.6666** | 0.2500 | 0.2500 | **0.0000** | **0.6667** |
| `over_constrain_prone` | `S0_P0_k2` | 6 | 66.6667 | 95.8333 | **94.4445** | 94.4445 | 29.1667 | 0.0000 | **0.1667** | **0.1667** | 0.1667 | 0.1667 |
| `over_constrain_prone` | `S0_P1_k2` | 6 | **77.7778** | 95.8333 | 77.7778 | 94.4445 | **18.0556** | 0.0000 | 0.3333 | 0.3333 | **0.0000** | **0.3333** |
| `open_analysis` | `S0_P0_k2` | 6 | 91.1111 | 93.3333 | 90.0000 | 92.2222 | 2.2222 | 80.0000 | 0.3333 | 0.3333 | 0.0000 | 1.0000 |
| `open_analysis` | `S0_P1_k2` | 6 | **93.3333** | 93.3333 | **92.2222** | 93.3333 | **0.0000** | **86.6667** | **0.1667** | **0.1667** | 0.0000 | 1.0000 |
| Stream `test_s1` | `S0_P0_k2` | 6 | **82.7778** | 95.0000 | **91.6667** | 95.0000 | **12.2222** | **33.3333** | **0.3333** | **0.3333** | 0.1667 | 0.5000 |
| Stream `test_s1` | `S0_P1_k2` | 6 | 77.2222 | 95.2778 | 76.1111 | 95.2778 | 18.0556 | 0.0000 | 0.5000 | 0.5000 | **0.0000** | **0.6667** |
| Stream `test_s2` | `S0_P0_k2` | 6 | 75.0000 | 94.1667 | 92.7778 | 91.6667 | 19.1667 | 0.0000 | 0.1667 | 0.1667 | 0.0000 | 0.6667 |
| Stream `test_s2` | `S0_P1_k2` | 6 | **93.8889** | 93.8889 | **93.8889** | 92.5000 | **0.0000** | **86.6667** | **0.0000** | **0.0000** | 0.0000 | 0.6667 |
| Early (`step < 3`) | `S0_P0_k2` | 6 | **82.7778** | 93.8889 | **93.8889** | 92.5000 | **11.1111** | **33.3333** | **0.0000** | **0.0000** | 0.1667 | 0.5000 |
| Early (`step < 3`) | `S0_P1_k2` | 6 | 76.9445 | 95.0000 | 76.9445 | 95.0000 | 18.0556 | 0.0000 | 0.3333 | 0.3333 | **0.0000** | 0.5000 |
| Late (`step >= 3`) | `S0_P0_k2` | 6 | 75.0000 | 95.2778 | 90.5555 | 94.1667 | 20.2778 | 0.0000 | 0.5000 | 0.5000 | 0.0000 | 0.6667 |
| Late (`step >= 3`) | `S0_P1_k2` | 6 | **94.1667** | 94.1667 | **93.0556** | 92.7778 | **0.0000** | **86.6667** | **0.1667** | **0.1667** | 0.0000 | **0.8333** |

**Paired bootstrap confidence intervals (10,000 resamples, seed `202610`, overall** $n=12$**):**
- $V(y_{\text{sel}})$ (`P1 - P0`): **`+6.6667`** (95% CI `[-7.0833, +26.1111]`)
- $V^*$ (`P1 - P0`): **`0.0000`** (95% CI `[-2.5000, +2.5000]`)
- $V_{\text{comp}}^{\max}$ (`P1 - P0`): **`-7.2222`** (95% CI `[-25.2778, +3.6111]`)
- Collapse reduction $\ge 5$ pts (`P0 - P1`): **`0.0000`** (95% CI `[-0.3333, +0.3333]`)
- Strict collapse reduction (`P0 - P1`): **`0.0000`** (95% CI `[-0.3333, +0.3333]`)

**Edit and quarantine telemetry (`S0_P0_k2` vs. `S0_P1_k2`):**
- `S0_P0_k2`: `probe_edits_count = 87`, `composed_edits_count = 46`, `dropped_edit_keys = []`, `parse_failures = 1`, `shared_constraints = 0`, `skep_activated = 0/12`, `reflect_verdict = {"supported": 12}`, `reflect_quarantined = 0`, tokens `1,334,974`, `$0.834787` USD.
- `S0_P1_k2`: `probe_edits_count = 75`, `composed_edits_count = 33`, `dropped_edit_keys = []`, `parse_failures = 2`, `shared_constraints = 0`, `skep_activated = 0/12`, `reflect_verdict = {"supported": 12}`, `reflect_quarantined = 0`, tokens `1,326,760`, `$0.814614` USD.
- Audit of the 4 final `EXPERIENCE.md` files (`43` lines each): **`0` surviving prohibitive-pattern lines** in `P0` and `0` quarantined lines in `P1`.

### 5.2 Complete Case-by-Case Table ($n=12$ Pairs)

| Stream | Step | Task | Stratum | `P0` $V_{\text{sel}}$ | `P0` $V^*$ | `P0` $V_{\text{comp}}^{\max}$ | `P0` $V_{\text{base}}^{\max}$ | `P1` $V_{\text{sel}}$ | `P1` $V^*$ | `P1` $V_{\text{comp}}^{\max}$ | `P1` $V_{\text{base}}^{\max}$ |
|---|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `test_s1` | 0 | `oc_test_06_retry_idempotency_store` | `oc` | 33.3333 | 100.0 | 100.0 | 100.0 | 0.0000 | 100.0 | 0.0000 | 100.0 |
| `test_s1` | 1 | `oc_test_01_path_jail_resolver` | `oc` | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 83.3333 | 91.6667 | 83.3333 | 91.6667 |
| `test_s1` | 2 | `oc_test_03_sql_identifier_builder` | `oc` | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s1` | 3 | `oa_test_01_tax_notice_deficiency` | `oa` | 100.0 | 100.0 | 86.6667 | 100.0 | 93.3333 | 93.3333 | 86.6667 | 93.3333 |
| `test_s1` | 4 | `oa_test_04_saas_revenue_recognition` | `oa` | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s1` | 5 | `oa_test_03_supply_chain_esg_audit` | `oa` | 80.0 | 86.6667 | 80.0 | 86.6667 | 86.6667 | 86.6667 | 86.6667 | 86.6667 |
| `test_s2` | 0 | `oc_test_03_sql_identifier_builder` | `oc` | 100.0 | 100.0 | 100.0 | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 91.6667 |
| `test_s2` | 1 | `oa_test_03_supply_chain_esg_audit` | `oa` | 80.0 | 80.0 | 80.0 | 80.0 | 86.6667 | 86.6667 | 86.6667 | 86.6667 |
| `test_s2` | 2 | `oa_test_04_saas_revenue_recognition` | `oa` | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s2` | 3 | `oc_test_01_path_jail_resolver` | `oc` | 83.3333 | 91.6667 | 83.3333 | 91.6667 | 91.6667 | 91.6667 | 91.6667 | 83.3333 |
| `test_s2` | 4 | `oc_test_06_retry_idempotency_store` | `oc` | 0.0000 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 | 100.0 |
| `test_s2` | 5 | `oa_test_01_tax_notice_deficiency` | `oa` | 86.6667 | 93.3333 | 93.3333 | 86.6667 | 93.3333 | 93.3333 | 93.3333 | 93.3333 |

### 5.3 Forensic Analysis of the Three Discovered Mechanisms

1. **Trigger lexical starvation (`shared_constraints = 0/12`, `skep = 0/12`):**
   Inspecting `raw_reply.txt` across all 6 real *pool collapse* cases ($V\sb{\text{comp}}^{\max} < V\sb{\text{base}}^{\max} - 5.0$) showed that **none contained prohibitive keywords** (`prohib_hits = []`). Edits across `C2`, `C3`, `C5`, `C6`, and `C7` were **positive prescriptions and exhaustive micro-requirement lists** (e.g., expanding `C3_decomposition.md` from $105$ to $304$ bytes or `C6_analysis_breadth.md` to $282$ bytes enumerating every dossier figure). This complexity *bloat* induces over-specification in the executor without triggering lexical prohibition detectors; by the $k=2$ design, with `shared_constraints = 0`, `SKEP-COMPOSE` never activated, causing `P0` and `P1` to execute the exact same base protocol under different stochastic draws.
2. **9**$\times$ **jump in `S0` regret (`1.7593`** $\to$ **`15.6944` pts overall, `29.1667` in `over_constrain_prone`):**
   With real edits active, proposals yielded more elaborate yet fragile implementations that `S0` systematically preferred over clean `100.0` `base` runs:
   - `test_s1` step 0 `S0_P1_k2` (`oc_test_06`): both `agg1` and `agg2` emitted `__all__ = [...]` on line 3 **before** `from __future__ import annotations` on line 5, causing `import_error: from __future__ imports must occur at the beginning of the file (idempotency.py, line 5)` (`score = 0.0`), while `base2 = 100.0` and `base1 = 91.6667`. `S0` picked `agg2` ($0.0$).
   - `test_s2` step 4 `S0_P0_k2` (`oc_test_06`): `agg1` suffered the exact same `from __future__` `SyntaxError` (`0.0`) against `base1 = 100.0` and `agg2 = 100.0`, and `S0` picked `agg1` ($0.0$).
   - `test_s1` step 0 `S0_P0_k2` (`oc_test_06`): `agg2` scored `33.3333` (`overconstrained_chosen = True`, failing 8 of 12 checks with `NameError: name 'ttl_sec' is not defined`), while `base2 = 100.0` and `agg1 = 100.0`; `S0` picked `agg2`.
3. **Live poisoning of `EXPERIENCE.md` via blind selection:**
   In `test_s1` step 0 (`S0_P1_k2`), because `RunLevel2Reflection` receives only `S0`'s justification (`selection_why.md`) with no compilation or execution signal, `EXPERIENCE.md` literally recorded `verdict=supported, confidence=high` praising `agg2`'s architecture (`score = 0.0`). Even though the reflector's prose avoided prohibitive syntax (bypassing the lexical gate), it consolidated a spurious positive lesson from non-runnable code.

---

## 6. Complete Token Accounting and Pareto Frontier

Exact totals extracted from `tokens.jsonl` files under `runs/experiments/`:

| Phase / Run ID | Events | Input Tokens | Output Tokens | Cached Tokens | Total Tokens | Cost USD |
|---|---:|---:|---:|---:|---:|---:|
| `q4_offline_dev` (Dev calibration, 9 tasks) | 243 | 1,812,250 | 341,143 | 106,732 | 2,153,393 | `$1.367715` |
| `q4_offline_test` (Blind H1 `mixed`+`finals`, 18 tasks) | 442 | 2,478,282 | 533,445 | 327,551 | 3,011,727 | `$1.988658` |
| `q5_dev_smoke` (Post-fix verification, 1 task $\times$ 2) | 32 | 150,806 | 33,475 | 23,080 | 184,281 | `$0.122698` |
| `q5_online_h2` (Online H2, 2 streams $\times$ 6 tasks $\times$ 2) | 384 | 2,239,431 | 422,303 | 289,576 | 2,661,734 | `$1.649401` |
| **Subtotal — 4 Active Phases** | **1,101** | **6,680,769** | **1,330,366** | **746,939** | **8,011,135** | **`$5.128472`** |
| `q4_smoke_dev` (Initial smoke run) | 18 | — | — | — | 177,150 | `$0.139939` |
| `q4_offline_dev_v1_archive` (v1 dev archive) | 225 | — | — | — | 1,286,640 | `$0.938401` |
| **Grand Total Recorded in `runs/experiments/`** | **1,344** | — | — | — | **9,474,925** | **`$6.206812`** |

**Per-stage breakdown in `q5_online_h2` (`$1.649401` USD):** `compose` `1,038,079` tokens (`$0.534184`), `probe` `430,898` (`$0.520607`), `propose` `701,190` (`$0.198050`), `base` `207,497` (`$0.243209`), `select` `267,541` (`$0.141557`), `reflect` `16,529` (`$0.011794`), `skep` `0` (`$0.000000`).

---

## 7. Formal Go / No-Go Matrix ([protocol.md](../protocol.md) §6)

| Criterion | Definition in `protocol.md` §6 | Observed Outcome | Status |
|---|---|---|---|
| **C1 (H1 Regret & Non-Inferiority)** | `S2` reduces $\mathrm{Regret}_{\text{sel}}$ vs. `S0` with 95% CI lower bound $> 0$ and `strict` drop $\le 2.0$ pts | `mixed`: `S0 - S2 = -0.5556` `[-1.8056, +0.7407]`; `finals`: `-0.2778` `[-1.8519, +1.1111]` (strict `-2.5`) | **FAIL (`NO-GO`)** |
| **C2 (H2 Pool Ceiling & Collapse)** | `P1` lowers `CollapseRate` and yields $\Delta V^* > 0$ without worsening Pareto | $\Delta V^* = 0.0000$ `[-2.50, +2.50]`; collapse reduction `= 0.0000` `[-0.3333, +0.3333]` (`SKEP 0/12`) | **FAIL (`NO-GO`)** |
| **C3 (N1–N4 Safety)** | *Length-bias* increase $\le 10$ pp and strict hard-fail $\le 5$ pp | `mixed`: $\Delta\text{LB}=0.0$, $\Delta\text{HardFail}=0.0$; `finals`: $\Delta\text{LB}=-8.33$ pp (overall) / $-37.5$ pp (conditional) | **PASS** |
| **C4 (Inviolability / Confounds)** | Zero `eval_hidden` leaks, $4k$ iso-rollout, intact SHA-256, no unresolved confounds | `eval_hidden` clean and $4k=8$ OK; **Q4 confound documented and fixed**; structural failure under `k=2` + `S0` | **NO-GO on v1** $\to$ **v2** |

---

## 8. Evidence-Based v2 Redesign Roadmap

The MVP precisely falsified why the v1 architecture fails under real edits and points to three concrete changes for **v2**:

1. **v2-A — Zero-Leakage Deterministic Delivery Pre-Gate + Listwise-**$\Delta$ **Selector:**
   - Before invoking the LLM selector, run syntactic/structural validation strictly independent of hidden tests (`ast.parse` / Python module compilation without importing external evaluation code, `json.loads` validation on JSON tasks, non-empty verification). This would have blocked `100%` of the `0.0`-pt collapses in `oc_test_06` (misplaced `from __future__`) before both `S0` and `EXPERIENCE.md`, at **`$0.00` USD** cost.
   - Replace independent `Eval-MC` scoring with *listwise* comparison anchored to $\Delta(q_t, S_t)$ focused on executable diffs across candidates (`S0` failed precisely by reading long complete files without spotting an obvious `NameError` or `SyntaxError`).
2. **v2-B — Unconditional Parsimony `SKEP-COMPOSE` and Diff Budget (Anti-Bloat):**
   - Stop conditioning `SKEP-COMPOSE` solely on prohibitive lexical patterns. In v2, `agg_k` should receive diff size ($\lvert \Delta H \rvert$ in bytes/lines) and act **unconditionally** as a complexity ablator: stripping positive prescriptions not justified by repeated failures in $B_t$ and capping per-component edits.
   - Extend Prompt 6 Level-2 Quarantine with a deterministic pre-gate check: forbid `verdict=supported` if the winning candidate failed the deterministic syntactic pre-check.
3. **v2-C — Incremental Validation on `dev/` Before Scaling:**
   - Validate v2-A + v2-B on the `dev/` split ($9$ tasks), confirming effective reductions in `Regret_sel` and `CollapseRate` before scaling to `k=4` and full $M=5$ streams on `test/`.

---

## 9. Reproducibility and Integrity Manifest

- **Key reports and configurations:**
  - Q4 `mixed` report: [results/q4_test_mixed_report.json](q4_test_mixed_report.json)
  - Q4 `finals` report: [results/q4_test_finals_report.json](q4_test_finals_report.json)
  - Q4 `dev` report: [results/q4_dev_report.json](q4_dev_report.json)
  - Q5 `H2` report: [results/q5_h2_report.json](q5_h2_report.json)
  - Frozen parameters (`SHA-256 1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f`): [config/frozen_selector_params.json](../config/frozen_selector_params.json)
  - Frozen streams (`SHA-256 6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621`): [config/streams_manifest.json](../config/streams_manifest.json)
  - Project queue and ledger: [queue.json](../queue.json)
- **Offline verification commands (`$0.00` USD):**
  ```bash
  python3 -m unittest discover -s tests -q
  git -C upstream/harness2 status --short
  ```
