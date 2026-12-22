# Harness² V1 → V2 Unified Research Report: Zero-Token Structural Verification, Selection Regret, and Level-2 Anti-Poisoning

**Date:** 2026-12-22  
**Project:** `Harness2-Research-AdaptiveSelector-AntiPoisoning`  
**Upstream Reference:** `github.com/google-research/harness2` (`SHA 6868817518876de8fd170c6a8354daca273b6191`, untouched)  
**Frozen Executor Model** ($M$): `google/gemini-3.5-flash-lite` (`reasoning_effort=low`, `k=2`, `4k=8` rollouts/task, `pool_kind=mixed`)  
**Primary Artifacts:** [v2_final_holdout_report.json](v2_final_holdout_report.json), [v2_final_manifest.json](../config/v2_final_manifest.json), [v2_final_freeze.json](../config/v2_final_freeze.json), [MVP_RESEARCH_REPORT.md](MVP_RESEARCH_REPORT.md)

---

## 1. Executive Summary & Hypothesis Verdict Table

Across two experimental generations (**V1**: Q0–Q5; **V2**: V0, V1-A, and blind confirmation V2-Final), we audited and redesigned the recursive self-improving agent architecture **Harness²** across a 27-task stratified MVP benchmark (`dev=9`, `test=18`, `eval_hidden/` physically isolated).

In **V1**, two LLM-heavy interventions (`S1`/`S2` 3-stage adaptive selector and `P1` regex-gated `SKEP` + prohibitive-line Level-2 quarantine) failed formal Go/No-Go criteria (`NO-GO`). A forensic audit of V1 exposed three concrete failure mechanisms: (1) real edits induced syntax/import crashes (`score=0.0`, e.g., `from __future__` ordering) and latent `NameError` regressions (`ttl_sec`, `score=33.33`) that the blind lexicographic selector `S0` repeatedly selected over `100.0` base rollouts; (2) *pool collapse* (`25.0%` in Q5) came from **positive complexity bloat** (`3–8` modified files, up to `11.36x` expansion) rather than explicit prohibitive wording (`shared_constraints=0/12`, `skep_activated=0/12`); and (3) blind Level-2 reflection wrote `verdict=supported` entries into `EXPERIENCE.md` from broken (`score=0.0`), zero-diff (`base`-win), and bloated runs.

In **V2**, we replaced expensive LLM pre-committers with zero-token deterministic gates ([static_delivery_gate.py](../src/selector/static_delivery_gate.py), [listwise_v2.py](../src/selector/listwise_v2.py), [harness_diff_metrics.py](../src/pool/harness_diff_metrics.py)) and structural Level-2 Quarantine (`L2-Gates 1/2/3` in `P0_L2`), then executed **V2-Final** blindly on the 12 virgin `test_holdout_v2` tasks (`holdout_s3` + `holdout_s4`, $n=24$ paired evaluations).

