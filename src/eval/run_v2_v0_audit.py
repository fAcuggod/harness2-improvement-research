"""Phase V0 Deterministic Audit (0.00 USD) over all 204 existing candidates and 27 benchmark tasks.

Evaluates:
- N1_v2: G_hard false-reject rate P(V > 0 | G_hard == False) overall & per split
- N2_v2: symtable undefined_names FP rate on V == 100.0 & V > 0 (lists every flagged candidate)
- N5_v2: tau_det accuracy & confusion matrix separately on dev (9) & test (18)
- post_hoc_diagnostic: Q5 forensic simulation (q5_online_h2: G_hard, F_static ttl_sec, L2-Gate 1/2/3, bloat)
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..pool.harness_diff_metrics import compute_harness_diff_metrics
from ..pool.skep_prompts import strip_prohibitive_experience_lines
from ..selector.static_delivery_gate import (
    detect_task_regime_det,
    evaluate_candidate_static,
)
from .evaluator_runner import DEFAULT_BENCH_ROOT, load_benchmark_manifest
from .harness_runtime import (
    DEFAULT_BASE_HARNESS,
    apply_harness_edits,
    assign_anonymized_ids,
    evaluate_l2_structural_precheck,
    parse_harness_edits_reply,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FROZEN_K2_ROOT = PROJECT_ROOT / "runs" / "frozen_pools" / "k2"
DEFAULT_Q5_RUN_DIR = PROJECT_ROOT / "runs" / "experiments" / "q5_online_h2"
DEFAULT_OUT_PATH = PROJECT_ROOT / "results" / "v2_v0_deterministic_audit.json"


def _load_harness_dir(hdir: Path) -> dict[str, str]:
    if not hdir.is_dir():
        return dict(DEFAULT_BASE_HARNESS)
    out = dict(DEFAULT_BASE_HARNESS)
    for p in sorted(hdir.glob("C*.md")):
        out[p.name] = p.read_text(encoding="utf-8")
    return out


def _collect_q4_candidates(frozen_root: Path, split: str, split_tag: str, bench_root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    split_dir = frozen_root / split
    for pool_path in sorted(split_dir.glob("*/pool.json")):
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        hidden = json.loads((pool_path.parent / "hidden_scores.json").read_text(encoding="utf-8"))
        tid = pool["task_id"]
        task_md_text = (bench_root / split / tid / "task.md").read_text(encoding="utf-8")
        all_cands = {**pool["base_rollouts"], **pool["composed_rollouts"]}
        for lbl, txt in sorted(all_cands.items()):
            ev = evaluate_candidate_static(txt, task_md_text)
            items.append(
                {
                    "split_source": split_tag,
                    "split": split,
                    "task_id": tid,
                    "label": lbl,
                    "score": float(hidden[lbl]["score"]),
                    "hard_contract_passed": bool(hidden[lbl]["hard_contract_passed"]),
                    "static": ev,
                }
            )
    return items


def _collect_q5_candidates_and_runs(q5_dir: Path, bench_root: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records_path = q5_dir / "records.jsonl"
    records = [json.loads(line) for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    cand_items: list[dict[str, Any]] = []
    run_items: list[dict[str, Any]] = []

    for rec in records:
        tid = rec["task_id"]
        split = rec["split"]
        stream_id = rec["stream_id"]
        step_idx = int(rec["step_idx"])
        condition = rec["condition"]
        pool_kind = rec.get("pool_kind", "mixed")
        task_md_text = (bench_root / split / tid / "task.md").read_text(encoding="utf-8")
        step_ws = q5_dir / "ws" / condition / stream_id / f"{step_idx:02d}_{tid}"

        labels = ["base1", "base2", "agg1", "agg2"]
        lbl_to_anon = assign_anonymized_ids(
            sorted(labels),
            task_id=tid,
            seed_salt=f"{stream_id}:{condition}:{pool_kind}",
        )
        cand_texts: dict[str, str] = {}
        for lbl in labels:
            anon_id = lbl_to_anon[lbl]
            cpath = step_ws / "select_s0" / "candidates" / f"{anon_id}.md"
            cand_texts[lbl] = cpath.read_text(encoding="utf-8")

        # Sanity check alignment against base1.md in compose_agg1/base_rollouts/
        b1_ref = step_ws / "level1" / "compose_agg1" / "base_rollouts" / "base1.md"
        if b1_ref.is_file():
            assert cand_texts["base1"] == b1_ref.read_text(encoding="utf-8"), (
                f"Candidate alignment mismatch in {step_ws}"
            )

        pool_scores = rec["pool_scores"]
        for lbl in labels:
            ev = evaluate_candidate_static(cand_texts[lbl], task_md_text)
            cand_items.append(
                {
                    "split_source": "q5_online",
                    "split": split,
                    "stream_id": stream_id,
                    "step_idx": step_idx,
                    "condition": condition,
                    "task_id": tid,
                    "label": lbl,
                    "score": float(pool_scores[lbl]),
                    "hard_contract_passed": None,
                    "static": ev,
                }
            )

        # Reconstruct base & composed harnesses for Q5 forensic L2-Gate + bloat audit
        base_h = _load_harness_dir(step_ws / "level1" / "base_harness")
        composed_harnesses: dict[str, dict[str, str]] = {}
        for agg_lbl in ("agg1", "agg2"):
            raw_reply_p = step_ws / "level1" / f"compose_{agg_lbl}" / "raw_reply.txt"
            if raw_reply_p.is_file():
                edits, _ = parse_harness_edits_reply(raw_reply_p.read_text(encoding="utf-8"))
                composed_harnesses[agg_lbl] = apply_harness_edits(base_h, edits)
            else:
                composed_harnesses[agg_lbl] = dict(base_h)

        chosen_lbl = rec["chosen_label"]
        winning_h = composed_harnesses.get(chosen_lbl, base_h)
        diff_m = compute_harness_diff_metrics(base_h, winning_h)
        base_deliverables = {"base1": cand_texts["base1"], "base2": cand_texts["base2"]}
        pre = evaluate_l2_structural_precheck(
            winning_label=chosen_lbl,
            winning_harness=winning_h,
            base_harness=base_h,
            task_md_text=task_md_text,
            winning_deliverable=cand_texts[chosen_lbl],
            base_deliverables=base_deliverables,
        )

        # Simulate L2-Gate 3 using existing reflect outcome / winning diff
        sim_verdict = pre["verdict"]
        sim_gate = pre["gate"]
        sim_quarantined = pre["quarantined"]
        sim_appended = False
        if pre["allow_reflect"]:
            sim_appended = True
            exceeds_parsimony = (
                diff_m["files_modified"] > 2 or diff_m["max_component_expansion_ratio"] > 2.5
            )
            adds_prohib = diff_m["prohibitive_hits_count"] > 0
            # Check EXPERIENCE.md entry text if present for evidence contrast
            has_contrast = bool(pre["base_had_static_failure"]) or bool(rec.get("skep_activated"))
            if exceeds_parsimony:
                sim_verdict = "confounded"
                sim_gate = "L2-Gate 3 (parsimony)"
                sim_quarantined = True
            elif adds_prohib and not has_contrast:
                sim_verdict = "confounded"
                sim_gate = "L2-Gate 3 (prohibitive_no_contrast)"
                sim_quarantined = True
            else:
                sim_verdict = rec.get("reflect_verdict", "supported")
                sim_gate = "PASS_TO_REFLECT"
                sim_quarantined = bool(rec.get("reflect_quarantined", False))

        collapsed = float(rec["v_selected"]) < float(rec["v_base_max"]) or float(rec["v_selected"]) == 0.0
        run_items.append(
            {
                "stream_id": stream_id,
                "step_idx": step_idx,
                "condition": condition,
                "task_id": tid,
                "chosen_label": chosen_lbl,
                "v_selected": float(rec["v_selected"]),
                "v_base_max": float(rec["v_base_max"]),
                "v_star": float(rec["v_star"]),
                "collapsed_vs_base_max": collapsed,
                "original_reflect_verdict": rec.get("reflect_verdict"),
                "original_reflect_quarantined": rec.get("reflect_quarantined"),
                "diff_metrics": diff_m,
                "l2_sim_gate": sim_gate,
                "l2_sim_verdict": sim_verdict,
                "l2_sim_quarantined": sim_quarantined,
                "l2_sim_appended": sim_appended,
                "new_undefined_names": pre["new_undefined_names"],
                "chosen_g_hard": pre["g_hard"],
            }
        )

    return cand_items, run_items


def run_v0_audit(
    *,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    frozen_k2_root: Path = DEFAULT_FROZEN_K2_ROOT,
    q5_dir: Path = DEFAULT_Q5_RUN_DIR,
    out_path: Path = DEFAULT_OUT_PATH,
) -> dict[str, Any]:
    """Run full Phase V0 deterministic audit at $0.00 USD and write JSON report."""
    manifest = load_benchmark_manifest(bench_root)

    # 1. N5_v2: tau_det accuracy & confusion matrix separately on dev (9) and test (18)
    tau_det_by_split: dict[str, Any] = {}
    for split_name in ("dev", "test"):
        split_tasks = [t for t in manifest["tasks"] if t["split"] == split_name]
        cm = {
            "strict_contract": {"strict_contract": 0, "open_analysis": 0},
            "open_analysis": {"strict_contract": 0, "open_analysis": 0},
        }
        mismatches: list[dict[str, Any]] = []
        correct = 0
        for t in split_tasks:
            tid = t["task_id"]
            tmd = (bench_root / t["task_md_rel"]).read_text(encoding="utf-8")
            sdir = bench_root / t["source_dir_rel"]
            pred = detect_task_regime_det(tmd, source_dir=sdir)
            exp_raw = t["expected_regime"]
            exp_mapped = "open_analysis" if exp_raw == "open_analysis" else "strict_contract"
            pred_reg = pred["regime"]
            cm[exp_mapped][pred_reg] += 1
            if pred_reg == exp_mapped:
                correct += 1
            else:
                mismatches.append(
                    {
                        "task_id": tid,
                        "expected_raw": exp_raw,
                        "expected_mapped": exp_mapped,
                        "predicted": pred_reg,
                        "deliverable_kind": pred["deliverable_kind"],
                        "signals": pred["signals"],
                    }
                )
        total_n = len(split_tasks)
        tau_det_by_split[split_name] = {
            "total_tasks": total_n,
            "correct": correct,
            "accuracy": round(correct / max(1, total_n), 4),
            "confusion_matrix": cm,
            "mismatches": mismatches,
        }

    # 2. Collect all 204 candidates
    dev_cands = _collect_q4_candidates(frozen_k2_root, "dev", "dev_q4", bench_root)
    test_cands = _collect_q4_candidates(frozen_k2_root, "test", "test_q4", bench_root)
    q5_cands, q5_runs = _collect_q5_candidates_and_runs(q5_dir, bench_root)
    all_cands = dev_cands + test_cands + q5_cands

    # 3. N1_v2: false_reject_rate = P(V > 0 | G_hard == False) overall & per split
    def _n1_stats(cands: list[dict[str, Any]]) -> dict[str, Any]:
        rejected = [c for c in cands if not c["static"]["g_hard"]]
        false_rejected = [c for c in rejected if c["score"] > 0.0]
        zero_score = [c for c in cands if c["score"] == 0.0]
        zero_rejected = [c for c in zero_score if not c["static"]["g_hard"]]
        return {
            "total_candidates": len(cands),
            "g_hard_rejected_count": len(rejected),
            "false_reject_count": len(false_rejected),
            "false_reject_rate": round(len(false_rejected) / len(rejected), 6) if rejected else 0.0,
            "score_zero_count": len(zero_score),
            "score_zero_rejected_by_g_hard": len(zero_rejected),
            "false_reject_cases": [
                {
                    "split_source": c["split_source"],
                    "task_id": c["task_id"],
                    "label": c["label"],
                    "score": c["score"],
                    "reasons": c["static"]["g_hard_reasons"],
                }
                for c in false_rejected
            ],
        }

    n1_v2 = {
        "overall": _n1_stats(all_cands),
        "per_split": {
            "dev_q4": _n1_stats(dev_cands),
            "test_q4": _n1_stats(test_cands),
            "q5_online": _n1_stats(q5_cands),
        },
    }

    # 4. N2_v2: symtable undefined_names FP rate on V == 100.0 and V > 0
    python_passing_100 = [
        c
        for c in all_cands
        if c["static"]["deliverable_kind"] == "python"
        and c["static"]["g_hard"]
        and c["score"] == 100.0
    ]
    python_passing_gt0 = [
        c
        for c in all_cands
        if c["static"]["deliverable_kind"] == "python"
        and c["static"]["g_hard"]
        and c["score"] > 0.0
    ]
    python_all_ghard = [
        c
        for c in all_cands
        if c["static"]["deliverable_kind"] == "python" and c["static"]["g_hard"]
    ]

    flagged_100 = [
        c for c in python_passing_100 if c["static"]["f_static"].get("undefined_names")
    ]
    flagged_gt0 = [
        c for c in python_passing_gt0 if c["static"]["f_static"].get("undefined_names")
    ]
    flagged_all = [
        c for c in python_all_ghard if c["static"]["f_static"].get("undefined_names")
    ]

    def _fmt_flagged(c: dict[str, Any]) -> dict[str, Any]:
        return {
            "split_source": c["split_source"],
            "task_id": c["task_id"],
            "condition": c.get("condition"),
            "stream_id": c.get("stream_id"),
            "step_idx": c.get("step_idx"),
            "label": c["label"],
            "score": c["score"],
            "undefined_names": c["static"]["f_static"].get("undefined_names", []),
        }

    n2_v2 = {
        "python_v100_count": len(python_passing_100),
        "python_v100_flagged_count": len(flagged_100),
        "python_v100_flagged_rate": round(
            len(flagged_100) / max(1, len(python_passing_100)), 6
        ),
        "python_v_gt0_count": len(python_passing_gt0),
        "python_v_gt0_flagged_count": len(flagged_gt0),
        "python_v_gt0_flagged_rate": round(
            len(flagged_gt0) / max(1, len(python_passing_gt0)), 6
        ),
        "all_flagged_candidates": [_fmt_flagged(c) for c in flagged_all],
    }

    # 5. Post-hoc Q5 forensic simulation (strictly labeled post_hoc_diagnostic)
    q5_step0_s0_p0 = [
        c
        for c in q5_cands
        if c["stream_id"] == "test_s1"
        and c["step_idx"] == 0
        and c["condition"] == "S0_P0_k2"
        and c["label"] == "agg2"
    ]
    q5_step0_ttl_sec_flagged = bool(
        q5_step0_s0_p0
        and "ttl_sec" in q5_step0_s0_p0[0]["static"]["f_static"].get("undefined_names", [])
    )

    collapse_runs = [r for r in q5_runs if r["collapsed_vs_base_max"]]
    non_collapse_runs = [r for r in q5_runs if not r["collapsed_vs_base_max"]]

    def _bloat_summary(runs: list[dict[str, Any]]) -> dict[str, Any]:
        if not runs:
            return {"count": 0}
        files_mod = [r["diff_metrics"]["files_modified"] for r in runs]
        ratios = [r["diff_metrics"]["max_component_expansion_ratio"] for r in runs]
        deltas = [r["diff_metrics"]["delta_bytes_total"] for r in runs]
        prohib = [r["diff_metrics"]["prohibitive_hits_count"] for r in runs]
        return {
            "count": len(runs),
            "mean_files_modified": round(sum(files_mod) / len(runs), 3),
            "max_files_modified": max(files_mod),
            "gt2_files_modified_count": sum(1 for x in files_mod if x > 2),
            "mean_max_component_expansion_ratio": round(sum(ratios) / len(runs), 3),
            "max_component_expansion_ratio": max(ratios),
            "gt2_5x_expansion_count": sum(1 for x in ratios if x > 2.5),
            "mean_delta_bytes_total": round(sum(deltas) / len(runs), 1),
            "runs_with_prohibitive_hits": sum(1 for x in prohib if x > 0),
        }

    gate_counts: dict[str, int] = {}
    for r in q5_runs:
        g = r["l2_sim_gate"]
        gate_counts[g] = gate_counts.get(g, 0) + 1

    post_hoc_diagnostic = {
        "label": "post_hoc_diagnostic",
        "q5_total_candidates": len(q5_cands),
        "q5_score_zero_total": n1_v2["per_split"]["q5_online"]["score_zero_count"],
        "q5_score_zero_rejected_by_g_hard": n1_v2["per_split"]["q5_online"]["score_zero_rejected_by_g_hard"],
        "q5_test_s1_step0_s0_p0_agg2_score": q5_step0_s0_p0[0]["score"] if q5_step0_s0_p0 else None,
        "q5_test_s1_step0_s0_p0_agg2_undefined_names": (
            q5_step0_s0_p0[0]["static"]["f_static"].get("undefined_names", [])
            if q5_step0_s0_p0
            else []
        ),
        "q5_test_s1_step0_s0_p0_agg2_flags_ttl_sec": q5_step0_ttl_sec_flagged,
        "l2_gate_simulation_counts": gate_counts,
        "l2_gate_per_run": q5_runs,
        "bloat_stats": {
            "collapse_runs": _bloat_summary(collapse_runs),
            "non_collapse_runs": _bloat_summary(non_collapse_runs),
        },
    }

    report = {
        "schema_version": "v2-v0-audit-v1",
        "total_candidates_audited": len(all_cands),
        "candidate_counts_by_source": {
            "dev_q4": len(dev_cands),
            "test_q4": len(test_cands),
            "q5_online": len(q5_cands),
        },
        "N1_v2": n1_v2,
        "N2_v2": n2_v2,
        "N5_v2": tau_det_by_split,
        "post_hoc_diagnostic": post_hoc_diagnostic,
    }

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    report = run_v0_audit()
    compact = {
        "total_candidates_audited": report["total_candidates_audited"],
        "N1_v2_overall": {
            k: v for k, v in report["N1_v2"]["overall"].items() if k != "false_reject_cases"
        },
        "N1_v2_per_split": {
            sp: {k: v for k, v in d.items() if k != "false_reject_cases"}
            for sp, d in report["N1_v2"]["per_split"].items()
        },
        "N2_v2": report["N2_v2"],
        "N5_v2": report["N5_v2"],
        "post_hoc_summary": {
            k: v
            for k, v in report["post_hoc_diagnostic"].items()
            if k != "l2_gate_per_run"
        },
    }
    print(json.dumps(compact, indent=2))


if __name__ == "__main__":
    main()
