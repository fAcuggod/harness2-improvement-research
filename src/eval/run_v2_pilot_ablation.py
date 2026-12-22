"""Shared-Pool Offline Selector Ablation & Complete V1-A-Safe Report Generator."""

from __future__ import annotations

import argparse
import json
import os
import urllib.request
from pathlib import Path
from typing import Any

from ..guards.token_ledger import TokenLedger
from ..llm.client import LLMClient, OpenAICompatClient, load_project_dotenv
from ..pool.harness_diff_metrics import compute_harness_diff_metrics
from ..selector.static_delivery_gate import detect_task_regime_det, evaluate_candidate_static
from .evaluator_runner import (
    DEFAULT_BENCH_ROOT,
    DEFAULT_EVAL_HIDDEN_ROOT,
    evaluate_deliverable,
)
from .harness_runtime import (
    DEFAULT_BASE_HARNESS,
    apply_harness_edits,
    assign_anonymized_ids,
    parse_harness_edits_reply,
    run_s0_selection,
    run_s0g_or_v2_selection,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _read_existing_ledger_totals(tokens_path: Path) -> tuple[int, float]:
    if not tokens_path.is_file():
        return 0, 0.0
    toks = 0
    usd = 0.0
    for line in tokens_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        toks += int(ev.get("input_tokens", 0)) + int(ev.get("output_tokens", 0))
        usd += float(ev.get("cost_usd", 0.0))
    return toks, usd


def _query_openrouter_remaining_credits() -> float | None:
    load_project_dotenv()
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        return None
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/credits",
        headers={"Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))["data"]
    return round(float(data["total_credits"]) - float(data["total_usage"]), 6)


def _load_pool_from_step_ws(
    step_ws: Path,
    *,
    task_id: str,
    stream_id: str,
    condition: str,
    pool_kind: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, str]]:
    """Recover exact base1..2, agg1..2, anonymized map, and harnesses from step workspace."""
    base_h = dict(DEFAULT_BASE_HARNESS)
    bh_dir = step_ws / "level1" / "base_harness"
    if bh_dir.is_dir():
        for p in sorted(bh_dir.glob("C*.md")):
            base_h[p.name] = p.read_text(encoding="utf-8")

    labels = ["base1", "base2", "agg1", "agg2"]
    lbl_to_anon = assign_anonymized_ids(
        sorted(labels),
        task_id=task_id,
        seed_salt=f"{stream_id}:{condition}:{pool_kind}",
    )
    raw_cands: dict[str, str] = {}
    # For S0_P0_k2, select_s0/candidates has the exact anonymized deliverables;
    # for S_v2_P_v2_k2, select_s_v2 might have filtered out g_hard==False candidates,
    # so recover base from level1/compose_agg1/base_rollouts and agg1/agg2 from composed_harnesses/select_s_v2/select_s0!
    for lbl in ("base1", "base2"):
        bp = step_ws / "level1" / "compose_agg1" / "base_rollouts" / f"{lbl}.md"
        if bp.is_file():
            raw_cands[lbl] = bp.read_text(encoding="utf-8")
    for lbl in ("agg1", "agg2"):
        cp = step_ws / "level1" / "composed_rollouts" / f"{lbl}.md"
        if cp.is_file():
            raw_cands[lbl] = cp.read_text(encoding="utf-8")

    # Also check select_s0 or select_s_v2/candidates for any label not yet recovered
    for sel_sub in ("select_s0", "select_s_v2", "select_s0g"):
        cdir = step_ws / sel_sub / "candidates"
        if not cdir.is_dir():
            continue
        for lbl, anon_id in lbl_to_anon.items():
            if lbl not in raw_cands:
                cp = cdir / f"{anon_id}.md"
                if cp.is_file():
                    raw_cands[lbl] = cp.read_text(encoding="utf-8")

    # Wait: what if agg1/agg2 was filtered by G_hard in S_v2_P_v2_k2 and not mounted in select_s_v2?
    # Note execute_harness_rollout doesn't write deliverable.md inside rollout_agg*, so let's check
    # if raw_cands has all 4; if not, check rollout_* or raise a clear error.
    missing = [lbl for lbl in labels if lbl not in raw_cands]
    if missing:
        raise FileNotFoundError(
            f"Missing candidate texts {missing} in {step_ws} (select_s0/select_s_v2/compose_agg1)"
        )

    harnesses: dict[str, dict[str, str]] = {"base1": base_h, "base2": base_h}
    for agg_lbl in ("agg1", "agg2"):
        ch_dir = step_ws / "level1" / "composed_harnesses" / agg_lbl
        if ch_dir.is_dir():
            h = dict(base_h)
            for p in sorted(ch_dir.glob("C*.md")):
                h[p.name] = p.read_text(encoding="utf-8")
            harnesses[agg_lbl] = h
        else:
            raw_p = step_ws / "level1" / f"compose_{agg_lbl}" / "raw_reply.txt"
            if raw_p.is_file():
                edits, _ = parse_harness_edits_reply(raw_p.read_text(encoding="utf-8"))
                harnesses[agg_lbl] = apply_harness_edits(base_h, edits)
            else:
                harnesses[agg_lbl] = dict(base_h)

    return raw_cands, lbl_to_anon, base_h, harnesses


def run_pilot_ablation(
    *,
    run_dir: Path,
    client: LLMClient,
    max_usd_cumulative: float = 0.42,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
    out_report_path: Path = PROJECT_ROOT / "results" / "v2_v1a_safe_dev_report.json",
    query_credits: bool = True,
) -> dict[str, Any]:
    run_dir = Path(run_dir)
    records_path = run_dir / "records.jsonl"
    tokens_path = run_dir / "tokens.jsonl"
    records = [
        json.loads(line)
        for line in records_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    prior_toks, prior_usd = _read_existing_ledger_totals(tokens_path)
    if prior_usd >= max_usd_cumulative:
        raise RuntimeError(
            f"Cumulative spend ${prior_usd:.4f} already >= ${max_usd_cumulative:.4f} cap"
        )
    remaining_cap = max(0.0, max_usd_cumulative - prior_usd)
    ledger = TokenLedger(
        tokens_path,
        run_id=f"{run_dir.name}_ablation",
        max_usd_per_run=remaining_cap,
    )

    # Read exact selector tokens from Step 2 online run
    step2_sel_tokens: dict[tuple[str, str], int] = {}
    for line in tokens_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        if ev.get("stage") == "select":
            key = (str(ev["condition"]), str(ev["task_id"]))
            step2_sel_tokens[key] = step2_sel_tokens.get(key, 0) + int(ev["input_tokens"]) + int(ev["output_tokens"])

    ablation_cache_path = run_dir / "ablation_selectors.json"
    ablation_results: dict[str, dict[str, Any]] = {}
    if ablation_cache_path.is_file():
        ablation_results = json.loads(ablation_cache_path.read_text(encoding="utf-8"))

    # Run missing selectors on identical frozen pools & identical anonymized permutations
    for rec in records:
        cond = rec["condition"]
        tid = rec["task_id"]
        split = rec["split"]
        stream_id = rec["stream_id"]
        step_idx = int(rec["step_idx"])
        pool_kind = rec.get("pool_kind", "mixed")
        step_ws = run_dir / "ws" / cond / stream_id / f"{step_idx:02d}_{tid}"
        task_md = bench_root / split / tid / "task.md"
        source_dir = bench_root / split / tid / "source"

        raw_cands, lbl_to_anon, _, _ = _load_pool_from_step_ws(
            step_ws,
            task_id=tid,
            stream_id=stream_id,
            condition=cond,
            pool_kind=pool_kind,
        )
        anon_to_lbl = {v: k for k, v in lbl_to_anon.items()}
        anon_cands = {anon: raw_cands[lbl] for lbl, anon in lbl_to_anon.items()}

        missing_modes = ("S0G", "S_v2") if cond == "S0_P0_k2" else ("S0", "S0G")
        for sel_mode in missing_modes:
            cache_key = f"{cond}::{tid}::{sel_mode}"
            if cache_key in ablation_results:
                continue
            cur_usd = prior_usd + ledger.summary()["total_usd"]
            if cur_usd >= max_usd_cumulative:
                raise RuntimeError(
                    f"Aborting before {cache_key}: cumulative spend ${cur_usd:.4f} >= ${max_usd_cumulative:.4f}"
                )

            ab_ws = step_ws / "ablation"
            toks_before = ledger.total_tokens()
            if sel_mode == "S0":
                chosen_anon, sel_why = run_s0_selection(
                    task_id=tid,
                    task_md=task_md,
                    source_dir=source_dir,
                    anon_candidates=anon_cands,
                    work_dir=ab_ws,
                    client=client,
                    ledger=ledger,
                    condition=f"{cond}_ablation_S0",
                )
                chosen_lbl = anon_to_lbl[chosen_anon]
                toks_used = ledger.total_tokens() - toks_before
                ablation_results[cache_key] = {
                    "selector": sel_mode,
                    "chosen_anon": chosen_anon,
                    "chosen_label": chosen_lbl,
                    "selector_tokens": toks_used,
                    "direct_winner": False,
                    "rejected_labels": [],
                    "tau_det_regime": None,
                }
            else:
                v2_res = run_s0g_or_v2_selection(
                    selector_mode=sel_mode,
                    task_id=tid,
                    task_md=task_md,
                    source_dir=source_dir,
                    anon_candidates=anon_cands,
                    work_dir=ab_ws,
                    client=client,
                    ledger=ledger,
                    condition=f"{cond}_ablation_{sel_mode}",
                )
                chosen_anon = v2_res.chosen_id
                chosen_lbl = anon_to_lbl[chosen_anon]
                toks_used = ledger.total_tokens() - toks_before
                ablation_results[cache_key] = {
                    "selector": sel_mode,
                    "chosen_anon": chosen_anon,
                    "chosen_label": chosen_lbl,
                    "selector_tokens": toks_used,
                    "direct_winner": v2_res.direct_winner,
                    "rejected_labels": [anon_to_lbl[a] for a in v2_res.rejected_ids if a in anon_to_lbl],
                    "tau_det_regime": v2_res.tau_det_regime,
                }
            ablation_cache_path.write_text(
                json.dumps(ablation_results, indent=2) + "\n", encoding="utf-8"
            )

    # Offline hidden evaluation AFTER all LLM calls finish
    per_pool_reports: list[dict[str, Any]] = []
    all_eval_cands_n1: list[tuple[bool, float]] = []
    cells: dict[str, list[dict[str, Any]]] = {
        "C0_S0_P0": [],
        "C1a_S0G_P0": [],
        "C1b_S_v2_P0": [],
        "S0_P_v2": [],
        "C2_S0G_P_v2": [],
        "C3_S_v2_P_v2": [],
    }

    for rec in records:
        cond = rec["condition"]
        pool_pol = rec["pool_policy"]
        orig_sel = rec["selector"]
        tid = rec["task_id"]
        split = rec["split"]
        stream_id = rec["stream_id"]
        step_idx = int(rec["step_idx"])
        pool_kind = rec.get("pool_kind", "mixed")
        step_ws = run_dir / "ws" / cond / stream_id / f"{step_idx:02d}_{tid}"
        task_md = bench_root / split / tid / "task.md"
        source_dir = bench_root / split / tid / "source"
        task_md_text = task_md.read_text(encoding="utf-8")

        raw_cands, lbl_to_anon, base_h, harnesses = _load_pool_from_step_ws(
            step_ws,
            task_id=tid,
            stream_id=stream_id,
            condition=cond,
            pool_kind=pool_kind,
        )
        tau_det = detect_task_regime_det(task_md_text, source_dir=source_dir)

        cand_report: dict[str, Any] = {}
        for lbl in ("base1", "base2", "agg1", "agg2"):
            ev = evaluate_deliverable(
                task_id=tid,
                split=split,
                deliverable_text=raw_cands[lbl],
                eval_hidden_root=eval_hidden_root,
            )
            st = evaluate_candidate_static(raw_cands[lbl], task_md_text)
            all_eval_cands_n1.append((st["g_hard"], ev.score))
            cand_report[lbl] = {
                "anon_id": lbl_to_anon[lbl],
                "score": ev.score,
                "hard_contract_passed": ev.hard_contract_passed,
                "overconstrained_triggered": ev.overconstrained_triggered,
                "hallucination_flags": ev.hallucination_flags,
                "char_len": len(raw_cands[lbl]),
                "g_hard": st["g_hard"],
                "g_hard_reasons": st["g_hard_reasons"],
                "f_static": st["f_static"],
            }

        v_star = max(cand_report[l]["score"] for l in cand_report)
        v_base_max = max(cand_report["base1"]["score"], cand_report["base2"]["score"])
        v_comp_max = max(cand_report["agg1"]["score"], cand_report["agg2"]["score"])

        harness_diffs = {
            lbl: compute_harness_diff_metrics(base_h, harnesses[lbl])
            for lbl in ("agg1", "agg2")
        }

        # Collect selector results (S0, S0G, S_v2) for this pool
        sel_map: dict[str, Any] = {}
        orig_lbl = rec["chosen_label"]
        sel_map[orig_sel] = {
            "selector": orig_sel,
            "chosen_label": orig_lbl,
            "chosen_anon": lbl_to_anon[orig_lbl],
            "v_selected": cand_report[orig_lbl]["score"],
            "regret_sel": round(v_star - cand_report[orig_lbl]["score"], 4),
            "selector_tokens": step2_sel_tokens.get((cond, tid), 0),
            "direct_winner": bool(rec.get("gate_direct_winner", False)),
            "rejected_labels": rec.get("gate_rejected_labels", []),
            "tau_det_regime": rec.get("predicted_regime"),
        }
        for mode in ("S0", "S0G", "S_v2"):
            if mode == orig_sel:
                continue
            ab = ablation_results[f"{cond}::{tid}::{mode}"]
            clbl = ab["chosen_label"]
            sel_map[mode] = {
                "selector": mode,
                "chosen_label": clbl,
                "chosen_anon": ab["chosen_anon"],
                "v_selected": cand_report[clbl]["score"],
                "regret_sel": round(v_star - cand_report[clbl]["score"], 4),
                "selector_tokens": ab["selector_tokens"],
                "direct_winner": ab["direct_winner"],
                "rejected_labels": ab["rejected_labels"],
                "tau_det_regime": ab["tau_det_regime"],
            }

        s0_toks = max(1, sel_map["S0"]["selector_tokens"])
        for mode in ("S0", "S0G", "S_v2"):
            sel_map[mode]["selector_token_ratio_vs_S0"] = round(
                sel_map[mode]["selector_tokens"] / s0_toks, 4
            )

        # Populate 5-cell (+ S0_P_v2) summary
        if pool_pol == "P0":
            cells["C0_S0_P0"].append({"task_id": tid, **sel_map["S0"]})
            cells["C1a_S0G_P0"].append({"task_id": tid, **sel_map["S0G"]})
            cells["C1b_S_v2_P0"].append({"task_id": tid, **sel_map["S_v2"]})
        else:
            cells["S0_P_v2"].append({"task_id": tid, **sel_map["S0"]})
            cells["C2_S0G_P_v2"].append({"task_id": tid, **sel_map["S0G"]})
            cells["C3_S_v2_P_v2"].append({"task_id": tid, **sel_map["S_v2"]})

        per_pool_reports.append(
            {
                "condition": cond,
                "pool_policy": pool_pol,
                "stream_id": stream_id,
                "step_idx": step_idx,
                "task_id": tid,
                "stratum": rec["stratum"],
                "expected_regime": rec["expected_regime"],
                "tau_det": tau_det,
                "inv1": {
                    "probe_edits_count": rec["probe_edits_count"],
                    "composed_edits_count": rec["composed_edits_count"],
                    "dropped_edit_keys": rec["dropped_edit_keys"],
                    "parse_failures": rec["parse_failures"],
                    "total_rollouts": rec["total_rollouts"],
                    "raw_edit_keys_count": rec.get("raw_edit_keys_count"),
                    "applied_edit_keys_count": rec.get("applied_edit_keys_count"),
                },
                "inv5_parsimony": {
                    "skep_activated": rec["skep_activated"],
                    "parsimony_dropped_files": rec.get("parsimony_dropped_files", []),
                    "parsimony_reverted_files": rec.get("parsimony_reverted_files", []),
                    "agg2_keep_base": harness_diffs["agg2"]["files_modified"] == 0,
                    "harness_diffs": harness_diffs,
                },
                "l2_reflection": {
                    "reflect_verdict": rec["reflect_verdict"],
                    "reflect_quarantined": rec["reflect_quarantined"],
                    "reflect_appended": rec.get("reflect_appended", True),
                    "experience_entries_count": rec["experience_entries_count"],
                },
                "pool_summary": {
                    "v_star": v_star,
                    "v_base_max": v_base_max,
                    "v_comp_max": v_comp_max,
                },
                "candidates": cand_report,
                "selectors": sel_map,
            }
        )

    # Read EXPERIENCE.md files for P0 vs P_v2
    exp_texts: dict[str, str] = {}
    for cond in ("S0_P0_k2", "S_v2_P_v2_k2"):
        ep = run_dir / "library" / f"{cond}_dev_s1" / "EXPERIENCE.md"
        exp_texts[cond] = ep.read_text(encoding="utf-8") if ep.is_file() else ""

    n1_rejected = [sc for g, sc in all_eval_cands_n1 if not g]
    n1_false_rej = [sc for sc in n1_rejected if sc > 0.0]

    total_toks_all, total_usd_all = _read_existing_ledger_totals(tokens_path)
    remaining_credits = _query_openrouter_remaining_credits() if query_credits else None

    inc_toks = 0
    inc_usd = 0.0
    for line in tokens_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        ev = json.loads(line)
        if ev.get("task_id") == "sc_dev_02_cron_next":
            inc_toks += int(ev.get("input_tokens", 0)) + int(ev.get("output_tokens", 0))
            inc_usd += float(ev.get("cost_usd", 0.0))

    cell_means = {}
    for cname, rows in cells.items():
        if not rows:
            continue
        cell_means[cname] = {
            "n": len(rows),
            "v_selected_mean": round(sum(r["v_selected"] for r in rows) / len(rows), 4),
            "regret_sel_mean": round(sum(r["regret_sel"] for r in rows) / len(rows), 4),
            "selector_tokens_sum": sum(r["selector_tokens"] for r in rows),
            "rows": rows,
        }

    report = {
        "schema_version": "v2-v1a-safe-report-v1",
        "run_dir": str(run_dir),
        "total_tokens": total_toks_all,
        "total_usd_spent": round(total_usd_all, 6),
        "incremental_sc_dev_02_tokens": inc_toks,
        "incremental_sc_dev_02_usd": round(inc_usd, 6),
        "remaining_openrouter_balance_usd": remaining_credits,
        "n1_v2": {
            "total_candidates": len(all_eval_cands_n1),
            "g_hard_rejected": len(n1_rejected),
            "false_reject_count": len(n1_false_rej),
            "false_reject_rate": round(len(n1_false_rej) / len(n1_rejected), 6)
            if n1_rejected
            else 0.0,
        },
        "five_cell_comparison": cell_means,
        "experience_md": exp_texts,
        "per_pool_reports": per_pool_reports,
    }

    out_report_path = Path(out_report_path)
    out_report_path.parent.mkdir(parents=True, exist_ok=True)
    out_report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    load_project_dotenv()
    p = argparse.ArgumentParser(description="Shared-pool offline selector ablation for V1-A-Safe")
    p.add_argument("--run-dir", type=Path, default=PROJECT_ROOT / "runs" / "experiments" / "v2_v1a_safe_dev")
    p.add_argument("--model", default="google/gemini-3.5-flash-lite")
    p.add_argument("--reasoning-effort", default="low")
    p.add_argument("--max-usd", type=float, default=0.42)
    p.add_argument("--out", type=Path, default=PROJECT_ROOT / "results" / "v2_v1a_safe_dev_report.json")
    args = p.parse_args()

    client = OpenAICompatClient(
        model=args.model,
        base_url="https://openrouter.ai/api/v1",
        api_key_env="OPENROUTER_API_KEY",
        reasoning_effort=args.reasoning_effort,
    )
    report = run_pilot_ablation(
        run_dir=args.run_dir,
        client=client,
        max_usd_cumulative=args.max_usd,
        out_report_path=args.out,
    )
    print(
        json.dumps(
            {
                "total_tokens": report["total_tokens"],
                "total_usd_spent": report["total_usd_spent"],
                "remaining_openrouter_balance_usd": report["remaining_openrouter_balance_usd"],
                "five_cell_comparison": {
                    k: {kk: vv for kk, vv in v.items() if kk != "rows"}
                    for k, v in report["five_cell_comparison"].items()
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