| Hypothesis / Criterion | Scope & Sample | Measured Outcome | Verdict |
|---|---|---:|---|
| **v1 H1 (Offline `S2` vs `S0`)** | Q4 `test/` (`mixed`, $n=36$) | `S0=90.65` vs `S2=90.09` ($\Delta = -0.56$, 95% CI `[-1.81, +0.74]`), `1.46x` tokens | **Falsified (`NO-GO`)** |
| **v1 H2 (Online `P1` vs `P0`)** | Q5 `test_s1/s2` ($n=12$ pairs) | $\Delta V^* = 0.00$ `[-2.50, +2.50]`; collapse `25%` vs `25%`; `skep=0/12` | **Falsified (`NO-GO`)** |
| **v2 Safety `N1_v2` (`G_hard`)** | All `416` audited candidates | `0/17` (`0.0%`) false rejects; catches `17/18` `score=0.0` (`+1` via `F_static` = `18/18`) | **Confirmed (`100%` safe)** |
| **v2 Safety `N2_v2` (`symtable`)** | All `234` `V>0` Python candidates | `0/234` (`0.0%`) false positives on `V>0`; catches `4` real `NameError`s | **Confirmed (`0%` FP)** |
| **v2 Safety `N5_v2` (`tau_det`)** | All `27` benchmark tasks | `27/27` (`100.0%`: `dev=9/9`, `test=18/18`) at `0` LLM tokens | **Confirmed (`100%`)** |
| **v2 H1-v2 (`C0_offline_S0G` vs `C0`)** | V2-Final same-pool ($n=24$) | `92.0139` vs `91.2500` ($\Delta V = +0.7639$, 95% CI `[0.0, +1.9444]`, `p=0.50`); `2` wins / `0` losses | **Directionally Positive (Underpowered)** |
| **v2 H2-v2 (`C1_Clean` vs `C0` Online)** | V2-Final blind ($n=24$ pairs) | $\Delta V = +0.4167$ `[-1.5972, +2.2917]`, `p=0.6875`; code $\Delta V = +0.9259$; **`0.9585x` tokens** | **Pareto-Dominant, Statistically Null on** $V$ |
| **v2 Level-2 Contamination (`C1_Clean` vs `C0`)** | V2-Final libraries ($n=24$ vs $24$) | `C0`: `24/24` contaminated (`18` zero-diff, `6` bloated) vs `C1_Clean`: `0/24` (Fisher `p=6.202e-14`) | **Confirmed (Zero-Admission Trade-off)** |

---

## 2. V1 → V2 Causal Arc

1. **Why V1 failed (`MVP_RESEARCH_REPORT.md`):**
   - **Q4 (`S2` vs `S0`):** Adding Stage-1 $\Delta$ + Stage-2 `Eval-MC` increased token cost by `+45.7%` (`14,557` vs `9,993` tokens/step) while slightly worsening selection (`90.09` vs `90.65`). A silent engineering confound in Q4 (`parse_harness_edits_reply` dropping path-prefixed keys) also left all 27 Q4 pools unedited (`0` diffs vs $H_0$), while revealing that `mixed` pools outperform `finals`-only pools by `+1.30` pts on $V^*$.
   - **Q5 (`P1` vs `P0`):** After fixing key canonicalization and enforcing symmetric JSON mode, real edits appeared (`87` probe edits in `P0`, `75` in `P1`), causing `S0` regret to spike $9\times$ (`1.76` → `15.69` pts, `29.17` in `over_constrain_prone`) because `S0` selected uncompilable `0.0` (`from __future__` line 5) and `NameError: ttl_sec` (`33.33`) candidates over `100.0` base rollouts. Meanwhile `P1`'s `SKEP` trigger starved (`0/12` activations) because real bloat was positive complexity expansion rather than prohibitive regexes.
2. **V0 Audit (`results/v2_v0_deterministic_audit.json`, `$0.00` USD):**
   - Audited all `204` existing V1 candidates (`36` `dev_q4`, `72` `test_q4`, `96` `q5_online`): `G_hard` rejected `9/9` `score=0.0` candidates with `0/9` (`0.0%`) false rejects. `symtable` flagged `3/103` `V>0` Python candidates (`name` in `oc_dev_01/agg2`, `curr_end` in `sc_test_01/base2`, `ttl_sec` in `oc_test_06/agg2`) — all `3` verified genuine runtime `NameError` bugs (`0` FPs). `tau_det` achieved `27/27` (`100%`) accuracy (`dev=9/9`, `test=18/18`).
