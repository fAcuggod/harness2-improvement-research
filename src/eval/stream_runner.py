"""Phase Q5 Online 2x2 (+3x2) Shuffled Stream Runner (H2 & H3, iso-rollout 4k, append-only)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any, Sequence

from ..guards.token_ledger import TokenLedger, sha256_file
from ..llm.client import (
    GeminiRESTClient,
    LLMClient,
    MockLLMClient,
    OpenAICompatClient,
    load_project_dotenv,
)
from ..selector.aggregator import SelectorParams
from .evaluator_runner import (
    DEFAULT_BENCH_ROOT,
    DEFAULT_EVAL_HIDDEN_ROOT,
    evaluate_deliverable,
    load_benchmark_manifest,
)
from .harness_runtime import (
    DEFAULT_BASE_HARNESS,
    ExperienceLibrary,
    assign_anonymized_ids,
    generate_level1_pool,
    run_level2_reflection,
    run_s0_selection,
    run_s0g_or_v2_selection,
    run_s1_s2_selection,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STREAMS_MANIFEST = PROJECT_ROOT / "config" / "streams_manifest.json"


def run_online_stream(
    *,
    run_id: str,
    split: str,
    stream_id: str,
    task_ids: list[str],
    selector_mode: str,  # "S0", "S1", "S2", "S0G", or "S_v2"
    pool_policy: str,  # "P0", "P1", "P_v2", or "P0_L2"
    pool_kind: str,  # "mixed" (default) or "finals"
    k: int,
    client: LLMClient,
    out_run_dir: Path,
    ledger: TokenLedger,
    params: SelectorParams | None = None,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
    strict_edits: bool = False,
    resume_completed_tids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Run one full online stream resetting R_0 = empty and updating R_{t+1} per task."""
    if selector_mode not in ("S0", "S1", "S2", "S0G", "S_v2"):
        raise ValueError("Online stream selector_mode must be one of 'S0', 'S1', 'S2', 'S0G', 'S_v2'")
    if pool_policy not in ("P0", "P1", "P_v2", "P0_L2"):
        raise ValueError("pool_policy must be 'P0', 'P1', 'P_v2', or 'P0_L2'")

    out_run_dir = Path(out_run_dir)
    out_run_dir.mkdir(parents=True, exist_ok=True)
    condition = f"{selector_mode}_{pool_policy}_k{k}"
    records_path = out_run_dir / "records.jsonl"

    manifest = load_benchmark_manifest(bench_root)
    task_map = {t["task_id"]: t for t in manifest["tasks"] if t["split"] == split}

    # Reset Level-2 Library R_0 = empty at start of every fresh stream permutation,
    # or reload persisted R_t when resuming an incomplete stream.
    library = ExperienceLibrary(root_dir=out_run_dir / "library" / f"{condition}_{stream_id}")
    if resume_completed_tids:
        library.load_from_disk()
    else:
        library.reset()

    stream_records: list[dict[str, Any]] = []
    for step_idx, tid in enumerate(task_ids):
        if resume_completed_tids and tid in resume_completed_tids:
            continue
        tmeta = task_map[tid]
        task_md = bench_root / tmeta["task_md_rel"]
        source_dir = bench_root / tmeta["source_dir_rel"]
        step_ws = out_run_dir / "ws" / condition / stream_id / f"{step_idx:02d}_{tid}"

        toks_before = ledger.total_tokens()
        pool_res = generate_level1_pool(
            task_id=tid,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=step_ws / "level1",
            client=client,
            ledger=ledger,
            condition=condition,
            pool_policy=pool_policy,
            k=k,
            library=library,
            base_harness=DEFAULT_BASE_HARNESS,
            strict_edits=strict_edits,
        )

        raw_cands = pool_res.build_selection_candidates(pool_kind=pool_kind)
        lbl_to_anon = assign_anonymized_ids(
            sorted(raw_cands.keys()),
            task_id=tid,
            seed_salt=f"{stream_id}:{condition}:{pool_kind}",
        )
        anon_to_lbl = {v: k_lbl for k_lbl, v in lbl_to_anon.items()}
        anon_cands = {anon: raw_cands[lbl] for lbl, anon in lbl_to_anon.items()}

        # Blind selection
        s1_counterfactual_lbl: str | None = None
        tau_val: float | None = None
        pred_regime: str | None = None
        p_halluc_chosen: float | None = None
        s_cov_eff_by_label: dict[str, float] = {}
        gate_rejected_labels: list[str] = []
        gate_direct_winner = False

        if selector_mode == "S0":
            chosen_anon, sel_why = run_s0_selection(
                task_id=tid,
                task_md=task_md,
                source_dir=source_dir,
                anon_candidates=anon_cands,
                work_dir=step_ws,
                client=client,
                ledger=ledger,
                condition=condition,
            )
            chosen_lbl = anon_to_lbl[chosen_anon]
        elif selector_mode in ("S0G", "S_v2"):
            v2_res = run_s0g_or_v2_selection(
                selector_mode=selector_mode,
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
            gate_rejected_labels = [anon_to_lbl[aid] for aid in v2_res.rejected_ids if aid in anon_to_lbl]
            gate_direct_winner = v2_res.direct_winner
        else:
            adap = run_s1_s2_selection(
                task_id=tid,
                task_md=task_md,
                source_dir=source_dir,
                anon_candidates=anon_cands,
                work_dir=step_ws,
                client=client,
                ledger=ledger,
                condition=condition,
                params=params,
            )
            if selector_mode == "S1":
                chosen_anon = adap.s1_result.chosen_id
                chosen_lbl = anon_to_lbl[chosen_anon]
                sel_why = adap.s1_result.render_prompt5_compatible_reply()
                p_halluc_chosen = adap.s1_result.scores[chosen_anon].p_halluc
                s_cov_eff_by_label = {
                    anon_to_lbl[aid]: sc.s_cov_eff for aid, sc in adap.s1_result.scores.items()
                }
            else:
                chosen_anon = adap.s2_result.chosen_id
                chosen_lbl = anon_to_lbl[chosen_anon]
                sel_why = adap.s2_result.render_prompt5_compatible_reply()
                s1_counterfactual_lbl = anon_to_lbl[adap.s1_result.chosen_id]
                p_halluc_chosen = adap.s2_result.scores[chosen_anon].p_halluc
                s_cov_eff_by_label = {
                    anon_to_lbl[aid]: sc.s_cov_eff for aid, sc in adap.s2_result.scores.items()
                }
            tau_val = adap.delta.spec["tau"]
            pred_regime = adap.delta.spec["task_regime"]

        # Level-2 Reflection Update(R_t, H_t*, D_t) — strictly BEFORE any offline evaluation
        winning_harness = pool_res.composed_harnesses.get(chosen_lbl, DEFAULT_BASE_HARNESS)
        task_md_text = (
            task_md.read_text(encoding="utf-8") if pool_policy in ("P_v2", "P0_L2") else None
        )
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
            quarantine_enabled=(pool_policy in ("P1", "P_v2", "P0_L2")),
            had_ablation_contrast=pool_res.skep_activated,
            pool_policy=pool_policy,
            task_md_text=task_md_text,
            winning_deliverable=raw_cands.get(chosen_lbl),
            base_deliverables=pool_res.base_rollouts,
        )
        toks_delta = ledger.total_tokens() - toks_before

        # Offline hidden evaluation (strictly AFTER all agent calls for this task have finished)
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
            "selector": selector_mode,
            "pool_policy": pool_policy,
            "pool_kind": pool_kind,
            "k": k,
            "total_rollouts": pool_res.total_rollouts,
            "skep_activated": pool_res.skep_activated,
            "shared_constraints_count": int(
                pool_res.shared_constraints_report.get("high_consensus_count", 0)
            ),
            "probe_edits_count": pool_res.probe_edits_count,
            "composed_edits_count": pool_res.composed_edits_count,
            "dropped_edit_keys": list(pool_res.dropped_edit_keys),
            "partial_dropped_keys": list(pool_res.partial_dropped_keys),
            "raw_edit_keys_count": pool_res.raw_edit_keys_count,
            "applied_edit_keys_count": pool_res.applied_edit_keys_count,
            "parsimony_dropped_files": list(pool_res.parsimony_dropped_files),
            "parsimony_reverted_files": list(pool_res.parsimony_reverted_files),
            "gate_rejected_labels": gate_rejected_labels,
            "gate_direct_winner": gate_direct_winner,
            "parse_failures": pool_res.parse_failures,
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
            "tau": tau_val,
            "predicted_regime": pred_regime,
            "p_halluc_chosen": p_halluc_chosen,
            "s_cov_eff_by_label": s_cov_eff_by_label,
            "reflect_verdict": reflect_entry["verdict"],
            "reflect_quarantined": reflect_entry["quarantined"],
            "reflect_appended": reflect_entry.get("appended", True),
            "tokens_total": toks_delta,
        }
        stream_records.append(rec)
        with records_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")

        # Also log S1 counterfactual (0 extra LLM tokens) whenever selector_mode == S2
        if s1_counterfactual_lbl is not None:
            s1_rec = dict(rec)
            s1_rec["condition"] = f"S1_{pool_policy}_k{k}"
            s1_rec["selector"] = "S1"
            s1_rec["chosen_label"] = s1_counterfactual_lbl
            s1_rec["chosen_is_base"] = s1_counterfactual_lbl in pool_res.base_rollouts
            s1_rec["chosen_is_longest"] = s1_counterfactual_lbl == longest_lbl
            s1_rec["v_selected"] = evals[s1_counterfactual_lbl].score
            s1_rec["hard_contract_passed"] = evals[s1_counterfactual_lbl].hard_contract_passed
            s1_rec["overconstrained_chosen"] = evals[s1_counterfactual_lbl].overconstrained_triggered
            stream_records.append(s1_rec)
            with records_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(s1_rec) + "\n")

    return stream_records


