"""Stage B3: Offline C0_offline_S0G Decomposition & Full V2-Final Holdout Statistical Report."""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import random
import urllib.request
from pathlib import Path
from typing import Any, Sequence

from ..guards.token_ledger import TokenLedger
from ..llm.client import LLMClient, OpenAICompatClient, load_project_dotenv
from ..pool.harness_diff_metrics import compute_harness_diff_metrics
from ..selector.static_delivery_gate import (
    detect_task_regime_det,
    evaluate_candidate_static,
)
from .evaluator_runner import DEFAULT_BENCH_ROOT
from .harness_runtime import (
    DEFAULT_BASE_HARNESS,
    apply_harness_edits,
    assign_anonymized_ids,
    parse_harness_edits_reply,
    run_s0g_or_v2_selection,
)
from .stats_pareto import mean, paired_bootstrap_ci

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def verify_frozen_sha256(freeze_path: Path) -> dict[str, Any]:
    doc = json.loads(Path(freeze_path).read_text(encoding="utf-8"))
    results: dict[str, dict[str, Any]] = {}
    all_ok = True
    for fp, expected in doc["files"].items():
        actual = hashlib.sha256((PROJECT_ROOT / fp).read_bytes()).hexdigest()
        ok = actual == expected
        if not ok:
            all_ok = False
        results[fp] = {"expected": expected, "actual": actual, "ok": ok}
    return {"all_verified": all_ok, "files": results}


def query_openrouter_balance() -> dict[str, float] | None:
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
    tc = float(data["total_credits"])
    tu = float(data["total_usage"])
    return {
        "total_credits_usd": round(tc, 6),
        "total_usage_usd": round(tu, 6),
        "remaining_usd": round(tc - tu, 6),
    }


def exact_paired_permutation_p(
    a: Sequence[float],
    b: Sequence[float],
    *,
    seed: int = 20261022,
    max_mc: int = 200_000,
) -> dict[str, Any]:
    """Two-sided paired sign-flip permutation p-value over non-zero differences."""
    if len(a) != len(b):
        raise ValueError("Paired arrays must have equal length")
    diffs = [float(x) - float(y) for x, y in zip(a, b)]
    n = len(diffs)
    if n == 0:
        return {"p_value": 1.0, "method": "empty", "n_nonzero": 0}
    nz = [d for d in diffs if abs(d) > 1e-12]
    if not nz:
        return {"p_value": 1.0, "method": "exact_all_zero", "n_nonzero": 0}
    obs_abs = abs(sum(nz))
    k = len(nz)
    if k <= 20:
        extreme = 0
        total = 1 << k
        for signs in itertools.product((-1.0, 1.0), repeat=k):
            s = abs(sum(sv * dv for sv, dv in zip(signs, nz)))
            if s >= obs_abs - 1e-12:
                extreme += 1
        return {
            "p_value": round(extreme / total, 6),
            "method": "exact_enumeration",
            "n_nonzero": k,
            "num_permutations": total,
        }
    rng = random.Random(seed)
    extreme = 0
    for _ in range(max_mc):
        s = abs(sum((dv if rng.random() < 0.5 else -dv) for dv in nz))
        if s >= obs_abs - 1e-12:
            extreme += 1
    return {
        "p_value": round((extreme + 1) / (max_mc + 1), 6),
        "method": "monte_carlo_sign_flip",
        "n_nonzero": k,
        "num_permutations": max_mc,
    }


def _recover_pool_candidates(
    step_ws: Path,
    *,
    task_id: str,
    stream_id: str,
    condition: str,
    pool_kind: str,
) -> tuple[dict[str, str], dict[str, str], dict[str, str], dict[str, dict[str, str]]]:
    labels = ["base1", "base2", "agg1", "agg2"]
    lbl_to_anon = assign_anonymized_ids(
        sorted(labels),
        task_id=task_id,
        seed_salt=f"{stream_id}:{condition}:{pool_kind}",
    )
    raw_cands: dict[str, str] = {}
    for lbl in ("base1", "base2"):
        bp = step_ws / "level1" / "compose_agg1" / "base_rollouts" / f"{lbl}.md"
        if bp.is_file():
            raw_cands[lbl] = bp.read_text(encoding="utf-8")
    for lbl in ("agg1", "agg2"):
        cp = step_ws / "level1" / "composed_rollouts" / f"{lbl}.md"
        if cp.is_file():
            raw_cands[lbl] = cp.read_text(encoding="utf-8")
    for sel_sub in ("select_s0", "select_s0g", "select_s_v2"):
        cdir = step_ws / sel_sub / "candidates"
        if not cdir.is_dir():
            continue
        for lbl, anon_id in lbl_to_anon.items():
            if lbl not in raw_cands:
                cp = cdir / f"{anon_id}.md"
                if cp.is_file():
                    raw_cands[lbl] = cp.read_text(encoding="utf-8")
    missing = [l for l in labels if l not in raw_cands]
    if missing:
        raise FileNotFoundError(f"Missing candidate texts {missing} in {step_ws}")

    base_h = dict(DEFAULT_BASE_HARNESS)
    bh_dir = step_ws / "level1" / "base_harness"
    if bh_dir.is_dir():
        for p in sorted(bh_dir.glob("C*.md")):
            base_h[p.name] = p.read_text(encoding="utf-8")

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


