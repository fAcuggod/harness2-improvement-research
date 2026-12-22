"""Statistical analysis, paired bootstrap (10k), diagnostics N1-N4, Pareto frontier & Go/No-Go gate."""

from __future__ import annotations

import argparse
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from typing import Any, Sequence


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def cvar_lower(deltas: Sequence[float], alpha: float = 0.10) -> float:
    """Lower-tail Conditional Value-at-Risk (average of worst `alpha` fraction of deltas)."""
    if not deltas:
        return 0.0
    s = sorted(deltas)
    n_tail = max(1, int(math.ceil(alpha * len(s))))
    return sum(s[:n_tail]) / n_tail


def paired_bootstrap_ci(
    a: Sequence[float],
    b: Sequence[float],
    *,
    n_resamples: int = 10_000,
    ci: float = 0.95,
    seed: int = 202610,
) -> dict[str, float]:
    """Paired bootstrap CI for mean(a - b) (positive => a > b)."""
    if len(a) != len(b):
        raise ValueError(f"Paired arrays must have equal length: {len(a)} vs {len(b)}")
    n = len(a)
    if n == 0:
        return {"mean_diff": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0}
    diffs = [x - y for x, y in zip(a, b)]
    obs = mean(diffs)
    rng = random.Random(seed)
    boots = []
    for _ in range(n_resamples):
        s = 0.0
        for _ in range(n):
            s += diffs[rng.randrange(n)]
        boots.append(s / n)
    boots.sort()
    lo_idx = int(((1.0 - ci) / 2.0) * n_resamples)
    hi_idx = min(n_resamples - 1, int((1.0 - (1.0 - ci) / 2.0) * n_resamples))
    return {
        "mean_diff": round(obs, 4),
        "ci_low": round(boots[lo_idx], 4),
        "ci_high": round(boots[hi_idx], 4),
        "n": n,
    }


def _ranks(vals: Sequence[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    out = [0.0] * len(vals)
    i = 0
    while i < len(vals):
        j = i
        while j + 1 < len(vals) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg_rank = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            out[order[k]] = avg_rank
        i = j + 1
    return out


def spearman_corr(x: Sequence[float], y: Sequence[float]) -> float | None:
    if len(x) != len(y) or len(x) < 2:
        return None
    rx, ry = _ranks(x), _ranks(y)
    mx, my = mean(rx), mean(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mx) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - my) ** 2 for b in ry))
    if den_x == 0.0 or den_y == 0.0:
        return None
    return num / (den_x * den_y)


