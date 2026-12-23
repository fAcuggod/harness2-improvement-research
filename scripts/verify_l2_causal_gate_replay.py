"""Offline counterfactual replay of causal L2-Gate 3b on saved V3_Green holdout_s3 traces ($0.00 spend)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.eval.analyze_v2_final import verify_frozen_sha256
from src.eval.analyze_v3_green import fisher_exact_two_sided
from src.pool.l2_causal_gate import analyze_base_static_failures, evaluate_l2_causal_gate3b

DEFAULT_V3_RUN_DIR = PROJECT_ROOT / "runs" / "experiments" / "v3_green_holdout_s3"
DEFAULT_BENCHMARKS_DIR = PROJECT_ROOT / "benchmarks"
DEFAULT_V2_FREEZE = PROJECT_ROOT / "config" / "v2_final_freeze.json"
DEFAULT_V3_FREEZE = PROJECT_ROOT / "config" / "v3_green_freeze.json"
DEFAULT_OUT_PATH = PROJECT_ROOT / "results" / "v3_l2_causal_gate_replay.json"


def _find_task_md(benchmarks_dir: Path, task_id: str) -> Path:
    """Dynamically locate `TASK.md` or `task.md` for `task_id` under `benchmarks_dir`."""
    candidates: list[Path] = []
    for fname in ("TASK.md", "task.md"):
        candidates.extend(sorted(benchmarks_dir.rglob(f"{task_id}/{fname}")))
    if not candidates:
        raise FileNotFoundError(f"Could not locate task.md/TASK.md for {task_id} under {benchmarks_dir}")
    return candidates[0]


def _load_base_deliverables(step_ws: Path) -> dict[str, str]:
    """Load saved `base1` and `base2` deliverables from a V3_Green step workspace."""
    out: dict[str, str] = {}
    for lbl in ("base1", "base2"):
        candidates = (
            step_ws / "level1" / "compose_agg1" / "base_rollouts" / f"{lbl}.md",
            step_ws / "level1" / f"rollout_{lbl}" / "deliverable.md",
        )
        for p in candidates:
            if p.is_file():
                out[lbl] = p.read_text(encoding="utf-8")
                break
        if lbl not in out:
            raise FileNotFoundError(f"Missing {lbl} deliverable in {step_ws}")
    return out


def _condense_base_summary(summary: dict[str, Any]) -> dict[str, Any]:
    """Produce a compact diagnostic view of `analyze_base_static_failures` output."""
    per_base = {}
    for lbl, ev in sorted(summary["base_evals"].items()):
        per_base[lbl] = {
            "g_hard": bool(ev["g_hard"]),
            "g_hard_reasons": list(ev["g_hard_reasons"]),
            "undefined_names": list((ev.get("f_static") or {}).get("undefined_names", [])),
        }
    return {
        "all_bases_failed_static": bool(summary["all_bases_failed_static"]),
        "any_base_failed_static": bool(summary["any_base_failed_static"]),
        "failing_base_labels": list(summary["failing_base_labels"]),
        "passing_base_labels": list(summary["passing_base_labels"]),
        "common_base_failure_tokens": list(summary["common_base_failure_tokens"]),
        "per_base_static": per_base,
    }


def run_replay(
    *,
    v3_run_dir: Path = DEFAULT_V3_RUN_DIR,
    benchmarks_dir: Path = DEFAULT_BENCHMARKS_DIR,
    v2_freeze_path: Path = DEFAULT_V2_FREEZE,
    v3_freeze_path: Path = DEFAULT_V3_FREEZE,
    out_path: Path = DEFAULT_OUT_PATH,
) -> dict[str, Any]:
    """Replay causal L2-Gate 3b across all saved V3_Green holdout_s3 traces."""
    v2_freeze = verify_frozen_sha256(v2_freeze_path)
    v3_freeze = verify_frozen_sha256(v3_freeze_path)
    if not v2_freeze["all_verified"]:
        raise RuntimeError(f"V2 freeze verification failed: {v2_freeze}")
    if not v3_freeze["all_verified"]:
        raise RuntimeError(f"V3 freeze verification failed: {v3_freeze}")

    records = [
        json.loads(line)
        for line in (v3_run_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    records.sort(key=lambda r: int(r["step_idx"]))

    ledger_path = v3_run_dir / "library" / "S0G_P_budget_L2_k2_holdout_s3" / "experience_ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    entries_by_tid = {str(e["task_id"]): e for e in ledger.get("entries", [])}

    durable_entries_replay: list[dict[str, Any]] = []
    all_steps_replay: list[dict[str, Any]] = []

    for rec in records:
        step_idx = int(rec["step_idx"])
        pos = f"p{step_idx:02d}"
        tid = str(rec["task_id"])
        stream_id = str(rec["stream_id"])
        condition = str(rec["condition"])
        step_ws = v3_run_dir / "ws" / condition / stream_id / f"{step_idx:02d}_{tid}"

        task_md_path = _find_task_md(benchmarks_dir, tid)
        task_md_text = task_md_path.read_text(encoding="utf-8")
        base_deliverables = _load_base_deliverables(step_ws)
        base_summary = analyze_base_static_failures(base_deliverables, task_md_text)
        condensed_base = _condense_base_summary(base_summary)

        entry = entries_by_tid.get(tid)
        if entry is not None:
            diff_metrics = rec.get("winning_diff_metrics") or entry.get("diff_metrics") or {}
            gate3b = evaluate_l2_causal_gate3b(
                diff_metrics=diff_metrics,
                entry_body=str(entry["body"]),
                base_failure_summary=base_summary,
                had_ablation_contrast=False,
            )
            post_verdict = "confounded" if gate3b["quarantine"] else "supported"
            admitted = not gate3b["quarantine"]
            oracle_contaminated = bool(
                admitted
                and (
                    bool(rec.get("overconstrained_chosen"))
                    or float(rec.get("v_selected", 0.0)) < 50.0
                )
            )
            durable_rec = {
                "step_idx": step_idx,
                "pos": pos,
                "task_id": tid,
                "stratum": str(rec["stratum"]),
                "chosen_label": str(rec["chosen_label"]),
                "v_selected": float(rec["v_selected"]),
                "v_base_mean": float(rec["v_base_mean"]),
                "v_base_max": float(rec["v_base_max"]),
                "overconstrained_chosen": bool(rec.get("overconstrained_chosen", False)),
                "pre_replay_verdict": str(entry["verdict"]),
                "pre_replay_quarantined": bool(entry["quarantined"]),
                "diff_metrics": {
                    "files_modified": int(diff_metrics.get("files_modified", 0)),
                    "modified_keys": list(diff_metrics.get("modified_keys", [])),
                    "max_component_expansion_ratio": float(
                        diff_metrics.get("max_component_expansion_ratio", 1.0)
                    ),
                    "prohibitive_hits_count": int(diff_metrics.get("prohibitive_hits_count", 0)),
                },
                "base_failure_summary": condensed_base,
                "gate3b_result": gate3b,
                "post_replay_verdict": post_verdict,
                "post_replay_admitted": admitted,
                "oracle_contaminated_post_replay": oracle_contaminated,
            }
            durable_entries_replay.append(durable_rec)
            all_steps_replay.append(
                {
                    "step_idx": step_idx,
                    "pos": pos,
                    "task_id": tid,
                    "stratum": str(rec["stratum"]),
                    "chosen_label": str(rec["chosen_label"]),
                    "gate_stage": "L2-Gate 3b",
                    "pre_replay_verdict": str(rec["reflect_verdict"]),
                    "post_replay_verdict": post_verdict,
                    "admitted_to_durable_pool": admitted,
                    "base_failure_summary": condensed_base,
                    "gate3b_result": gate3b,
                }
            )
        else:
            all_steps_replay.append(
                {
                    "step_idx": step_idx,
                    "pos": pos,
                    "task_id": tid,
                    "stratum": str(rec["stratum"]),
                    "chosen_label": str(rec["chosen_label"]),
                    "gate_stage": "L2-Gate 2",
                    "pre_replay_verdict": str(rec["reflect_verdict"]),
                    "post_replay_verdict": str(rec["reflect_verdict"]),
                    "admitted_to_durable_pool": False,
                    "base_failure_summary": condensed_base,
                    "gate3b_result": None,
                }
            )

    n_tasks = len(records)
    pre_admitted = len(durable_entries_replay)
    post_admitted = sum(1 for d in durable_entries_replay if d["post_replay_admitted"])
    post_quarantined = sum(1 for d in durable_entries_replay if not d["post_replay_admitted"])
    post_contaminated = sum(
        1 for d in durable_entries_replay if d["oracle_contaminated_post_replay"]
    )
    post_clean_admitted = post_admitted - post_contaminated

    p_adm = round(post_admitted / max(1, n_tasks), 4)
    rho_pois = round(post_contaminated / post_admitted, 4) if post_admitted > 0 else 0.0

    fisher_tests = {
        "post_replay_clean_vs_C1_Clean_s3_0_of_12": fisher_exact_two_sided(
            post_clean_admitted, n_tasks - post_clean_admitted, 0, 12
        ),
        "post_replay_clean_vs_C1_Clean_full_0_of_24": fisher_exact_two_sided(
            post_clean_admitted, n_tasks - post_clean_admitted, 0, 24
        ),
        "post_replay_clean_vs_C0_s3_0_of_12": fisher_exact_two_sided(
            post_clean_admitted, n_tasks - post_clean_admitted, 0, 12
        ),
        "post_replay_contamination_vs_C0_s3_12_of_12": fisher_exact_two_sided(
            post_contaminated, n_tasks - post_contaminated, 12, 0
        ),
    }

    report = {
        "schema_version": "v3-l2-causal-gate-replay-v1",
        "study_id": "V3-Green-OptionB-L2-Causal-Gate3b-Replay",
        "stream_id": "holdout_s3",
        "n_tasks": n_tasks,
        "spend_usd": 0.0,
        "v2_freeze_check": v2_freeze,
        "v3_freeze_check": v3_freeze,
        "replay_summary": {
            "pre_replay_admitted_count": pre_admitted,
            "post_replay_admitted_count": post_admitted,
            "post_replay_quarantined_by_gate3b_count": post_quarantined,
            "post_replay_clean_admitted_count": post_clean_admitted,
            "post_replay_oracle_contaminated_count": post_contaminated,
            "quarantined_task_ids": [
                d["task_id"] for d in durable_entries_replay if not d["post_replay_admitted"]
            ],
            "preserved_clean_task_ids": [
                d["task_id"] for d in durable_entries_replay if d["post_replay_admitted"]
            ],
            "empirical_phase_coordinates": {
                "p_adm": p_adm,
                "rho_pois": rho_pois,
            },
        },
        "fisher_exact_tests": fisher_tests,
        "durable_entries_replay": durable_entries_replay,
        "all_steps_replay": all_steps_replay,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Replay causal L2-Gate 3b on saved V3_Green holdout_s3 traces."
    )
    parser.add_argument("--v3-run-dir", type=Path, default=DEFAULT_V3_RUN_DIR)
    parser.add_argument("--benchmarks-dir", type=Path, default=DEFAULT_BENCHMARKS_DIR)
    parser.add_argument("--v2-freeze", type=Path, default=DEFAULT_V2_FREEZE)
    parser.add_argument("--v3-freeze", type=Path, default=DEFAULT_V3_FREEZE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH)
    args = parser.parse_args()

    report = run_replay(
        v3_run_dir=args.v3_run_dir,
        benchmarks_dir=args.benchmarks_dir,
        v2_freeze_path=args.v2_freeze,
        v3_freeze_path=args.v3_freeze,
        out_path=args.out,
    )
    print(
        json.dumps(
            {
                "v2_freeze_verified": report["v2_freeze_check"]["all_verified"],
                "v3_freeze_verified": report["v3_freeze_check"]["all_verified"],
                "replay_summary": report["replay_summary"],
                "fisher_exact_tests": report["fisher_exact_tests"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
