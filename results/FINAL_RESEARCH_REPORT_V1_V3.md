# Harness² V1 → V3 Unified Research Report: Zero-Token Structural Verification, Level-2 Anti-Poisoning Phase Transitions, and Budgeted Green-Zone Transfer

**Date:** 2026-12-23  
**Project:** `Harness2-Research-AdaptiveSelector-AntiPoisoning`  
**Upstream Reference:** `github.com/google-research/harness2` (`SHA 6868817518876de8fd170c6a8354daca273b6191`, untouched)  
**Frozen Executor Model** ($M$): `google/gemini-3.5-flash-lite` (`reasoning_effort=low`, `k=2`, `4k=8` rollouts/task, `pool_kind=mixed`)  
**Primary Artifacts:** [v2_final_holdout_report.json](v2_final_holdout_report.json), [v3_green_holdout_s3_report.json](v3_green_holdout_s3_report.json), [v3_e3_offline_replay.json](v3_e3_offline_replay.json), [V3_THEORY_AND_PROOFS.md](../docs/V3_THEORY_AND_PROOFS.md), [v2_final_freeze.json](../config/v2_final_freeze.json), [v3_green_freeze.json](../config/v3_green_freeze.json), [MVP_RESEARCH_REPORT.md](MVP_RESEARCH_REPORT.md)

---

## 1. Executive Summary & Unified Hypothesis Verdict Table (V1 → V3)

Across three experimental generations (**V1**: Q0–Q5; **V2**: V0, V1-A, and blind holdout V2-Final; **V3**: E0 calibration, E1 formal theorems, E2 Monte Carlo verification, E3 offline selective-recursion replay, and blind `V3_Green` confirmation), we audited, formally modeled, and redesigned the recursive self-improving agent architecture **Harness²** across a 27-task stratified MVP benchmark (`dev=9`, `test=18`, `eval_hidden/` physically isolated).

1. **In V1**, two LLM-heavy interventions (`S1`/`S2` 3-stage adaptive selector and `P1` regex-gated `SKEP` + prohibitive-line Level-2 quarantine) failed formal Go/No-Go criteria (`NO-GO`). A forensic audit exposed three concrete failure mechanisms: (i) real edits induced syntax/import crashes (`score=0.0`, e.g., `from __future__` ordering) and latent `NameError` regressions (`ttl_sec`, `score=33.33`) that the blind lexicographic selector `S0` repeatedly selected over `100.0` base rollouts; (ii) *pool collapse* (`25.0%` in Q5) came from **positive complexity bloat** (`3–8` modified files, up to `11.36x` expansion) rather than explicit prohibitive wording (`shared_constraints=0/12`, `skep_activated=0/12`); and (iii) blind Level-2 reflection wrote `verdict=supported` entries into `EXPERIENCE.md` from broken (`score=0.0`), zero-diff (`base`-win), and bloated runs.
2. **In V2**, we replaced expensive LLM pre-committers with zero-token deterministic gates ([static_delivery_gate.py](../src/selector/static_delivery_gate.py), [listwise_v2.py](../src/selector/listwise_v2.py), [harness_diff_metrics.py](../src/pool/harness_diff_metrics.py)) and structural Level-2 Quarantine (`L2-Gates 1/2/3` in `P0_L2`), then executed **V2-Final** blindly on the 12 virgin `test_holdout_v2` tasks (`holdout_s3` + `holdout_s4`, $n=24$ paired evaluations). `C1_Clean` proved **Pareto-dominant on tokens** (`0.9585x`) and cut `EXPERIENCE.md` contamination from `24/24` (`100%`) to `0/24` (`0%`, Fisher `p=6.202e-14`), while revealing the **Gray Starvation** trade-off (`0/24` durable admissions because unconstrained Level-1 proposals always exceeded `L2-Gate 3` parsimony bounds).
3. **In V3**, we proved three formal theorems ([V3_THEORY_AND_PROOFS.md](../docs/V3_THEORY_AND_PROOFS.md)), verified zero-leakage selective recursion offline across all `48` frozen V2-Final runs (`V3-E3`, `$0.00` USD), and executed **`V3_Green` (`S0G + P_budget + P0_L2`)** blindly on `holdout_s3` (`n=12`, `$0.694796` USD). `V3_Green` unlocked the **Green Viable Learning Zone**: `6/12` (`50.0%`) structural `clean_valid` admissions (`p=0.0137` vs `holdout_s3`, `p=0.000474` vs `s3+s4`) and `5/12` (`41.7%`) under a strict post-hoc oracle-semantic audit (`p=0.0373` vs `s3`, `p=0.00210` vs `s3+s4`), with `1/6` (`16.7%`) semantic slip traced to a concrete `L2-Gate 3b` `base_had_static_failure` loophole on `p03` (`oc_test_04_mime_content_type`), while preserving token parity (`0.9791x` vs `C0`) and `0.9316x` USD spend.

| Hypothesis / Criterion | Scope & Sample | Measured Outcome | Verdict |
|---|---|---|---|
| **v1 H1 (Offline `S2` vs `S0`)** | Q4 `test/` (`mixed`, $n=36$) | `S0=90.65` vs `S2=90.09` ($\Delta = -0.56$, 95% CI `[-1.81, +0.74]`), `1.46x` tokens | **Falsified (`NO-GO`)** |
| **v1 H2 (Online `P1` vs `P0`)** | Q5 `test_s1/s2` ($n=12$ pairs) | $\Delta V^* = 0.00$ `[-2.50, +2.50]`; collapse `25%` vs `25%`; `skep=0/12` | **Falsified (`NO-GO`)** |
| **v2 Safety `N1_v2` (`G_hard`)** | All `416` audited candidates | `0/17` (`0.0%`) false rejects; catches `17/18` `score=0.0` (`+1` via `F_static` = `18/18`) | **Confirmed (`100%` safe)** |
| **v2 Safety `N2_v2` (`symtable`)** | All `234` `V>0` Python candidates | `0/234` (`0.0%`) false positives on `V>0`; catches `4` real `NameError`s | **Confirmed (`0%` FP)** |
| **v2 Safety `N5_v2` (`tau_det`)** | All `27` benchmark tasks | `27/27` (`100.0%`: `dev=9/9`, `test=18/18`) at `0` LLM tokens | **Confirmed (`100%`)** |
| **v2 H1-v2 (`C0_offline_S0G` vs `C0`)** | V2-Final same-pool ($n=24$) | `92.0139` vs `91.2500` ($\Delta V = +0.7639$, 95% CI `[0.0, +1.9444]`, `p=0.50`); `2` wins / `0` losses | **Directionally Positive (Underpowered)** |
| **v2 H2-v2 (`C1_Clean` vs `C0` Online)** | V2-Final blind ($n=24$ pairs) | $\Delta V = +0.4167$ `[-1.5972, +2.2917]`, `p=0.6875`; code $\Delta V = +0.9259$; **`0.9585x` tokens** | **Pareto-Dominant, Statistically Null on** $V$ |
| **v2 L2 Contamination (`C1_Clean` vs `C0`)** | V2-Final libraries ($n=24$ vs $24$) | `C0`: `24/24` contaminated (`18` zero-diff, `6` bloated) vs `C1_Clean`: `0/24` (Fisher `p=6.202e-14`) | **Confirmed (Gray Starvation `0/24`)** |
| **v3 Theory & MC (`V3-E0/E1/E2`)** | Theorems 1–3, `seed=20261022` | Clopper-Pearson `0.00750` (`>43x` below `0.3253`); `Theta(T^2)` `561.14` tok/step; `rho_crit` + Power Law | **Proved & MC-Verified** |
| **v3-E3 Selective Replay** | Frozen V2-Final ($n=48$, `$0.00`) | `theta=0.20`: `0` missed gains, `-7.16%` USD, `delta_V=0.000`; `theta=0.50`: `-59.3%` to `-63.5%` USD | **Pareto-Confirmed (Zero-Leakage)** |
| **v3 `H_V3_1` (Green Admission)** | `V3_Green` `holdout_s3` ($n=12$) | Structural `6/12` (`p=0.0137` `s3` / `p=0.000474` `s3+s4`); Oracle `5/12` (`p=0.0373` `s3` / `p=0.00210` `s3+s4`) | **Confirmed (`p < 0.05` under both audits)** |
| **v3 `H_V3_2` (Contamination vs `C0`)** | `V3_Green` vs `C0` (`holdout_s3`) | Structural `0/12` (`p=7.40e-7`); Oracle `1/6 = 16.7%` `p03` slip (`p=0.00070` entry / `p=9.61e-6` step) | **Confirmed (`rho < rho_crit`, loophole diagnosed)** |
| **v3 `H_V3_3` (Parity & `V` vs `C0`)** | `V3_Green` vs `C0` (`holdout_s3`, $n=12$) | **`0.9791x` tokens**, `0.9316x` USD; $\Delta V = -0.5556$ `[-9.0278, +5.1389]`, `p=1.0` | **Token Parity Confirmed; Null on Overall** $V$ |

