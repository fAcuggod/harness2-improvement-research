# Harness² V1 → V2 Improvement Research

**Zero-Token Structural Verification, Selection Regret, and Level-2 Anti-Poisoning**

[![Tests](https://img.shields.io/badge/unittest-39%2F39%20passing-brightgreen)](#verification--reproducibility)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Upstream Commit](https://img.shields.io/badge/upstream-6868817-lightgrey)](https://github.com/google-research/harness2)

📄 **Full Technical Reports:**
- **[Markdown Report (`results/FINAL_RESEARCH_REPORT_V1_V2.md`)](results/FINAL_RESEARCH_REPORT_V1_V2.md)**
- **[Compiled Academic PDF (`results/FINAL_RESEARCH_REPORT_V1_V2.pdf`)](results/FINAL_RESEARCH_REPORT_V1_V2.pdf)**
- **[V1 MVP Diagnostic Report (`results/MVP_RESEARCH_REPORT.md`)](results/MVP_RESEARCH_REPORT.md)**

---

## Abstract

We audited and redesigned the recursive self-improving agent architecture **Harness²** ([`google-research/harness2`](https://github.com/google-research/harness2), `arXiv:2610.14224v1`) across a 27-task stratified MVP benchmark (`dev=9`, `test=18`, with `eval_hidden/` physically isolated) using a frozen executor (`google/gemini-3.5-flash-lite`, `reasoning_effort=low`, `k=2`, `4k=8` rollouts/task).

In **V1**, two LLM-heavy interventions (`S1`/`S2` 3-stage adaptive selector and `P1` regex-gated `SKEP` + prohibitive-line Level-2 quarantine) failed pre-registered Go/No-Go gates (`NO-GO`) while revealing three failure modes: (1) uncompilable syntax/import crashes (`score=0.0`) and `NameError` regressions (`score=33.33`) selected by the blind lexicographic selector `S0` over `100.0` base rollouts; (2) *pool collapse* (`25.0%` in Q5) driven by positive complexity bloat (`3–8` modified files, up to `11.36x` expansion) rather than prohibitive wording (`skep_activated=0/12`); and (3) blind Level-2 reflection writing `verdict=supported` entries into `EXPERIENCE.md` from broken, zero-diff, and bloated runs.

In **V2**, we replaced expensive LLM pre-committers with **zero-token deterministic verification gates** (`G_hard`, `F_static` via `symtable`, and `tau_det`) and **structural Level-2 Quarantine** (`L2-Gates 1/2/3` in `P0_L2`), then evaluated **`C1_Clean (S0G + P0_L2)` vs `C0 (S0 + P0)`** blindly on the 12 virgin `test_holdout_v2` tasks (`holdout_s3` + `holdout_s4`, `n=24` paired runs). Across all `416` audited candidates (`V0` + `V1-A` + `V2-Final`), deterministic gates caught `18/18` (`100%`) `score=0.0` failures with `0/17` (`0.0%`) false rejects and `0/234` (`0.0%`) `symtable` false positives on `V>0` Python deliverables. Online, `C1_Clean` proved **Pareto-dominant on tokens** (`0.9585x` overall, `0.9335x` on code, `0.9169x` late-stream) and reduced `EXPERIENCE.md` contamination from **`24/24` (`100%`) in `C0` to `0/24` (`0%`) in `C1_Clean`** (exact Fisher `p = 6.202e-14`), while raw `V` differences near the `V*=93.82` ceiling remained statistically null at `n=24` (`+0.4167`, `p=0.6875`).

---

## TL;DR Results (`V2-Final` Blind Holdout, `n=24` + Cumulative `416`-Candidate Audit)

| Arm / Cohort | Scope | Mean Score `V` | Mean Regret | Token Ratio vs `C0` | Durable `EXPERIENCE.md` Contamination | Verdict |
|---|---|---:|---:|---:|---:|---|
| **`C0` (`S0 + P0`)** | Holdout (`n=24`) | 91.2500 | 2.5694 | `1.0000x` (`91,879`/step) | **24 / 24** (`18` zero-diff, `6` bloated) | Baseline |
| **`C0_offline_S0G`** | Same-pool (`n=24`) | **92.0139** | **1.8056** | `1.0039x` (`92,241`/step) | — | `+0.7639` (`2` wins / `0` losses, `p=0.50`) |
| **`C1_Clean` (`S0G + P0_L2`)** | Holdout (`n=24`) | **91.6667** | **2.0833** | **`0.9585x`** (**`0.9335x`** code) | **0 / 24** (`17` L2-G2, `7` L2-G3; Fisher `p=6.202e-14`) | **Pareto-Dominant, Null on `V` (`p=0.6875`)** |
| **Safety Audit (`G_hard` + `F_static`)** | `416` cands (`V0+V1A+V2`) | — | — | `0` LLM tokens | `18/18` (`100%`) `V=0` caught; `0/17` FR; `0/234` `symtable` FP | **100% Safe & Zero-FP** |

![Level-2 EXPERIENCE.md Contamination Audit](results/figures/fig1_experience_contamination.png)

![Pareto Token Efficiency Across Stream Positions](results/figures/fig2_stream_token_ratio.png)

---

## Repository Structure

```text
├── ARCHITECTURE.md                  # Research architecture, CPT discipline, invariants
├── CITATION.cff                     # Citation metadata (this repo + arXiv:2610.14224v1)
├── LICENSE                          # MIT License
├── protocol.md                      # Pre-registered experimental protocol (H1-H3, N1-N5)
├── queue.json                       # Autonomous experiment queue & verified run ledger
├── requirements.txt                 # matplotlib & numpy (core src/ and tests/ use stdlib only)
├── .env.example                     # API key template (OPENROUTER_API_KEY, GEMINI_API_KEY)
├── benchmarks/mvp/                  # 27-task stratified benchmark (dev=9, test=18)
├── eval_hidden/                     # Physically isolated evaluators & reference probes
├── config/
│   ├── frozen_selector_params.json  # Frozen V1 selector hyperparameters + SHA-256
│   ├── streams_manifest.json        # Frozen shuffled task streams & seeds
│   ├── v2_final_manifest.json       # Frozen V2-Final holdout manifest (12 tasks x 2 streams)
│   └── v2_final_freeze.json         # Cryptographic SHA-256 freeze manifest (7 files)
├── docs/upstream_map.md             # Interface map of pinned google-research/harness2
├── src/
│   ├── selector/                    # static_delivery_gate.py (frozen), listwise_v2.py (frozen), V1 selectors
│   ├── pool/                        # harness_diff_metrics.py (frozen), SKEP & patch hooks
│   ├── guards/                      # anti_leakage_guard.py, token_ledger.py
│   ├── llm/                         # Provider-agnostic client & MockLLMClient
│   └── eval/                        # harness_runtime.py (frozen), stream_runner.py (frozen), analyzers
├── scripts/
│   ├── generate_figures.py          # Generates 4 PNG+PDF figures directly from results/*.json
│   └── build_report_pdf.py          # Generates LaTeX source & compiles FINAL_RESEARCH_REPORT_V1_V2.pdf
├── results/
│   ├── FINAL_RESEARCH_REPORT_V1_V2.md
│   ├── FINAL_RESEARCH_REPORT_V1_V2.pdf
│   ├── MVP_RESEARCH_REPORT.md
│   ├── figures/                     # fig1..fig4 (.png @ 300 DPI + vector .pdf)
│   ├── report_src/                  # Generated LaTeX source (.tex)
│   └── *.json                       # Machine-readable audit & holdout reports (Q4, Q5, V0, V1-A, V2-Final)
└── tests/                           # 39 offline deterministic unit & anti-leakage tests ($0.00)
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

### 2. Run Offline Unit & Anti-Leakage Test Suite (`$0.00`)

```bash
python3 -m unittest discover -s tests -q
```

### 3. Verify Frozen SHA-256 Integrity (`config/v2_final_freeze.json`)

```bash
python3 -c '
import hashlib, json
freeze = json.load(open("config/v2_final_freeze.json"))
for path, expected in freeze["files"].items():
    actual = hashlib.sha256(open(path, "rb").read()).hexdigest()
    assert actual == expected, f"MISMATCH: {path}"
    print(f"OK  {path}  {actual[:16]}...")
print(f"Verified {len(freeze[\"files\"])}/{len(freeze[\"files\"])} frozen files.")
'
```

### 4. Regenerate Figures & Compile PDF Report

```bash
pip install -r requirements.txt
python3 scripts/generate_figures.py
python3 scripts/build_report_pdf.py
```
