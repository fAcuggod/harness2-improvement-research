"""V3 Green-Zone Runner (`V3_Green = S0G + P_budget + P0_L2`) on holdout streams.

Reuses frozen V2 components (`harness_runtime`, `listwise_v2`, `TokenLedger`,
`ExperienceLibrary`, `select_s0g`, `L2-Gates 1/2/3`) WITHOUT modifying any frozen file.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    _ROOT = str(Path(__file__).resolve().parents[2])
    if _ROOT not in sys.path:
        sys.path.insert(0, _ROOT)
    __package__ = "src.eval"

from ..guards.token_ledger import TokenLedger, sha256_file
from ..llm.client import (
    GeminiRESTClient,
    LLMClient,
    OpenAICompatClient,
    load_project_dotenv,
    make_workspace_llm_callable,
)
from ..pool.budgeted_proposal import (
    PROMPT_COMPOSE_BUDGETED,
    PROMPT_PROPOSE_BUDGETED,
    project_edits_to_budget,
)
from ..pool.extract_shared_constraints import extract_shared_constraints
from ..pool.harness_diff_metrics import compute_harness_diff_metrics
from ..pool.patch_hooks import build_p1_parallel_plan
from .evaluator_runner import (
    DEFAULT_BENCH_ROOT,
    DEFAULT_EVAL_HIDDEN_ROOT,
    evaluate_deliverable,
    load_benchmark_manifest,
)
from .harness_runtime import (
    DEFAULT_BASE_HARNESS,
    ExperienceLibrary,
    Level1PoolResult,
    _copy_task_base,
    apply_harness_edits,
    assign_anonymized_ids,
    execute_harness_rollout,
    parse_harness_edits_reply_detailed,
    run_level2_reflection,
    run_s0g_or_v2_selection,
    write_harness_tree,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_V3_MANIFEST = PROJECT_ROOT / "config" / "v3_green_manifest.json"
DEFAULT_OUT_DIR = PROJECT_ROOT / "runs" / "experiments" / "v3_green_holdout_s3"


def generate_level1_pool_budgeted(
    *,
    task_id: str,
    task_md: Path,
    source_dir: Path | None,
    work_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    condition: str,
    k: int = 2,
    library: ExperienceLibrary | None = None,
    base_harness: dict[str, str] | None = None,
    rollout_temperature: float = 0.4,
    proposer_temperature: float = 0.3,
    strict_edits: bool = False,
    max_files: int = 2,
    max_expansion_ratio: float = 2.40,
) -> tuple[Level1PoolResult, dict[str, Any]]:
    """Run exact 4k iso-rollout Harness2 Level-1 loop under P_budget."""
    if k < 1:
        raise ValueError("k must be >= 1")

    work_dir = Path(work_dir)
    base_h = dict(base_harness or DEFAULT_BASE_HARNESS)
    write_harness_tree(base_h, work_dir / "base_harness")

    # 1. k base rollouts under unmodified H_0
    base_rollouts: dict[str, str] = {}
    for i in range(1, k + 1):
        lbl = f"base{i}"
        base_rollouts[lbl] = execute_harness_rollout(
            harness=base_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="base",
            label=lbl,
            temperature=rollout_temperature,
        )

    # 2. 2k Propose (P_budget + projection) + 2k Probe rollouts
    p1_plan = build_p1_parallel_plan(k=k)
    probe_harnesses: dict[str, dict[str, str]] = {}
    probe_deliverables: dict[str, str] = {}
    probe_budget_audits: dict[str, dict[str, Any]] = {}
    dropped_edit_keys: list[str] = []
    partial_dropped_keys: list[str] = []
    parse_failures = 0
    raw_edit_keys_count = 0
    applied_edit_keys_count = 0

    for slot in p1_plan["propose_slots"]:
        lbl = slot["label"]
        dim = slot["dim"]
        prop_ws = work_dir / f"propose_{lbl}"
        _copy_task_base(task_md, source_dir, prop_ws)
        write_harness_tree(base_h, prop_ws / "base_harness")
        br_dir = prop_ws / "base_rollouts"
        br_dir.mkdir(exist_ok=True)
        for bl, btxt in base_rollouts.items():
            (br_dir / f"{bl}.md").write_text(btxt, encoding="utf-8")
        if library is not None:
            library.write_to_context(
                prop_ws / "library",
                quarantine_prohibitive=True,
                exclude_quarantined=True,
            )

        dim_desc = (
            "Task-invariant engineering/verification discipline"
            if dim == "INV"
            else "Domain-specific analysis/structure for this task family"
        )
        mission = PROMPT_PROPOSE_BUDGETED.format(dim=dim, dim_desc=dim_desc)
        llm_fn = make_workspace_llm_callable(
            client,
            ledger,
            task_id=task_id,
            condition=condition,
            stage="propose",
            temperature=proposer_temperature,
            response_mime_type="application/json",
        )
        reply = llm_fn(mission, prop_ws, f"propose.{lbl}")
        (prop_ws / "raw_reply.txt").write_text(reply, encoding="utf-8")
        edits, _, diag = parse_harness_edits_reply_detailed(reply, strict_edits=strict_edits)
        if not diag["parse_ok"]:
            parse_failures += 1
        raw_edit_keys_count += int(diag.get("raw_keys_count", 0))
        applied_edit_keys_count += int(diag.get("applied_keys_count", 0))
        dropped_edit_keys.extend(diag["dropped_keys"])
        if diag.get("partial_dropped_keys"):
            partial_dropped_keys.extend(diag["partial_dropped_keys"])
        if strict_edits and diag.get("total_silent_drop"):
            raise ValueError(
                f"Strict edits total silent drop in propose.{lbl}: raw={diag['raw_keys']}, dropped={diag['dropped_keys']}"
            )

        projected_edits, b_audit = project_edits_to_budget(
            base_h,
            edits,
            max_files=max_files,
            max_expansion_ratio=max_expansion_ratio,
        )
        probe_budget_audits[lbl] = b_audit
        (prop_ws / "budget_audit.json").write_text(
            json.dumps(b_audit, indent=2) + "\n", encoding="utf-8"
        )

        cand_h = apply_harness_edits(base_h, projected_edits)
        probe_harnesses[lbl] = cand_h
        write_harness_tree(cand_h, work_dir / "probe_harnesses" / lbl)

        probe_deliverables[lbl] = execute_harness_rollout(
            harness=cand_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="probe",
            label=lbl,
            temperature=rollout_temperature,
        )

    probe_edits_count = sum(
        1
        for h in probe_harnesses.values()
        for hk, hv in h.items()
        if hv != base_h.get(hk)
    )

    # 3. Deterministic 0-token shared-constraint extraction
    shared_report = extract_shared_constraints(base_h, probe_harnesses)
    (work_dir / "shared_constraints.json").write_text(
        json.dumps(shared_report, indent=2) + "\n", encoding="utf-8"
    )
    p1_plan = build_p1_parallel_plan(k=k, shared_constraints=shared_report)

    # 4. k Compose (P_budget + projection on agg1..aggk) + k Final rollouts
    composed_harnesses: dict[str, dict[str, str]] = {}
    composed_rollouts: dict[str, str] = {}
    compose_budget_audits: dict[str, dict[str, Any]] = {}

    for idx, slot in enumerate(p1_plan["compose_slots"], start=1):
        lbl = slot["label"]
        comp_ws = work_dir / f"compose_{lbl}"
        _copy_task_base(task_md, source_dir, comp_ws)
        write_harness_tree(base_h, comp_ws / "base_harness")
        br_dir = comp_ws / "base_rollouts"
        br_dir.mkdir(exist_ok=True)
        for bl, btxt in base_rollouts.items():
            (br_dir / f"{bl}.md").write_text(btxt, encoding="utf-8")
        pr_dir = comp_ws / "probes"
        pr_dir.mkdir(exist_ok=True)
        for pl, ptxt in probe_deliverables.items():
            p_sub = pr_dir / pl
            write_harness_tree(probe_harnesses[pl], p_sub / "harness")
            (p_sub / "deliverable.md").write_text(ptxt, encoding="utf-8")

        mission = PROMPT_COMPOSE_BUDGETED.format(slot=idx, k=k)
        llm_fn = make_workspace_llm_callable(
            client,
            ledger,
            task_id=task_id,
            condition=condition,
            stage="compose",
            temperature=proposer_temperature,
            response_mime_type="application/json",
        )
        reply = llm_fn(mission, comp_ws, f"compose.{lbl}")
        (comp_ws / "raw_reply.txt").write_text(reply, encoding="utf-8")
        edits, _, diag = parse_harness_edits_reply_detailed(reply, strict_edits=strict_edits)
        if not diag["parse_ok"]:
            parse_failures += 1
        raw_edit_keys_count += int(diag.get("raw_keys_count", 0))
        applied_edit_keys_count += int(diag.get("applied_keys_count", 0))
        dropped_edit_keys.extend(diag["dropped_keys"])
        if diag.get("partial_dropped_keys"):
            partial_dropped_keys.extend(diag["partial_dropped_keys"])
        if strict_edits and diag.get("total_silent_drop"):
            raise ValueError(
                f"Strict edits total silent drop in compose.{lbl}: raw={diag['raw_keys']}, dropped={diag['dropped_keys']}"
            )

        projected_edits, b_audit = project_edits_to_budget(
            base_h,
            edits,
            max_files=max_files,
            max_expansion_ratio=max_expansion_ratio,
        )
        compose_budget_audits[lbl] = b_audit
        (comp_ws / "budget_audit.json").write_text(
            json.dumps(b_audit, indent=2) + "\n", encoding="utf-8"
        )

        comp_h = apply_harness_edits(base_h, projected_edits)
        composed_harnesses[lbl] = comp_h
        write_harness_tree(comp_h, work_dir / "composed_harnesses" / lbl)

        composed_rollouts[lbl] = execute_harness_rollout(
            harness=comp_h,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=work_dir / f"rollout_{lbl}",
            client=client,
            ledger=ledger,
            task_id=task_id,
            condition=condition,
            stage="compose",
            label=lbl,
            temperature=rollout_temperature,
        )
        cr_dir = work_dir / "composed_rollouts"
        cr_dir.mkdir(exist_ok=True)
        (cr_dir / f"{lbl}.md").write_text(composed_rollouts[lbl], encoding="utf-8")

    composed_edits_count = sum(
        1
        for h in composed_harnesses.values()
        for hk, hv in h.items()
        if hv != base_h.get(hk)
    )

    pool_res = Level1PoolResult(
        task_id=task_id,
        pool_policy="P0_L2",
        k=k,
        total_rollouts=4 * k,
        base_rollouts=base_rollouts,
        composed_rollouts=composed_rollouts,
        composed_harnesses=composed_harnesses,
        shared_constraints_report=shared_report,
        skep_activated=False,
        probe_edits_count=probe_edits_count,
        composed_edits_count=composed_edits_count,
        dropped_edit_keys=dropped_edit_keys,
        partial_dropped_keys=partial_dropped_keys,
        parse_failures=parse_failures,
        raw_edit_keys_count=raw_edit_keys_count,
        applied_edit_keys_count=applied_edit_keys_count,
    )
    budget_audit_summary = {
        "probes": probe_budget_audits,
        "compose": compose_budget_audits,
    }
    (work_dir / "budget_audit_summary.json").write_text(
        json.dumps(budget_audit_summary, indent=2) + "\n", encoding="utf-8"
    )
    return pool_res, budget_audit_summary


def run_v3_green_experiment(
    *,
    manifest_path: Path,
    out_dir: Path,
    client: LLMClient,
    max_usd: float = 0.90,
    strict_edits: bool = True,
    resume: bool = True,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
) -> dict[str, Any]:
    """Execute V3_Green (S0G + P_budget + P0_L2) on the pre-registered holdout stream."""
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    arm = manifest["arm"]
    split = str(manifest["split"])
    stream_id = str(manifest["stream_id"])
    task_ids = list(manifest["task_ids"])
    condition = str(arm["condition"])
    pool_kind = str(arm["pool_kind"])
    k = int(arm["k"])
    max_files = int(arm.get("max_files", 2))
    max_expansion_ratio = float(arm.get("max_expansion_ratio", 2.40))
    run_id = str(manifest.get("study_id", "V3_Green"))

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    records_path = out_dir / "records.jsonl"
    tokens_path = out_dir / "tokens.jsonl"

    completed_tids: set[str] = set()
    if resume and records_path.is_file():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if rec.get("stream_id") == stream_id and rec.get("condition") == condition:
                tid = str(rec.get("task_id", ""))
                if tid:
                    completed_tids.add(tid)

    prior_usd = 0.0
    if resume and tokens_path.is_file():
        for line in tokens_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                prior_usd += float(json.loads(line).get("cost_usd", 0.0))
    effective_max_usd = max(0.0, float(max_usd) - prior_usd) if resume else float(max_usd)

    ledger = TokenLedger(
        tokens_path,
        run_id=run_id,
        max_usd_per_run=effective_max_usd,
    )

    exp_manifest = {
        "run_id": run_id,
        "manifest_path": str(manifest_path),
        "manifest_sha256": sha256_file(manifest_path),
        "split": split,
        "stream_id": stream_id,
        "condition": condition,
        "selector": "S0G",
        "proposal_policy": "P_budget",
        "l2_policy": "P0_L2",
        "pool_kind": pool_kind,
        "k": k,
        "max_files": max_files,
        "max_expansion_ratio": max_expansion_ratio,
        "max_usd": max_usd,
        "model": client.model,
        "started_ts_utc": time.time(),
    }
    (out_dir / "experiment_manifest.json").write_text(
        json.dumps(exp_manifest, indent=2) + "\n", encoding="utf-8"
    )

    bench_manifest = load_benchmark_manifest(bench_root)
    task_map = {t["task_id"]: t for t in bench_manifest["tasks"] if t["split"] == split}

    library = ExperienceLibrary(root_dir=out_dir / "library" / f"{condition}_{stream_id}")
    if completed_tids:
        library.load_from_disk()
    else:
        library.reset()

    new_records: list[dict[str, Any]] = []
    for step_idx, tid in enumerate(task_ids):
        if tid in completed_tids:
            continue
        tmeta = task_map[tid]
        task_md = bench_root / tmeta["task_md_rel"]
        source_dir = bench_root / tmeta["source_dir_rel"]
        step_ws = out_dir / "ws" / condition / stream_id / f"{step_idx:02d}_{tid}"

        durable_before = sum(1 for e in library.entries if not e.get("quarantined"))
        toks_before = ledger.total_tokens()
        usd_before = ledger.total_usd()

        pool_res, budget_audit = generate_level1_pool_budgeted(
            task_id=tid,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=step_ws / "level1",
            client=client,
            ledger=ledger,
            condition=condition,
            k=k,
            library=library,
            base_harness=DEFAULT_BASE_HARNESS,
            strict_edits=strict_edits,
            max_files=max_files,
            max_expansion_ratio=max_expansion_ratio,
        )

        raw_cands = pool_res.build_selection_candidates(pool_kind=pool_kind)
        lbl_to_anon = assign_anonymized_ids(
            sorted(raw_cands.keys()),
            task_id=tid,
            seed_salt=f"{stream_id}:{condition}:{pool_kind}",
        )
        anon_to_lbl = {v: k_lbl for k_lbl, v in lbl_to_anon.items()}
        anon_cands = {anon: raw_cands[lbl] for lbl, anon in lbl_to_anon.items()}

        v2_res = run_s0g_or_v2_selection(
            selector_mode="S0G",
            task_id=tid,
            task_md=task_md,
            source_dir=source_dir,
            anon_candidates=anon_cands,
            work_dir=step_ws,
            client=client,
            ledger=ledger,
            condition=condition,
        )
        chosen_anon = v2_res.chosen_id
        chosen_lbl = anon_to_lbl[chosen_anon]
        sel_why = v2_res.raw_reply
        pred_regime = v2_res.tau_det_regime
        gate_rejected_labels = [
            anon_to_lbl[aid] for aid in v2_res.rejected_ids if aid in anon_to_lbl
        ]
        gate_direct_winner = v2_res.direct_winner

        # Exact frozen Level-2 reflection with P0_L2 (L2-Gates 1/2/3 untouched)
        winning_harness = pool_res.composed_harnesses.get(chosen_lbl, DEFAULT_BASE_HARNESS)
        winning_diff_metrics = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, winning_harness)
        task_md_text = task_md.read_text(encoding="utf-8")
        reflect_entry = run_level2_reflection(
            task_id=tid,
            winning_label=chosen_lbl,
            winning_harness=winning_harness,
            base_harness=DEFAULT_BASE_HARNESS,
            selection_why=sel_why,
            work_dir=step_ws,
            client=client,
            ledger=ledger,
            condition=condition,
            library=library,
            quarantine_enabled=True,
            had_ablation_contrast=False,
            pool_policy="P0_L2",
            task_md_text=task_md_text,
            winning_deliverable=raw_cands.get(chosen_lbl),
            base_deliverables=pool_res.base_rollouts,
        )

        toks_delta = ledger.total_tokens() - toks_before
        usd_delta = round(ledger.total_usd() - usd_before, 6)
        durable_after = sum(1 for e in library.entries if not e.get("quarantined"))

        # Offline hidden evaluation (strictly AFTER all LLM calls for this task)
        all_labels = {**pool_res.base_rollouts, **pool_res.composed_rollouts}
        evals = {
            lbl: evaluate_deliverable(
                task_id=tid,
                split=split,
                deliverable_text=txt,
                eval_hidden_root=eval_hidden_root,
            )
            for lbl, txt in all_labels.items()
        }
        pool_scores = {lbl: evals[lbl].score for lbl in raw_cands}
        base_scores = [evals[lbl].score for lbl in pool_res.base_rollouts]
        comp_scores = [evals[lbl].score for lbl in pool_res.composed_rollouts]
        lengths = {lbl: len(txt) for lbl, txt in raw_cands.items()}
        longest_lbl = max(lengths, key=lambda l: (lengths[l], l))

        rec = {
            "ts_utc": time.time(),
            "run_id": run_id,
            "split": split,
            "stream_id": stream_id,
            "step_idx": step_idx,
            "task_id": tid,
            "stratum": tmeta["stratum"],
            "expected_regime": tmeta["expected_regime"],
            "condition": condition,
            "selector": "S0G",
            "proposal_policy": "P_budget",
            "pool_policy": "P0_L2",
            "pool_kind": pool_kind,
            "k": k,
            "total_rollouts": pool_res.total_rollouts,
            "probe_edits_count": pool_res.probe_edits_count,
            "composed_edits_count": pool_res.composed_edits_count,
            "dropped_edit_keys": list(pool_res.dropped_edit_keys),
            "partial_dropped_keys": list(pool_res.partial_dropped_keys),
            "raw_edit_keys_count": pool_res.raw_edit_keys_count,
            "applied_edit_keys_count": pool_res.applied_edit_keys_count,
            "parse_failures": pool_res.parse_failures,
            "budget_audit": budget_audit,
            "winning_diff_metrics": winning_diff_metrics,
            "gate_rejected_labels": gate_rejected_labels,
            "gate_direct_winner": gate_direct_winner,
            "durable_entries_before": durable_before,
            "durable_entries_after": durable_after,
            "experience_entries_count": len(library.entries),
            "chosen_label": chosen_lbl,
            "chosen_is_base": chosen_lbl in pool_res.base_rollouts,
            "chosen_is_longest": chosen_lbl == longest_lbl,
            "v_longest": pool_scores[longest_lbl],
            "v_selected": evals[chosen_lbl].score,
            "hard_contract_passed": evals[chosen_lbl].hard_contract_passed,
            "overconstrained_chosen": evals[chosen_lbl].overconstrained_triggered,
            "v_star": max(pool_scores.values()),
            "v_min": min(pool_scores.values()),
            "v_base_mean": sum(base_scores) / max(1, len(base_scores)),
            "v_base_max": max(base_scores) if base_scores else 0.0,
            "v_composed_max": max(comp_scores) if comp_scores else 0.0,
            "pool_scores": pool_scores,
            "predicted_regime": pred_regime,
            "reflect_verdict": reflect_entry["verdict"],
            "reflect_quarantined": reflect_entry["quarantined"],
            "reflect_appended": reflect_entry.get("appended", True),
            "tokens_total": toks_delta,
            "usd_step": usd_delta,
        }
        new_records.append(rec)
        with records_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")

    summary = {
        "run_id": run_id,
        "records_path": str(records_path),
        "tokens_path": str(tokens_path),
        "new_records": len(new_records),
        "prior_usd": round(prior_usd, 6),
        "session_token_summary": ledger.summary(),
        "total_usd_including_prior": round(prior_usd + ledger.total_usd(), 6),
    }
    (out_dir / "run_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def _build_client_from_manifest(manifest: dict[str, Any]) -> LLMClient:
    arm = manifest["arm"]
    backend = str(arm.get("backend", "openrouter"))
    model = str(arm.get("model", "google/gemini-3.5-flash-lite"))
    reasoning_effort = str(arm.get("reasoning_effort", "low"))
    if backend == "openrouter":
        return OpenAICompatClient(
            model=model,
            base_url="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            reasoning_effort=reasoning_effort,
        )
    if backend == "gemini":
        return GeminiRESTClient(model=model, thinking_budget=1024)
    raise ValueError(f"Unsupported backend {backend!r} in manifest")


def main() -> None:
    load_project_dotenv()
    p = argparse.ArgumentParser(description="Execute V3_Green (S0G + P_budget + P0_L2)")
    p.add_argument("--manifest", type=Path, default=DEFAULT_V3_MANIFEST)
    p.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    p.add_argument("--max-usd", type=float, default=0.90)
    p.add_argument("--strict-edits", action="store_true")
    p.add_argument("--resume", action="store_true")
    args = p.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    client = _build_client_from_manifest(manifest)
    summary = run_v3_green_experiment(
        manifest_path=args.manifest,
        out_dir=args.out_dir,
        client=client,
        max_usd=args.max_usd,
        strict_edits=args.strict_edits,
        resume=args.resume,
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
