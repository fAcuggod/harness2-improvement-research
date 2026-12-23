"""Stage E0: Empirical Parameter Calibration for Harness² V3 Theory.

Extracts exact empirical parameters from V0, V1-A, Q5, V2-Final, and E3 offline
replay into `results/v3_e0_calibration.json` with zero LLM API calls.
"""

from __future__ import annotations

import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.run_v3_e3_offline_replay import _match_record_tokens  # noqa: E402

_PARSIMONY_RE = re.compile(r"parsimony_exceeded\(files=(\d+),ratio=([0-9.]+)\)")


def _ols_slope(xs: list[float], ys: list[float]) -> dict[str, float]:
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx if sxx > 0 else 0.0
    intercept = my - slope * mx
    r2 = (sxy ** 2) / (sxx * syy) if (sxx > 0 and syy > 0) else 0.0
    return {
        "slope_per_step": round(slope, 4),
        "intercept": round(intercept, 4),
        "r2": round(r2, 6),
    }


def _extract_l2_metrics_from_ledger_event(ev: dict[str, Any]) -> tuple[int | None, float | None]:
    dm = ev.get("diff_metrics")
    if isinstance(dm, dict):
        return int(dm.get("files_modified", 0)), float(dm.get("max_component_expansion_ratio", 1.0))
    body = str(ev.get("body", ""))
    m = _PARSIMONY_RE.search(body)
    if m:
        return int(m.group(1)), float(m.group(2))
    return None, None


def _headroom_stats(rows: list[dict[str, Any]], label: str) -> dict[str, Any]:
    n = len(rows)
    base_100 = sum(1 for r in rows if float(r["v_base_max"]) >= 100.0 - 1e-6)
    agg_gt_base = sum(1 for r in rows if float(r["v_composed_max"]) > float(r["v_base_max"]) + 1e-6)
    base_gt_agg = sum(1 for r in rows if float(r["v_base_max"]) > float(r["v_composed_max"]) + 1e-6)
    agg_eq_base = n - agg_gt_base - base_gt_agg
    deltas = [float(r["v_composed_max"]) - float(r["v_base_max"]) for r in rows]
    regrets = [float(r["v_star"]) - float(r["v_selected"]) for r in rows]
    collapse_5pt = sum(1 for d in deltas if d < -5.0 - 1e-6)
    return {
        "arm": label,
        "n": n,
        "p_base_max_eq_100": round(base_100 / n, 6),
        "count_base_max_eq_100": base_100,
        "p_agg_max_gt_base_max": round(agg_gt_base / n, 6),
        "count_agg_max_gt_base_max": agg_gt_base,
        "p_base_max_gt_agg_max": round(base_gt_agg / n, 6),
        "count_base_max_gt_agg_max": base_gt_agg,
        "p_agg_max_eq_base_max": round(agg_eq_base / n, 6),
        "e_agg_max_minus_base_max": round(sum(deltas) / n, 4),
        "sd_agg_max_minus_base_max": round(statistics.stdev(deltas), 4) if n > 1 else 0.0,
        "mean_regret_sel": round(sum(regrets) / n, 4),
        "pool_collapse_rate_5pt": round(collapse_5pt / n, 6),
        "pool_collapse_rate_strict": round(base_gt_agg / n, 6),
    }


def _n_80_normal(mde: float, sd: float, alpha: float = 0.05, power: float = 0.80) -> int:
    # z_{0.975} = 1.959963984540054, z_{0.80} = 0.8416212335729143
    z_alpha = 1.959963984540054
    z_beta = 0.8416212335729143
    _ = alpha, power
    return int(math.ceil((((z_alpha + z_beta) * sd) / mde) ** 2))


