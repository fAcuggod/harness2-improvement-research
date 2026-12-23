# Harness² V1 → V3 Improvement Research

**Zero-Token Structural Verification, Level-2 Anti-Poisoning Phase Transitions, and Budgeted Green-Zone Transfer**

**Author:** Facundo Antelo — Computer Science Student, Universidad de Buenos Aires (UBA)

[![Tests](https://img.shields.io/badge/unittest-64%2F64%20passing-brightgreen)](#verification--reproducibility)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Upstream Commit](https://img.shields.io/badge/upstream-6868817-lightgrey)](https://github.com/google-research/harness2)

📄 **arXiv Preprint Paper, Full Technical Reports & Formal Theory:**
- **[1-Column arXiv Preprint PDF (`paper/harness2_workshop_paper.pdf`)](paper/harness2_workshop_paper.pdf)** ([LaTeX source](paper/harness2_workshop_paper.tex), [BibTeX](paper/references.bib), [arXiv source tarball](paper/arxiv_submission.tar.gz))
- **[Unified V1 → V3 Markdown Report (`results/FINAL_RESEARCH_REPORT_V1_V3.md`)](results/FINAL_RESEARCH_REPORT_V1_V3.md)**
- **[Compiled Full Technical Report PDF (`results/FINAL_RESEARCH_REPORT_V1_V3.pdf`)](results/FINAL_RESEARCH_REPORT_V1_V3.pdf)**
- **[V3 Formal Proofs & Theorems 1–3 (`docs/V3_THEORY_AND_PROOFS.md`)](docs/V3_THEORY_AND_PROOFS.md)**
- **[V1 MVP Diagnostic Archive (`results/MVP_RESEARCH_REPORT.md`)](results/MVP_RESEARCH_REPORT.md)**

---

## Abstract

We audited, formally modeled, and redesigned the recursive self-improving agent architecture **Harness²** ([`google-research/harness2`](https://github.com/google-research/harness2), `arXiv:2610.14224v1`) across a 27-task stratified MVP benchmark (`dev=9`, `test=18`, with `eval_hidden/` physically isolated) using a frozen executor (`google/gemini-3.5-flash-lite`, `reasoning_effort=low`, `k=2`, `4k=8` rollouts/task).

In **V1**, two LLM-heavy interventions (`S1`/`S2` 3-stage adaptive selector and `P1` regex-gated `SKEP` + prohibitive-line Level-2 quarantine) failed pre-registered Go/No-Go gates (`NO-GO`) while revealing three failure modes: (1) uncompilable syntax/import crashes (`score=0.0`) and `NameError` regressions (`score=33.33`) selected by the blind lexicographic selector `S0` over `100.0` base rollouts; (2) *pool collapse* (`25.0%` in Q5) driven by positive complexity bloat (`3–8` modified files, up to `11.36x` expansion) rather than prohibitive wording (`skep_activated=0/12`); and (3) blind Level-2 reflection writing `verdict=supported` entries into `EXPERIENCE.md` from broken, zero-diff, and bloated runs.

In **V2**, we replaced expensive LLM pre-committers with **zero-token deterministic verification gates** (`G_hard`, `F_static` via `symtable`, and `tau_det`) and **structural Level-2 Quarantine** (`L2-Gates 1/2/3` in `P0_L2`), then evaluated **`C1_Clean (S0G + P0_L2)` vs `C0 (S0 + P0)`** blindly on the 12 virgin `test_holdout_v2` tasks (`holdout_s3` + `holdout_s4`, `n=24` paired runs). Across `416` audited candidates (`V0` + `V1-A` + `V2-Final`), deterministic gates caught `18/18` (`100%`) `score=0.0` failures with `0/17` (`0.0%`) false rejects and `0/234` (`0.0%`) `symtable` false positives on `V>0` Python deliverables. Online, `C1_Clean` proved **Pareto-dominant on tokens** (`0.9585x` overall, `0.9335x` code, `0.9169x` late-stream) and cut `EXPERIENCE.md` contamination from **`24/24` (`100%`) to `0/24` (`0%`)** (Fisher `p=6.202e-14`), at the cost of **Gray Starvation** (`0/24` admissions).

In **V3**, we proved three formal theorems ([docs/V3_THEORY_AND_PROOFS.md](docs/V3_THEORY_AND_PROOFS.md)): (1) pre-gate dominance (`0.00750` Clopper-Pearson UCB, `>43x` below `alpha_G^* = 0.3253`), (2) quadratic `Propose` token blowup `Theta(T^2)` (`561.14` tok/step) and the Level-2 phase boundary `rho_crit = mu_+ / (mu_+ + mu_-)`, and (3) zero-leakage selective recursion (`V3-E3` offline replay on `n=48`: `theta=0.20` saves `7.16%` USD with `0` missed gains; `theta=0.50` saves `59.3%–63.5%` USD) plus pre-spend power feasibility. Finally, blind holdout confirmation of **`V3_Green (S0G + P_budget + P0_L2)`** on `holdout_s3` (`n=12`, `$0.6948` USD) unlocked the **Green Viable Learning Zone**: `6/12` (`50.0%`) structural `clean_valid` admissions (`p=0.0137` vs `s3` / `p=0.000474` vs `s3+s4`) and `5/12` (`41.7%`) under a strict post-hoc oracle-semantic audit (`p=0.0373` vs `s3` / `p=0.00210` vs `s3+s4`, `1/6 = 16.7%` `p03` `L2-Gate 3b` loophole), at **`0.9791x` tokens** and `0.9316x` USD vs `C0`.

---

## TL;DR Results (`holdout_s3` 3-Regime Comparison, `V2-Final`, `V3-E3`, & `416`-Candidate Audit)

| Arm / Cohort | Scope | Mean Score `V` | Mean Regret | Token / USD Ratio vs `C0` | Durable `EXPERIENCE.md` Status | Verdict |
|---|---|---:|---:|---:|---|---|
| **`C0` (`S0 + P0`)** | `holdout_s3` (`n=12`) | 90.8333 | 3.7500 | `1.0000x` (`$0.7458`) | **12/12 poisoned** (`0` clean) | **Red Collapse** |
| **`C1_Clean` (`S0G + P0_L2`)** | `holdout_s3` (`n=12`) | **91.2500** | **2.5000** | **`0.9584x`** (`$0.6933`) | **0/12 admitted** (`6` G2, `6` G3) | **Gray Starvation** |
| **`V3_Green` (`S0G + P_budget + P0_L2`)** | `holdout_s3` (`n=12`) | 90.2778 | 3.4722 | **`0.9791x`** (`0.9316x` USD, `$0.6948`) | **6/12 structural** (`p=0.0137`), **5/12 oracle** (`p=0.0373`, `1/6` `p03` slip) | **Green Viable Zone** (Null on $V$) |
| **`V3_Green` + Causal `L2-Gate 3b`** | Offline Replay (`s3`, `$0.00`) | *(counterfactual gate)* | — | `$0.00` (frozen `V3_Green` traces) | **`p03` quarantined; `5/5` clean preserved** (`0/5` oracle cont., `p=0.0373`) | **Phase-2 Fix Verified** |
| **`C1_Clean` vs `C0` (`V2-Final`)** | `s3+s4` (`n=24` pairs) | **91.6667** vs 91.25 | **2.0833** vs 2.57 | **`0.9585x`** (`0.9335x` code) | `0/24` vs `24/24` poisoned (`p=6.202e-14`) | **Pareto-Dominant, Null on $V$** |
| **`V3-E3` Selective (`theta=0.20`)** | Replay (`n=48`, `$0.00`) | `delta_V = 0.000` | `0` missed gains | `0.9229x` tok / `0.9284x` USD | Avoids `sc_test_02` correlated error (`d=0.276`) | **Zero-Miss Pareto Safe** |
| **Safety Audit (`G_hard` + `F_static`)** | `416` cands (`V0+V1A+V2`) | — | — | `0` LLM tokens | `18/18` (`100%`) `V=0` caught; `0/17` FR; `0/234` `symtable` FP | **Clopper-Pearson `0.00750`** |

![Level-2 EXPERIENCE.md Contamination Audit](results/figures/fig1_experience_contamination.png)

![Level-2 Memory Phase Diagram and Quadratic Token Overhead](results/figures/fig5_v3_l2_phase_diagram.png)

![Real-Data Selective Pareto Frontier and Pre-Spend Power Feasibility](results/figures/fig6_v3_selective_pareto_and_power.png)

---

## Repository Structure

```text
├── ARCHITECTURE.md                  # Research architecture, CPT discipline, invariants
├── CITATION.cff                     # Citation metadata (V1–V3 repo + arXiv:2610.14224v1)
├── LICENSE                          # MIT License
├── protocol.md                      # Pre-registered experimental protocol (H1-H3, N1-N5)
├── queue.json                       # Experiment queue & verified V1–V3 run ledger
├── requirements.txt                 # matplotlib & numpy (core src/ and tests/ use stdlib only)
├── .env.example                     # API key template (OPENROUTER_API_KEY, GEMINI_API_KEY)
├── benchmarks/mvp/                  # 27-task stratified benchmark (dev=9, test=18)
├── eval_hidden/                     # Physically isolated evaluators & reference probes
├── config/
│   ├── frozen_selector_params.json  # Frozen V1 selector hyperparameters + SHA-256
│   ├── streams_manifest.json        # Frozen shuffled task streams & seeds
│   ├── v2_final_manifest.json       # Frozen V2-Final holdout manifest (12 tasks x 2 streams)
│   ├── v2_final_freeze.json         # Cryptographic SHA-256 freeze manifest (7 V2 files)
│   ├── v3_green_manifest.json       # Frozen V3_Green holdout_s3 manifest (12 tasks)
│   └── v3_green_freeze.json         # Cryptographic SHA-256 freeze manifest (4 V3 files)
├── docs/
│   ├── upstream_map.md              # Interface map of pinned google-research/harness2
│   └── V3_THEORY_AND_PROOFS.md      # Complete V3 proofs (Theorems 1–3, Corollaries, Power Law)
├── paper/
│   ├── harness2_workshop_paper.tex  # 1-column arXiv preprint LaTeX source
│   ├── harness2_workshop_paper.pdf  # Compiled 1-column arXiv preprint PDF
│   ├── arxiv_submission.tar.gz      # Verified self-contained arXiv AutoTeX source bundle
│   └── references.bib               # BibTeX bibliography
├── src/
│   ├── selector/                    # static_delivery_gate.py (frozen), listwise_v2.py (frozen), selective_recursion.py, V1 selectors
│   ├── pool/                        # harness_diff_metrics.py (frozen), budgeted_proposal.py (frozen), l2_causal_gate.py (Phase-2), SKEP & hooks
│   ├── guards/                      # anti_leakage_guard.py, token_ledger.py
│   ├── llm/                         # Provider-agnostic client & MockLLMClient
│   ├── theory/                      # v3_simulator.py (calibrated Monte Carlo & power feasibility)
│   └── eval/                        # harness_runtime.py (frozen), stream_runner.py (frozen), v3_green_runner.py (frozen), analyze_v3_green.py (frozen)
├── scripts/
│   ├── generate_figures.py          # Generates fig1..fig4 (.png @ 300 DPI + vector .pdf)
│   ├── v3_e0_calibrate_params.py    # Calibrates empirical V3 parameters from V1+V2 runs ($0.00)
│   ├── run_v3_e2_simulation.py      # Runs E2 Monte Carlo & generates fig5..fig6 (.png + .pdf)
│   ├── run_v3_e3_offline_replay.py  # Runs E3 counterfactual selective-recursion replay ($0.00)
│   ├── verify_l2_causal_gate_replay.py # Offline causal L2-Gate 3b replay on frozen V3_Green traces ($0.00)
│   ├── build_report_pdf.py          # Generates LaTeX source & compiles FINAL_RESEARCH_REPORT_V1_V3.pdf
│   ├── build_workshop_paper.py      # Compiles paper/harness2_workshop_paper.pdf via pdflatex + bibtex
│   └── verify_gfm_math.py           # Live GitHub GFM server + pdflatex math verification
├── results/
│   ├── FINAL_RESEARCH_REPORT_V1_V3.md
│   ├── FINAL_RESEARCH_REPORT_V1_V3.pdf
│   ├── MVP_RESEARCH_REPORT.md
│   ├── figures/                     # fig1..fig6 (.png @ 300 DPI + vector .pdf)
│   ├── report_src/                  # Generated LaTeX source (.tex)
│   └── *.json                       # Machine-readable reports (Q4, Q5, V0, V1-A, V2-Final, V3 E0/E2/E3, V3_Green, L2-Gate 3b replay)
└── tests/                           # 64 offline deterministic unit, theory, causal-gate, & GFM math tests ($0.00)
```

---

## Verification & Reproducibility

### 1. Clone Pinned Upstream Reference (`google-research/harness2`)

`upstream/harness2/` is excluded from this repository and must remain untouched at commit `6868817518876de8fd170c6a8354daca273b6191`:

```bash
git clone https://github.com/google-research/harness2 upstream/harness2
git -C upstream/harness2 checkout 6868817518876de8fd170c6a8354daca273b6191
git -C upstream/harness2 status --short
```

### 2. Run Offline Unit, Theory, Anti-Leakage & GFM Math Test Suite (`$0.00`)

```bash
python3 -m unittest discover -s tests -q
python3 scripts/verify_gfm_math.py
```

### 3. Verify Frozen SHA-256 Integrity (`7/7` V2-Final + `4/4` V3-Green)

```bash
python3 -c '
import hashlib, json
for freeze_path in ("config/v2_final_freeze.json", "config/v3_green_freeze.json"):
    freeze = json.load(open(freeze_path))
    for path, expected in freeze["files"].items():
        actual = hashlib.sha256(open(path, "rb").read()).hexdigest()
        assert actual == expected, f"MISMATCH: {path}"
        print(f"OK  {path}  {actual[:16]}...")
    print(f"Verified {len(freeze[\"files\"])}/{len(freeze[\"files\"])} files in {freeze_path}.")
'
```

### 4. Zero-Dollar V3 Analysis, Figures & PDF Compilation (`$0.00`)

```bash
pip install -r requirements.txt
python3 scripts/generate_figures.py
python3 scripts/run_v3_e2_simulation.py --figures-only
python3 scripts/run_v3_e3_offline_replay.py
python3 scripts/build_report_pdf.py
python3 scripts/build_workshop_paper.py
```

### 5. Re-Run `V3_Green` Blind Confirmation Runner (Optional Live API)

```bash
python3 -m src.eval.v3_green_runner --manifest config/v3_green_manifest.json --max-usd 0.90
python3 -m src.eval.analyze_v3_green
```