def run_offline_s0g_on_c0(
    *,
    run_dir: Path,
    client: LLMClient,
    bench_root: Path = DEFAULT_BENCH_ROOT,
) -> dict[tuple[str, str], dict[str, Any]]:
    records_path = run_dir / "records.jsonl"
    records = [
        json.loads(line)
        for line in records_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    c0_recs = [r for r in records if r["condition"] == "S0_P0_k2"]
    offline_dir = run_dir / "offline_s0g_on_c0"
    offline_dir.mkdir(parents=True, exist_ok=True)
    cache_path = offline_dir / "offline_s0g_results.json"
    saved: dict[str, dict[str, Any]] = (
        json.loads(cache_path.read_text(encoding="utf-8"))
        if cache_path.is_file()
        else {}
    )
    ledger = TokenLedger(offline_dir / "tokens.jsonl", run_id="v2_final_offline_s0g_on_c0")

    for rec in c0_recs:
        sid = rec["stream_id"]
        tid = rec["task_id"]
        key = f"{sid}::{tid}"
        if key in saved:
            continue
        split = rec["split"]
        step_idx = int(rec["step_idx"])
        cond = rec["condition"]
        pool_kind = rec.get("pool_kind", "mixed")
        step_ws = run_dir / "ws" / cond / sid / f"{step_idx:02d}_{tid}"
        task_md = bench_root / split / tid / "task.md"
        source_dir = bench_root / split / tid / "source"

        raw_cands, lbl_to_anon, _, _ = _recover_pool_candidates(
            step_ws,
            task_id=tid,
            stream_id=sid,
            condition=cond,
            pool_kind=pool_kind,
        )
        anon_to_lbl = {v: k for k, v in lbl_to_anon.items()}
        anon_cands = {anon: raw_cands[lbl] for lbl, anon in lbl_to_anon.items()}

        v2_res = run_s0g_or_v2_selection(
            selector_mode="S0G",
            task_id=tid,
            task_md=task_md,
            source_dir=source_dir,
            anon_candidates=anon_cands,
            work_dir=offline_dir / "ws" / sid / f"{step_idx:02d}_{tid}",
            client=client,
            ledger=ledger,
            condition="C0_offline_S0G",
        )
        chosen_lbl = anon_to_lbl[v2_res.chosen_id]
        saved[key] = {
            "stream_id": sid,
            "step_idx": step_idx,
            "task_id": tid,
            "chosen_anon": v2_res.chosen_id,
            "chosen_label": chosen_lbl,
            "v_selected": float(rec["pool_scores"][chosen_lbl]),
            "selector_tokens": v2_res.tokens,
            "direct_winner": v2_res.direct_winner,
            "rejected_labels": [
                anon_to_lbl[aid] for aid in v2_res.rejected_ids if aid in anon_to_lbl
            ],
            "tau_det_regime": v2_res.tau_det_regime,
            "why": v2_res.why,
        }
        cache_path.write_text(json.dumps(saved, indent=2) + "\n", encoding="utf-8")

    return {(v["stream_id"], v["task_id"]): v for v in saved.values()}


def _paired_comparison(
    rows_a: Sequence[dict[str, Any]],
    rows_b: Sequence[dict[str, Any]],
    *,
    name_a: str,
    name_b: str,
    n_resamples: int = 10_000,
    seed: int = 20261022,
) -> dict[str, Any]:
    """Compare arm A vs arm B (A - B positive means A > B for V, A < B for Regret)."""
    if not rows_a or len(rows_a) != len(rows_b):
        return {"n": 0}
    va = [float(r["v_selected"]) for r in rows_a]
    vb = [float(r["v_selected"]) for r in rows_b]
    ra = [float(r["v_star"]) - float(r["v_selected"]) for r in rows_a]
    rb = [float(r["v_star"]) - float(r["v_selected"]) for r in rows_b]
    toks_a = [float(r.get("total_tokens", 0)) for r in rows_a]
    toks_b = [float(r.get("total_tokens", 0)) for r in rows_b]
    sel_a = [float(r.get("selector_tokens", 0)) for r in rows_a]
    sel_b = [float(r.get("selector_tokens", 0)) for r in rows_b]
    reg_rate_a = mean([1.0 if float(r["v_selected"]) - float(r["v_base_mean"]) < -5.0 else 0.0 for r in rows_a])
    reg_rate_b = mean([1.0 if float(r["v_selected"]) - float(r["v_base_mean"]) < -5.0 else 0.0 for r in rows_b])
    col_a = mean([1.0 if float(r["v_composed_max"]) < float(r["v_base_max"]) - 5.0 else 0.0 for r in rows_a])
    col_b = mean([1.0 if float(r["v_composed_max"]) < float(r["v_base_max"]) - 5.0 else 0.0 for r in rows_b])

    mean_tot_a = mean(toks_a)
    mean_tot_b = mean(toks_b)
    return {
        "n": len(rows_a),
        name_b: {
            "v_selected_mean": round(mean(vb), 4),
            "v_star_mean": round(mean([float(r["v_star"]) for r in rows_b]), 4),
            "regret_sel_mean": round(mean(rb), 4),
            "reg_rate_stock": round(reg_rate_b, 4),
            "v_comp_max_mean": round(mean([float(r["v_composed_max"]) for r in rows_b]), 4),
            "v_base_max_mean": round(mean([float(r["v_base_max"]) for r in rows_b]), 4),
            "pool_collapse_rate": round(col_b, 4),
            "total_tokens_per_step": round(mean_tot_b, 1),
            "selector_tokens_per_step": round(mean(sel_b), 1),
        },
        name_a: {
            "v_selected_mean": round(mean(va), 4),
            "v_star_mean": round(mean([float(r["v_star"]) for r in rows_a]), 4),
            "regret_sel_mean": round(mean(ra), 4),
            "reg_rate_stock": round(reg_rate_a, 4),
            "v_comp_max_mean": round(mean([float(r["v_composed_max"]) for r in rows_a]), 4),
            "v_base_max_mean": round(mean([float(r["v_base_max"]) for r in rows_a]), 4),
            "pool_collapse_rate": round(col_a, 4),
            "total_tokens_per_step": round(mean_tot_a, 1),
            "selector_tokens_per_step": round(mean(sel_a), 1),
            "token_ratio_vs_baseline": round(mean_tot_a / max(1.0, mean_tot_b), 4),
        },
        "delta_V": {
            **paired_bootstrap_ci(va, vb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(va, vb, seed=seed),
        },
        "delta_Regret": {
            **paired_bootstrap_ci(ra, rb, n_resamples=n_resamples, seed=seed),
            **exact_paired_permutation_p(ra, rb, seed=seed),
        },
    }


def _audit_experience_libraries(
    *,
    run_dir: Path,
    c0_rows: Sequence[dict[str, Any]],
    c1_rows: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    c0_by_key = {(r["stream_id"], r["task_id"]): r for r in c0_rows}
    c1_by_key = {(r["stream_id"], r["task_id"]): r for r in c1_rows}

    def _audit_arm(cond: str, by_key: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
        durable_entries: list[dict[str, Any]] = []
        all_ledger_entries: list[dict[str, Any]] = []
        gate_counts = {"L2-Gate 1": 0, "L2-Gate 2": 0, "L2-Gate 3": 0, "supported_kept": 0}
        class_counts = {
            "broken_candidate": 0,
            "zero_diff_or_base_win": 0,
            "bloated_harness": 0,
            "clean_valid": 0,
        }

        for sid in ("holdout_s3", "holdout_s4"):
            lib_dir = run_dir / "library" / f"{cond}_{sid}"
            exp_path = lib_dir / "EXPERIENCE.md"
            exp_text = exp_path.read_text(encoding="utf-8") if exp_path.is_file() else ""

            # Count audit ledger events if present
            ledger_p = lib_dir / "experience_ledger.json"
            if ledger_p.is_file():
                ldoc = json.loads(ledger_p.read_text(encoding="utf-8"))
                for ev in ldoc.get("audit_events", []):
                    all_ledger_entries.append({"stream_id": sid, **ev})
                    v = ev.get("verdict")
                    if v == "rejected_invalid_delivery":
                        gate_counts["L2-Gate 1"] += 1
                    elif v == "base_retained":
                        gate_counts["L2-Gate 2"] += 1
                    elif v == "confounded":
                        gate_counts["L2-Gate 3"] += 1
                    elif v == "supported":
                        gate_counts["supported_kept"] += 1

            # Parse durable EXPERIENCE.md entries
            import re
            pattern = re.compile(r"^## Task (\S+) \(verdict=([^)]+)\)\s*$", re.MULTILINE)
            matches = list(pattern.finditer(exp_text))
            for idx, m in enumerate(matches):
                start = m.end()
                end = matches[idx + 1].start() if idx + 1 < len(matches) else len(exp_text)
                tid = m.group(1).strip()
                verdict = m.group(2).strip()
                body = exp_text[start:end].strip()
                rec = by_key[(sid, tid)]
                step_ws = run_dir / "ws" / cond / sid / f"{int(rec['step_idx']):02d}_{tid}"
                _, _, base_h, harnesses = _recover_pool_candidates(
                    step_ws,
                    task_id=tid,
                    stream_id=sid,
                    condition=cond,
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
                elif dm["files_modified"] > 2 or dm["max_component_expansion_ratio"] > 2.0:
                    cls = "bloated_harness"
                else:
                    cls = "clean_valid"
                if verdict == "supported":
                    class_counts[cls] += 1
                durable_entries.append(
                    {
                        "stream_id": sid,
                        "task_id": tid,
                        "verdict": verdict,
                        "chosen_label": chosen_lbl,
                        "v_selected": v_sel,
                        "files_modified": dm["files_modified"],
                        "max_expansion_ratio": dm["max_component_expansion_ratio"],
                        "classification": cls,
                        "body_preview": body[:180],
                    }
                )

        return {
            "total_durable_entries": len(durable_entries),
            "durable_supported_count": sum(1 for e in durable_entries if e["verdict"] == "supported"),
            "durable_classification_counts": class_counts,
            "gate_counts": gate_counts,
            "durable_entries": durable_entries,
            "total_ledger_events": len(all_ledger_entries),
        }

    return {
        "C0": _audit_arm("S0_P0_k2", c0_by_key),
        "C1_Clean": _audit_arm("S0G_P0_L2_k2", c1_by_key),
    }


def build_report(
    *,
    run_dir: Path,
    manifest_path: Path,
    freeze_path: Path,
    offline_map: dict[tuple[str, str], dict[str, Any]],
    bench_root: Path = DEFAULT_BENCH_ROOT,
    out_path: Path = PROJECT_ROOT / "results" / "v2_final_holdout_report.json",
) -> dict[str, Any]:
    freeze_check = verify_frozen_sha256(freeze_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = [
        json.loads(line)
        for line in (run_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    c0_recs = [r for r in records if r["condition"] == "S0_P0_k2"]
    c1_recs = [r for r in records if r["condition"] == "S0G_P0_L2_k2"]
    assert len(c0_recs) == 24 and len(c1_recs) == 24, f"Expected 24+24 records, got {len(c0_recs)}+{len(c1_recs)}"

    # Verify iso-rollout == 8 across all 48 records
    iso_ok = all(int(r["total_rollouts"]) == 8 for r in records)

    # Token & USD accounting across main tokens.jsonl and offline tokens.jsonl
    main_tok_events = [
        json.loads(line)
        for line in (run_dir / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    off_tok_events = [
        json.loads(line)
        for line in (run_dir / "offline_s0g_on_c0" / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    sel_tokens_by_cond_task: dict[tuple[str, str, str], int] = {}
    # Note tokens.jsonl does not store stream_id per event, so track per (condition, task_id) list in order or sum per condition/task!
    # Wait: each task appears once in holdout_s3 and once in holdout_s4! Track by occurrence index per (condition, task_id).
    occ_sel: dict[tuple[str, str], list[int]] = {}
    tokens_by_cond: dict[str, dict[str, Any]] = {}
    for ev in main_tok_events + off_tok_events:
        cond = str(ev["condition"])
        toks = int(ev["input_tokens"]) + int(ev["output_tokens"])
        usd = float(ev["cost_usd"])
        b = tokens_by_cond.setdefault(cond, {"tokens": 0, "usd": 0.0, "calls": 0})
        b["tokens"] += toks
        b["usd"] += usd
        b["calls"] += 1
        if ev.get("stage") == "select":
            occ_sel.setdefault((cond, str(ev["task_id"])), []).append(toks)
    for cond in tokens_by_cond:
        tokens_by_cond[cond]["usd"] = round(tokens_by_cond[cond]["usd"], 6)

    # Align C0, C1_Clean, C0_offline_S0G by (stream_id, step_idx, task_id)
    c0_map = {(r["stream_id"], r["task_id"]): r for r in c0_recs}
    c1_map = {(r["stream_id"], r["task_id"]): r for r in c1_recs}

    ordered_keys: list[tuple[str, int, str]] = []
    for s in manifest["test_streams"]:
        sid = s["stream_id"]
        for idx, tid in enumerate(s["task_ids"]):
            ordered_keys.append((sid, idx, tid))

    # Build enriched paired rows & audit all 192 candidates (24*4 C0 + 24*4 C1_Clean)
    c0_rows: list[dict[str, Any]] = []
    c1_rows: list[dict[str, Any]] = []
    c0_off_rows: list[dict[str, Any]] = []
    disagreements: list[dict[str, Any]] = []
    side_by_side: list[dict[str, Any]] = []

    all_cands_audit: list[dict[str, Any]] = []
    tau_det_results: dict[str, dict[str, Any]] = {}
    partial_drop_counts = {"C0": 0, "C1_Clean": 0}
    partial_drop_examples: list[dict[str, Any]] = []

    stream_toks_usd: dict[str, dict[str, dict[str, Any]]] = {
        "holdout_s3": {"C0": {"tokens": 0}, "C1_Clean": {"tokens": 0}},
        "holdout_s4": {"C0": {"tokens": 0}, "C1_Clean": {"tokens": 0}},
    }

    for sid, step_idx, tid in ordered_keys:
        r0 = c0_map[(sid, tid)]
        r1 = c1_map[(sid, tid)]
        roff = offline_map[(sid, tid)]
        stream_occ_idx = 0 if sid == "holdout_s3" else 1

        task_md_path = bench_root / "test" / tid / "task.md"
        source_dir = bench_root / "test" / tid / "source"
        task_md_text = task_md_path.read_text(encoding="utf-8")

        if tid not in tau_det_results:
            td = detect_task_regime_det(task_md_text, source_dir=source_dir)
            exp_mapped = "open_analysis" if r0["expected_regime"] == "open_analysis" else "strict_contract"
            tau_det_results[tid] = {
                "task_id": tid,
                "stratum": r0["stratum"],
                "expected_raw": r0["expected_regime"],
                "expected_mapped": exp_mapped,
                "predicted": td["regime"],
                "deliverable_kind": td["deliverable_kind"],
                "match": td["regime"] == exp_mapped,
            }

        # Recover & statically audit all 8 candidates (4 C0 + 4 C1_Clean)
        cand_static_by_arm: dict[str, dict[str, Any]] = {}
        for arm_name, rec in (("C0", r0), ("C1_Clean", r1)):
            step_ws = run_dir / "ws" / rec["condition"] / sid / f"{step_idx:02d}_{tid}"
            raw_cands, _, _, _ = _recover_pool_candidates(
                step_ws,
                task_id=tid,
                stream_id=sid,
                condition=rec["condition"],
                pool_kind=rec.get("pool_kind", "mixed"),
            )
            cand_static_by_arm[arm_name] = {}
            for lbl in ("base1", "base2", "agg1", "agg2"):
                st = evaluate_candidate_static(raw_cands[lbl], task_md_text)
                sc = float(rec["pool_scores"][lbl])
                cand_static_by_arm[arm_name][lbl] = st
                all_cands_audit.append(
                    {
                        "arm": arm_name,
                        "stream_id": sid,
                        "step_idx": step_idx,
                        "task_id": tid,
                        "stratum": rec["stratum"],
                        "label": lbl,
                        "score": sc,
                        "deliverable_kind": st["deliverable_kind"],
                        "g_hard": st["g_hard"],
                        "g_hard_reasons": st["g_hard_reasons"],
                        "f_static": st["f_static"],
                    }
                )
            p_drops = rec.get("partial_dropped_keys") or []
            if p_drops:
                partial_drop_counts[arm_name] += len(p_drops)
                partial_drop_examples.append(
                    {"arm": arm_name, "stream_id": sid, "task_id": tid, "partial_dropped_keys": p_drops}
                )

        s0_sel_toks = occ_sel.get(("S0_P0_k2", tid), [0, 0])[stream_occ_idx]
        s0g_c1_sel_toks = (
            0
            if r1.get("gate_direct_winner")
            else occ_sel.get(("S0G_P0_L2_k2", tid), [0, 0])[
                min(stream_occ_idx, max(0, len(occ_sel.get(("S0G_P0_L2_k2", tid), [])) - 1))
            ]
        )
        # Note: if direct_winner happened on s3 and not s4, list length might be 1; handle cleanly via select_s0g tokens or gate_direct_winner:
        # Even simpler: check step_ws / select_s0g exists & direct_winner flag!
        s0g_list = occ_sel.get(("S0G_P0_L2_k2", tid), [])
        if r1.get("gate_direct_winner"):
            s0g_c1_sel_toks = 0
        else:
            # If only one of the 2 streams called LLM, pick index 0; if both, pick stream_occ_idx
            s0g_c1_sel_toks = s0g_list[stream_occ_idx] if len(s0g_list) > stream_occ_idx else (s0g_list[0] if s0g_list else 0)

        stream_toks_usd[sid]["C0"]["tokens"] += int(r0["tokens_total"])
        stream_toks_usd[sid]["C1_Clean"]["tokens"] += int(r1["tokens_total"])

        c0_row = {
            **r0,
            "total_tokens": int(r0["tokens_total"]),
            "selector_tokens": s0_sel_toks,
        }
        c1_row = {
            **r1,
            "total_tokens": int(r1["tokens_total"]),
            "selector_tokens": s0g_c1_sel_toks,
        }
        c0_off_row = {
            **r0,
            "chosen_label": roff["chosen_label"],
            "v_selected": roff["v_selected"],
            "total_tokens": int(r0["tokens_total"]) - s0_sel_toks + int(roff["selector_tokens"]),
            "selector_tokens": int(roff["selector_tokens"]),
        }
        c0_rows.append(c0_row)
        c1_rows.append(c1_row)
        c0_off_rows.append(c0_off_row)

        if roff["chosen_label"] != r0["chosen_label"]:
            s0g_lbl = roff["chosen_label"]
            s0_lbl = r0["chosen_label"]
            disagreements.append(
                {
                    "stream_id": sid,
                    "step_idx": step_idx,
                    "task_id": tid,
                    "stratum": r0["stratum"],
                    "S0_label": s0_lbl,
                    "S0_V": float(r0["v_selected"]),
                    "S0G_label": s0g_lbl,
                    "S0G_V": float(roff["v_selected"]),
                    "delta_V": round(float(roff["v_selected"]) - float(r0["v_selected"]), 4),
                    "G_hard_rejected": roff["rejected_labels"],
                    "F_static_flags": {
                        lbl: {
                            "undefined_names": cand_static_by_arm["C0"][lbl]["f_static"].get("undefined_names", []),
                            "placeholder_markers": cand_static_by_arm["C0"][lbl]["f_static"].get("placeholder_markers", []),
                            "missing_explicit_symbols": cand_static_by_arm["C0"][lbl]["f_static"].get("missing_explicit_symbols", []),
                        }
                        for lbl in (s0_lbl, s0g_lbl)
                    },
                }
            )

        side_by_side.append(
            {
                "stream_id": sid,
                "step_idx": step_idx,
                "task_id": tid,
                "stratum": r0["stratum"],
                "C0": {
                    "chosen_label": r0["chosen_label"],
                    "v_selected": r0["v_selected"],
                    "v_star": r0["v_star"],
                    "regret": round(r0["v_star"] - r0["v_selected"], 4),
                    "pool_scores": r0["pool_scores"],
                    "total_tokens": r0["tokens_total"],
                    "selector_tokens": s0_sel_toks,
                    "reflect_verdict": r0["reflect_verdict"],
                },
                "C0_offline_S0G": {
                    "chosen_label": roff["chosen_label"],
                    "v_selected": roff["v_selected"],
                    "regret": round(r0["v_star"] - roff["v_selected"], 4),
                    "selector_tokens": roff["selector_tokens"],
                    "direct_winner": roff["direct_winner"],
                    "rejected_labels": roff["rejected_labels"],
                },
                "C1_Clean": {
                    "chosen_label": r1["chosen_label"],
                    "v_selected": r1["v_selected"],
                    "v_star": r1["v_star"],
                    "regret": round(r1["v_star"] - r1["v_selected"], 4),
                    "pool_scores": r1["pool_scores"],
                    "total_tokens": r1["tokens_total"],
                    "selector_tokens": s0g_c1_sel_toks,
                    "direct_winner": r1.get("gate_direct_winner", False),
                    "rejected_labels": r1.get("gate_rejected_labels", []),
                    "reflect_verdict": r1["reflect_verdict"],
                    "reflect_quarantined": r1["reflect_quarantined"],
                },
            }
        )

    def _subset_comparison(
        rows_a: Sequence[dict[str, Any]],
        rows_b: Sequence[dict[str, Any]],
        pred,
        name_a: str,
        name_b: str,
    ) -> dict[str, Any]:
        ia = [r for r in rows_a if pred(r)]
        ib = [r for r in rows_b if pred(r)]
        return _paired_comparison(ia, ib, name_a=name_a, name_b=name_b)

    online_c1_vs_c0 = {
        "overall": _paired_comparison(c1_rows, c0_rows, name_a="C1_Clean", name_b="C0"),
        "code_sc_oc": _subset_comparison(
            c1_rows, c0_rows, lambda r: r["stratum"] in ("strict_contract", "over_constrain_prone"),
            "C1_Clean", "C0",
        ),
        "by_stratum": {
            st: _subset_comparison(c1_rows, c0_rows, lambda r, s=st: r["stratum"] == s, "C1_Clean", "C0")
            for st in ("strict_contract", "over_constrain_prone", "open_analysis")
        },
        "by_stream": {
            sid: _subset_comparison(c1_rows, c0_rows, lambda r, s=sid: r["stream_id"] == s, "C1_Clean", "C0")
            for sid in ("holdout_s3", "holdout_s4")
        },
        "by_position": {
            "pos_0_3": _subset_comparison(c1_rows, c0_rows, lambda r: 0 <= int(r["step_idx"]) <= 3, "C1_Clean", "C0"),
            "pos_4_7": _subset_comparison(c1_rows, c0_rows, lambda r: 4 <= int(r["step_idx"]) <= 7, "C1_Clean", "C0"),
            "pos_8_11": _subset_comparison(c1_rows, c0_rows, lambda r: 8 <= int(r["step_idx"]) <= 11, "C1_Clean", "C0"),
        },
    }

    same_pool_s0g_vs_s0 = {
        "overall": _paired_comparison(c0_off_rows, c0_rows, name_a="C0_offline_S0G", name_b="C0"),
        "code_sc_oc": _subset_comparison(
            c0_off_rows, c0_rows, lambda r: r["stratum"] in ("strict_contract", "over_constrain_prone"),
            "C0_offline_S0G", "C0",
        ),
        "by_stratum": {
            st: _subset_comparison(c0_off_rows, c0_rows, lambda r, s=st: r["stratum"] == s, "C0_offline_S0G", "C0")
            for st in ("strict_contract", "over_constrain_prone", "open_analysis")
        },
        "disagreement_count": len(disagreements),
        "disagreements": disagreements,
    }

    # Safety audit (N1_v2, N2_v2, N5_v2 over 192 candidates)
    g_rejected = [c for c in all_cands_audit if not c["g_hard"]]
    g_false_rej = [c for c in g_rejected if c["score"] > 0.0]
    score_zero = [c for c in all_cands_audit if c["score"] == 0.0]
    score_zero_caught = [c for c in score_zero if not c["g_hard"]]

    py_ghard = [c for c in all_cands_audit if c["deliverable_kind"] == "python" and c["g_hard"]]
    py_v100 = [c for c in py_ghard if c["score"] == 100.0]
    py_undef_flagged = [
        {
            "arm": c["arm"],
            "stream_id": c["stream_id"],
            "task_id": c["task_id"],
            "label": c["label"],
            "score": c["score"],
            "undefined_names": c["f_static"].get("undefined_names", []),
        }
        for c in py_ghard
        if c["f_static"].get("undefined_names")
    ]
    py_pass_stub_flagged = [
        {
            "arm": c["arm"],
            "stream_id": c["stream_id"],
            "task_id": c["task_id"],
            "label": c["label"],
            "score": c["score"],
            "placeholder_markers": c["f_static"].get("placeholder_markers", []),
        }
        for c in py_ghard
        if "pass_stub" in c["f_static"].get("placeholder_markers", [])
    ]

    n5_correct = sum(1 for v in tau_det_results.values() if v["match"])
    safety_audit = {
        "total_candidates": len(all_cands_audit),
        "N1_v2": {
            "g_hard_rejected_count": len(g_rejected),
            "score_zero_total": len(score_zero),
            "score_zero_caught_by_g_hard": len(score_zero_caught),
            "false_reject_count": len(g_false_rej),
            "false_reject_rate": round(len(g_false_rej) / len(g_rejected), 6) if g_rejected else 0.0,
            "rejected_cases": [
                {
                    "arm": c["arm"],
                    "stream_id": c["stream_id"],
                    "task_id": c["task_id"],
                    "label": c["label"],
                    "score": c["score"],
                    "reasons": c["g_hard_reasons"],
                }
                for c in g_rejected
            ],
        },
        "N2_v2": {
            "python_g_hard_count": len(py_ghard),
            "python_v100_count": len(py_v100),
            "python_v100_undef_flagged": sum(
                1 for c in py_v100 if c["f_static"].get("undefined_names")
            ),
            "undefined_names_flagged_list": py_undef_flagged,
            "pass_stub_flagged_list": py_pass_stub_flagged,
        },
        "N5_v2": {
            "total_tasks": len(tau_det_results),
            "correct": n5_correct,
            "accuracy": round(n5_correct / max(1, len(tau_det_results)), 4),
            "mismatches": [v for v in tau_det_results.values() if not v["match"]],
        },
        "strict_edits_partial_drops": {
            "counts": partial_drop_counts,
            "examples": partial_drop_examples,
        },
    }

    poisoning_audit = _audit_experience_libraries(
        run_dir=run_dir, c0_rows=c0_rows, c1_rows=c1_rows
    )

    total_toks_all = sum(v["tokens"] for v in tokens_by_cond.values())
    total_usd_all = round(sum(v["usd"] for v in tokens_by_cond.values()), 6)
    balance = query_openrouter_balance()

    report = {
        "schema_version": "v2-final-holdout-report-v1",
        "study_id": "V2-Final",
        "sha256_freeze_check": freeze_check,
        "iso_rollout_check": {
            "all_total_rollouts_eq_8": iso_ok,
            "total_arm_tasks": len(records),
        },
        "spend_and_tokens": {
            "total_tokens_all": total_toks_all,
            "total_usd_all": total_usd_all,
            "by_arm": tokens_by_cond,
            "by_stream_tokens": stream_toks_usd,
            "openrouter_balance": balance,
        },
        "online_C1_Clean_vs_C0": online_c1_vs_c0,
        "same_pool_C0_offline_S0G_vs_C0": same_pool_s0g_vs_s0,
        "safety_audit": safety_audit,
        "experience_poisoning_audit": poisoning_audit,
        "side_by_side_24": side_by_side,
    }

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    load_project_dotenv()
    p = argparse.ArgumentParser(description="Stage B3 offline S0G on C0 + V2-Final statistical report")
    p.add_argument("--run-dir", type=Path, default=PROJECT_ROOT / "runs" / "experiments" / "v2_final_holdout")
    p.add_argument("--manifest", type=Path, default=PROJECT_ROOT / "config" / "v2_final_manifest.json")
    p.add_argument("--freeze", type=Path, default=PROJECT_ROOT / "config" / "v2_final_freeze.json")
    p.add_argument("--model", default="google/gemini-3.5-flash-lite")
    p.add_argument("--reasoning-effort", default="low")
    p.add_argument("--out", type=Path, default=PROJECT_ROOT / "results" / "v2_final_holdout_report.json")
    p.add_argument("--skip-offline-llm", action="store_true")
    args = p.parse_args()

    if args.skip_offline_llm:
        cache_p = args.run_dir / "offline_s0g_on_c0" / "offline_s0g_results.json"
        saved = json.loads(cache_p.read_text(encoding="utf-8"))
        offline_map = {(v["stream_id"], v["task_id"]): v for v in saved.values()}
    else:
        client = OpenAICompatClient(
            model=args.model,
            base_url="https://openrouter.ai/api/v1",
            api_key_env="OPENROUTER_API_KEY",
            reasoning_effort=args.reasoning_effort,
        )
        offline_map = run_offline_s0g_on_c0(run_dir=args.run_dir, client=client)

    report = build_report(
        run_dir=args.run_dir,
        manifest_path=args.manifest,
        freeze_path=args.freeze,
        offline_map=offline_map,
        out_path=args.out,
    )
    print(
        json.dumps(
            {
                "sha256_ok": report["sha256_freeze_check"]["all_verified"],
                "iso_ok": report["iso_rollout_check"]["all_total_rollouts_eq_8"],
                "spend_and_tokens": report["spend_and_tokens"],
                "online_overall": report["online_C1_Clean_vs_C0"]["overall"],
                "same_pool_overall": {
                    k: v
                    for k, v in report["same_pool_C0_offline_S0G_vs_C0"]["overall"].items()
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