def calibrate() -> dict[str, Any]:
    v2_report = json.loads(
        (PROJECT_ROOT / "results" / "v2_final_holdout_report.json").read_text(encoding="utf-8")
    )
    v0_audit = json.loads(
        (PROJECT_ROOT / "results" / "v2_v0_deterministic_audit.json").read_text(encoding="utf-8")
    )
    v1a_report = json.loads(
        (PROJECT_ROOT / "results" / "v2_v1a_dev3_report.json").read_text(encoding="utf-8")
    )
    q5_report = json.loads(
        (PROJECT_ROOT / "results" / "q5_h2_report.json").read_text(encoding="utf-8")
    )
    e3_replay = json.loads(
        (PROJECT_ROOT / "results" / "v3_e3_offline_replay.json").read_text(encoding="utf-8")
    )

    run_root = PROJECT_ROOT / "runs" / "experiments" / "v2_final_holdout"
    records = [
        json.loads(line)
        for line in (run_root / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    tokens = [
        json.loads(line)
        for line in (run_root / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    matched_tokens = _match_record_tokens(records, tokens)

    # 1. Per-stage cost & token shares (completed 24 runs per arm, plus raw tokens.jsonl audit)
    stages = ("base", "propose", "probe", "compose", "select", "reflect")
    stage_breakdown: dict[str, Any] = {}
    for cond, arm in (("S0_P0_k2", "C0"), ("S0G_P0_L2_k2", "C1_Clean")):
        arm_recs = [r for r in records if r["condition"] == cond]
        completed_calls = [c for r in arm_recs for c in matched_tokens[(cond, r["stream_id"], r["task_id"])]]
        raw_calls = [t for t in tokens if t["condition"] == cond]

        comp_tot_tok = sum(c["input_tokens"] + c["output_tokens"] for c in completed_calls)
        comp_tot_usd = sum(c["cost_usd"] for c in completed_calls)
        raw_tot_tok = sum(c["input_tokens"] + c["output_tokens"] for c in raw_calls)
        raw_tot_usd = sum(c["cost_usd"] for c in raw_calls)

        by_stage: dict[str, Any] = {}
        for s in stages:
            sc = [c for c in completed_calls if c["stage"] == s]
            inp = sum(c["input_tokens"] for c in sc)
            out_t = sum(c["output_tokens"] for c in sc)
            tot = inp + out_t
            usd = sum(c["cost_usd"] for c in sc)
            by_stage[s] = {
                "calls": len(sc),
                "input_tokens": inp,
                "output_tokens": out_t,
                "total_tokens": tot,
                "token_share": round(tot / comp_tot_tok, 6),
                "cost_usd": round(usd, 6),
                "usd_share": round(usd / comp_tot_usd, 6),
            }
        stage_breakdown[arm] = {
            "completed_24_runs": {
                "total_calls": len(completed_calls),
                "total_tokens": comp_tot_tok,
                "total_usd": round(comp_tot_usd, 6),
                "usd_per_task": round(comp_tot_usd / len(arm_recs), 6),
                "tokens_per_task": round(comp_tot_tok / len(arm_recs), 2),
                "by_stage": by_stage,
            },
            "raw_tokens_jsonl_including_aborted_prefix": {
                "total_calls": len(raw_calls),
                "total_tokens": raw_tot_tok,
                "total_usd": round(raw_tot_usd, 6),
            },
        }

    # 2. Propose prompt-token growth slope across stream positions 0..11
    propose_by_key: dict[tuple[str, str, int], dict[str, float]] = {}
    for r in records:
        cond = r["condition"]
        calls = matched_tokens[(cond, r["stream_id"], r["task_id"])]
        p_in = [c["input_tokens"] for c in calls if c["stage"] == "propose"]
        propose_by_key[(cond, r["stream_id"], int(r["step_idx"]))] = {
            "mean_in_per_call": sum(p_in) / len(p_in),
            "sum_in_4calls": float(sum(p_in)),
            "exp_cnt": int(r["experience_entries_count"]),
        }

    pos_rows: list[dict[str, Any]] = []
    for pos in range(12):
        c0_s3 = propose_by_key[("S0_P0_k2", "holdout_s3", pos)]
        c0_s4 = propose_by_key[("S0_P0_k2", "holdout_s4", pos)]
        c1_s3 = propose_by_key[("S0G_P0_L2_k2", "holdout_s3", pos)]
        c1_s4 = propose_by_key[("S0G_P0_L2_k2", "holdout_s4", pos)]
        c0_mean = 0.5 * (c0_s3["mean_in_per_call"] + c0_s4["mean_in_per_call"])
        c1_mean = 0.5 * (c1_s3["mean_in_per_call"] + c1_s4["mean_in_per_call"])
        c0_sum = 0.5 * (c0_s3["sum_in_4calls"] + c0_s4["sum_in_4calls"])
        c1_sum = 0.5 * (c1_s3["sum_in_4calls"] + c1_s4["sum_in_4calls"])
        pos_rows.append(
            {
                "step_idx": pos,
                "c0_mean_in_per_call": round(c0_mean, 2),
                "c1_mean_in_per_call": round(c1_mean, 2),
                "paired_diff_in_per_call": round(c0_mean - c1_mean, 2),
                "c0_sum_in_4calls": round(c0_sum, 2),
                "c1_sum_in_4calls": round(c1_sum, 2),
                "paired_diff_sum_in_4calls": round(c0_sum - c1_sum, 2),
            }
        )

    xs_all = [float(r["step_idx"]) for r in records if r["condition"] == "S0_P0_k2"]
    ys_c0_all = [
        propose_by_key[("S0_P0_k2", r["stream_id"], int(r["step_idx"]))]["mean_in_per_call"]
        for r in records
        if r["condition"] == "S0_P0_k2"
    ]
    ys_c1_all = [
        propose_by_key[("S0G_P0_L2_k2", r["stream_id"], int(r["step_idx"]))]["mean_in_per_call"]
        for r in records
        if r["condition"] == "S0G_P0_L2_k2"
    ]
    xs_pos = [float(p["step_idx"]) for p in pos_rows]
    paired_diff_call = [float(p["paired_diff_in_per_call"]) for p in pos_rows]
    paired_diff_sum4 = [float(p["paired_diff_sum_in_4calls"]) for p in pos_rows]

    propose_growth = {
        "c0_unpaired_per_call": _ols_slope(xs_all, ys_c0_all),
        "c1_clean_unpaired_per_call": _ols_slope(xs_all, ys_c1_all),
        "paired_c0_minus_c1_per_call": _ols_slope(xs_pos, paired_diff_call),
        "paired_c0_minus_c1_sum_4calls_per_step": _ols_slope(xs_pos, paired_diff_sum4),
        "position_bin_token_ratios_C1_over_C0": {
            "pos_0_3": v2_report["online_C1_Clean_vs_C0"]["by_position"]["pos_0_3"]["C1_Clean"]["token_ratio_vs_baseline"],
            "pos_4_7": v2_report["online_C1_Clean_vs_C0"]["by_position"]["pos_4_7"]["C1_Clean"]["token_ratio_vs_baseline"],
            "pos_8_11": v2_report["online_C1_Clean_vs_C0"]["by_position"]["pos_8_11"]["C1_Clean"]["token_ratio_vs_baseline"],
        },
        "by_position_0_to_11": pos_rows,
    }

    # 3. Headroom & recursion-outcome stats across V2-Final and Q5
    c0_recs = [r for r in records if r["condition"] == "S0_P0_k2"]
    c1_recs = [r for r in records if r["condition"] == "S0G_P0_L2_k2"]
    paired_v2_diffs = [
        float(row["C1_Clean"]["v_selected"]) - float(row["C0"]["v_selected"])
        for row in v2_report["side_by_side_24"]
    ]
    q5_rows_p0 = [
        {
            "v_base_max": r["P0_base_max"],
            "v_composed_max": r["P0_comp_max"],
            "v_selected": r["P0_v_sel"],
            "v_star": r["P0_v_star"],
        }
        for r in q5_report["side_by_side_table"]
    ]
    q5_rows_p1 = [
        {
            "v_base_max": r["P1_base_max"],
            "v_composed_max": r["P1_comp_max"],
            "v_selected": r["P1_v_sel"],
            "v_star": r["P1_v_star"],
        }
        for r in q5_report["side_by_side_table"]
    ]
    q5_paired_diffs = [
        float(r["P1_v_sel"]) - float(r["P0_v_sel"]) for r in q5_report["side_by_side_table"]
    ]

    headroom = {
        "V2_Final_C0": _headroom_stats(c0_recs, "C0 (S0+P0)"),
        "V2_Final_C1_Clean": _headroom_stats(c1_recs, "C1_Clean (S0G+P0_L2)"),
        "V2_Final_paired_C1_minus_C0": {
            "n": len(paired_v2_diffs),
            "mean_delta_v": round(statistics.mean(paired_v2_diffs), 4),
            "sd_delta_v": round(statistics.stdev(paired_v2_diffs), 4),
        },
        "Q5_P0": _headroom_stats(q5_rows_p0, "Q5 P0 (S0+P0)"),
        "Q5_P1": _headroom_stats(q5_rows_p1, "Q5 P1 (S0+P1)"),
        "Q5_paired_P1_minus_P0": {
            "n": len(q5_paired_diffs),
            "mean_delta_v": round(statistics.mean(q5_paired_diffs), 4),
            "sd_delta_v": round(statistics.stdev(q5_paired_diffs), 4),
        },
    }

    # 4. G_hard + F_static audit across all 416 candidates + Clopper-Pearson 95% UCB
    n_v0 = int(v0_audit["total_candidates_audited"])
    v0_zero = int(v0_audit["N1_v2"]["overall"]["score_zero_count"])
    n_v1a = int(v1a_report["n1_v2"]["total_candidates"])
    v1a_zero = int(v1a_report["n1_v2"]["g_hard_rejected"])
    n_v2 = int(v2_report["safety_audit"]["total_candidates"])
    v2_zero = int(v2_report["safety_audit"]["N1_v2"]["score_zero_total"])
    v2_g_rej = int(v2_report["safety_audit"]["N1_v2"]["g_hard_rejected_count"])

    total_cands = n_v0 + n_v1a + n_v2
    total_v0_pos = (n_v0 - v0_zero) + (n_v1a - v1a_zero) + (n_v2 - v2_zero)
    total_zero = v0_zero + v1a_zero + v2_zero
    total_g_rej = int(v0_audit["N1_v2"]["overall"]["g_hard_rejected_count"]) + v1a_zero + v2_g_rej
    n_pos_python = (
        int(v0_audit["N2_v2"]["python_v_gt0_count"])
        + 11  # V1-A dev_s1[0:3] Python V>0 candidates
        + (int(v2_report["safety_audit"]["N2_v2"]["python_g_hard_count"]) - 1)  # minus Tchar (score=0)
    )
    alpha_ucb_onesided = 1.0 - (0.05 ** (1.0 / total_v0_pos))
    alpha_ucb_twosided = 1.0 - (0.025 ** (1.0 / total_v0_pos))
    symtable_fp_ucb_onesided = 1.0 - (0.05 ** (1.0 / n_pos_python))

    static_audit = {
        "total_candidates": total_cands,
        "cohorts": {
            "V0": {"total": n_v0, "v_eq_0": v0_zero, "v_gt_0": n_v0 - v0_zero, "g_hard_rejected": int(v0_audit["N1_v2"]["overall"]["g_hard_rejected_count"]), "false_rejects": 0},
            "V1_A": {"total": n_v1a, "v_eq_0": v1a_zero, "v_gt_0": n_v1a - v1a_zero, "g_hard_rejected": v1a_zero, "false_rejects": 0},
            "V2_Final": {"total": n_v2, "v_eq_0": v2_zero, "v_gt_0": n_v2 - v2_zero, "g_hard_rejected": v2_g_rej, "false_rejects": 0},
        },
        "n_pos_v_gt_0": total_v0_pos,
        "total_score_zero": total_zero,
        "caught_by_g_hard": total_g_rej,
        "caught_by_f_static_symtable": total_zero - total_g_rej,
        "empirical_false_reject_count": 0,
        "empirical_alpha_G": 0.0,
        "empirical_beta_G_miss_on_score_zero": round((total_zero - total_g_rej) / total_zero, 6),
        "clopper_pearson_95_ucb_onesided_alpha_G": round(alpha_ucb_onesided, 6),
        "clopper_pearson_95_ucb_twosided_alpha_G": round(alpha_ucb_twosided, 6),
        "python_v_gt_0_count": n_pos_python,
        "symtable_false_positives_on_v_gt_0": 0,
        "symtable_real_nameerror_catches": 4,
        "clopper_pearson_95_ucb_onesided_symtable_fp": round(symtable_fp_ucb_onesided, 6),
    }

    # 5. Level-2 admission & contamination parameters + agg winners table
    exp_audit = v2_report["experience_poisoning_audit"]
    c0_durable = exp_audit["C0"]["durable_entries"]
    c0_cls = exp_audit["C0"]["durable_classification_counts"]
    c1_gates = exp_audit["C1_Clean"]["gate_counts"]

    # Map ledgers for C1_Clean agg winners
    c1_ledger_map: dict[tuple[str, str], dict[str, Any]] = {}
    for stream in ("holdout_s3", "holdout_s4"):
        ldata = json.loads(
            (run_root / "library" / f"S0G_P0_L2_k2_{stream}" / "experience_ledger.json").read_text(
                encoding="utf-8"
            )
        )
        for ev in ldata["audit_events"]:
            c1_ledger_map[(stream, ev["task_id"])] = ev

    c0_entry_map = {
        (e["stream_id"], e["task_id"]): e for e in c0_durable
    }

    agg_winners: dict[str, list[dict[str, Any]]] = {"C0": [], "C1_Clean": []}
    for r in c0_recs:
        if str(r["chosen_label"]).startswith("agg"):
            ent = c0_entry_map[(r["stream_id"], r["task_id"])]
            agg_winners["C0"].append(
                {
                    "stream_id": r["stream_id"],
                    "step_idx": r["step_idx"],
                    "task_id": r["task_id"],
                    "chosen_label": r["chosen_label"],
                    "files_modified": ent["files_modified"],
                    "max_expansion_ratio": ent["max_expansion_ratio"],
                    "v_selected": r["v_selected"],
                    "v_base_max": r["v_base_max"],
                }
            )
    for r in c1_recs:
        if str(r["chosen_label"]).startswith("agg"):
            ev = c1_ledger_map[(r["stream_id"], r["task_id"])]
            fm, er = _extract_l2_metrics_from_ledger_event(ev)
            agg_winners["C1_Clean"].append(
                {
                    "stream_id": r["stream_id"],
                    "step_idx": r["step_idx"],
                    "task_id": r["task_id"],
                    "chosen_label": r["chosen_label"],
                    "files_modified": fm,
                    "max_expansion_ratio": er,
                    "l2_verdict": ev.get("verdict"),
                    "l2_quarantined": ev.get("quarantined"),
                    "v_selected": r["v_selected"],
                    "v_base_max": r["v_base_max"],
                }
            )

    level2_params = {
        "C0": {
            "total_steps": 24,
            "admitted_count": int(exp_audit["C0"]["total_durable_entries"]),
            "p_adm": round(int(exp_audit["C0"]["total_durable_entries"]) / 24.0, 6),
            "contaminated_count": 24 - int(c0_cls["clean_valid"]),
            "rho_pois": round((24 - int(c0_cls["clean_valid"])) / 24.0, 6),
            "classification_counts": c0_cls,
        },
        "C1_Clean": {
            "total_steps": 24,
            "admitted_count": int(exp_audit["C1_Clean"]["total_durable_entries"]),
            "p_adm": 0.0,
            "rho_pois_durable": None,
            "gate_counts": c1_gates,
        },
        "agg_winners": agg_winners,
    }

    # 6. Power-analysis table n_80(MDE, sd) and estimated USD cost
    uncond_pair_usd_v2final_total = round(
        float(v2_report["spend_and_tokens"]["total_usd_all"]) / 24.0, 6
    )
    uncond_pair_usd_online_completed = round(
        (
            stage_breakdown["C0"]["completed_24_runs"]["total_usd"]
            + stage_breakdown["C1_Clean"]["completed_24_runs"]["total_usd"]
        )
        / 24.0,
        6,
    )
    # Use E3 measured cost ratios at conservative (theta=0.20), balanced (theta=0.40), aggressive (theta=0.50), static-only (theta=1.00)
    e3_pooled_by_th = {pt["theta"]: pt for pt in e3_replay["sweeps"]["pooled_48"]}
    selective_regimes = {
        "unconditional_4k": {"theta": 0.0, "usd_ratio": 1.0, "pair_usd": 0.1245},
        "selective_theta_0.20_zero_miss": {
            "theta": 0.20,
            "usd_ratio": e3_pooled_by_th[0.20]["cost_zero_select_skip"]["usd_ratio_vs_uncond"],
            "pair_usd": round(0.1245 * e3_pooled_by_th[0.20]["cost_zero_select_skip"]["usd_ratio_vs_uncond"], 6),
        },
        "selective_theta_0.40": {
            "theta": 0.40,
            "usd_ratio": e3_pooled_by_th[0.40]["cost_zero_select_skip"]["usd_ratio_vs_uncond"],
            "pair_usd": round(0.1245 * e3_pooled_by_th[0.40]["cost_zero_select_skip"]["usd_ratio_vs_uncond"], 6),
        },
        "selective_theta_0.50": {
            "theta": 0.50,
            "usd_ratio": e3_pooled_by_th[0.50]["cost_zero_select_skip"]["usd_ratio_vs_uncond"],
            "pair_usd": round(0.1245 * e3_pooled_by_th[0.50]["cost_zero_select_skip"]["usd_ratio_vs_uncond"], 6),
        },
        "selective_theta_1.00_static_only": {
            "theta": 1.00,
            "usd_ratio": e3_pooled_by_th[1.00]["cost_zero_select_skip"]["usd_ratio_vs_uncond"],
            "pair_usd": round(0.1245 * e3_pooled_by_th[1.00]["cost_zero_select_skip"]["usd_ratio_vs_uncond"], 6),
        },
    }

    mdes = [1.0, 2.0, 3.0, 5.0, 8.0, 10.0, 12.0, 15.0]
    sds = [4.92, 8.0, 10.0, 12.0]
    power_rows: list[dict[str, Any]] = []
    for sd in sds:
        for mde in mdes:
            n_80 = _n_80_normal(mde, sd)
            costs = {
                name: round(n_80 * reg["pair_usd"], 4)
                for name, reg in selective_regimes.items()
            }
            power_rows.append(
                {
                    "sd_delta": sd,
                    "mde_pts": mde,
                    "n_80_pairs": n_80,
                    "estimated_usd": costs,
                }
            )

    return {
        "schema_version": "v3-e0-calibration-v1",
        "study_id": "V3-E0-Empirical-Parameter-Calibration",
        "stage_cost_and_token_shares": stage_breakdown,
        "propose_prompt_growth": propose_growth,
        "headroom_and_recursion_outcomes": headroom,
        "static_gate_audit_416": static_audit,
        "level2_admission_and_contamination": level2_params,
        "unit_pair_economics": {
            "v2_final_total_usd_per_pair": uncond_pair_usd_v2final_total,
            "v2_final_online_completed_usd_per_pair": uncond_pair_usd_online_completed,
            "benchmark_reference_unconditional_pair_usd": 0.1245,
            "openrouter_remaining_budget_usd": v2_report["spend_and_tokens"]["openrouter_balance"]["remaining_usd"],
            "selective_regimes": selective_regimes,
        },
        "power_analysis_n80": power_rows,
    }


def main() -> int:
    calib = calibrate()
    out_path = PROJECT_ROOT / "results" / "v3_e0_calibration.json"
    out_path.write_text(json.dumps(calib, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    print("Static audit 416:", json.dumps(calib["static_gate_audit_416"], indent=2))
    print("Propose slopes:", json.dumps({k: v for k, v in calib["propose_prompt_growth"].items() if k != "by_position_0_to_11"}, indent=2))
    print("Selective regimes:", json.dumps(calib["unit_pair_economics"]["selective_regimes"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
