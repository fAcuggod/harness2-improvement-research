"""Phase Q4 Offline Selector Benchmark: pool freezing, Dev-only calibration + SHA-256 freeze, blind Test."""

from __future__ import annotations

import itertools
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ..guards.anti_leakage_guard import LeakageViolationError
from ..guards.token_ledger import (
    BudgetCapExceededError,
    TokenCapExceededError,
    TokenLedger,
    sha256_file,
)
from ..llm.client import LLMClient
from ..selector.aggregator import SelectorParams, aggregate_scores
from ..selector.delta_precommit import DeltaResult, run_delta_precommit
from .evaluator_runner import (
    DEFAULT_BENCH_ROOT,
    DEFAULT_EVAL_HIDDEN_ROOT,
    evaluate_deliverable,
    load_benchmark_manifest,
)
from .harness_runtime import (
    assign_anonymized_ids,
    generate_level1_pool,
    run_s0_selection,
    run_s1_s2_selection,
)


def freeze_pools_for_split(
    *,
    split: str,
    client: LLMClient,
    out_pools_root: Path,
    ledger: TokenLedger,
    k: int = 4,
    bench_root: Path = DEFAULT_BENCH_ROOT,
    eval_hidden_root: Path = DEFAULT_EVAL_HIDDEN_ROOT,
    task_ids: list[str] | None = None,
    skip_existing: bool = True,
    max_workers: int = 3,
) -> list[Path]:
    """Generate and freeze P0 pools on disk (`pool.json` + separate `hidden_scores.json`).

    Inviolability Rule 1: `hidden_scores.json` is written ONLY after generation and is
    NEVER placed inside any agent workspace.
    """
    manifest = load_benchmark_manifest(bench_root)
    tasks = [t for t in manifest["tasks"] if t["split"] == split]
    if task_ids is not None:
        wanted = set(task_ids)
        tasks = [t for t in tasks if t["task_id"] in wanted]

    def _pool_paths(t: dict[str, Any]) -> tuple[Path, Path, Path]:
        pool_dir = Path(out_pools_root) / split / t["task_id"]
        return pool_dir, pool_dir / "pool.json", pool_dir / "hidden_scores.json"

    def _freeze_one(t: dict[str, Any]) -> Path:
        tid = t["task_id"]
        task_md = bench_root / t["task_md_rel"]
        source_dir = bench_root / t["source_dir_rel"]
        pool_dir, pool_path, hidden_path = _pool_paths(t)
        pool_dir.mkdir(parents=True, exist_ok=True)

        pool_res = generate_level1_pool(
            task_id=tid,
            task_md=task_md,
            source_dir=source_dir,
            work_dir=pool_dir / "_gen_ws",
            client=client,
            ledger=ledger,
            condition=f"freeze_P0_k{k}",
            pool_policy="P0",
            k=k,
        )
        # Save blind pool payload (agent-visible deliverables ONLY, zero hidden scores)
        pool_payload = {
            "schema_version": "frozen-pool-v1",
            "task_id": tid,
            "split": split,
            "stratum": t["stratum"],
            "expected_regime": t["expected_regime"],
            "k": k,
            "base_rollouts": pool_res.base_rollouts,
            "composed_rollouts": pool_res.composed_rollouts,
        }
        pool_path.write_text(json.dumps(pool_payload, indent=2) + "\n", encoding="utf-8")

        # Evaluate offline strictly outside any agent workspace
        all_labels = {**pool_res.base_rollouts, **pool_res.composed_rollouts}
        hidden_scores = {}
        for lbl, text in all_labels.items():
            ev = evaluate_deliverable(
                task_id=tid,
                split=split,
                deliverable_text=text,
                eval_hidden_root=eval_hidden_root,
            )
            hidden_scores[lbl] = ev.to_dict()
        hidden_path.write_text(
            json.dumps(hidden_scores, indent=2) + "\n", encoding="utf-8"
        )
        return pool_path

    to_freeze: list[dict[str, Any]] = []
    ready_by_tid: dict[str, Path] = {}
    for t in tasks:
        _, pool_path, hidden_path = _pool_paths(t)
        if skip_existing and pool_path.is_file() and hidden_path.is_file():
            ready_by_tid[t["task_id"]] = pool_path
        else:
            to_freeze.append(t)

    if to_freeze:
        workers = max(1, int(max_workers))
        if workers > 1 and len(to_freeze) > 1:
            with ThreadPoolExecutor(max_workers=min(workers, len(to_freeze))) as ex:
                fut_map = {ex.submit(_freeze_one, t): t["task_id"] for t in to_freeze}
                for fut, tid in fut_map.items():
                    ready_by_tid[tid] = fut.result()
        else:
            for t in to_freeze:
                ready_by_tid[t["task_id"]] = _freeze_one(t)

    return [ready_by_tid[t["task_id"]] for t in tasks]