def run_factorial_experiment(
    *,
    run_id: str,
    split: str,
    client: LLMClient,
    out_root: Path,
    k: int = 4,
    num_streams: int = 3,
    pool_kind: str = "mixed",
    conditions: tuple[tuple[str, str], ...] = (("S0", "P0"), ("S2", "P0"), ("S0", "P1"), ("S2", "P1")),
    frozen_params_path: Path | None = None,
    expected_params_sha256: str | None = None,
    max_tokens_per_task: int | None = None,
    max_usd_per_run: float | None = None,
    streams_manifest_path: Path = DEFAULT_STREAMS_MANIFEST,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
    max_tasks_per_stream: int | None = None,
    stream_ids: Sequence[str] | None = None,
    task_ids_filter: Sequence[str] | None = None,
    resume: bool = False,
    strict_edits: bool = False,
) -> dict[str, Any]:
    """Execute the full 2x2 (+3x2) factorial across M shuffled streams with append-only logs."""
    out_run_dir = Path(out_root) / run_id
    out_run_dir.mkdir(parents=True, exist_ok=True)
    params = (
        SelectorParams.from_frozen_json(frozen_params_path, expected_sha256=expected_params_sha256)
        if frozen_params_path is not None
        else SelectorParams()
    )
    streams_doc = json.loads(Path(streams_manifest_path).read_text(encoding="utf-8"))
    stream_key = "test_streams" if split == "test" else "dev_streams"
    all_streams = streams_doc[stream_key]
    if stream_ids is not None:
        by_id = {s["stream_id"]: s for s in all_streams}
        streams = []
        for sid in stream_ids:
            if sid not in by_id:
                raise ValueError(f"Unknown stream_id {sid!r} for split {split!r}")
            streams.append(by_id[sid])
    else:
        streams = all_streams[:num_streams]

    allowed_set = set(task_ids_filter) if task_ids_filter is not None else None
    records_path = out_run_dir / "records.jsonl"
    completed_by_pair: dict[tuple[str, str], set[str]] = {}
    if resume and records_path.is_file():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            pair_key = (str(rec.get("stream_id", "")), str(rec.get("condition", "")))
            tid_val = str(rec.get("task_id", ""))
            if tid_val:
                completed_by_pair.setdefault(pair_key, set()).add(tid_val)

    prior_usd = 0.0
    tokens_path = out_run_dir / "tokens.jsonl"
    if resume and tokens_path.is_file():
        for line in tokens_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                prior_usd += float(json.loads(line).get("cost_usd", 0.0))
    effective_max_usd = (
        max(0.0, max_usd_per_run - prior_usd)
        if (resume and max_usd_per_run is not None)
        else max_usd_per_run
    )
    ledger = TokenLedger(
        tokens_path,
        run_id=run_id,
        max_tokens_per_task=max_tokens_per_task,
        max_usd_per_run=effective_max_usd,
    )
    manifest_info = {
        "run_id": run_id,
        "split": split,
        "k": k,
        "pool_kind": pool_kind,
        "model": client.model,
        "conditions": [f"{s}_{p}_k{k}" for s, p in conditions],
        "streams": [s["stream_id"] for s in streams],
        "streams_manifest_sha256": sha256_file(streams_manifest_path),
        "frozen_params_sha256": (
            sha256_file(frozen_params_path) if frozen_params_path else None
        ),
        "started_ts_utc": time.time(),
    }
    (out_run_dir / "experiment_manifest.json").write_text(
        json.dumps(manifest_info, indent=2) + "\n", encoding="utf-8"
    )

    total_records = 0
    for s_entry in streams:
        tids = list(s_entry["task_ids"])
        if allowed_set is not None:
            tids = [t for t in tids if t in allowed_set]
        if max_tasks_per_stream:
            tids = tids[:max_tasks_per_stream]
        tids_set = set(tids)
        for sel_mode, pool_pol in conditions:
            condition = f"{sel_mode}_{pool_pol}_k{k}"
            seen_tids = (
                completed_by_pair.get((s_entry["stream_id"], condition), set()) & tids_set
                if resume and tids_set
                else set()
            )
            if resume and tids_set and len(seen_tids) >= len(tids_set):
                continue
            recs = run_online_stream(
                run_id=run_id,
                split=split,
                stream_id=s_entry["stream_id"],
                task_ids=tids,
                selector_mode=sel_mode,
                pool_policy=pool_pol,
                pool_kind=pool_kind,
                k=k,
                client=client,
                out_run_dir=out_run_dir,
                ledger=ledger,
                params=params,
                bench_root=bench_root,
                eval_hidden_root=eval_hidden_root,
                strict_edits=strict_edits,
                resume_completed_tids=seen_tids if resume else None,
            )
            total_records += len(recs)

    summary = {
        "run_id": run_id,
        "records_path": str(out_run_dir / "records.jsonl"),
        "tokens_path": str(out_run_dir / "tokens.jsonl"),
        "total_records": total_records,
        "token_summary": ledger.summary(),
    }
    (out_run_dir / "run_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def _build_cli_client(args: argparse.Namespace) -> LLMClient:
    if args.backend == "gemini":
        return GeminiRESTClient(model=args.model, thinking_budget=args.thinking_budget)
    if args.backend == "openrouter":
        return OpenAICompatClient(
            model=args.model,
            base_url="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            reasoning_effort=args.reasoning_effort,
        )
    if args.backend == "openai_compat":
        if not args.base_url:
            raise ValueError("--base-url is required for --backend openai_compat")
        return OpenAICompatClient(
            model=args.model,
            base_url=args.base_url,
            reasoning_effort=args.reasoning_effort,
        )
    raise ValueError(f"Unsupported CLI backend {args.backend!r}")


_VALID_SELECTORS = {"S0": "S0", "S1": "S1", "S2": "S2", "S0G": "S0G", "S_V2": "S_v2"}
_VALID_POLICIES = {"P0": "P0", "P1": "P1", "P_V2": "P_v2", "P0_L2": "P0_L2"}


def _parse_conditions(raw_conditions: Sequence[str] | None) -> tuple[tuple[str, str], ...]:
    if not raw_conditions:
        return (("S0", "P0"), ("S2", "P0"), ("S0", "P1"), ("S2", "P1"))
    parsed: list[tuple[str, str]] = []
    for item in raw_conditions:
        parts = [part.strip().upper() for part in item.split(":")]
        if len(parts) != 2 or parts[0] not in _VALID_SELECTORS or parts[1] not in _VALID_POLICIES:
            raise ValueError(
                f"Invalid condition {item!r}; expected SEL:POL (e.g. S0:P0, S0G:P0_L2, or S_v2:P_v2)"
            )
        parsed.append((_VALID_SELECTORS[parts[0]], _VALID_POLICIES[parts[1]]))
    return tuple(parsed)


def main() -> None:
    load_project_dotenv()
    p = argparse.ArgumentParser(description="Harness2 Research 2x2 (+3x2) Online Stream Runner")
    p.add_argument("--run-id", required=True)
    p.add_argument("--split", choices=["dev", "test"], default="dev")
    p.add_argument("--backend", choices=["gemini", "openrouter", "openai_compat"], default="gemini")
    p.add_argument("--model", default="gemini-3.5-flash-lite")
    p.add_argument("--base-url", default="")
    p.add_argument("--reasoning-effort", default="low")
    p.add_argument("--thinking-budget", type=int, default=1024)
    p.add_argument("--k", type=int, default=4)
    p.add_argument("--num-streams", type=int, default=3)
    p.add_argument("--pool-kind", choices=["mixed", "finals"], default="mixed")
    p.add_argument("--conditions", nargs="+", default=None, help="Conditions in SEL:POL format (e.g. S0:P0 S0:P1)")
    p.add_argument("--stream-ids", nargs="+", default=None, help="Explicit stream IDs to execute in order")
    p.add_argument("--task-ids", nargs="+", default=None, help="Filter each stream to these task IDs")
    p.add_argument("--max-tasks-per-stream", type=int, default=None)
    p.add_argument("--resume", action="store_true", help="Skip (stream_id, condition) pairs already complete in records.jsonl")
    p.add_argument("--strict-edits", action="store_true", help="Abort on total silent drop (raw_keys > 0 and applied_keys == 0)")
    p.add_argument("--streams-manifest", type=Path, default=DEFAULT_STREAMS_MANIFEST, help="Path to streams manifest JSON")
    p.add_argument("--frozen-params", type=Path, default=None)
    p.add_argument("--expected-params-sha256", default=None)
    p.add_argument("--max-tokens-per-task", type=int, default=None)
    p.add_argument("--max-usd", type=float, default=15.0)
    p.add_argument("--out-root", type=Path, default=PROJECT_ROOT / "runs" / "experiments")
    args = p.parse_args()

    client = _build_cli_client(args)
    res = run_factorial_experiment(
        run_id=args.run_id,
        split=args.split,
        client=client,
        out_root=args.out_root,
        k=args.k,
        num_streams=args.num_streams,
        pool_kind=args.pool_kind,
        conditions=_parse_conditions(args.conditions),
        stream_ids=args.stream_ids,
        task_ids_filter=args.task_ids,
        max_tasks_per_stream=args.max_tasks_per_stream,
        resume=args.resume,
        strict_edits=args.strict_edits,
        streams_manifest_path=args.streams_manifest,
        frozen_params_path=args.frozen_params,
        expected_params_sha256=args.expected_params_sha256,
        max_tokens_per_task=args.max_tokens_per_task,
        max_usd_per_run=args.max_usd,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