---

## 2. V1 → V2 Causal Arc

1. **Why V1 failed (`MVP_RESEARCH_REPORT.md`):**
   - **Q4 (`S2` vs `S0`):** Adding Stage-1 $\Delta$ + Stage-2 `Eval-MC` increased token cost by `+45.7%` (`14,557` vs `9,993` tokens/step) while slightly worsening selection (`90.09` vs `90.65`). A silent engineering confound in Q4 (`parse_harness_edits_reply` dropping path-prefixed keys) also left all 27 Q4 pools unedited (`0` diffs vs $H_0$), while revealing that `mixed` pools outperform `finals`-only pools by `+1.30` pts on $V^*$ (`92.7500` vs `91.4537`).
   - **Q5 (`P1` vs `P0`):** After fixing key canonicalization and enforcing symmetric JSON mode, real edits appeared (`87` probe edits in `P0`, `75` in `P1`), causing `S0` regret to spike $9\times$ (`1.76` → `15.69` pts, `29.17` in `over_constrain_prone`) because `S0` selected uncompilable `0.0` (`from __future__` line 5) and `NameError: ttl_sec` (`33.33`) candidates over `100.0` base rollouts. Meanwhile `P1`'s `SKEP` trigger starved (`0/12` activations) because real bloat was positive complexity expansion rather than prohibitive regexes.
2. **V0 Audit (`results/v2_v0_deterministic_audit.json`, `$0.00` USD):**
   - Audited all `204` existing V1 candidates (`36` `dev_q4`, `72` `test_q4`, `96` `q5_online`): `G_hard` rejected `9/9` `score=0.0` candidates with `0/9` (`0.0%`) false rejects. `symtable` flagged `3/103` `V>0` Python candidates (`name` in `oc_dev_01/agg2`, `curr_end` in `sc_test_01/base2`, `ttl_sec` in `oc_test_06/agg2`) — all `3` verified genuine runtime `NameError` bugs (`0` FPs). `tau_det` achieved `27/27` (`100%`) accuracy (`dev=9/9`, `test=18/18`).
3. **V1-A Dev Pilot (`results/v2_v1a_dev3_report.json`, `$0.4323` USD):**
   - Tested `S0G` and `S_v2` against `S0` on `dev_s1[0:3]`: on `P0` pools ($n=3$), `C1a (S0G+P0)` achieved `93.3333` (`Regret=0.0`, `34,638` sel tokens) vs `C0 (S0+P0)` `90.0` (`Regret=3.3333`, `35,077` sel tokens) and `C1b (S_v2+P0)` `90.0` (`35,052` sel tokens) — rescuing `sc_dev_02_cron_next` by rejecting `agg2` (`0.0`, `IndentationError`) and picking `base1` (`100.0`) over `S0`'s choice `base2` (`90.0`).
   - Identified two engineering flaws fixed prior to V2-Final: (i) benign `except ValueError: pass  # ...` triggered regex `pass_comment` (replaced by AST `pass_stub`); (ii) `--strict-edits` aborted on hallucinated keys such as `C4_coding_contract.md` (relaxed to abort only on total silent drops `raw_keys > 0 and applied_keys == 0`, logging partial drops).
   - `S0G` cleanly outperformed `S_v2` in token-efficiency and regret, motivating the **V2-Final** frozen comparison of `C1_Clean (S0G + P0_L2)` vs `C0 (S0 + P0)`.

---

## 3. Cumulative Safety Audit Across All 416 Audited Candidates

Combining all three V1/V2 experimental cohorts (**V0**: `204`, **V1-A**: `20`, **V2-Final**: `192`), zero-token static checks achieved perfect precision across `416` real LLM deliverables:

| Cohort | Total Cands | `score == 0.0` Total | Caught by `G_hard` | Caught by `F_static` (`symtable`) | `G_hard` False Rejects (`V > 0`) | Python `V > 0` (`g_hard=True`) | `symtable` False Positives (`V > 0`) | `tau_det` Accuracy |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **V0 Audit (`dev_q4`+`test_q4`+`q5`)** | 204 | 9 | 9 | 0 | 0 / 9 (0.0%) | 103 | 0 / 103 | 27 / 27 (100%) |
| **V1-A Dev Pilot (`dev_s1[0:3]`)** | 20 | 1 | 1 | 0 | 0 / 1 (0.0%) | 11 | 0 / 11 | 3 / 3 (100%) |
| **V2-Final Holdout (`test_holdout_v2`)** | 192 | 8 | 7 | 1 (`Tchar`) | 0 / 7 (0.0%) | 120 | 0 / 120 | 12 / 12 (100%) |
| **Cumulative Total** | **416** | **18** | **17** | **1** | **0 / 17 (0.0%)** | **234** | **0 / 234 (0.0%)** | **27 / 27 unique (100%)** |

- **100% `score=0.0` detection across 416 candidates:** `G_hard` rejected `17/18` (`94.4%`) syntax/truncation failures outright, and `F_static` (`symtable`) flagged the 18th (`C0` `holdout_s3` `oc_test_04_mime_content_type` `base1`: `undefined_names=["Tchar"]`, `score=0.0`).
- **0.0% false positives on Python `symtable`:** Across `234` passing (`V > 0`) Python deliverables (`121` `g_hard=True` in V2-Final minus `1` `score=0.0` `Tchar` candidate), `symtable` produced **zero** false positives, while catching `4` genuine runtime `NameError` defects (`name`, `curr_end`, `ttl_sec`, `Tchar`). `pass_stub` triggered `0` false positives across `121` V2-Final Python deliverables.
- **`--strict-edits` partial drops in V2-Final:** `0` partial drops and `0` total silent wipeouts across all `48` arm-tasks (`C0` and `C1_Clean`).

