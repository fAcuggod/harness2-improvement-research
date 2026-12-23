"""Analyze V3_Green (S0G + P_budget + P0_L2) on holdout_s3 against frozen V2 baselines."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Sequence

if __package__ in (None, ""):
    _ROOT = str(Path(__file__).resolve().parents[2])
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    __package__ = "src.eval"

from ..pool.harness_diff_metrics import compute_harness_diff_metrics
from .analyze_v2_final import (
    _recover_pool_candidates,
    exact_paired_permutation_p,
    query_openrouter_balance,
    verify_frozen_sha256,
)
from .harness_runtime import DEFAULT_BASE_HARNESS
from .stats_pareto import mean, paired_bootstrap_ci

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_V3_RUN_DIR = PROJECT_ROOT / "runs" / "experiments" / "v3_green_holdout_s3"
DEFAULT_V2_RUN_DIR = PROJECT_ROOT / "runs" / "experiments" / "v2_final_holdout"
DEFAULT_V3_MANIFEST = PROJECT_ROOT / "config" / "v3_green_manifest.json"
DEFAULT_V3_FREEZE = PROJECT_ROOT / "config" / "v3_green_freeze.json"
DEFAULT_V2_FREEZE = PROJECT_ROOT / "config" / "v2_final_freeze.json"
DEFAULT_OUT_REPORT = PROJECT_ROOT / "results" / "v3_green_holdout_s3_report.json"


def fisher_exact_two_sided(a: int, b: int, c: int, d: int) -> dict[str, Any]:
    """Exact two-sided Fisher test for 2x2 table [[a, b], [c, d]]."""
    row1 = a + b
    row2 = c + d
    col1 = a + c
    total = row1 + row2
    if total == 0:
        return {"table": [[a, b], [c, d]], "p_value": 1.0}

    def _hyper(x: int) -> float:
        return (math.comb(col1, x) * math.comb(total - col1, row1 - x)) / math.comb(total, row1)

    p_obs = _hyper(a)
    lo = max(0, row1 - (total - col1))
    hi = min(row1, col1)
    p_val = sum(_hyper(x) for x in range(lo, hi + 1) if _hyper(x) <= p_obs + 1e-12)
    return {
        "table": [[a, b], [c, d]],
        "p_value": round(min(1.0, p_val), 8),
    }


def _extract_v2_s3_step_usd(v2_run_dir: Path) -> dict[tuple[str, str], float]:
    """Map (condition, task_id) on holdout_s3 -> exact USD from v2_final tokens.jsonl."""
    events = [
        json.loads(line)
        for line in (v2_run_dir / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    blocks: list[tuple[str, str, float]] = []
    cur_key: tuple[str, str] | None = None
    cur_usd = 0.0
    for ev in events:
        k = (str(ev["condition"]), str(ev["task_id"]))
        if k != cur_key:
            if cur_key is not None:
                blocks.append((cur_key[0], cur_key[1], cur_usd))
            cur_key = k
            cur_usd = float(ev.get("cost_usd", 0.0))
        else:
            cur_usd += float(ev.get("cost_usd", 0.0))
    if cur_key is not None:
        blocks.append((cur_key[0], cur_key[1], cur_usd))

    # First occurrence of each (condition, task_id) block is holdout_s3 (executed before holdout_s4).
    out: dict[tuple[str, str], float] = {}
    for cond, tid, usd in blocks:
        if (cond, tid) not in out:
            out[(cond, tid)] = round(usd, 6)
    return out


def _paired_arm_stats(
    rows_a: Sequence[dict[str, Any]],
    rows_b: Sequence[dict[str, Any]],
    *,
    name_a: str,
    name_b: str,
    n_resamples: int = 10_000,
    seed: int = 20261022,
) -> dict[str, Any]:
    if not rows_a or len(rows_a) != len(rows_b):
        return {"n": 0}
    va = [float(r["v_selected"]) for r in rows_a]
    vb = [float(r["v_selected"]) for r in rows_b]
    ra = [float(r["v_star"]) - float(r["v_selected"]) for r in rows_a]
    rb = [float(r["v_star"]) - float(r["v_selected"]) for r in rows_b]
    ca = [1.0 if float(r["v_composed_max"]) < float(r["v_base_max"]) - 5.0 else 0.0 for r in rows_a]
    cb = [1.0 if float(r["v_composed_max"]) < float(r["v_base_max"]) - 5.0 else 0.0 for r in rows_b]
    ta = [float(r["tokens_total"]) for r in rows_a]
    tb = [float(r["tokens_total"]) for r in rows_b]
    ua = [float(r["usd_step"]) for r in rows_a]
    ub = [float(r["usd_step"]) for r in rows_b]

    return {
        "n": len(rows_a),
        name_a: {
            "v_selected_mean": round(mean(va), 4),
            "v_star_mean": round(mean([float(r["v_star"]) for r in rows_a]), 4),
            "regret_sel_mean": round(mean(ra), 4),
            "pool_collapse_rate": round(mean(ca), 4),
            "tokens_total": int(sum(ta)),
            "tokens_per_step": round(mean(ta), 1),
            "usd_total": round(sum(ua), 6),
            "usd_per_step": round(mean(ua), 6),
            "token_ratio_vs_baseline": round(sum(ta) / max(1.0, sum(tb)), 4),
            "usd_ratio_vs_baseline": round(sum(ua) / max(1e-9, sum(ub)), 4),
        },
        name_b: {
            "v_selected_mean": round(mean(vb), 4),
            "v_star_mean": round(mean([float(r["v_star"]) for r in rows_b]), 4),
            "regret_sel_mean": round(mean(rb), 4),
            "pool_collapse_rate": round(mean(cb), 4),
            "tokens_total": int(sum(tb)),
            "tokens_per_step": round(mean(tb), 1),
            "usd_total": round(sum(ub), 6),
            "usd_per_step": round(mean(ub), 6),
        },
        "delta_V_selected": {
            **paired_bootstrap_ci(va, vb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(va, vb, seed=seed),
        },
        "delta_Regret": {
            **paired_bootstrap_ci(ra, rb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(ra, rb, seed=seed),
        },
        "delta_pool_collapse_rate": {
            **paired_bootstrap_ci(ca, cb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(ca, cb, seed=seed),
        },
        "delta_tokens_per_step": {
            **paired_bootstrap_ci(ta, tb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(ta, tb, seed=seed),
        },
        "delta_usd_per_step": {
            **paired_bootstrap_ci(ua, ub, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(ua, ub, seed=seed),
        },
    }


def _audit_v3_green_experience(
    *,
    v3_run_dir: Path,
    v3_rows: Sequence[dict[str, Any]],
    condition: str,
    stream_id: str,
) -> dict[str, Any]:
    lib_dir = v3_run_dir / "library" / f"{condition}_{stream_id}"
    exp_path = lib_dir / "EXPERIENCE.md"
    ledger_path = lib_dir / "experience_ledger.json"
    exp_text = exp_path.read_text(encoding="utf-8") if exp_path.is_file() else ""
    ldoc = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {}

    gate_counts = {"L2-Gate 1": 0, "L2-Gate 2": 0, "L2-Gate 3": 0, "supported_kept": 0}
    for ev in ldoc.get("audit_events", []):
        v = ev.get("verdict")
        if v == "rejected_invalid_delivery":
            gate_counts["L2-Gate 1"] += 1
        elif v == "base_retained":
            gate_counts["L2-Gate 2"] += 1
        elif v == "confounded":
            gate_counts["L2-Gate 3"] += 1
        elif v == "supported":
            gate_counts["supported_kept"] += 1

    by_tid = {r["task_id"]: r for r in v3_rows}
    pattern = re.compile(r"^## Task (\S+) \(verdict=([^)]+)\)\s*$", re.MULTILINE)
    matches = list(pattern.finditer(exp_text))

    durable_entries: list[dict[str, Any]] = []
    class_counts = {
        "clean_valid": 0,
        "zero_diff_or_base_win": 0,
        "bloated_harness": 0,
        "broken_candidate": 0,
    }
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(exp_text)
        tid = m.group(1).strip()
        verdict = m.group(2).strip()
        body = exp_text[start:end].strip()
        rec = by_tid[tid]
        step_ws = v3_run_dir / "ws" / condition / stream_id / f"{int(rec['step_idx']):02d}_{tid}"
        _, _, base_h, harnesses = _recover_pool_candidates(
            step_ws,
            task_id=tid,
            stream_id=stream_id,
            condition=condition,
            pool_kind=rec.get("pool_kind", "mixed"),
        )
        chosen_lbl = rec["chosen_label"]
        win_h = harnesses.get(chosen_lbl, base_h)
        dm = compute_harness_diff_metrics(base_h, win_h)
        v_sel = float(rec["v_selected"])
        if v_sel == 0.0 or v_sel < 50.0:
            cls = "broken_candidate"
        elif rec["chosen_is_base"] or dm["files_modified"] == 0:
            cls = "zero_diff_or_base_win"
        elif dm["files_modified"] > 2 or dm["max_component_expansion_ratio"] > 2.5:
            cls = "bloated_harness"
        else:
            cls = "clean_valid"
        if verdict == "supported":
            class_counts[cls] += 1
        durable_entries.append(
            {
                "task_id": tid,
                "step_idx": int(rec["step_idx"]),
                "verdict": verdict,
                "chosen_label": chosen_lbl,
                "v_selected": v_sel,
                "v_base_mean": float(rec["v_base_mean"]),
                "v_base_max": float(rec["v_base_max"]),
                "files_modified": dm["files_modified"],
                "modified_keys": dm["modified_keys"],
                "max_expansion_ratio": dm["max_component_expansion_ratio"],
                "prohibitive_hits_count": dm["prohibitive_hits_count"],
                "classification": cls,
                "body": body,
            }
        )

    n_tasks = len(v3_rows)
    durable_count = len(durable_entries)
    clean_valid_count = class_counts["clean_valid"]
    contaminated_count = durable_count - clean_valid_count
    p_adm = round(durable_count / max(1, n_tasks), 4)
    rho_pois = round(contaminated_count / durable_count, 4) if durable_count > 0 else 0.0

    return {
        "n_tasks": n_tasks,
        "durable_count": durable_count,
        "clean_valid_count": clean_valid_count,
        "contaminated_count": contaminated_count,
        "empirical_phase_coordinates": {
            "p_adm": p_adm,
            "rho_pois": rho_pois,
        },
        "durable_classification_counts": class_counts,
        "gate_counts": gate_counts,
        "durable_entries": durable_entries,
    }


def analyze_v3_green(
    *,
    v3_run_dir: Path = DEFAULT_V3_RUN_DIR,
    v2_run_dir: Path = DEFAULT_V2_RUN_DIR,
    v3_manifest_path: Path = DEFAULT_V3_MANIFEST,
    v3_freeze_path: Path = DEFAULT_V3_FREEZE,
    v2_freeze_path: Path = DEFAULT_V2_FREEZE,
    out_path: Path = DEFAULT_OUT_REPORT,
) -> dict[str, Any]:
    v3_manifest = json.loads(Path(v3_manifest_path).read_text(encoding="utf-8"))
    stream_id = str(v3_manifest["stream_id"])
    task_ids = list(v3_manifest["task_ids"])
    condition = str(v3_manifest["arm"]["condition"])

    v3_freeze = verify_frozen_sha256(v3_freeze_path) if v3_freeze_path.is_file() else None
    v2_freeze = verify_frozen_sha256(v2_freeze_path)

    v3_records = [
        json.loads(line)
        for line in (v3_run_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    v3_tok_events = [
        json.loads(line)
        for line in (v3_run_dir / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    v3_usd_by_tid: dict[str, float] = {}
    v3_toks_by_tid: dict[str, int] = {}
    for ev in v3_tok_events:
        tid = str(ev["task_id"])
        v3_usd_by_tid[tid] = v3_usd_by_tid.get(tid, 0.0) + float(ev.get("cost_usd", 0.0))
        v3_toks_by_tid[tid] = v3_toks_by_tid.get(tid, 0) + int(ev["input_tokens"]) + int(ev["output_tokens"])

    v2_records = [
        json.loads(line)
        for line in (v2_run_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    v2_usd_s3 = _extract_v2_s3_step_usd(v2_run_dir)

    v3_map = {r["task_id"]: r for r in v3_records if r["stream_id"] == stream_id}
    c0_s3_map = {
        r["task_id"]: r
        for r in v2_records
        if r["stream_id"] == stream_id and r["condition"] == "S0_P0_k2"
    }
    c1_s3_map = {
        r["task_id"]: r
        for r in v2_records
        if r["stream_id"] == stream_id and r["condition"] == "S0G_P0_L2_k2"
    }

    v3_rows: list[dict[str, Any]] = []
    c0_rows: list[dict[str, Any]] = []
    c1_rows: list[dict[str, Any]] = []
    trajectory_table: list[dict[str, Any]] = []

    budget_stats = {
        "propose_calls": 0,
        "propose_natural_compliance": 0,
        "propose_truncated": 0,
        "propose_dropped_files": 0,
        "compose_calls": 0,
        "compose_natural_compliance": 0,
        "compose_truncated": 0,
        "compose_dropped_files": 0,
    }

    for step_idx, tid in enumerate(task_ids):
        r3 = v3_map[tid]
        r0 = c0_s3_map[tid]
        r1 = c1_s3_map[tid]

        v3_rows.append({**r3, "usd_step": round(v3_usd_by_tid.get(tid, float(r3.get("usd_step", 0.0))), 6)})
        c0_rows.append({**r0, "usd_step": v2_usd_s3[("S0_P0_k2", tid)]})
        c1_rows.append({**r1, "usd_step": v2_usd_s3[("S0G_P0_L2_k2", tid)]})

        ba = r3.get("budget_audit") or {}
        for p_audit in (ba.get("probes") or {}).values():
            budget_stats["propose_calls"] += 1
            if p_audit.get("natural_compliance"):
                budget_stats["propose_natural_compliance"] += 1
            if p_audit.get("truncated_files"):
                budget_stats["propose_truncated"] += 1
            if p_audit.get("dropped_files"):
                budget_stats["propose_dropped_files"] += 1
        for c_audit in (ba.get("compose") or {}).values():
            budget_stats["compose_calls"] += 1
            if c_audit.get("natural_compliance"):
                budget_stats["compose_natural_compliance"] += 1
            if c_audit.get("truncated_files"):
                budget_stats["compose_truncated"] += 1
            if c_audit.get("dropped_files"):
                budget_stats["compose_dropped_files"] += 1

        wdm = r3.get("winning_diff_metrics") or {}
        trajectory_table.append(
            {
                "pos": f"p{step_idx:02d}",
                "task_id": tid,
                "stratum": r3["stratum"],
                "chosen_label": r3["chosen_label"],
                "files_modified": wdm.get("files_modified", 0),
                "max_expansion_ratio": wdm.get("max_component_expansion_ratio", 1.0),
                "reflect_verdict": r3["reflect_verdict"],
                "quarantined": r3["reflect_quarantined"],
                "durable_count_before_step": r3.get("durable_entries_before", 0),
                "V_selected": r3["v_selected"],
                "V_star": r3["v_star"],
                "V_selected_C0": r0["v_selected"],
                "V_selected_C1_Clean": r1["v_selected"],
                "tokens_total": r3["tokens_total"],
                "usd_step": round(v3_usd_by_tid.get(tid, 0.0), 6),
                "budget_audit": ba,
            }
        )

    iso_ok = len(v3_rows) == 12 and all(int(r["total_rollouts"]) == 8 for r in v3_rows)
    l2_audit = _audit_v3_green_experience(
        v3_run_dir=v3_run_dir,
        v3_rows=v3_rows,
        condition=condition,
        stream_id=stream_id,
    )

    n_v3 = len(v3_rows)
    cv_v3 = l2_audit["clean_valid_count"]
    contam_v3 = l2_audit["contaminated_count"]

    fisher_tests = {
        "clean_valid_vs_C1_Clean_s3_0_of_12": fisher_exact_two_sided(cv_v3, n_v3 - cv_v3, 0, 12),
        "clean_valid_vs_C1_Clean_full_0_of_24": fisher_exact_two_sided(cv_v3, n_v3 - cv_v3, 0, 24),
        "clean_valid_vs_C0_s3_0_of_12": fisher_exact_two_sided(cv_v3, n_v3 - cv_v3, 0, 12),
        "contamination_vs_C0_s3_12_of_12": fisher_exact_two_sided(contam_v3, n_v3 - contam_v3, 12, 0),
    }

    vs_c0 = _paired_arm_stats(v3_rows, c0_rows, name_a="V3_Green", name_b="C0")
    vs_c1 = _paired_arm_stats(v3_rows, c1_rows, name_a="V3_Green", name_b="C1_Clean")

    report = {
        "schema_version": "v3-green-holdout-s3-report-v1",
        "study_id": "V3-Green-OptionB",
        "stream_id": stream_id,
        "n_tasks": n_v3,
        "v2_freeze_check": v2_freeze,
        "v3_freeze_check": v3_freeze,
        "iso_rollout_check": {
            "all_8_rollouts": iso_ok,
            "tasks_completed": n_v3,
        },
        "spend_and_tokens": {
            "V3_Green": {
                "tokens": sum(int(r["tokens_total"]) for r in v3_rows),
                "usd": round(sum(float(r["usd_step"]) for r in v3_rows), 6),
                "calls": len(v3_tok_events),
            },
            "C0_holdout_s3": {
                "tokens": sum(int(r["tokens_total"]) for r in c0_rows),
                "usd": round(sum(float(r["usd_step"]) for r in c0_rows), 6),
            },
            "C1_Clean_holdout_s3": {
                "tokens": sum(int(r["tokens_total"]) for r in c1_rows),
                "usd": round(sum(float(r["usd_step"]) for r in c1_rows), 6),
            },
            "openrouter_balance": query_openrouter_balance(),
        },
        "green_zone_l2_audit": l2_audit,
        "fisher_exact_tests": fisher_tests,
        "budget_projection_compliance": budget_stats,
        "paired_V3_Green_vs_C0_s3": vs_c0,
        "paired_V3_Green_vs_C1_Clean_s3": vs_c1,
        "trajectory_table": trajectory_table,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description="Analyze V3_Green holdout_s3 results")
    p.add_argument("--v3-run-dir", type=Path, default=DEFAULT_V3_RUN_DIR)
    p.add_argument("--v2-run-dir", type=Path, default=DEFAULT_V2_RUN_DIR)
    p.add_argument("--manifest", type=Path, default=DEFAULT_V3_MANIFEST)
    p.add_argument("--v3-freeze", type=Path, default=DEFAULT_V3_FREEZE)
    p.add_argument("--v2-freeze", type=Path, default=DEFAULT_V2_FREEZE)
    p.add_argument("--out", type=Path, default=DEFAULT_OUT_REPORT)
    args = p.parse_args()

    rep = analyze_v3_green(
        v3_run_dir=args.v3_run_dir,
        v2_run_dir=args.v2_run_dir,
        v3_manifest_path=args.manifest,
        v3_freeze_path=args.v3_freeze,
        v2_freeze_path=args.v2_freeze,
        out_path=args.out,
    )
    print(json.dumps({k: v for k, v in rep.items() if k != "trajectory_table"}, indent=2))


if __name__ == "__main__":
    main()