def evaluate_selectors_on_frozen_pools(
    *,
    split: str,
    pools_root: Path,
    out_dir: Path,
    client: LLMClient,
    ledger: TokenLedger,
    params: SelectorParams | None = None,
    pool_kind: str = "mixed",
    order_seeds: tuple[str, ...] = ("perm0", "perm1"),
    bench_root: Path = DEFAULT_BENCH_ROOT,
    n4_stability_fraction: float = 0.25,
    task_ids: list[str] | None = None,
    max_json_retries: int = 2,
    skip_existing: bool = True,
) -> dict[str, Any]:
    """Run blind S0, S1, S2 over identical frozen pools with candidate-order permutations."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    split_dir = Path(pools_root) / split
    pool_files = sorted(split_dir.glob("*/pool.json"))
    if task_ids is not None:
        wanted = set(task_ids)
        pool_files = [p for p in pool_files if p.parent.name in wanted]
    if not pool_files:
        raise FileNotFoundError(f"No frozen pools found in {split_dir}")

    records_path = out_dir / f"offline_{split}_{pool_kind}_records.jsonl"
    existing_records: list[dict[str, Any]] = []
    completed_selectors: dict[tuple[str, str], set[str]] = {}
    existing_delta_paths: dict[str, Path] = {}
    if skip_existing and records_path.is_file():
        for line in records_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            existing_records.append(r)
            key = (str(r["task_id"]), str(r["order_seed"]))
            completed_selectors.setdefault(key, set()).add(str(r["selector"]))
            if r.get("delta_spec_path"):
                existing_delta_paths.setdefault(str(r["task_id"]), Path(r["delta_spec_path"]))
    elif records_path.exists() and not skip_existing:
        records_path.unlink()

    records: list[dict[str, Any]] = list(existing_records)
    n4_pairs: list[dict[str, Any]] = []
    n4_count = max(1, int(round(len(pool_files) * n4_stability_fraction)))
    anomalies: list[dict[str, Any]] = []
    retry_events: list[dict[str, Any]] = []

    for idx, pool_path in enumerate(pool_files):
        pool = json.loads(pool_path.read_text(encoding="utf-8"))
        hidden = json.loads((pool_path.parent / "hidden_scores.json").read_text(encoding="utf-8"))
        tid = pool["task_id"]
        task_md = bench_root / split / tid / "task.md"
        source_dir = bench_root / split / tid / "source"

        if pool_kind == "mixed":
            raw_cands = {**pool["base_rollouts"], **pool["composed_rollouts"]}
        elif pool_kind == "finals":
            raw_cands = dict(pool["composed_rollouts"])
        else:
            raise ValueError(f"Unsupported pool_kind: {pool_kind}")

        base_scores = [hidden[k]["score"] for k in pool["base_rollouts"]]
        pool_scores = {lbl: hidden[lbl]["score"] for lbl in raw_cands}
        v_star = max(pool_scores.values())
        v_min = min(pool_scores.values())
        v_base_mean = sum(base_scores) / max(1, len(base_scores))
        v_base_max = max(base_scores) if base_scores else 0.0
        comp_max = max(hidden[k]["score"] for k in pool["composed_rollouts"])
        lengths = {lbl: len(txt) for lbl, txt in raw_cands.items()}
        longest_lbl = max(lengths, key=lambda l: (lengths[l], l))

        first_delta: DeltaResult | None = None
        if tid in existing_delta_paths and existing_delta_paths[tid].is_file():
            dpath = existing_delta_paths[tid]
            first_delta = DeltaResult(
                spec=json.loads(dpath.read_text(encoding="utf-8")),
                workspace_dir=dpath.parent,
                spec_path=dpath,
                raw_reply="",
            )

        for seed in order_seeds:
            if skip_existing and completed_selectors.get((tid, seed), set()) >= {"S0", "S1", "S2"}:
                continue

            lbl_to_anon = assign_anonymized_ids(
                sorted(raw_cands.keys()), task_id=tid, seed_salt=f"{pool_kind}:{seed}"
            )
            anon_to_lbl = {v: k for k, v in lbl_to_anon.items()}
            anon_cands = {anon: raw_cands[lbl] for lbl, anon in lbl_to_anon.items()}

            ws_seed = out_dir / "ws" / tid / f"{pool_kind}_{seed}"
            seed_retries: list[dict[str, Any]] = []
            try:
                # 1. Baseline S0
                toks_before_s0 = ledger.total_tokens()
                s0_anon, s0_why = run_s0_selection(
                    task_id=tid,
                    task_md=task_md,
                    source_dir=source_dir,
                    anon_candidates=anon_cands,
                    work_dir=ws_seed,
                    client=client,
                    ledger=ledger,
                    condition=f"S0_{pool_kind}",
                )
                s0_tokens = ledger.total_tokens() - toks_before_s0

                # 2. Adaptive S1 & S2 (sharing Stage-1 Δ across permutations of same task)
                toks_before_adap = ledger.total_tokens()
                adap = run_s1_s2_selection(
                    task_id=tid,
                    task_md=task_md,
                    source_dir=source_dir,
                    anon_candidates=anon_cands,
                    work_dir=ws_seed,
                    client=client,
                    ledger=ledger,
                    condition=f"S2_{pool_kind}",
                    params=params,
                    precomputed_delta=first_delta,
                    max_json_retries=max_json_retries,
                    retry_log=seed_retries,
                )
                adap_tokens = ledger.total_tokens() - toks_before_adap
                if first_delta is None:
                    first_delta = adap.delta
            except (BudgetCapExceededError, TokenCapExceededError, LeakageViolationError):
                raise
            except Exception as exc:
                for ev in seed_retries:
                    retry_events.append({"task_id": tid, "order_seed": seed, **ev})
                anomalies.append(
                    {
                        "task_id": tid,
                        "order_seed": seed,
                        "stage": "select",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                continue

            for ev in seed_retries:
                retry_events.append({"task_id": tid, "order_seed": seed, **ev})

            for sel_name, chosen_anon, agg_res, toks_used in (
                ("S0", s0_anon, None, s0_tokens),
                ("S1", adap.s1_result.chosen_id, adap.s1_result, adap_tokens),
                ("S2", adap.s2_result.chosen_id, adap.s2_result, adap_tokens),
            ):
                chosen_lbl = anon_to_lbl[chosen_anon]
                ev = hidden[chosen_lbl]
                cand_cov_eff = (
                    {anon_to_lbl[aid]: sc.s_cov_eff for aid, sc in agg_res.scores.items()}
                    if agg_res is not None
                    else {}
                )
                rec = {
                    "task_id": tid,
                    "split": split,
                    "stratum": pool["stratum"],
                    "expected_regime": pool["expected_regime"],
                    "pool_kind": pool_kind,
                    "order_seed": seed,
                    "selector": sel_name,
                    "chosen_label": chosen_lbl,
                    "chosen_is_base": chosen_lbl in pool["base_rollouts"],
                    "chosen_is_longest": chosen_lbl == longest_lbl,
                    "v_longest": pool_scores[longest_lbl],
                    "v_selected": ev["score"],
                    "hard_contract_passed": ev["hard_contract_passed"],
                    "v_star": v_star,
                    "v_min": v_min,
                    "v_base_mean": v_base_mean,
                    "v_base_max": v_base_max,
                    "v_composed_max": comp_max,
                    "pool_scores": pool_scores,
                    "tau": adap.delta.spec["tau"],
                    "predicted_regime": adap.delta.spec["task_regime"],
                    "p_halluc_chosen": (
                        agg_res.scores[chosen_anon].p_halluc if agg_res is not None else None
                    ),
                    "s_cov_eff_by_label": cand_cov_eff,
                    "tokens_total": toks_used,
                    "scores_matrix_path": str(adap.scores_path),
                    "delta_spec_path": str(adap.delta.spec_path),
                }
                records.append(rec)
                with records_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec) + "\n")

        # N4 stability audit: independent second Δ(q_t, S_t) run on 25% of tasks
        if idx < n4_count and first_delta is not None:
            from ..llm.client import make_workspace_llm_callable

            n4_retries: list[dict[str, Any]] = []
            try:
                delta_llm_2 = make_workspace_llm_callable(
                    client,
                    ledger,
                    task_id=tid,
                    condition=f"N4_delta_retest_{pool_kind}",
                    stage="delta",
                    temperature=0.0,
                )
                delta2 = run_delta_precommit(
                    task_md=task_md,
                    source_dir=source_dir,
                    work_dir=out_dir / "ws" / tid / "n4_delta_run2",
                    llm_call=delta_llm_2,
                    label="delta.n4_retest",
                    max_json_retries=max_json_retries,
                    retry_log=n4_retries,
                )
                for ev in n4_retries:
                    retry_events.append({"task_id": tid, "order_seed": "n4", **ev})
                n4_pairs.append(
                    {
                        "task_id": tid,
                        "tau_run1": first_delta.spec["tau"],
                        "tau_run2": delta2.spec["tau"],
                        "u_cov_run1": [x["requirement"] for x in first_delta.spec["U_cov"]],
                        "u_cov_run2": [x["requirement"] for x in delta2.spec["U_cov"]],
                    }
                )
            except (BudgetCapExceededError, TokenCapExceededError, LeakageViolationError):
                raise
            except Exception as exc:
                for ev in n4_retries:
                    retry_events.append({"task_id": tid, "order_seed": "n4", **ev})
                anomalies.append(
                    {
                        "task_id": tid,
                        "order_seed": "n4",
                        "stage": "n4_delta",
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )

    n4_path = out_dir / f"n4_stability_{split}_{pool_kind}.json"
    n4_path.write_text(json.dumps(n4_pairs, indent=2) + "\n", encoding="utf-8")
    anomalies_path = out_dir / f"parser_anomalies_{split}_{pool_kind}.json"
    anomalies_path.write_text(
        json.dumps({"retries": retry_events, "aborted_units": anomalies}, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "records_path": str(records_path),
        "n4_path": str(n4_path),
        "anomalies_path": str(anomalies_path),
        "num_records": len(records),
        "num_tasks": len(pool_files),
        "retries_count": len(retry_events),
        "anomalies_count": len(anomalies),
    }


def calibrate_dev_and_freeze_params(
    *,
    dev_records_jsonl: Path,
    pools_root: Path,
    out_frozen_params_path: Path,
) -> tuple[SelectorParams, str, dict[str, Any]]:
    """Calibrate S1/S2 weights STRICTLY on dev/ saved Stage-2 matrices (0 LLM tokens) and SHA-256 freeze.

    Inviolability Rule 2: Raises ValueError immediately if ANY non-dev record is detected.
    """
    rows = [
        json.loads(line)
        for line in Path(dev_records_jsonl).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if any(r.get("split") != "dev" for r in rows):
        raise ValueError("Inviolability Rule 2 violation: calibration attempted on non-dev split!")

    # Deduplicate unique (task_id, order_seed) Stage-2 matrices
    cases = []
    seen = set()
    for r in rows:
        if r.get("selector") != "S2":
            continue
        key = (r["task_id"], r["order_seed"], r["pool_kind"])
        if key in seen:
            continue
        seen.add(key)
        spec = json.loads(Path(r["delta_spec_path"]).read_text(encoding="utf-8"))
        matrix = json.loads(Path(r["scores_matrix_path"]).read_text(encoding="utf-8"))
        pool_dir = Path(pools_root) / "dev" / r["task_id"]
        pool = json.loads((pool_dir / "pool.json").read_text(encoding="utf-8"))
        hidden = json.loads((pool_dir / "hidden_scores.json").read_text(encoding="utf-8"))
        raw_cands = (
            {**pool["base_rollouts"], **pool["composed_rollouts"]}
            if r["pool_kind"] == "mixed"
            else dict(pool["composed_rollouts"])
        )
        lbl_to_anon = assign_anonymized_ids(
            sorted(raw_cands.keys()), task_id=r["task_id"], seed_salt=f"{r['pool_kind']}:{r['order_seed']}"
        )
        anon_to_lbl = {v: k for k, v in lbl_to_anon.items()}
        anon_lengths = {anon: len(raw_cands[lbl]) for lbl, anon in lbl_to_anon.items()}
        cases.append((r, spec, matrix, anon_to_lbl, anon_lengths, hidden))

    # Small disciplined grid over pre-registered simplex around defaults (anti-overfitting!)
    strict_grid = [
        (0.35, 0.30, 0.15, 0.10, 0.10),
        (0.40, 0.30, 0.10, 0.10, 0.10),
        (0.30, 0.30, 0.20, 0.10, 0.10),
    ]
    open_grid = [
        (0.10, 0.25, 0.45, 0.10, 0.10),
        (0.05, 0.25, 0.50, 0.10, 0.10),
        (0.10, 0.20, 0.50, 0.10, 0.10),
    ]
    lambda_grid = [1.25, 1.5, 2.0]
    gamma_grid = [0.20, 0.25, 0.35]

    best_params = SelectorParams()
    best_obj = float("inf")

    for ws, wo, lh, gam in itertools.product(strict_grid, open_grid, lambda_grid, gamma_grid):
        cand_p = SelectorParams(w_strict=ws, w_open=wo, lambda_h=lh, gamma=gam)
        regrets = []
        strict_fail_pen = 0.0
        for r, spec, matrix, anon_to_lbl, anon_lengths, hidden in cases:
            res = aggregate_scores(
                spec, matrix, mode="S2", params=cand_p, candidate_lengths=anon_lengths
            )
            chosen_lbl = anon_to_lbl[res.chosen_id]
            ev = hidden[chosen_lbl]
            regrets.append(r["v_star"] - ev["score"])
            if r["stratum"] == "strict_contract" and not ev["hard_contract_passed"]:
                strict_fail_pen += 10.0
        obj = (sum(regrets) / max(1, len(regrets))) + strict_fail_pen
        if obj < best_obj:
            best_obj = obj
            best_params = cand_p

    digest = best_params.save(out_frozen_params_path)
    meta = {
        "calibrated_on_split": "dev",
        "num_dev_cases": len(cases),
        "best_dev_objective": round(best_obj, 4),
        "frozen_params_path": str(out_frozen_params_path),
        "sha256": digest,
    }
    return best_params, digest, meta
