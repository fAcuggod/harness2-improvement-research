"""Stage E3: Zero-Dollar Offline Counterfactual Replay of Selective Level-1 Recursion.

Replays all 48 frozen V2-Final arm-tasks (24 C0 + 24 C1_Clean) in
`runs/experiments/v2_final_holdout/` using zero-leakage signals computed
exclusively from `(base1.md, base2.md, task.md)`.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.selector.selective_recursion import (  # noqa: E402
    compute_base_agreement_signals,
    select_base_when_skipped,
    should_trigger_recursion,
)

THETA_GRID: tuple[float, ...] = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 0.40, 0.50, 0.70, 1.0)


def _match_record_tokens(
    records: list[dict[str, Any]],
    tokens: list[dict[str, Any]],
) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    """Match each record to its exact final contiguous token call block.

    `tokens.jsonl` omits `stream_id` and `oc_test_02` in `C0` has an aborted
    partial prefix (12 calls, 50,723 tokens) prior to the completed run.
    Matching the contiguous block ending at `record['ts_utc']` whose token sum
    equals `record['tokens_total']` resolves every arm-task deterministically.
    """
    by_cond_task: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for t in tokens:
        by_cond_task.setdefault((t["condition"], t["task_id"]), []).append(t)
    for lst in by_cond_task.values():
        lst.sort(key=lambda x: x["ts_utc"])

    recs_by_cond_task: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in records:
        recs_by_cond_task.setdefault((r["condition"], r["task_id"]), []).append(r)

    matched: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for (cond, task_id), rlist in recs_by_cond_task.items():
        rlist_sorted = sorted(rlist, key=lambda x: x["ts_utc"])
        tlist = by_cond_task[(cond, task_id)]
        prev_end = -1
        for r in rlist_sorted:
            # Candidate calls before this record's completion timestamp and after previous record
            cand_indices = [
                idx
                for idx, t in enumerate(tlist)
                if idx > prev_end and t["ts_utc"] <= r["ts_utc"] + 1.0
            ]
            # Find suffix starting at a `stage == "base"` / `label == "base1"` whose token sum matches
            found_slice: list[dict[str, Any]] | None = None
            for start_pos, start_idx in enumerate(cand_indices):
                if tlist[start_idx]["stage"] != "base" or tlist[start_idx]["label"] != "base1":
                    continue
                sub = [tlist[idx] for idx in cand_indices[start_pos:]]
                if sum(x["input_tokens"] + x["output_tokens"] for x in sub) == r["tokens_total"]:
                    found_slice = sub
                    prev_end = cand_indices[-1]
                    break
            if found_slice is None:
                raise RuntimeError(
                    f"Exact token slice not found for {(cond, r['stream_id'], task_id)}"
                )
            matched[(cond, r["stream_id"], task_id)] = found_slice
    return matched


def _summarize_stage_costs(calls: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    stages = ("base", "propose", "probe", "compose", "select", "reflect")
    out: dict[str, dict[str, float]] = {}
    for s in stages:
        scalls = [c for c in calls if c["stage"] == s]
        inp = sum(int(c["input_tokens"]) for c in scalls)
        out_t = sum(int(c["output_tokens"]) for c in scalls)
        usd = sum(float(c["cost_usd"]) for c in scalls)
        out[s] = {
            "calls": len(scalls),
            "input_tokens": inp,
            "output_tokens": out_t,
            "total_tokens": inp + out_t,
            "cost_usd": round(usd, 8),
        }
    return out


def _evaluate_subset_at_theta(
    rows: list[dict[str, Any]],
    theta: float,
) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}

    triggers: list[bool] = []
    v_uncond: list[float] = []
    v_star_list: list[float] = []
    v_base1_policy: list[float] = []
    v_exp_rand_policy: list[float] = []
    v_oracle_base_policy: list[float] = []

    tok_uncond: list[float] = []
    usd_uncond: list[float] = []
    tok_sel_zero: list[float] = []
    usd_sel_zero: list[float] = []
    tok_sel_with_s0_2cand: list[float] = []
    usd_sel_with_s0_2cand: list[float] = []

    missed_gains = 0
    prevented_collapses_base1 = 0
    prevented_collapses_rand = 0
    triggered_reasons = {"g_hard_or_f_static": 0, "divergence_only": 0}

    for row in rows:
        sig = row["signals"]
        trig = should_trigger_recursion(sig, theta=theta)
        triggers.append(trig)

        if trig:
            if sig["any_g_hard_fail"] or sig["any_f_static_flag"]:
                triggered_reasons["g_hard_or_f_static"] += 1
            else:
                triggered_reasons["divergence_only"] += 1

        scores = row["pool_scores"]
        v_sel = float(row["v_selected"])
        v_st = float(row["v_star"])
        v_uncond.append(v_sel)
        v_star_list.append(v_st)

        tok_full = float(row["total_tokens"])
        usd_full = float(row["total_usd"])
        tok_base = float(row["stage_costs"]["base"]["total_tokens"])
        usd_base = float(row["stage_costs"]["base"]["cost_usd"])
        tok_s0 = float(row["stage_costs"]["select"]["total_tokens"])
        usd_s0 = float(row["stage_costs"]["select"]["cost_usd"])

        tok_uncond.append(tok_full)
        usd_uncond.append(usd_full)

        if trig:
            v_base1_policy.append(v_sel)
            v_exp_rand_policy.append(v_sel)
            v_oracle_base_policy.append(v_sel)
            tok_sel_zero.append(tok_full)
            usd_sel_zero.append(usd_full)
            tok_sel_with_s0_2cand.append(tok_full)
            usd_sel_with_s0_2cand.append(usd_full)
        else:
            picked = select_base_when_skipped(sig)
            v_b1 = float(scores[picked])
            v_rand = 0.5 * (float(scores["base1"]) + float(scores["base2"]))
            v_bmax = max(float(scores["base1"]), float(scores["base2"]))

            v_base1_policy.append(v_b1)
            v_exp_rand_policy.append(v_rand)
            v_oracle_base_policy.append(v_bmax)

            tok_sel_zero.append(tok_base)
            usd_sel_zero.append(usd_base)
            tok_sel_with_s0_2cand.append(tok_base + 0.5 * tok_s0)
            usd_sel_with_s0_2cand.append(usd_base + 0.5 * usd_s0)

            if float(row["v_composed_max"]) > float(row["v_base_max"]):
                missed_gains += 1
            if v_b1 > v_sel:
                prevented_collapses_base1 += 1
            if v_rand > v_sel:
                prevented_collapses_rand += 1

    mean_v_uncond = sum(v_uncond) / n
    mean_v_star = sum(v_star_list) / n
    mean_v_b1 = sum(v_base1_policy) / n
    mean_v_rand = sum(v_exp_rand_policy) / n
    mean_v_bmax = sum(v_oracle_base_policy) / n

    mean_tok_uncond = sum(tok_uncond) / n
    mean_usd_uncond = sum(usd_uncond) / n
    mean_tok_zero = sum(tok_sel_zero) / n
    mean_usd_zero = sum(usd_sel_zero) / n
    mean_tok_s02 = sum(tok_sel_with_s0_2cand) / n
    mean_usd_s02 = sum(usd_sel_with_s0_2cand) / n

    trig_cnt = sum(1 for x in triggers if x)
    skip_cnt = n - trig_cnt

    deltas_b1 = [a - b for a, b in zip(v_base1_policy, v_uncond)]
    deltas_rand = [a - b for a, b in zip(v_exp_rand_policy, v_uncond)]

    return {
        "theta": theta,
        "n": n,
        "trigger_count": trig_cnt,
        "skip_count": skip_cnt,
        "trigger_rate": round(trig_cnt / n, 6),
        "skip_rate": round(skip_cnt / n, 6),
        "triggered_reasons": triggered_reasons,
        "unconditional": {
            "v_selected_mean": round(mean_v_uncond, 4),
            "regret_mean": round(mean_v_star - mean_v_uncond, 4),
            "tokens_mean": round(mean_tok_uncond, 2),
            "usd_mean": round(mean_usd_uncond, 6),
        },
        "selective_base1_policy": {
            "v_mean": round(mean_v_b1, 4),
            "regret_mean": round(mean_v_star - mean_v_b1, 4),
            "delta_v_vs_uncond": round(mean_v_b1 - mean_v_uncond, 4),
            "delta_v_sd": round(statistics.stdev(deltas_b1), 4) if n > 1 else 0.0,
            "prevented_collapse_count": prevented_collapses_base1,
        },
        "selective_expected_random_policy": {
            "v_mean": round(mean_v_rand, 4),
            "regret_mean": round(mean_v_star - mean_v_rand, 4),
            "delta_v_vs_uncond": round(mean_v_rand - mean_v_uncond, 4),
            "delta_v_sd": round(statistics.stdev(deltas_rand), 4) if n > 1 else 0.0,
            "prevented_collapse_count": prevented_collapses_rand,
        },
        "selective_base_max_oracle_ref": {
            "v_mean": round(mean_v_bmax, 4),
            "delta_v_vs_uncond": round(mean_v_bmax - mean_v_uncond, 4),
        },
        "cost_zero_select_skip": {
            "tokens_mean": round(mean_tok_zero, 2),
            "usd_mean": round(mean_usd_zero, 6),
            "token_ratio_vs_uncond": round(mean_tok_zero / mean_tok_uncond, 6),
            "usd_ratio_vs_uncond": round(mean_usd_zero / mean_usd_uncond, 6),
            "token_savings_pct": round(100.0 * (1.0 - mean_tok_zero / mean_tok_uncond), 2),
            "usd_savings_pct": round(100.0 * (1.0 - mean_usd_zero / mean_usd_uncond), 2),
        },
        "cost_with_2cand_select_skip": {
            "tokens_mean": round(mean_tok_s02, 2),
            "usd_mean": round(mean_usd_s02, 6),
            "token_ratio_vs_uncond": round(mean_tok_s02 / mean_tok_uncond, 6),
            "usd_ratio_vs_uncond": round(mean_usd_s02 / mean_usd_uncond, 6),
            "token_savings_pct": round(100.0 * (1.0 - mean_tok_s02 / mean_tok_uncond), 2),
            "usd_savings_pct": round(100.0 * (1.0 - mean_usd_s02 / mean_usd_uncond), 2),
        },
        "missed_agg_gain_count": missed_gains,
    }


def run_replay() -> dict[str, Any]:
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

    rows: list[dict[str, Any]] = []
    for rec in records:
        cond = rec["condition"]
        stream_id = rec["stream_id"]
        step_idx = int(rec["step_idx"])
        task_id = rec["task_id"]
        arm = "C0" if cond == "S0_P0_k2" else "C1_Clean"

        tdir = run_root / "ws" / cond / stream_id / f"{step_idx:02d}_{task_id}"
        task_md = (tdir / "level1" / "compose_agg1" / "task.md").read_text(encoding="utf-8")
        base1_md = (
            tdir / "level1" / "compose_agg1" / "base_rollouts" / "base1.md"
        ).read_text(encoding="utf-8")
        base2_md = (
            tdir / "level1" / "compose_agg1" / "base_rollouts" / "base2.md"
        ).read_text(encoding="utf-8")

        signals = compute_base_agreement_signals(base1_md, base2_md, task_md)
        calls = matched_tokens[(cond, stream_id, task_id)]
        stage_costs = _summarize_stage_costs(calls)
        total_usd = sum(float(c["cost_usd"]) for c in calls)

        stratum_short = {
            "strict_contract": "sc",
            "over_constrain_prone": "oc",
            "open_analysis": "oa",
        }.get(rec["stratum"], rec["stratum"])

        rows.append(
            {
                "arm": arm,
                "condition": cond,
                "stream_id": stream_id,
                "step_idx": step_idx,
                "task_id": task_id,
                "stratum": rec["stratum"],
                "stratum_short": stratum_short,
                "chosen_label": rec["chosen_label"],
                "v_selected": rec["v_selected"],
                "v_star": rec["v_star"],
                "v_base_max": rec["v_base_max"],
                "v_composed_max": rec["v_composed_max"],
                "pool_scores": rec["pool_scores"],
                "total_tokens": rec["tokens_total"],
                "total_usd": round(total_usd, 8),
                "stage_costs": stage_costs,
                "signals": signals,
            }
        )

    c0_rows = [r for r in rows if r["arm"] == "C0"]
    c1_rows = [r for r in rows if r["arm"] == "C1_Clean"]

    sweeps = {
        "C0": [_evaluate_subset_at_theta(c0_rows, th) for th in THETA_GRID],
        "C1_Clean": [_evaluate_subset_at_theta(c1_rows, th) for th in THETA_GRID],
        "pooled_48": [_evaluate_subset_at_theta(rows, th) for th in THETA_GRID],
    }

    by_stratum: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for arm_name, sub_rows in (("C0", c0_rows), ("C1_Clean", c1_rows), ("pooled_48", rows)):
        by_stratum[arm_name] = {}
        for st in ("sc", "oc", "oa"):
            st_rows = [r for r in sub_rows if r["stratum_short"] == st]
            by_stratum[arm_name][st] = [
                _evaluate_subset_at_theta(st_rows, th) for th in THETA_GRID
            ]

    # Recommended canonical operating points (non-cherry-picked grid points)
    # Identify Pareto-nondominated points (maximizing delta_v_expected_random & usd_savings_pct)
    def _pareto_best(sweep_list: list[dict[str, Any]]) -> dict[str, Any]:
        # Pick highest theta among those with delta_v_vs_uncond >= 0 under expected_random
        non_neg = [
            pt
            for pt in sweep_list
            if pt["selective_expected_random_policy"]["delta_v_vs_uncond"] >= 0.0
            and pt["skip_count"] > 0
        ]
        if non_neg:
            return max(non_neg, key=lambda x: x["cost_zero_select_skip"]["usd_savings_pct"])
        return max(
            sweep_list,
            key=lambda x: x["selective_expected_random_policy"]["delta_v_vs_uncond"],
        )

    out = {
        "schema_version": "v3-e3-offline-replay-v1",
        "study_id": "V3-E3-Offline-Counterfactual-Replay",
        "anti_leakage_note": (
            "All trigger decisions depend exclusively on base1.md, base2.md, and task.md "
            "(G_hard, F_static, structural_divergence); no eval_hidden, pool_scores, agg*, "
            "or task_id prefixes are accessed."
        ),
        "theta_grid": list(THETA_GRID),
        "counts": {"C0": len(c0_rows), "C1_Clean": len(c1_rows), "pooled": len(rows)},
        "sweeps": sweeps,
        "by_stratum": by_stratum,
        "pareto_highlights": {
            "C0_best_non_negative_delta_v": _pareto_best(sweeps["C0"]),
            "C1_Clean_best_non_negative_delta_v": _pareto_best(sweeps["C1_Clean"]),
            "pooled_48_best_non_negative_delta_v": _pareto_best(sweeps["pooled_48"]),
        },
        "per_task_signals_and_outcomes": rows,
    }
    return out


def main() -> int:
    report = run_replay()
    out_path = PROJECT_ROOT / "results" / "v3_e3_offline_replay.json"
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {out_path}")
    for arm in ("C0", "C1_Clean", "pooled_48"):
        print(f"\n=== {arm} ===")
        for pt in report["sweeps"][arm]:
            b1 = pt["selective_base1_policy"]
            er = pt["selective_expected_random_policy"]
            cz = pt["cost_zero_select_skip"]
            c2 = pt["cost_with_2cand_select_skip"]
            print(
                f"theta={pt['theta']:4.2f} skip={pt['skip_rate']*100:5.1f}% ({pt['skip_count']:2d}/{pt['n']}) "
                f"USD_ratio={cz['usd_ratio_vs_uncond']:.4f} (-{cz['usd_savings_pct']:5.2f}%, 2cand:-{c2['usd_savings_pct']:5.2f}%) "
                f"dV(base1)={b1['delta_v_vs_uncond']:+6.3f} dV(rand)={er['delta_v_vs_uncond']:+6.3f} "
                f"missed_agg_gain={pt['missed_agg_gain_count']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