3. **V1-A Dev Pilot (`results/v2_v1a_dev3_report.json`, `$0.4323` USD):**
   - Tested `S0G` and `S_v2` against `S0` on `dev_s1[0:3]`: on `P0` pools ($n=3$), `C1a (S0G+P0)` achieved `93.3333` (`Regret=0.0`, `34,638` sel tokens) vs `C0 (S0+P0)` `90.0` (`Regret=3.3333`, `35,077` sel tokens) and `C1b (S_v2+P0)` `90.0` (`35,052` sel tokens) — rescuing `sc_dev_02_cron_next` by rejecting `agg2` (`0.0`, `IndentationError`) and picking `base1` (`100.0`) over `S0`'s choice `base2` (`90.0`).
   - Identified two engineering flaws fixed prior to V2-Final: (i) benign `except ValueError: pass  # ...` triggered regex `pass_comment` (replaced by AST `pass_stub`); (ii) `--strict-edits` aborted on hallucinated keys such as `C4_coding_contract.md` (relaxed to abort only on total silent drops `raw_keys > 0 and applied_keys == 0`, logging partial drops).
   - `S0G` cleanly outperformed `S_v2` in token-efficiency and regret, motivating the **V2-Final** frozen comparison of `C1_Clean (S0G + P0_L2)` vs `C0 (S0 + P0)`.

---

## 3. Cumulative Safety Audit Across All 416 Audited Candidates

Combining all three experimental cohorts (**V0**: `204`, **V1-A**: `20`, **V2-Final**: `192`), zero-token static checks achieved perfect precision across `416` real LLM deliverables:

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

| Slice | $n$ | `C0` $V_{\text{sel}}$ | `C1_Clean` $V_{\text{sel}}$ | $\Delta V$ (95% Bootstrap CI) | Exact Perm $p$ | `C0` Regret | `C1_Clean` Regret | `C1` Token Ratio vs `C0` |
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

| Slice | $n$ | `C0` (`S0`) $V_{\text{sel}}$ | `C0_offline_S0G` $V_{\text{sel}}$ | $\Delta V$ (95% CI) | Exact Perm $p$ | `S0` Regret | `S0G` Regret | Token Ratio |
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

## 5. Level-2 `EXPERIENCE.md` Contamination Audit (`C0` vs `C1_Clean`)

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

**Honest Trade-off Note:** Because `P0_L2` leaves Level-1 unconstrained (`agg` composers routinely expand `1` file by `>2.5x` or edit `>2` files), `L2-Gate 2` + `L2-Gate 3` blocked all 24 entries (`0/24` durable admissions). Clean non-zero cross-task transfer requires Level-1 parsimony (`P_v2` / `M_max=2` & expansion caps) so *valid minimal edits* can pass `L2-Gate 3`.

![Level-2 EXPERIENCE.md Contamination Audit](figures/fig1_experience_contamination.png)

---

## 6. Reproducibility, Integrity & Complete Spend Accounting

- **Upstream tree:** `upstream/harness2/` at commit `6868817518876de8fd170c6a8354daca273b6191`, `git status --short` completely clean.
- **Unit tests:** `python3 -m unittest discover -s tests -q` → **39/39 passing** (`26` v1 + `13` v2 & anti-leakage tests, `$0.00` MockLLMClient).
- **Anti-leakage:** `src/selector/` and `src/pool/` never import `evaluator_runner`, never read `eval_hidden/` or `manifest.json`, and never inspect `task_id` prefixes.
- **Frozen SHA-256 Hashes:**
  - `config/streams_manifest.json`: `6c823535bb09603da1979aa06ef9d64a20cdd3ebc8440dd61842f26716df6621`
  - `config/frozen_selector_params.json`: `1a33fd347d91a4f1fe46222f2b5210eeacfd50878f7995d086ab095a5a14635f`
  - `config/v2_final_manifest.json`: `bcd5a8d4f2cfd84e50f93365b8a04c5177ca06578810851eb8aa86ff005c8ba2`
  - `src/selector/static_delivery_gate.py`: `f786c1f0f8f9c0cf998463a5917155bc5aacc6b92e577565b1e8809ee01f833e`
  - `src/selector/listwise_v2.py`: `e29a5f9c2a78c1cd3e003de3c4c7cf07d4b607eb3008135220b231c395153595`
  - `src/pool/harness_diff_metrics.py`: `540781ad9d3b7612cd1bcfbbe83d3088e4b45ecfa6dc8586ff8bc4ca4963ba6f`
  - `src/eval/harness_runtime.py`: `7a4668e6058b641fb7890c818faf47a7b2fd402a72b7518381a49899ec11bef4`
  - `src/eval/stream_runner.py`: `0038e8bdc1a3428f82403461ed59ac9f427fa69ca244f4074a4c2c1408067c70`