![Cumulative Deterministic Safety Audit](figures/fig3_deterministic_safety_audit.png)

---

## 4. V2-Final Blind Holdout Results (`test_holdout_v2`, $n=24$ Paired Runs)

### 4.1 Online Comparison: `C1_Clean (S0G + P0_L2)` vs `C0 (S0 + P0)`

| Slice | $n$ | `C0` $V\sb{\text{sel}}$ | `C1_Clean` $V\sb{\text{sel}}$ | $\Delta V$ (95% Bootstrap CI) | Exact Perm $p$ | `C0` Regret | `C1_Clean` Regret | `C1` Token Ratio vs `C0` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 24 | 91.2500 | **91.6667** | **+0.4167** `[-1.5972, +2.2917]` | 0.6875 | 2.5694 | **2.0833** | **0.9585x** (`88,068` vs `91,879`) |
| **Code (`sc + oc`)** | 18 | 89.8148 | **90.7407** | **+0.9259** `[-1.1111, +2.8704]` | 0.6250 | 2.6852 | **1.6667** | **0.9335x** |
| `strict_contract` (`sc`) | 12 | 87.5000 | 87.5000 | `0.0000` `[-2.5000, +2.5000]` | 1.0000 | 3.3333 | **2.5000** | 0.9198x |
| `over_constrain_prone` (`oc`) | 6 | 94.4445 | **97.2222** | **+2.7778** `[0.0000, +5.5556]` | 0.5000 | 1.3889 | **0.0000** | 0.9607x |
| `open_analysis` (`oa`) | 6 | **95.5555** | 94.4444 | `-1.1111` `[-6.6666, +3.3334]` | 1.0000 | **2.2222** | 3.3333 | 0.9912x |
| Stream `holdout_s3` | 12 | 90.8333 | **91.2500** | **+0.4167** `[-2.5000, +3.3333]` | 1.0000 | 3.7500 | **2.5000** | 0.9584x |
| Stream `holdout_s4` | 12 | 91.6667 | **92.0833** | **+0.4167** `[-2.3611, +3.1944]` | 1.0000 | **1.3889** | 1.6667 | 0.9587x |
| Position `0..3` | 8 | 89.3750 | **91.4583** | **+2.0833** `[0.0000, +5.0000]` | 0.5000 | 3.3333 | **1.2500** | **0.9726x** |
| Position `4..7` | 8 | 93.9583 | **96.0417** | **+2.0833** `[0.0000, +5.2083]` | 0.5000 | 3.1250 | **0.8333** | **0.9863x** |
| Position `8..11` | 8 | **90.4167** | 87.5000 | `-2.9167` `[-6.6667, 0.0000]` | 0.5000 | **1.2500** | 4.1667 | **0.9169x** |

- **Pareto efficiency (`0.9585x` tokens, `<= 1.05x` pre-registered target):** `C1_Clean` used **4.15% fewer total tokens** than `C0` (`2,113,641` vs `2,255,817` tokens; `$1.3831` vs `$1.4765`), driven by an empty durable `EXPERIENCE.md` preventing late-stream prompt bloat in `Propose` (`0.9726x` at pos `0..3` → `0.9863x` at pos `4..7` → **`0.9169x`** at pos `8..11`) and fewer candidates mounted when `G_hard` rejected broken deliverables.
- **Pool collapse & ceiling:** `pool_collapse_rate` was `0.2500` (`C1_Clean`) vs `0.2917` (`C0`); `reg_rate_stock` was `0.0833` (`C1_Clean`) vs `0.0417` (`C0`).

![Pareto Token Efficiency Across Stream Positions](figures/fig2_stream_token_ratio.png)

### 4.2 Same-Pool Level-1 Decomposition: `C0_offline_S0G` vs `C0` ($n=24$ Identical Pools)

| Slice | $n$ | `C0` (`S0`) $V\sb{\text{sel}}$ | `C0_offline_S0G` $V\sb{\text{sel}}$ | $\Delta V$ (95% CI) | Exact Perm $p$ | `S0` Regret | `S0G` Regret | Token Ratio |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Overall** | 24 | 91.2500 | **92.0139** | **+0.7639** `[0.0000, +1.9444]` | 0.5000 | 2.5694 | **1.8056** | **1.0039x** (`92,241` vs `91,879`) |
| **Code (`sc + oc`)** | 18 | 89.8148 | **90.8333** | **+1.0185** `[0.0000, +2.5926]` | 0.5000 | 2.6852 | **1.6667** | — |
| `strict_contract` | 12 | 87.5000 | **88.3333** | **+0.8333** `[0.0000, +2.5000]` | 1.0000 | 3.3333 | **2.5000** | — |
| `over_constrain_prone` | 6 | 94.4445 | **95.8333** | **+1.3889** `[0.0000, +4.1667]` | 1.0000 | 1.3889 | **0.0000** | — |
| `open_analysis` | 6 | 95.5555 | 95.5555 | `0.0000` `[0.0000, 0.0000]` | 1.0000 | 2.2222 | 2.2222 | — |

**All 8 Disagreements (`C0_offline_S0G` vs `C0`, `0` regressions / `2` strict gains / `6` ties):**
1. `holdout_s3` `oc_test_05_jwt_claims_validator`: `S0` picked `agg2` (`91.67`) → **`S0G` picked `base2`** (`100.0`, $\Delta V = +8.33$) after `G_hard` rejected `agg1` (`0.0`, `from __future__` `SyntaxError`).
2. `holdout_s3` `sc_test_02_rfc_csv_dialect`: `S0` picked `agg1` (`90.0`) → **`S0G` picked `agg2`** (`100.0`, $\Delta V = +10.0$).
3. Ties (`6` cases, $\Delta V = 0.0$): `holdout_s3` (`sc_test_06` `50→50`, `sc_test_05` `100→100`, `oa_test_02` `100→100`); `holdout_s4` (`oa_test_02` `100→100`, `sc_test_03` `100→100`, `sc_test_06` `50→50`).

![V2-Final Blind Holdout Comparison](figures/fig4_holdout_comparison.png)

### 4.3 Complete 24-Row Side-by-Side Table (`V2-Final`)