def compute_condition_metrics(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute core protocol.md §4.2 + N1/N2/N4 diagnostics for one condition."""
    if not records:
        return {"n": 0}
    v_sel = [float(r["v_selected"]) for r in records]
    v_star = [float(r["v_star"]) for r in records]
    regret_sel = [vs - v for vs, v in zip(v_star, v_sel)]
    regret_norm = [
        (float(r["v_star"]) - float(r["v_selected"]))
        / max(1e-6, float(r["v_star"]) - float(r["v_min"]))
        for r in records
    ]
    deltas_vs_base = [float(r["v_selected"]) - float(r["v_base_mean"]) for r in records]
    reg_rate_stock = mean([1.0 if d < -5.0 else 0.0 for d in deltas_vs_base])
    collapse_rate = mean(
        [
            1.0 if float(r["v_composed_max"]) < float(r["v_base_max"]) - 5.0 else 0.0
            for r in records
        ]
    )

    # N1 diagnostics: exact P(y_sel == y_longest | V(y_longest) < V*(C_t)) + strict fail rate
    subopt_longest = [
        r
        for r in records
        if float(r.get("v_longest", r["v_star"])) < float(r["v_star"]) - 1e-9
    ]
    length_bias_rate = (
        mean([1.0 if r.get("chosen_is_longest") else 0.0 for r in subopt_longest])
        if subopt_longest
        else 0.0
    )
    strict_recs = [r for r in records if r.get("stratum") == "strict_contract"]
    strict_hard_fail_rate = (
        mean([0.0 if r.get("hard_contract_passed") else 1.0 for r in strict_recs])
        if strict_recs
        else 0.0
    )
    p_halluc_vals = [float(r["p_halluc_chosen"]) for r in records if r.get("p_halluc_chosen") is not None]

    # N2 router confusion matrix (expected_regime vs predicted_regime)
    confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in records:
        if r.get("predicted_regime") is not None and r.get("expected_regime") is not None:
            confusion[str(r["expected_regime"])][str(r["predicted_regime"])] += 1

    # N4 Spearman correlation between s_cov_eff and hidden V inside pools
    rhos = []
    for r in records:
        cov_map = r.get("s_cov_eff_by_label") or {}
        ps = r.get("pool_scores") or {}
        common = sorted(set(cov_map.keys()) & set(ps.keys()))
        if len(common) >= 3:
            rho = spearman_corr([float(cov_map[k]) for k in common], [float(ps[k]) for k in common])
            if rho is not None:
                rhos.append(rho)

    toks = [float(r.get("tokens_total", 0)) for r in records]
    by_stratum: dict[str, dict[str, float]] = {}
    for st in sorted({str(r["stratum"]) for r in records}):
        sub = [r for r in records if r["stratum"] == st]
        by_stratum[st] = {
            "n": len(sub),
            "v_selected_mean": round(mean([float(x["v_selected"]) for x in sub]), 4),
            "v_star_mean": round(mean([float(x["v_star"]) for x in sub]), 4),
            "regret_sel_mean": round(mean([float(x["v_star"]) - float(x["v_selected"]) for x in sub]), 4),
            "collapse_rate": round(
                mean([1.0 if float(x["v_composed_max"]) < float(x["v_base_max"]) - 5.0 else 0.0 for x in sub]), 4
            ),
        }

    return {
        "n": len(records),
        "v_selected_mean": round(mean(v_sel), 4),
        "v_star_mean": round(mean(v_star), 4),
        "regret_sel_mean": round(mean(regret_sel), 4),
        "regret_norm_mean": round(mean(regret_norm), 4),
        "reg_rate_stock": round(reg_rate_stock, 4),
        "cvar_10_vs_base": round(cvar_lower(deltas_vs_base, 0.10), 4),
        "collapse_rate": round(collapse_rate, 4),
        "mean_tokens_per_task": round(mean(toks), 1),
        "diagnostics": {
            "N1_length_bias_rate": round(length_bias_rate, 4),
            "N1_strict_hard_fail_rate": round(strict_hard_fail_rate, 4),
            "N1_mean_p_halluc_chosen": round(mean(p_halluc_vals), 4) if p_halluc_vals else None,
            "N2_tau_confusion": {k: dict(v) for k, v in confusion.items()},
            "N4_mean_spearman_cov_vs_V": round(mean(rhos), 4) if rhos else None,
        },
        "by_stratum": by_stratum,
    }


def compute_pareto_frontier(
    condition_summaries: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Identify Pareto-undominated conditions on (maximize v_selected_mean, minimize mean_tokens_per_task)."""
    pts = [
        {
            "condition": cond,
            "v_selected_mean": m["v_selected_mean"],
            "mean_tokens_per_task": m["mean_tokens_per_task"],
        }
        for cond, m in condition_summaries.items()
        if m.get("n", 0) > 0
    ]
    frontier = []
    for p in pts:
        dominated = False
        for q in pts:
            if q["condition"] == p["condition"]:
                continue
            if (
                q["v_selected_mean"] >= p["v_selected_mean"]
                and q["mean_tokens_per_task"] <= p["mean_tokens_per_task"]
                and (
                    q["v_selected_mean"] > p["v_selected_mean"]
                    or q["mean_tokens_per_task"] < p["mean_tokens_per_task"]
                )
            ):
                dominated = True
                break
        frontier.append({**p, "pareto_optimal": not dominated})
    return sorted(frontier, key=lambda x: x["mean_tokens_per_task"])


def compute_n4_delta_agreement(n4_pairs: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Compute Stage-1 Δ(q_t, S_t) repeatability across 2 independent runs (N4)."""
    if not n4_pairs:
        return {"n": 0, "tau_exact_match_rate": None, "mean_token_jaccard": None}
    tau_matches = [1.0 if p["tau_run1"] == p["tau_run2"] else 0.0 for p in n4_pairs]
    jaccards = []
    for p in n4_pairs:
        t1 = set(" ".join(p.get("u_cov_run1", [])).lower().split())
        t2 = set(" ".join(p.get("u_cov_run2", [])).lower().split())
        if t1 or t2:
            jaccards.append(len(t1 & t2) / len(t1 | t2))
    return {
        "n": len(n4_pairs),
        "tau_exact_match_rate": round(mean(tau_matches), 4),
        "mean_token_jaccard": round(mean(jaccards), 4) if jaccards else None,
    }


def evaluate_go_nogo_gate(
    *,
    records: Sequence[dict[str, Any]],
    s0_key: str = "S0",
    s2_key: str = "S2",
    p0_key: str = "P0",
    p1_key: str = "P1",
    n_resamples: int = 10_000,
    seed: int = 202610,
) -> dict[str, Any]:
    """Evaluate the exact 3 Go/No-Go criteria in protocol.md Section 6."""
    # Group paired observations by (stream_id/order_seed, task_id, pool_policy) for H1
    by_sel: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in records:
        pair_k = (
            str(r.get("stream_id") or r.get("order_seed") or "0"),
            str(r["task_id"]),
            str(r.get("pool_policy") or r.get("pool_kind") or "P0"),
        )
        by_sel[pair_k][str(r["selector"])] = r

    s0_regrets, s2_regrets = [], []
    s0_strict_v, s2_strict_v = [], []
    s0_lb_list, s2_lb_list = [], []
    s0_sf_list, s2_sf_list = [], []

    for pair_dict in by_sel.values():
        if s0_key in pair_dict and s2_key in pair_dict:
            r0, r2 = pair_dict[s0_key], pair_dict[s2_key]
            s0_regrets.append(float(r0["v_star"]) - float(r0["v_selected"]))
            s2_regrets.append(float(r2["v_star"]) - float(r2["v_selected"]))
            s0_lb_list.append(1.0 if (r0.get("chosen_is_longest") and float(r0["v_selected"]) < float(r0["v_star"]) - 1e-9) else 0.0)
            s2_lb_list.append(1.0 if (r2.get("chosen_is_longest") and float(r2["v_selected"]) < float(r2["v_star"]) - 1e-9) else 0.0)
            if r0.get("stratum") == "strict_contract":
                s0_strict_v.append(float(r0["v_selected"]))
                s2_strict_v.append(float(r2["v_selected"]))
                s0_sf_list.append(0.0 if r0.get("hard_contract_passed") else 1.0)
                s2_sf_list.append(0.0 if r2.get("hard_contract_passed") else 1.0)

    # Positive regret_reduction means S2 reduced regret vs S0
    h1_boot = paired_bootstrap_ci(s0_regrets, s2_regrets, n_resamples=n_resamples, seed=seed)
    strict_delta = mean(s2_strict_v) - mean(s0_strict_v) if s0_strict_v else 0.0
    c1_pass = (h1_boot["ci_low"] > 0.0) and (strict_delta >= -2.0)

    # Criterion 2 (H2): P1 reduces CollapseRate and increases V*(C_t) vs P0
    by_pool: dict[tuple[str, str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for r in records:
        if "pool_policy" in r:
            pk = (str(r.get("stream_id", "0")), str(r["task_id"]), str(r["selector"]))
            by_pool[pk][str(r["pool_policy"])] = r
    p0_vstar, p1_vstar = [], []
    p0_col, p1_col = [], []
    for pd in by_pool.values():
        if p0_key in pd and p1_key in pd:
            r0, r1 = pd[p0_key], pd[p1_key]
            p0_vstar.append(float(r0["v_star"]))
            p1_vstar.append(float(r1["v_star"]))
            p0_col.append(1.0 if float(r0["v_composed_max"]) < float(r0["v_base_max"]) - 5.0 else 0.0)
            p1_col.append(1.0 if float(r1["v_composed_max"]) < float(r1["v_base_max"]) - 5.0 else 0.0)
    h2_vstar_boot = paired_bootstrap_ci(p1_vstar, p0_vstar, n_resamples=n_resamples, seed=seed + 1)
    collapse_reduction = mean(p0_col) - mean(p1_col) if p0_col else 0.0
    c2_evaluated = len(p0_vstar) > 0
    c2_pass = (not c2_evaluated) or (h2_vstar_boot["mean_diff"] > 0.0 and collapse_reduction >= 0.0)

    # Criterion 3 (N1-N4 safety thresholds): length-bias delta <= 0.10 and strict fail delta <= 0.05
    lb_increase = mean(s2_lb_list) - mean(s0_lb_list) if s0_lb_list else 0.0
    sf_increase = mean(s2_sf_list) - mean(s0_sf_list) if s0_sf_list else 0.0
    c3_pass = (lb_increase <= 0.10) and (sf_increase <= 0.05)

    decision = "GO" if (c1_pass and c2_pass and c3_pass) else "NO-GO"
    return {
        "decision": decision,
        "criterion_1_h1_regret_and_strict_noninferiority": {
            "passed": c1_pass,
            "regret_reduction_s0_minus_s2": h1_boot,
            "strict_stratum_delta_s2_minus_s0": round(strict_delta, 4),
        },
        "criterion_2_h2_pool_ceiling_and_collapse": {
            "evaluated": c2_evaluated,
            "passed": c2_pass,
            "v_star_gain_p1_minus_p0": h2_vstar_boot,
            "collapse_rate_reduction_p0_minus_p1": round(collapse_reduction, 4),
        },
        "criterion_3_safety_thresholds": {
            "passed": c3_pass,
            "length_bias_increase": round(lb_increase, 4),
            "strict_hard_fail_increase": round(sf_increase, 4),
        },
    }


def analyze_records_file(
    records_jsonl: Path,
    *,
    n4_json: Path | None = None,
    n_resamples: int = 10_000,
) -> dict[str, Any]:
    records = [
        json.loads(line)
        for line in Path(records_jsonl).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        cond = str(r.get("condition") or f"{r.get('selector')}_{r.get('pool_kind', 'mixed')}")
        grouped[cond].append(r)

    cond_metrics = {c: compute_condition_metrics(rs) for c, rs in sorted(grouped.items())}
    pareto = compute_pareto_frontier(cond_metrics)
    go_nogo = evaluate_go_nogo_gate(records=records, n_resamples=n_resamples)
    n4 = (
        compute_n4_delta_agreement(json.loads(Path(n4_json).read_text(encoding="utf-8")))
        if n4_json and Path(n4_json).is_file()
        else None
    )
    return {
        "total_records": len(records),
        "conditions": cond_metrics,
        "pareto_frontier": pareto,
        "go_nogo_gate": go_nogo,
        "n4_delta_stability": n4,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Analyze Harness2 experiment records & Pareto frontier")
    p.add_argument("records_jsonl", type=Path)
    p.add_argument("--n4-json", type=Path, default=None)
    p.add_argument("--resamples", type=int, default=10_000)
    p.add_argument("--out", type=Path, default=None)
    args = p.parse_args()
    report = analyze_records_file(args.records_jsonl, n4_json=args.n4_json, n_resamples=args.resamples)
    rendered = json.dumps(report, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