**Cumulative Token & USD Accounting (`runs/experiments/**/tokens.jsonl`):**

| Phase / Run ID | Backend / Model | Calls | Total Tokens | Ledger USD |
|---|---|---:|---:|---:|
| `q4_smoke_dev` | Direct Gemini (`gemini-3.5-flash-lite`) | 18 | 177,150 | $0.139939 |
| `q4_offline_dev_v1_archive` | Direct Gemini (`gemini-3.5-flash-lite`) | 225 | 1,286,640 | $0.938401 |
| `q4_offline_dev` (mixed Gemini + OpenRouter) | Direct Gemini (119) + OpenRouter (124) | 243 | 2,153,393 | $1.367715 |
| `q4_offline_test` | OpenRouter (`google/gemini-3.5-flash-lite`) | 442 | 3,011,727 | $1.988658 |
| `q5_dev_smoke` | OpenRouter (`google/gemini-3.5-flash-lite`) | 32 | 184,281 | $0.122698 |
| `q5_online_h2` | OpenRouter (`google/gemini-3.5-flash-lite`) | 384 | 2,661,734 | $1.649401 |
| `v2_v1a_safe_dev` (V1-A Dev Pilot) | OpenRouter (`google/gemini-3.5-flash-lite`) | 91 | 698,547 | $0.432303 |
| `v2_final_holdout` (Stages B1+B2) | OpenRouter (`google/gemini-3.5-flash-lite`) | 763 | 4,369,458 | $2.859589 |
| `v2_final_holdout/offline_s0g_on_c0` (Stage B3) | OpenRouter (`google/gemini-3.5-flash-lite`) | 24 | 235,060 | $0.129025 |
| **OpenRouter Subtotal (`1,860` calls)** | **Live credits: `$10.00` total, `$7.930531` billed, `$2.069469` remaining** | **1,860** | **12,473,886** | **$7.955967** |
| **Direct Gemini Subtotal (`362` calls)** | Direct Gemini API | **362** | **2,304,104** | **$1.671763** |
| **Combined Grand Total** | **All V1 + V2 runs** | **2,222** | **14,777,990** | **$9.627729** |

---

## 7. Honest Limitations & Open Future Work

1. **Ceiling Effect & Statistical Power** ($n=24$): Both `C0` (`91.25`) and `C1_Clean` (`91.67`) sit near the benchmark ceiling (`V* = 93.82`), leaving only `6/24` non-zero online differences and `2/24` non-zero same-pool differences. A `+0.76` to `+0.93` pt quality improvement is indistinguishable from noise at $n=24$ ($p=0.50\text{–}0.69$), even though `S0G` is strictly non-regressing on identical pools (`2` wins / `0` losses) and `C1_Clean` saves `4.15%` tokens.
2. **Model-Capacity & Length Bias in `open_analysis`:** Neither `S0G` nor `S_v2` eliminated length/omission errors on long multi-document memos (`oa_dev_01`, `oa_test_02`: `100.0 → 86.7` in `C1_Clean` `holdout_s3`). With `google/gemini-3.5-flash-lite` (`reasoning_effort=low`), listwise reading across 6+ source documents still exhibits residual preference for surface polish/length.
3. **Zero-Admission vs Parsimony Tension:** `P0_L2`'s `L2-Gate 3` reduced spurious `EXPERIENCE.md` entries from `24/24` to `0/24` ($p=6.202 \times 10^{-14}$), proving `EXPERIENCE.md` in `P0` was pure noise. However, without Level-1 parsimony constraints (`P_v2`), valid improvements never stay under `files_modified <= 2` and `ratio <= 2.5x`, preventing positive cross-task transfer. Testing `S0G + P_v2` on harder non-ceiling benchmarks with stronger proposers/executors remains open future work.