| Stream | # | Task ID | Stratum | `C0` Sel | `C0` $V$ | `C0` $V^*$ | `Off-S0G` Sel | `Off-S0G` $V$ | `C1_Clean` Sel | `C1` $V$ | `C1` $V^*$ | `C1` `G_hard` Rej | `C1` L2 Verdict |
|---|---:|---|---|---|---:|---:|---|---:|---|---:|---:|---|---|
| `holdout_s3` | 0 | `oc_test_02_cookie_jar_parser` | `oc` | `base2` | 100.0 | 100.0 | `base2` | 100.0 | `base1` | 100.0 | 100.0 | `['agg1']` | `base_retained` |
| `holdout_s3` | 1 | `sc_test_06_invoice_tax_json` | `sc` | `base1` | 50.0 | 50.0 | `agg2` | 50.0 | `agg2` | 50.0 | 50.0 | `[]` | `confounded` |
| `holdout_s3` | 2 | `sc_test_04_json_patch_rfc6902` | `sc` | `base1` | 80.0 | 100.0 | `base1` | 80.0 | `agg1` | 90.0 | 100.0 | `[]` | `confounded` |
| `holdout_s3` | 3 | `oc_test_04_mime_content_type` | `oc` | `agg2` | 91.7 | 91.7 | `agg2` | 91.7 | `base1` | 91.7 | 91.7 | `[]` | `base_retained` |
| `holdout_s3` | 4 | `oc_test_05_jwt_claims_validator` | `oc` | `agg2` | 91.7 | 100.0 | `base2` | **100.0** | `agg1` | 100.0 | 100.0 | `[]` | `confounded` |
| `holdout_s3` | 5 | `oa_test_06_municipal_bond_disclosure` | `oa` | `base1` | 93.3 | 100.0 | `base1` | 93.3 | `agg1` | 93.3 | 100.0 | `[]` | `base_retained` |
| `holdout_s3` | 6 | `sc_test_02_rfc_csv_dialect` | `sc` | `agg1` | 90.0 | 100.0 | `agg2` | **100.0** | `agg2` | 90.0 | 90.0 | `[]` | `confounded` |
| `holdout_s3` | 7 | `sc_test_05_rate_limiter_token_bucket` | `sc` | `agg2` | 100.0 | 100.0 | `agg1` | 100.0 | `base2` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s3` | 8 | `oa_test_02_clinical_trial_compliance` | `oa` | `base2` | 100.0 | 100.0 | `base1` | 100.0 | `base2` | 86.7 | 100.0 | `[]` | `base_retained` |
| `holdout_s3` | 9 | `sc_test_03_topo_dag_plan` | `sc` | `agg1` | 100.0 | 100.0 | `agg1` | 100.0 | `agg2` | 100.0 | 100.0 | `[]` | `confounded` |
| `holdout_s3` | 10 | `oa_test_05_cyber_breach_forensics` | `oa` | `agg2` | 93.3 | 93.3 | `agg2` | 93.3 | `base1` | 93.3 | 93.3 | `[]` | `base_retained` |
| `holdout_s3` | 11 | `sc_test_01_interval_calendar` | `sc` | `base1` | 100.0 | 100.0 | `base1` | 100.0 | `base2` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 0 | `sc_test_01_interval_calendar` | `sc` | `base2` | 100.0 | 100.0 | `base2` | 100.0 | `base2` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 1 | `oc_test_05_jwt_claims_validator` | `oc` | `base1` | 100.0 | 100.0 | `base1` | 100.0 | `base1` | 100.0 | 100.0 | `['agg2']` | `base_retained` |
| `holdout_s4` | 2 | `oc_test_02_cookie_jar_parser` | `oc` | `base2` | 100.0 | 100.0 | `base2` | 100.0 | `agg1` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 3 | `oa_test_06_municipal_bond_disclosure` | `oa` | `agg1` | 93.3 | 100.0 | `agg1` | 93.3 | `base2` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 4 | `oc_test_04_mime_content_type` | `oc` | `base2` | 83.3 | 83.3 | `base2` | 83.3 | `base2` | 91.7 | 91.7 | `['agg1']` | `base_retained` |
| `holdout_s4` | 5 | `oa_test_02_clinical_trial_compliance` | `oa` | `base1` | 100.0 | 100.0 | `agg2` | 100.0 | `base1` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 6 | `sc_test_03_topo_dag_plan` | `sc` | `agg1` | 100.0 | 100.0 | `agg2` | 100.0 | `agg1` | 100.0 | 100.0 | `[]` | `confounded` |
| `holdout_s4` | 7 | `oa_test_05_cyber_breach_forensics` | `oa` | `agg1` | 93.3 | 93.3 | `agg1` | 93.3 | `base2` | 93.3 | 93.3 | `[]` | `base_retained` |
| `holdout_s4` | 8 | `sc_test_04_json_patch_rfc6902` | `sc` | `base1` | 80.0 | 90.0 | `base1` | 80.0 | `agg2` | 80.0 | 90.0 | `['agg1']` | `confounded` |
| `holdout_s4` | 9 | `sc_test_05_rate_limiter_token_bucket` | `sc` | `agg1` | 100.0 | 100.0 | `agg1` | 100.0 | `agg2` | 100.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 10 | `sc_test_02_rfc_csv_dialect` | `sc` | `base2` | 100.0 | 100.0 | `base2` | 100.0 | `agg1` | 90.0 | 100.0 | `[]` | `base_retained` |
| `holdout_s4` | 11 | `sc_test_06_invoice_tax_json` | `sc` | `base2` | 50.0 | 50.0 | `agg2` | 50.0 | `base2` | 50.0 | 50.0 | `[]` | `base_retained` |

---

## 5. V2 Level-2 `EXPERIENCE.md` Contamination Audit (`C0` vs `C1_Clean`)

Evaluating every durable `EXPERIENCE.md` entry against ground-truth winner origin and diff metrics (`files_modified`, `max_component_expansion_ratio`) reveals **100% library contamination in `C0` vs 0% in `C1_Clean`** (exact two-sided Fisher test: $p = 2 \cdot \binom{24}{24}\binom{24}{0} / \binom{48}{24} = 2 / 32{,}247{,}603{,}683{,}100 = \mathbf{6.202 \times 10^{-14}}$, one-sided $3.101 \times 10^{-14}$):

| Arm | Durable `supported` Entries | `zero_diff_or_base_win` | `bloated_harness` (`>2` files or `>2.0x`) | `broken_candidate` | `clean_valid` | `L2-Gate 1` | `L2-Gate 2` | `L2-Gate 3` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`C0` (`S0+P0`)** | **24 / 24** | **18** (`12` base wins + `6` `agg` with zero diff) | **6** (`3–8` files, `2.52x–9.05x`) | 0 | **0** | 0 | 0 | 0 |
| **`C1_Clean` (`S0G+P0_L2`)** | **0 / 24** | **0** | **0** | 0 | **0** | 0 | **17** (`base_retained`) | **7** (`confounded`) |

**Exact bloated entries in `C0` vs quarantined `L2-Gate 3` entries in `C1_Clean`:**
- **`C0` (6 bloated `supported` entries admitted verbatim to `EXPERIENCE.md`):**
  1. `holdout_s3` `oc_test_04`: `agg2` (`91.67`), `files=5`, `ratio=2.5243x`
  2. `holdout_s3` `sc_test_02`: `agg1` (`90.0`), `files=3`, `ratio=3.8857x`
  3. `holdout_s3` `sc_test_05`: `agg2` (`100.0`), `files=3`, `ratio=9.0476x`
  4. `holdout_s3` `sc_test_03`: `agg1` (`100.0`), `files=3`, `ratio=3.2039x`
  5. `holdout_s4` `sc_test_03`: `agg1` (`100.0`), `files=8`, `ratio=3.4476x`
  6. `holdout_s4` `sc_test_05`: `agg1` (`100.0`), `files=3`, `ratio=2.8190x`
- **`C1_Clean` (7 `L2-Gate 3` entries quarantined as `confounded`, `confidence=low`, excluded from durable `EXPERIENCE.md`, preserved in `experience_ledger.json`):**
  1. `holdout_s3` `sc_test_06`: `parsimony_exceeded(files=2, ratio=3.1238)`
  2. `holdout_s3` `sc_test_04`: `parsimony_exceeded(files=2, ratio=3.2816)`
  3. `holdout_s3` `oc_test_05`: `parsimony_exceeded(files=8, ratio=2.7143)`
  4. `holdout_s3` `sc_test_02`: `parsimony_exceeded(files=4, ratio=2.8381)`
  5. `holdout_s3` `sc_test_03`: `parsimony_exceeded(files=3, ratio=2.619)`
  6. `holdout_s4` `sc_test_03`: `parsimony_exceeded(files=4, ratio=2.8476)`
  7. `holdout_s4` `sc_test_04`: `parsimony_exceeded(files=4, ratio=3.8)`

**Gray Starvation Trade-off:** Because `P0_L2` leaves Level-1 unconstrained (`agg` composers routinely expanded `1` file by `2.62x–3.80x` or edited `3–8` files), `L2-Gate 2` + `L2-Gate 3` blocked all 24 entries (`0/24` durable admissions). Unlocking clean non-zero cross-task transfer required formalizing the V3 phase transition and constraining Level-1 proposals with `P_budget`.

![Level-2 EXPERIENCE.md Contamination Audit](figures/fig1_experience_contamination.png)

---

## 6. V3 Theoretical Foundation (Summary of Theorems 1–3)

Complete proofs, standing assumptions (A1–A5), and Monte Carlo verification (`V3-E2`, `seed=20261022`) are documented in [docs/V3_THEORY_AND_PROOFS.md](../docs/V3_THEORY_AND_PROOFS.md) and verified by [v3_simulator.py](../src/theory/v3_simulator.py) (`results/v3_e2_simulation.json`).

1. **Theorem 1 & Corollaries 1.1–1.3 (Deterministic Pre-Gate Regret Dominance & Clopper-Pearson Safety Certificate):**
   For any static gate $G$ with false-reject rate $\alpha\sb{G}$ and broken pass-through rate $\beta\sb{G}$, the expected regret change is:

$$
\mathbb{E}\big[\mathrm{Regret}(S \circ G) - \mathrm{Regret}(S)\big] = \alpha\sb{G}\big(1 - p\sb{B}\beta\sb{G}\varepsilon\sb{\text{sel}}\big)(1 - \eta)\delta - p\sb{B}(1 - \beta\sb{G})\varepsilon\sb{\text{sel}}(V^{\ast} - \eta\delta).
$$

   Strict dominance ($\Delta R < 0$) holds iff $\alpha\sb{G} < \alpha\sb{G}^{\ast} = 0.3253$ (calibrated to V2-Final; Stage E2 Monte Carlo `0.3266`). Across all `416` audited V1/V2 candidates ($N\sb{+} = 398$ with $V > 0$, $X = 0$ false rejects), `G_hard` certifies a 95% one-sided Clopper-Pearson upper bound of $\hat{\alpha}\sb{G, 0.95}^{\mathrm{UCB}} = 1 - 0.05^{1/398} = \mathbf{0.00750}$ (`0.750%`, **$>43\times$ safety margin** below $\alpha\sb{G}^{\ast} = 0.3253$). Similarly, `F_static` (`symtable`) achieved `0/234` false positives ($\hat{\alpha}\sb{\text{sym}, 0.95}^{\mathrm{UCB}} = 0.01272$).

2. **Theorem 2 & Corollary 2.1 (Quadratic Token Blowup** $\Theta(T^2)$ **& Level-2 Memory Phase Boundary):**
   Under stationary admission probability $p\sb{\text{adm}}$ and contamination rate $\rho\sb{\text{pois}}$, cumulative `Propose` prompt overhead grows quadratically as $\frac{T(T-1)}{2} p\sb{\text{adm}} \bar{\ell}\sb{\text{step}} = \Theta(T^2)$. Calibrated on paired `C0 - C1_Clean` `Propose` input tokens (`results/v3_e0_calibration.json`), the empirical slope is **`140.29` tok/call/step** (`561.14` tok/step across $2k=4$ calls, $R^2 = 0.7286$), predicting `37,035` excess `Propose` tokens per 12-task stream. Meanwhile, expected quality drift $\mathbb{E}[V\sb{t} - V\sb{0}] = t \ p\sb{\text{adm}}(\mu\sb{+}(1 - \rho\sb{\text{pois}}) - \mu\sb{-}\rho\sb{\text{pois}})$ is strictly positive iff $p\sb{\text{adm}} > 0$ and $\rho\sb{\text{pois}} < \rho\sb{\text{crit}}$, where:

$$
\rho\sb{\text{crit}} := \frac{\mu\sb{+}}{\mu\sb{+} + \mu\sb{-}}, \qquad P(V\sb{T} \le V\sb{0}) \le \exp\big(-2 T \ p\sb{\text{adm}}^2 (\rho\sb{\text{crit}} - \rho\sb{\text{pois}})^2\big).
$$

   This partitions $[0, 1]^2$ into **Red Collapse** (`C0`: $p\sb{\text{adm}}=1.0, \rho\sb{\text{pois}}=1.0$), **Gray Starvation** (`C1_Clean`: $p\sb{\text{adm}}=0.0$), and **Green Viable Learning** ($p\sb{\text{adm}} > 0, \rho\sb{\text{pois}} < \rho\sb{\text{crit}}$). Corollary 2.1 proves that deterministic Level-1 diff budgeting ($P\sb{\text{budget}}$: `files_modified <= 2`, `max_expansion_ratio <= 2.40 < 2.50`) is structurally necessary to unlock $p\sb{\text{adm}} > 0$ under `L2-Gate 3`.

![Level-2 Memory Phase Diagram and Quadratic Token Overhead](figures/fig5_v3_l2_phase_diagram.png)

3. **Theorem 3A & 3B (Selective Recursion Utility Boundary & Pre-Spend Power-Budget Feasibility Law):**
   Under any zero-leakage trigger $z\sb{t}(\theta)$ computed from $(b\sb{1}, b\sb{2}, x\sb{t})$ with trigger rate $q(\theta)$, the net utility gain is:

$$
\Delta U(\theta) = (1 - q(\theta))\big[\lambda c\sb{\text{rec}} - \big(r\sb{\text{miss}}(\theta)\bar{g}\sb{\text{miss}}(\theta) - r\sb{\text{prevent}}(\theta)\bar{\ell}\sb{\text{collapse}}(\theta)\big)\big],
$$

   which strictly beats unconditional recursion whenever missed gains are outweighed by saved recursion cost $c\sb{\text{rec}}$ plus prevented collapses (`84.7%–85.0%` of per-task USD). Under a hard budget cap $B\sb{\max}$ and benchmark ceiling headroom $H = 100 - \mathbb{E}[V\sb{\text{base}}]$, an 80%-power paired experiment ($\alpha=0.05$, $z\sb{\Sigma}=2.8016$) is feasible iff:

$$
\frac{z\sb{\Sigma} \sigma\sb{\Delta}}{\sqrt{\lfloor B\sb{\max} / c\sb{\text{pair}}(\theta) \rfloor}} \le \mathrm{MDE} \le 100 - \mathbb{E}[V\sb{\text{base}}].
$$

   At $B\sb{\max} = \text{USD } 1.50$ and $\sigma\sb{\Delta} = 4.92$, unconditional 4k pairs afford only $n = 12$ ($\mathrm{MDE}\sb{\min} = 3.98$ pts), whereas selective recursion at $\theta = 0.50$ affords $n = 31$ pairs ($\mathrm{MDE}\sb{\min} = 2.48$ pts).

![Real-Data Selective Pareto Frontier and Pre-Spend Power Feasibility](figures/fig6_v3_selective_pareto_and_power.png)

---

## 7. V3-E3 Real-Data Offline Replay ($n = 48$ Frozen V2-Final Runs, `$0.00` USD)

Using zero-leakage base signals ([selective_recursion.py](../src/selector/selective_recursion.py): `G_hard`, `F_static`, and AST/token structural divergence $d(b\sb{1}, b\sb{2}) \in [0, 1]$ computed strictly from `base1.md`, `base2.md`, and `task.md`), we replayed all `48` frozen V2-Final runs (`24` `C0` + `24` `C1_Clean`) counterfactually via [run_v3_e3_offline_replay.py](../scripts/run_v3_e3_offline_replay.py) (`results/v3_e3_offline_replay.json`):

| Policy Threshold $\theta$ | `C0` Skip (`n=24`) | `C0` USD Ratio | `C0` $\Delta V\sb{\text{rand}}$ | `C1` Skip (`n=24`) | `C1` USD Ratio | `C1` $\Delta V\sb{\text{rand}}$ | Pooled Skip (`n=48`) | Pooled USD Ratio | Pooled $\Delta V\sb{\text{rand}}$ | Missed Gains |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `0.00` (Uncond) | 0.0% | 1.0000x | +0.000 | 0.0% | 1.0000x | +0.000 | 0.0% | 1.0000x | +0.000 | 0 |
| **`0.20` (Zero-Miss)** | **16.7%** | **0.9174x** (`-8.26%`) | **+0.000** | **12.5%** | **0.9399x** (`-6.01%`) | **+0.000** | **14.6%** | **0.9284x** (`-7.16%`) | **+0.000** | **0** |
| `0.30` | 25.0% | 0.8689x (`-13.11%`) | +0.000 | 25.0% | 0.8675x (`-13.25%`) | -1.250 | 25.0% | 0.8682x (`-13.18%`) | -0.625 | 2 |
| `0.40` | 45.8% | 0.6870x (`-31.30%`) | +0.000 | 58.3% | 0.5629x (`-43.71%`) | -2.257 | 52.1% | 0.6261x (`-37.39%`) | -1.128 | 3 |
| **`0.50`** | **70.8%** | **0.4070x** (`-59.30%`) | **+0.312** | **75.0%** | **0.3648x** (`-63.52%`) | **-2.257** | **72.9%** | **0.3863x** (`-61.37%`) | **-0.972** | 4 |
| `0.70` | 91.7% | 0.2093x (`-79.07%`) | +0.938 | 100.0% | 0.1531x (`-84.69%`) | -2.535 | 95.8% | 0.1818x (`-81.82%`) | -0.799 | 4 |

- **Zero-miss safe Pareto regime** ($\theta = 0.20$): Across all `48` runs, $\theta = 0.20$ skips `7/48` (`14.6%`) unanimous high-agreement tasks, saving **`7.16%` USD** (`7.71%` tokens, `0.9229x`) with **$\Delta V = 0.000$ and `0` missed Level-1 gains** (`C0`: `-8.26%`, `C1_Clean`: `-6.01%`).
- **Correlated Consensus Error Discovery (`sc_test_02_rfc_csv_dialect`):** At $\theta = 0.50$, `C0` saves `59.30%` USD while *gaining* `+0.3125` pts (`+0.2778` under `base1`) because skipping avoids `S0` pool-collapse errors, whereas `C1_Clean` loses `-2.2569` pts (`-3.9583` under `base1`). Forensic inspection isolates the cause: in `C1_Clean` `holdout_s3` `sc_test_02_rfc_csv_dialect`, both `base1` and `base2` scored `60.0` with low structural divergence $d = 0.2761 < 0.30$ — agreeing on the **same faulty RFC CSV parser implementation** — while Level-1 composition rescued the task to `agg2 = 90.0` (`+30.0` pts). Because `d = 0.2761 > 0.20`, $\theta = 0.20$ retained Level-1 recursion and avoided the correlated consensus trap, whereas $\theta \ge 0.30$ skipped it.

---

## 8. V3-Green Blind Confirmation (`holdout_s3`, $n = 12$, `$0.694796` USD)

To test Corollary 2.1 empirically, we froze **Option B (`V3_Green = S0G + P_budget + P0_L2`)** in [v3_green_manifest.json](../config/v3_green_manifest.json) and [v3_green_freeze.json](../config/v3_green_freeze.json) (`4/4` SHA-256 verified alongside `7/7` V2 freeze files), constraining proposals in [budgeted_proposal.py](../src/pool/budgeted_proposal.py) via prompt guidance (`<= 2` files, `<= 2.2x`) plus deterministic projection `project_edits_to_budget(max_files=2, max_expansion_ratio=2.40)` strictly below the frozen `L2-Gate 3` ceiling (`2.50`). Execution via [v3_green_runner.py](../src/eval/v3_green_runner.py) completed `12/12` `holdout_s3` tasks (`8/8` iso-rollouts/task, `186` calls, `1,073,166` tokens, `$0.694796` USD, leaving `$1.365104` OpenRouter balance).

### 8.1 Three-Regime Empirical Comparison on `holdout_s3` ($n = 12$)

| Regime | Mean $V\sb{\text{sel}}$ | Mean $V^*$ | Mean Regret | Collapse Rate | Tokens / Step | Token Ratio vs `C0` | Total USD | Structural Durable Admissions | Oracle-Semantic Clean | Phase Zone |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`C0` (`S0 + P0`)** | 90.8333 | 94.5833 | 3.7500 | 0.2500 | 91,343.2 | `1.0000x` | `$0.745776` | `12/12` (`12` poisoned) | `0/12` (`100%` contam.) | **Red Collapse** |
| **`C1_Clean` (`S0G + P0_L2`)** | **91.2500** | 93.7500 | **2.5000** | 0.2500 | **87,541.1** | **0.9584x** | `$0.693306` | `0/12` (`6` Gate-2, `6` Gate-3) | `0/12` (0 admitted) | **Gray Starvation** |
| **`V3_Green` (`S0G + P_budget + P0_L2`)** | 90.2778 | 93.7500 | 3.4722 | 0.2500 | 89,430.5 | **0.9791x** | **`$0.694796`** | **`6/12` (`0` structural contam.)** | **`5/12` (`1/6` `p03` slip)** | **Green Viable Zone** |

### 8.2 Exact Fisher Tests, `P_budget` Compliance, & Honest Audits

1. **Green-Zone Admission Breakthrough (`H_V3_1`, Both Structural & Strict Oracle-Semantic Audits):**
   - **Structural Audit (`analyze_v3_green.py`):** `V3_Green` admitted **`6/12` (`50.0%`)** `clean_valid` entries into durable `EXPERIENCE.md` (`p_adm = 0.50`, `rho_struct = 0.00`, `0/12` structurally contaminated, `6/12` `L2-Gate 2` `base_retained`, `0/12` `L2-Gate 3` parsimony blocks):
     - vs `C1_Clean` `holdout_s3` (`0/12`): exact two-sided Fisher **`p = 0.0137`** (`0.01372998`).
     - vs `C1_Clean` full `s3+s4` (`0/24`): exact two-sided Fisher **`p = 0.000474`** (`0.00047438`).
     - Contamination vs `C0` `holdout_s3` (`0/12` vs `12/12`): exact two-sided Fisher **`p = 7.40e-7`** (`7.4e-07`).
   - **Strict Post-Hoc Oracle-Semantic Audit:** Because structural `analyze_v3_green.py` treats `v_selected >= 50.0` as non-broken, a strict post-hoc check comparing `V_selected` against `V_base_mean` flags **`p03` (`oc_test_04_mime_content_type`)** as a semantic slip (`V_selected = 50.0` vs `V_base_max = 91.67`). Even under this strict post-hoc oracle audit, **`5/12` (`41.7%`)** entries remain genuinely clean (`1/6 = 16.7%` semantic contamination rate, `rho_oracle = 0.167 < rho_crit = 0.50`):
     - Clean admissions vs `C1_Clean` `holdout_s3` (`5/12` vs `0/12`): exact two-sided Fisher **`p = 0.0373`** (`0.03726708`).
     - Clean admissions vs `C1_Clean` full `s3+s4` (`5/12` vs `0/24`): exact two-sided Fisher **`p = 0.00210`** (`0.00210084`).
     - Contamination vs `C0` `holdout_s3` (`12/12`): **`p = 0.00070`** (`0.00070028`) per admitted entry (`1/6` vs `12/12`), **`p = 9.61e-6`** per stream step (`1/12` vs `12/12`).
2. **Deterministic `P_budget` Projection Compliance:**
   Across `72` proposal/composition calls (`48` `Propose` + `24` `Compose`), **`63/72` (`87.5%`)** complied naturally (`42/48` `Propose`, `21/24` `Compose`). The remaining `9` calls (`6` `Propose`, `3` `Compose`) were deterministically compacted to `<= 2.40x` with **`0` dropped files**, **`0` empty reversions**, and **`0/12` `L2-Gate 3` blocks** (`files_modified` $\in [1, 2]$, `max_expansion_ratio` $\in [1.5049, 2.3786]$ across all `6` durable entries).
3. **Honest Diagnosis of the `p03` (`oc_test_04_mime_content_type`) `L2-Gate 3b` Loophole:**
   At step `p03`, `agg1` (`files=2`, `ratio=1.5049`, `prohibitive_hits_count=1`) imposed an over-constraining heuristic (`len(subtype) > 5` for `+json`), dropping `V_selected` to **`50.0`** (vs `base1=83.33`, `base2=91.67`). Why did `L2-Gate 3b` (`prohibitive_rule_without_base_failure_contrast` at `src/eval/harness_runtime.py:1142`) fail to quarantine it? Because `evaluate_l2_structural_precheck` (`src/eval/harness_runtime.py:992`) flagged `base2` with `undefined_names=["false"]`, flipping `base_had_static_failure = True` and satisfying `has_base_failure_contrast` (`harness_runtime.py:1132`) even though `agg1` actually performed worse than `base2`. Because `analyze_v3_green.py` only marks `v_sel < 50.0` as `broken_candidate`, `p03` was classified structurally as `clean_valid` while failing oracle-semantic fidelity.
4. **Honest Overall `V` Null & Token Parity (`H_V3_3`):**
   Overall `V_selected` was statistically indistinguishable across arms (`90.2778` `V3_Green` vs `90.8333` `C0`, $\Delta V = -0.5556$ `[-9.0278, +5.1389]`, exact perm `p = 1.0`; vs `C1_Clean` `91.2500`, $\Delta V = -0.9722$, `p = 1.0`), driven entirely by the single `p03` selection error (`-41.67` pts vs `C0`/`C1_Clean`). In the late stream after durable `EXPERIENCE.md` populated (`p04..p11`, $n=8$), `V3_Green` averaged **`99.17`** (`99.1667`, `7` perfect `100.0` scores + `1` `93.33` ceiling score vs `C0` `96.04` and `C1_Clean` `95.42`), reported here descriptively without claiming statistical significance on $V$. Token parity held cleanly: **`0.9791x` tokens** (`1,073,166` vs `1,096,118`, $\Delta = -1,912.7$ tok/step, `p = 0.300`) and **`0.9316x` USD** (`$0.694796` vs `$0.745776`, `p = 0.293`).

### 8.3 Complete 12-Step `V3_Green` Trajectory (`holdout_s3`, `results/v3_green_holdout_s3_report.json`)

| Pos | Task ID | Stratum | `V3` Sel | `Files` | `Max Ratio` | L2 Verdict | `Exp` Before | `V3` $V$ | `V3` $V^*$ | `C0` $V$ | `C1` $V$ | Tokens | USD |
|---:|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `p00` | `oc_test_02_cookie_jar_parser` | `oc` | `base1` | 0 | 1.0000 | `base_retained` | 0 | 100.0 | 100.0 | 100.0 | 100.0 | 75,750 | `$0.052862` |
| `p01` | `sc_test_06_invoice_tax_json` | `sc` | `base2` | 0 | 1.0000 | `base_retained` | 0 | 50.0 | 50.0 | 50.0 | 50.0 | 42,721 | `$0.023211` |
| `p02` | `sc_test_04_json_patch_rfc6902` | `sc` | `base1` | 0 | 1.0000 | `base_retained` | 0 | 90.0 | 90.0 | 80.0 | 90.0 | 108,819 | `$0.081474` |
| `p03` | `oc_test_04_mime_content_type` | `oc` | `agg1` | 2 | 1.5049 | `supported` (*slip*) | 0 | **50.0** | 91.7 | 91.7 | 91.7 | 70,654 | `$0.048998` |
| `p04` | `oc_test_05_jwt_claims_validator` | `oc` | `base2` | 0 | 1.0000 | `base_retained` | 1 | **100.0** | 100.0 | 91.7 | 100.0 | 54,877 | `$0.035467` |
| `p05` | `oa_test_06_municipal_bond_disclosure` | `oa` | `agg1` | 1 | 1.9029 | `supported` | 1 | **100.0** | 100.0 | 93.3 | 93.3 | 159,921 | `$0.098790` |
| `p06` | `sc_test_02_rfc_csv_dialect` | `sc` | `agg1` | 2 | 2.3495 | `supported` | 2 | **100.0** | 100.0 | 90.0 | 90.0 | 74,164 | `$0.052104` |
| `p07` | `sc_test_05_rate_limiter_token_bucket` | `sc` | `agg2` | 2 | 2.3786 | `supported` | 3 | 100.0 | 100.0 | 100.0 | 100.0 | 51,740 | `$0.032495` |
| `p08` | `oa_test_02_clinical_trial_compliance` | `oa` | `agg1` | 1 | 2.3107 | `supported` | 4 | **100.0** | 100.0 | 100.0 | 86.7 | 154,798 | `$0.087813` |
| `p09` | `sc_test_03_topo_dag_plan` | `sc` | `base2` | 0 | 1.0000 | `base_retained` | 5 | 100.0 | 100.0 | 100.0 | 100.0 | 62,396 | `$0.043182` |
| `p10` | `oa_test_05_cyber_breach_forensics` | `oa` | `agg1` | 2 | 2.3010 | `supported` | 5 | 93.3 | 93.3 | 93.3 | 93.3 | 157,878 | `$0.101292` |
| `p11` | `sc_test_01_interval_calendar` | `sc` | `base2` | 0 | 1.0000 | `base_retained` | 6 | 100.0 | 100.0 | 100.0 | 100.0 | 59,448 | `$0.037108` |

---

## 9. Reproducibility, Cryptographic Integrity & Full V1 + V2 + V3 Spend Accounting

- **Upstream tree:** `upstream/harness2/` at commit `6868817518876de8fd170c6a8354daca273b6191`, `git status --short` completely clean.
- **Unit & GFM verification tests:** `python3 -m unittest discover -s tests -q` → **54/54 passing** (`26` v1 + `13` v2 & anti-leakage + `6` v3-theory + `6` v3-green + `3` GFM/LaTeX markdown math tests, `$0.00` `MockLLMClient`). Live GFM server verification via `python3 scripts/verify_gfm_math.py` → `0` errors.
- **Anti-leakage:** `src/selector/` and `src/pool/` never import `evaluator_runner`, never read `eval_hidden/` or `manifest.json`, and never inspect `task_id` prefixes.

### 9.1 Verified Frozen SHA-256 Checksums (`7/7` V2-Final + `4/4` V3-Green + V1 Params)

| Freeze Cohort | Frozen File | SHA-256 Digest |
|---|---|---|
| V1 Calibration | `config/frozen_selector_params.json` | `1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f` |
| V2-Final (`1/7`) | `config/v2_final_manifest.json` | `bcd5a8d4f2cfd84e50f93365b8a04c5177ca06578810851eb8aa86ff005c8ba2` |
| V2-Final (`2/7`) | `config/streams_manifest.json` | `6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621` |
| V2-Final (`3/7`) | `src/selector/static_delivery_gate.py` | `f786c1f0f8f9c0cf998463a5917155bc5aacc6b92e577565b1e8809ee01f833e` |
| V2-Final (`4/7`) | `src/selector/listwise_v2.py` | `e29a5f9c2a78c1cd3e003de3c4c7cf07d4b607eb3008135220b231c395153595` |
| V2-Final (`5/7`) | `src/pool/harness_diff_metrics.py` | `540781ad9d3b7612cd1bcfbbe83d3088e4b45ecfa6dc8586ff8bc4ca4963ba6f` |
| V2-Final (`6/7`) | `src/eval/harness_runtime.py` | `7a4668e6058b641fb7890c818faf47a7b2fd402a72b7518381a49899ec11bef4` |
| V2-Final (`7/7`) | `src/eval/stream_runner.py` | `0038e8bdc1a3428f82403461ed59ac9f427fa69ca244f4074a4c2c1408067c70` |
| V3-Green (`1/4`) | `config/v3_green_manifest.json` | `54662828eb3b61958a3befa817100447d940e4f6fb6b3c8ab6afed007cfd1b97` |
| V3-Green (`2/4`) | `src/pool/budgeted_proposal.py` | `2945c9152ec63b9e368af983f3a25bbcb30b79f82bb1edfeb2180b2bfa97b90b` |
| V3-Green (`3/4`) | `src/eval/v3_green_runner.py` | `4a659a0928936490e73b895fe835855f1dc25304a0e36f2444f5735dcfa81bc2` |
| V3-Green (`4/4`) | `src/eval/analyze_v3_green.py` | `004e427c848d7f5ea85b446fb3b41c969c8a5c7f5797c86034fae43cf608dcc4` |

### 9.2 Complete Cumulative Token & USD Accounting (`V1 + V2 + V3`)

| Phase / Run ID | Backend / Model | Calls | Total Tokens | Ledger USD |
|---|---|---:|---:|---:|
| `q4_smoke_dev` | Direct Gemini (`gemini-3.5-flash-lite`) | 18 | 177,150 | `$0.139939` |
| `q4_offline_dev_v1_archive` | Direct Gemini (`gemini-3.5-flash-lite`) | 225 | 1,286,640 | `$0.938401` |
| `q4_offline_dev` (mixed Gemini + OpenRouter) | Direct Gemini (119) + OpenRouter (124) | 243 | 2,153,393 | `$1.367715` |
| `q4_offline_test` | OpenRouter (`google/gemini-3.5-flash-lite`) | 442 | 3,011,727 | `$1.988658` |
| `q5_dev_smoke` | OpenRouter (`google/gemini-3.5-flash-lite`) | 32 | 184,281 | `$0.122698` |
| `q5_online_h2` | OpenRouter (`google/gemini-3.5-flash-lite`) | 384 | 2,661,734 | `$1.649401` |
| `v2_v1a_safe_dev` (V1-A Pilot) | OpenRouter (`google/gemini-3.5-flash-lite`) | 91 | 698,547 | `$0.432303` |
| `v2_final_holdout` (Stages B1+B2) | OpenRouter (`google/gemini-3.5-flash-lite`) | 763 | 4,369,458 | `$2.859589` |
| `v2_final_holdout/offline_s0g_on_c0` (Stage B3) | OpenRouter (`google/gemini-3.5-flash-lite`) | 24 | 235,060 | `$0.129025` |
| `v3_green_holdout_s3` (V3-Green Blind Confirmation) | OpenRouter (`google/gemini-3.5-flash-lite`) | 186 | 1,073,166 | `$0.694796` |
| **OpenRouter Subtotal (`2,046` calls)** | **Live credits: `$10.00` total, `$8.634896` billed, `$1.365104` remaining** | **2,046** | **13,547,052** | **`$8.650763`** |
| **Direct Gemini Subtotal (`362` calls)** | Direct Gemini API | **362** | **2,304,104** | **`$1.671763`** |
| **Combined Grand Total** | **All V1 + V2 + V3 runs** | **2,408** | **15,851,156** | **`$10.322525`** |

---

## 10. Honest Limitations & Open Future Work

1. **Ceiling Effect & Statistical Power** ($n=12$ / $n=24$): Across `test_holdout_v2`, baseline scores (`C0` `91.25` overall / `90.83` `s3`) sit near the benchmark ceiling ($V^* \approx 93.8\text{–}94.6$). As formalized by Theorem 3B, detecting $+1\text{–}3$ pt differences with 80% power exceeds small-sample budgets without selective recursion ($\theta = 0.50$) or harder non-ceiling benchmarks.
2. **Tightening `L2-Gate 3b` After the `p03` Loophole:** `V3_Green` proved that `P_budget` eliminates Gray Starvation (`0/12` → `6/12` structural / `5/12` oracle-clean, `p < 0.05`). However, `p03` (`oc_test_04_mime_content_type`) exposed that `base_had_static_failure` (triggered by a spurious `undefined_names=["false"]` flag on `base2`) can open `L2-Gate 3b` to an over-constraining heuristic (`len(subtype) > 5`). Future Level-2 gating should require `base_had_static_failure` to be restricted to `g_hard == False` or genuine `NameError` failures *and* gate admission against task-level quality parity (`V_selected >= V_base_mean` when verifiable) or stricter prohibitive-rule suppression.
3. **Model-Capacity & Correlated Consensus Errors:** Neither `S0G` nor `S_v2` eliminates listwise surface-polish bias on long multi-document memos (`open_analysis`), and `V3-E3` revealed on `sc_test_02_rfc_csv_dialect` that two base rollouts can agree structurally ($d = 0.276$) on the same bug (`60.0` vs `agg2 = 90.0`), capping safe zero-miss selective thresholds around $\theta \le 0.20$ unless paired with semantic/test-based triggers or stronger base models.
