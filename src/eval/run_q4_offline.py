"""Phase Q4 Offline Selector Benchmark CLI (`smoke_dev`, `dev`, `test`)."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from ..guards.anti_leakage_guard import assert_no_forbidden_content, assert_no_forbidden_paths
from ..guards.token_ledger import VALID_STAGES, TokenLedger, sha256_file
from ..llm.client import GeminiRESTClient, LLMClient, OpenAICompatClient, load_project_dotenv
from ..selector.aggregator import SelectorParams
from .evaluator_runner import DEFAULT_BENCH_ROOT, DEFAULT_EVAL_HIDDEN_ROOT
from .offline_selector_bench import (
    calibrate_dev_and_freeze_params,
    evaluate_selectors_on_frozen_pools,
    freeze_pools_for_split,
)
from .stats_pareto import analyze_records_file

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SMOKE_DEV_TASK_ID = "sc_dev_01_semver_ranges"


def _summarize_ledger_jsonl(ledger_path: Path, run_id: str) -> dict[str, Any]:
    by_stage: dict[str, int] = {s: 0 for s in VALID_STAGES}
    total_tokens = 0
    total_usd = 0.0
    num_events = 0
    if ledger_path.is_file():
        for line in ledger_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            ev = json.loads(line)
            num_events += 1
            toks = int(ev.get("input_tokens", 0)) + int(ev.get("output_tokens", 0))
            total_tokens += toks
            total_usd += float(ev.get("cost_usd", 0.0))
            st = str(ev.get("stage", ""))
            if st in by_stage:
                by_stage[st] += toks
    return {
        "run_id": run_id,
        "num_events": num_events,
        "total_tokens": total_tokens,
        "total_usd": round(total_usd, 6),
        "by_stage": by_stage,
    }


def _append_manifest(manifest_path: Path, entry: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")


def _resolve_expected_sha256(
    *,
    frozen_params_path: Path,
    manifest_path: Path,
    explicit_sha256: str | None,
) -> str:
    if explicit_sha256:
        return explicit_sha256.strip()
    if manifest_path.is_file():
        for line in reversed(manifest_path.read_text(encoding="utf-8").splitlines()):
            if not line.strip():
                continue
            row = json.loads(line)
            digest = row.get("frozen_params_sha256")
            if digest:
                return str(digest)
    raise ValueError(
        f"Cannot verify {frozen_params_path} without --expected-params-sha256 or a prior manifest entry in {manifest_path}."
    )


def _verify_smoke_outputs(
    *,
    pools_root: Path,
    eval_dir: Path,
    ledger_path: Path,
    task_id: str,
) -> dict[str, Any]:
    pool_dir = pools_root / "dev" / task_id
    pool_path = pool_dir / "pool.json"
    hidden_path = pool_dir / "hidden_scores.json"
    if not pool_path.is_file() or not hidden_path.is_file():
        raise RuntimeError(f"Smoke dev missing frozen pool files for {task_id}")

    # Verify anti-leakage inside agent workspaces
    gen_ws = pool_dir / "_gen_ws"
    if gen_ws.exists():
        assert_no_forbidden_paths(gen_ws)
        assert_no_forbidden_content(gen_ws)
    eval_ws = eval_dir / "ws" / task_id
    if eval_ws.exists():
        assert_no_forbidden_paths(eval_ws)
        assert_no_forbidden_content(eval_ws)

    # Verify JSON artifacts parsed cleanly
    spec_path = eval_ws / "mixed_perm0" / "select_adaptive" / "stage1_delta" / "precommit_spec.json"
    scores_path = eval_ws / "mixed_perm0" / "select_adaptive" / "scores_matrix.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    scores = json.loads(scores_path.read_text(encoding="utf-8"))
    if spec.get("schema_version") != "delta-v1" or scores.get("schema_version") != "eval-mc-v1":
        raise RuntimeError("Invalid schema versions in smoke_dev JSON outputs")

    # Verify non-zero usageMetadata tokens in ledger
    events = [
        json.loads(line)
        for line in ledger_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not events:
        raise RuntimeError("Smoke dev recorded zero TokenLedger events")
    zero_in = sum(1 for e in events if int(e["input_tokens"]) <= 0)
    zero_out = sum(1 for e in events if int(e["output_tokens"]) <= 0)
    if zero_in or zero_out:
        raise RuntimeError(
            f"Smoke dev detected zero usageMetadata tokens: zero_in={zero_in}, zero_out={zero_out}"
        )

    return {
        "zero_leakage_verified": True,
        "delta_tau": spec["tau"],
        "delta_regime": spec["task_regime"],
        "num_eval_candidates": len(scores["candidates"]),
        "num_ledger_events": len(events),
    }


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
    raise ValueError(f"Unsupported backend {args.backend!r}")


def run_smoke_dev(args: argparse.Namespace) -> dict[str, Any]:
    out_dir = args.out_root / "q4_smoke_dev"
    out_dir.mkdir(parents=True, exist_ok=True)
    pools_root = out_dir / "frozen_pools"
    eval_dir = out_dir / "eval"
    ledger_path = out_dir / "tokens.jsonl"
    if ledger_path.exists():
        ledger_path.unlink()

    client = _build_cli_client(args)
    ledger = TokenLedger(ledger_path, run_id="q4_smoke_dev", max_usd_per_run=args.max_usd)

    freeze_pools_for_split(
        split="dev",
        client=client,
        out_pools_root=pools_root,
        ledger=ledger,
        k=args.k,
        bench_root=DEFAULT_BENCH_ROOT,
        eval_hidden_root=DEFAULT_EVAL_HIDDEN_ROOT,
        task_ids=[SMOKE_DEV_TASK_ID],
        skip_existing=False,
        max_workers=1,
    )
    eval_res = evaluate_selectors_on_frozen_pools(
        split="dev",
        pools_root=pools_root,
        out_dir=eval_dir,
        client=client,
        ledger=ledger,
        pool_kind="mixed",
        order_seeds=("perm0",),
        n4_stability_fraction=1.0,
        task_ids=[SMOKE_DEV_TASK_ID],
        skip_existing=False,
    )
    checks = _verify_smoke_outputs(
        pools_root=pools_root,
        eval_dir=eval_dir,
        ledger_path=ledger_path,
        task_id=SMOKE_DEV_TASK_ID,
    )
    summary = {
        "phase": "smoke_dev",
        "task_id": SMOKE_DEV_TASK_ID,
        "model": args.model,
        "k": args.k,
        "thinking_budget": args.thinking_budget,
        "eval_res": eval_res,
        "checks": checks,
        "token_summary": ledger.summary(),
    }
    (out_dir / "smoke_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def run_dev_phase(args: argparse.Namespace) -> dict[str, Any]:
    pools_root = args.pools_root or (PROJECT_ROOT / "runs" / "frozen_pools" / f"k{args.k}")
    out_dir = args.out_root / "q4_offline_dev"
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = out_dir / "tokens.jsonl"
    prior_usd = _summarize_ledger_jsonl(ledger_path, "q4_offline_dev")["total_usd"]
    remaining_usd = max(0.0, float(args.max_usd) - prior_usd)

    client = _build_cli_client(args)
    ledger = TokenLedger(ledger_path, run_id="q4_offline_dev", max_usd_per_run=remaining_usd)

    frozen_paths = freeze_pools_for_split(
        split="dev",
        client=client,
        out_pools_root=pools_root,
        ledger=ledger,
        k=args.k,
        bench_root=DEFAULT_BENCH_ROOT,
        eval_hidden_root=DEFAULT_EVAL_HIDDEN_ROOT,
        skip_existing=True,
        max_workers=args.max_workers,
    )
    eval_res = evaluate_selectors_on_frozen_pools(
        split="dev",
        pools_root=pools_root,
        out_dir=out_dir,
        client=client,
        ledger=ledger,
        pool_kind="mixed",
        order_seeds=("perm0", "perm1"),
        n4_stability_fraction=0.25,
        skip_existing=True,
    )
    best_params, digest, cal_meta = calibrate_dev_and_freeze_params(
        dev_records_jsonl=Path(eval_res["records_path"]),
        pools_root=pools_root,
        out_frozen_params_path=args.frozen_params,
    )

    report = analyze_records_file(
        Path(eval_res["records_path"]),
        n4_json=Path(eval_res["n4_path"]),
        n_resamples=10_000,
    )
    report_path = PROJECT_ROOT / "results" / "q4_dev_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    token_summary = _summarize_ledger_jsonl(ledger_path, "q4_offline_dev")
    manifest_entry = {
        "ts_utc": time.time(),
        "phase": "dev",
        "split": "dev",
        "model": args.model,
        "k": args.k,
        "thinking_budget": args.thinking_budget,
        "num_frozen_tasks": len(frozen_paths),
        "pools_root": str(pools_root),
        "out_dir": str(out_dir),
        "records_path": eval_res["records_path"],
        "report_path": str(report_path),
        "frozen_params_path": str(args.frozen_params),
        "frozen_params_sha256": digest,
        "calibration_meta": cal_meta,
        "token_summary": token_summary,
    }
    _append_manifest(args.manifest, manifest_entry)
    (out_dir / "dev_run_summary.json").write_text(
        json.dumps(manifest_entry, indent=2) + "\n", encoding="utf-8"
    )
    return {
        **manifest_entry,
        "eval_res": eval_res,
        "frozen_params": {
            "w_fixed": best_params.w_fixed,
            "w_strict": best_params.w_strict,
            "w_open": best_params.w_open,
            "lambda_h": best_params.lambda_h,
            "gamma": best_params.gamma,
            "tie_eps": best_params.tie_eps,
            "tie_min_len_ratio": best_params.tie_min_len_ratio,
            "strict_conf_gate_margin": best_params.strict_conf_gate_margin,
        },
    }


def run_test_phase(args: argparse.Namespace) -> dict[str, Any]:
    expected_sha = _resolve_expected_sha256(
        frozen_params_path=args.frozen_params,
        manifest_path=args.manifest,
        explicit_sha256=args.expected_params_sha256,
    )
    params = SelectorParams.from_frozen_json(args.frozen_params, expected_sha256=expected_sha)

    pools_root = args.pools_root or (PROJECT_ROOT / "runs" / "frozen_pools" / f"k{args.k}")
    out_dir = args.out_root / "q4_offline_test"
    out_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = out_dir / "tokens.jsonl"
    prior_usd = _summarize_ledger_jsonl(ledger_path, "q4_offline_test")["total_usd"]
    remaining_usd = max(0.0, float(args.max_usd) - prior_usd)

    client = _build_cli_client(args)
    ledger = TokenLedger(ledger_path, run_id="q4_offline_test", max_usd_per_run=remaining_usd)

    frozen_paths = freeze_pools_for_split(
        split="test",
        client=client,
        out_pools_root=pools_root,
        ledger=ledger,
        k=args.k,
        bench_root=DEFAULT_BENCH_ROOT,
        eval_hidden_root=DEFAULT_EVAL_HIDDEN_ROOT,
        skip_existing=True,
        max_workers=args.max_workers,
    )

    slice_outputs: dict[str, Any] = {}
    for pool_kind, report_name in (
        ("mixed", "q4_test_mixed_report.json"),
        ("finals", "q4_test_finals_report.json"),
    ):
        eval_res = evaluate_selectors_on_frozen_pools(
            split="test",
            pools_root=pools_root,
            out_dir=out_dir / pool_kind,
            client=client,
            ledger=ledger,
            params=params,
            pool_kind=pool_kind,
            order_seeds=("perm0", "perm1"),
            n4_stability_fraction=0.25,
            skip_existing=True,
        )
        report = analyze_records_file(
            Path(eval_res["records_path"]),
            n4_json=Path(eval_res["n4_path"]),
            n_resamples=10_000,
        )
        report_path = PROJECT_ROOT / "results" / report_name
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        slice_outputs[pool_kind] = {
            "eval_res": eval_res,
            "report_path": str(report_path),
        }

    token_summary = _summarize_ledger_jsonl(ledger_path, "q4_offline_test")
    manifest_entry = {
        "ts_utc": time.time(),
        "phase": "test",
        "split": "test",
        "model": args.model,
        "k": args.k,
        "thinking_budget": args.thinking_budget,
        "num_frozen_tasks": len(frozen_paths),
        "pools_root": str(pools_root),
        "out_dir": str(out_dir),
        "frozen_params_path": str(args.frozen_params),
        "verified_params_sha256": expected_sha,
        "slices": slice_outputs,
        "token_summary": token_summary,
    }
    _append_manifest(args.manifest, manifest_entry)
    (out_dir / "test_run_summary.json").write_text(
        json.dumps(manifest_entry, indent=2) + "\n", encoding="utf-8"
    )
    return manifest_entry


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Phase Q4 Offline Selector Benchmark CLI")
    p.add_argument("--phase", choices=["smoke_dev", "dev", "test"], required=True)
    p.add_argument("--backend", choices=["gemini", "openrouter", "openai_compat"], default="gemini")
    p.add_argument("--model", default="gemini-3.5-flash-lite")
    p.add_argument("--base-url", default="")
    p.add_argument("--reasoning-effort", default="low")
    p.add_argument("--k", type=int, default=2)
    p.add_argument("--thinking-budget", type=int, default=1024)
    p.add_argument("--max-usd", type=float, default=5.0)
    p.add_argument("--max-workers", type=int, default=3)
    p.add_argument("--pools-root", type=Path, default=None)
    p.add_argument("--out-root", type=Path, default=PROJECT_ROOT / "runs" / "experiments")
    p.add_argument(
        "--frozen-params",
        type=Path,
        default=PROJECT_ROOT / "config" / "frozen_selector_params.json",
    )
    p.add_argument("--expected-params-sha256", default=None)
    p.add_argument(
        "--manifest",
        type=Path,
        default=PROJECT_ROOT / "runs" / "experiments" / "manifest.jsonl",
    )
    return p


def main() -> None:
    load_project_dotenv()
    args = build_parser().parse_args()
    if args.phase == "smoke_dev":
        res = run_smoke_dev(args)
    elif args.phase == "dev":
        res = run_dev_phase(args)
    elif args.phase == "test":
        res = run_test_phase(args)
    else:
        raise ValueError(f"Unknown phase: {args.phase}")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
