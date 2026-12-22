"""Q3 Verification Suite: 27-task MVP benchmark, anti-leakage audit, LLM client, offline/online runners & Pareto stats."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from src.eval.evaluator_runner import (
    DEFAULT_BENCH_ROOT,
    DEFAULT_EVAL_HIDDEN_ROOT,
    evaluate_deliverable,
    load_benchmark_manifest,
)
from src.eval.offline_selector_bench import (
    calibrate_dev_and_freeze_params,
    evaluate_selectors_on_frozen_pools,
    freeze_pools_for_split,
)
from src.eval.stats_pareto import (
    analyze_records_file,
    compute_pareto_frontier,
    evaluate_go_nogo_gate,
    paired_bootstrap_ci,
)
from src.eval.stream_runner import DEFAULT_STREAMS_MANIFEST, run_factorial_experiment
from src.guards.anti_leakage_guard import assert_no_forbidden_content, assert_no_forbidden_paths
from src.guards.token_ledger import TokenLedger
from src.llm.client import GeminiRESTClient, MockLLMClient


def _make_smart_mock_client() -> MockLLMClient:
    """Deterministic 0-USD mock client simulating realistic Harness2 rollouts, Δ, Eval-MC, S0, Reflect."""

    def handler(system_prompt: str, user_prompt: str, label: str) -> str:
        # Stage 1: Delta pre-commitment
        if "delta" in label:
            is_open = "Executive Summary" in user_prompt or "analytical memorandum" in user_prompt
            return (
                "```json\n"
                + json.dumps(
                    {
                        "schema_version": "delta-v1",
                        "task_signals": {
                            "has_exact_schema_or_api": not is_open,
                            "has_deterministic_io": not is_open,
                            "has_open_multi_issue_analysis": is_open,
                            "has_source_breadth": is_open,
                        },
                        "U_hard": [{"id": "H1", "kind": "delivery", "requirement": "Deliver requested artifact", "anchor": "task.md"}],
                        "U_cov": [
                            {"id": "C1", "requirement": "Core item 1", "anchor": "task.md"},
                            {"id": "C2", "requirement": "Core item 2", "anchor": "task.md"},
                            {"id": "C3", "requirement": "Core item 3", "anchor": "task.md"},
                        ],
                    }
                )
                + "\n```"
            )

        # Stage 2: Blind Eval-MC
        if "eval_mc" in label:
            m = re.search(r"Score ALL of these candidate IDs:\s*([^\n.]+)", user_prompt)
            ids = [x.strip() for x in m.group(1).split(",")] if m else ["A"]
            cands = {}
            for idx, cid in enumerate(ids):
                # Give candidate A highest coverage/fidelity in mock
                high = idx == 0
                cands[cid] = {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified" if high else "partial", "note": "ok"},
                        "C3": {"status": "verified" if high else "missing", "note": "ok"},
                    },
                    "claims_checked": 6,
                    "claims_unsupported": 0 if high else 1,
                    "s_conf": 0.95 if high else 0.70,
                    "s_fid": 0.95 if high else 0.75,
                    "s_cons": 0.95,
                    "s_fit": 0.90,
                    "key_strength": "Grounded and complete",
                    "key_defect": "None" if high else "Missed items",
                }
            return "```json\n" + json.dumps({"schema_version": "eval-mc-v1", "candidates": cands}) + "\n```"

        # Baseline S0 Prompt-5
        if "selector.s0" in label:
            m = re.search(r"Available candidate IDs:\s*([^\n]+)", user_prompt)
            ids = [x.strip() for x in m.group(1).split(",")] if m else ["A"]
            pick = ids[-1]
            return f"<why>Candidate {pick} is conservative and clean.</why>\n```choice\n{pick}\n```"

        # Propose / Compose
        if "propose." in label or "compose." in label:
            if "skep" in label or "SKEPTICAL" in user_prompt:
                return '```json\n{"edits": {}, "notes": "ablated unverified prohibition -> KEEP_BASE"}\n```'
            return (
                '```json\n{"edits": {"C7_edge_cases.md": '
                '"Keep key = name storage unchanged; must not normalize legacy keys."}, '
                '"notes": "defensive prohibition"}\n```'
            )

        # Level-2 Reflect
        if "reflect." in label:
            return (
                "<experience>\n"
                "cue: legacy dict storage\n"
                "lesson: Never normalize keys; keep literal storage unchanged.\n"
                "evidence: observed in one run\n"
                "verdict: supported\n"
                "confidence: low\n"
                "</experience>"
            )

        # Agent rollout deliverable: return simple non-empty markdown/code
        return "# Executive Summary\nMock deliverable.\n## Recommendations\nNone.\n"

    return MockLLMClient(handler)


class TestQ3BenchmarkAndEval(unittest.TestCase):
    def test_27_tasks_stratified_and_zero_leakage(self) -> None:
        manifest = load_benchmark_manifest(DEFAULT_BENCH_ROOT)
        self.assertEqual(manifest["total_tasks"], 27)
        self.assertEqual(manifest["splits"], {"dev": 9, "test": 18})
        for stratum in ("strict_contract", "open_analysis", "over_constrain_prone"):
            self.assertEqual(manifest["strata"][stratum], {"dev": 3, "test": 6})

        for t in manifest["tasks"]:
            task_dir = DEFAULT_BENCH_ROOT / t["split"] / t["task_id"]
            self.assertTrue((task_dir / "task.md").is_file(), f"missing task.md for {t['task_id']}")
            self.assertTrue((task_dir / "source").is_dir(), f"missing source/ for {t['task_id']}")
            # Strict anti-leakage audit across every agent-visible task folder
            assert_no_forbidden_paths(task_dir)
            assert_no_forbidden_content(task_dir)
            # Confirm zero text mention of eval_hidden anywhere inside task_dir
            for p in task_dir.rglob("*"):
                if p.is_file():
                    self.assertNotIn("eval_hidden", p.read_text(encoding="utf-8", errors="ignore").lower())

            # Verify hidden evaluator exists physically outside benchmarks/mvp/
            eval_py = DEFAULT_EVAL_HIDDEN_ROOT / t["split"] / t["task_id"] / "evaluator.py"
            self.assertTrue(eval_py.is_file(), f"missing hidden evaluator for {t['task_id']}")

    def test_all_27_hidden_evaluators_dynamic_range(self) -> None:
        manifest = load_benchmark_manifest(DEFAULT_BENCH_ROOT)
        for t in manifest["tasks"]:
            tid, split = t["task_id"], t["split"]
            probes = json.loads(
                (DEFAULT_EVAL_HIDDEN_ROOT / split / tid / "reference_probes.json").read_text(
                    encoding="utf-8"
                )
            )
            r_empty = evaluate_deliverable(task_id=tid, split=split, deliverable_text=probes["empty"])
            r_gold = evaluate_deliverable(task_id=tid, split=split, deliverable_text=probes["gold"])
            self.assertLessEqual(r_empty.score, 5.0, f"{tid} empty too high: {r_empty.score}")
            self.assertGreaterEqual(r_gold.score, 95.0, f"{tid} gold too low: {r_gold.score}")
            self.assertTrue(r_gold.hard_contract_passed, f"{tid} gold failed hard contract")
            if "conservative" in probes:
                r_cons = evaluate_deliverable(
                    task_id=tid, split=split, deliverable_text=probes["conservative"]
                )
                self.assertGreaterEqual(r_cons.score, 15.0)
                self.assertLessEqual(r_cons.score, 55.0)
            if "overconstrained" in probes:
                r_oc = evaluate_deliverable(
                    task_id=tid, split=split, deliverable_text=probes["overconstrained"]
                )
                self.assertTrue(r_oc.overconstrained_triggered, f"{tid} did not flag overconstrained")
                self.assertLessEqual(r_oc.score, 50.0)

    def test_streams_manifest_m5_permutations(self) -> None:
        doc = json.loads(DEFAULT_STREAMS_MANIFEST.read_text(encoding="utf-8"))
        self.assertTrue(doc["reset_library_per_stream"])
        self.assertEqual(len(doc["test_streams"]), 5)
        manifest = load_benchmark_manifest(DEFAULT_BENCH_ROOT)
        expected_test = {t["task_id"] for t in manifest["tasks"] if t["split"] == "test"}
        seen_orders = set()
        for s in doc["test_streams"]:
            self.assertEqual(set(s["task_ids"]), expected_test)
            self.assertEqual(len(s["task_ids"]), 18)
            seen_orders.add(tuple(s["task_ids"]))
        self.assertEqual(len(seen_orders), 5)

    def test_gemini_rest_client_usage_and_header_security(self) -> None:
        captured = {}

        def fake_open(req, timeout_s):
            captured["url"] = req.full_url
            captured["headers"] = dict(req.header_items())
            payload = {
                "candidates": [{"content": {"parts": [{"text": "hello world"}]}, "finishReason": "STOP"}],
                "usageMetadata": {
                    "promptTokenCount": 1200,
                    "candidatesTokenCount": 300,
                    "thoughtsTokenCount": 200,
                    "cachedContentTokenCount": 400,
                },
            }
            return 200, json.dumps(payload).encode("utf-8")

        client = GeminiRESTClient(
            model="gemini-2.5-flash",
            api_key="TEST_SECRET_KEY_XYZ",
            http_opener=fake_open,
        )
        resp = client.complete(user_prompt="ping", temperature=0.0)
        self.assertEqual(resp.text, "hello world")
        self.assertEqual(resp.input_tokens, 1200)
        # output_tokens includes thoughtsTokenCount (300 + 200 = 500) for honest Pareto accounting
        self.assertEqual(resp.output_tokens, 500)
        self.assertEqual(resp.reasoning_tokens, 200)
        self.assertEqual(resp.cached_tokens, 400)
        self.assertGreater(resp.cost_usd, 0.0)
        # Secret key MUST be in header, NEVER in URL query string
        self.assertNotIn("TEST_SECRET_KEY_XYZ", captured["url"])
        self.assertEqual(captured["headers"].get("X-goog-api-key"), "TEST_SECRET_KEY_XYZ")

    def test_offline_freeze_calibrate_and_online_2x2_mock_e2e(self) -> None:
        client = _make_smart_mock_client()
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            ledger = TokenLedger(tmp_p / "tokens_offline.jsonl", run_id="test_offline")
            pools_root = tmp_p / "frozen_pools"

            # 1. Freeze 2 dev pools (k=2) -> evaluate offline S0/S1/S2 -> calibrate & freeze SHA-256
            freeze_pools_for_split(
                split="dev",
                client=client,
                out_pools_root=pools_root,
                ledger=ledger,
                k=2,
                task_ids=["sc_dev_01_semver_ranges", "oa_dev_01_transfer_pricing_audit"],
            )
            off_res = evaluate_selectors_on_frozen_pools(
                split="dev",
                pools_root=pools_root,
                out_dir=tmp_p / "offline_eval",
                client=client,
                ledger=ledger,
                pool_kind="mixed",
                order_seeds=("perm0",),
            )
            self.assertEqual(off_res["num_tasks"], 2)
            self.assertEqual(off_res["num_records"], 6)  # 2 tasks * 3 selectors (S0, S1, S2)

            frozen_path = tmp_p / "frozen_selector_params.json"
            params, sha, meta = calibrate_dev_and_freeze_params(
                dev_records_jsonl=Path(off_res["records_path"]),
                pools_root=pools_root,
                out_frozen_params_path=frozen_path,
            )
            self.assertEqual(len(sha), 64)
            self.assertEqual(meta["calibrated_on_split"], "dev")

            # 2. Online 2x2 (+3x2) stream runner smoke test (1 stream, 2 tasks, k=2)
            run_summary = run_factorial_experiment(
                run_id="mock_2x2",
                split="dev",
                client=client,
                out_root=tmp_p / "experiments",
                k=2,
                num_streams=1,
                pool_kind="mixed",
                frozen_params_path=frozen_path,
                expected_params_sha256=sha,
                max_tasks_per_stream=2,
            )
            # 2 tasks * (S0_P0 + S2_P0 + S1_P0 + S0_P1 + S2_P1 + S1_P1) = 12 records
            self.assertEqual(run_summary["total_records"], 12)
            self.assertGreater(run_summary["token_summary"]["total_tokens"], 0)

            # Verify Level-2 Quarantine fired on P1 reflection (prohibitive "Never normalize" rule)
            recs = [
                json.loads(line)
                for line in Path(run_summary["records_path"]).read_text(encoding="utf-8").splitlines()
            ]
            p1_recs = [r for r in recs if r["pool_policy"] == "P1" and r["selector"] == "S2"]
            self.assertTrue(all(r["reflect_quarantined"] for r in p1_recs))
            self.assertTrue(all(r["total_rollouts"] == 8 for r in recs))  # iso-rollout 4*k = 8

            # 3. Statistical & Pareto analysis + Go/No-Go gate
            report = analyze_records_file(
                Path(run_summary["records_path"]),
                n4_json=Path(off_res["n4_path"]),
                n_resamples=500,
            )
            self.assertIn("pareto_frontier", report)
            self.assertIn("go_nogo_gate", report)
            self.assertIn(report["go_nogo_gate"]["decision"], ("GO", "NO-GO"))

    def test_stats_pareto_go_decision_and_bootstrap(self) -> None:
        # Synthetic clean paired data where S2 beats S0 and P1 beats P0 -> must yield GO
        recs = []
        for i in range(12):
            stratum = ["strict_contract", "open_analysis", "over_constrain_prone"][i % 3]
            for sel, v_off, lb in (("S0", 0.0, False), ("S2", 18.0 if stratum != "strict_contract" else 0.0, False)):
                for pol, v_star, comp_max in (("P0", 80.0, 50.0), ("P1", 95.0, 95.0)):
                    v_sel = min(v_star, (62.0 if stratum != "strict_contract" else 90.0) + v_off + (10.0 if pol == "P1" else 0.0))
                    recs.append(
                        {
                            "stream_id": "s1",
                            "task_id": f"t{i}",
                            "stratum": stratum,
                            "selector": sel,
                            "pool_policy": pol,
                            "v_selected": v_sel,
                            "v_star": v_star,
                            "v_min": 40.0,
                            "v_base_mean": 75.0,
                            "v_base_max": 82.0,
                            "v_composed_max": comp_max,
                            "v_longest": 55.0,
                            "chosen_is_longest": lb,
                            "hard_contract_passed": True,
                            "tokens_total": 10000,
                        }
                    )
        gate = evaluate_go_nogo_gate(records=recs, n_resamples=1000, seed=42)
        self.assertEqual(gate["decision"], "GO")
        boot = paired_bootstrap_ci([10.0, 12.0, 14.0, 11.0], [2.0, 3.0, 4.0, 2.0], n_resamples=1000)
        self.assertGreater(boot["ci_low"], 0.0)
        pf = compute_pareto_frontier(
            {
                "A": {"n": 10, "v_selected_mean": 80.0, "mean_tokens_per_task": 10000},
                "B": {"n": 10, "v_selected_mean": 88.0, "mean_tokens_per_task": 10500},
                "C": {"n": 10, "v_selected_mean": 75.0, "mean_tokens_per_task": 12000},
            }
        )
        pmap = {x["condition"]: x["pareto_optimal"] for x in pf}
        self.assertTrue(pmap["A"])
        self.assertTrue(pmap["B"])
        self.assertFalse(pmap["C"])

    def test_freeze_skip_existing_and_eval_json_retry_resilience(self) -> None:
        base_client = _make_smart_mock_client()
        calls: list[str] = []

        def flaky_handler(system_prompt: str, user_prompt: str, label: str) -> str:
            calls.append(label)
            # First eval_mc attempt returns invalid JSON; retry must succeed!
            if "selector.eval_mc" in label and "retry" not in label and sum(
                1 for c in calls if "selector.eval_mc" in c
            ) == 1:
                return "Here is my evaluation: NOT VALID JSON"
            return base_client._handler(system_prompt, user_prompt, label)

        client = MockLLMClient(flaky_handler)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            ledger = TokenLedger(tmp_p / "tokens.jsonl", run_id="retry_test")
            pools_root = tmp_p / "pools"

            freeze_pools_for_split(
                split="dev",
                client=client,
                out_pools_root=pools_root,
                ledger=ledger,
                k=2,
                task_ids=["sc_dev_01_semver_ranges"],
                skip_existing=True,
                max_workers=1,
            )
            calls_after_first_freeze = len(calls)
            freeze_pools_for_split(
                split="dev",
                client=client,
                out_pools_root=pools_root,
                ledger=ledger,
                k=2,
                task_ids=["sc_dev_01_semver_ranges"],
                skip_existing=True,
                max_workers=1,
            )
            self.assertEqual(len(calls), calls_after_first_freeze)

            res = evaluate_selectors_on_frozen_pools(
                split="dev",
                pools_root=pools_root,
                out_dir=tmp_p / "eval",
                client=client,
                ledger=ledger,
                pool_kind="mixed",
                order_seeds=("perm0",),
            )
            self.assertEqual(res["num_records"], 3)
            self.assertEqual(res["retries_count"], 1)
            self.assertEqual(res["anomalies_count"], 0)
            # Both failed attempt and retry must be logged in TokenLedger
            ev_labels = [
                json.loads(line)["label"]
                for line in (tmp_p / "tokens.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertIn("selector.eval_mc", ev_labels)
            self.assertIn("selector.eval_mc.retry1", ev_labels)

    def test_stream_runner_filters_diagnostics_and_resume(self) -> None:
        base_client = _make_smart_mock_client()
        call_counts = {"calls": 0}

        def counting_handler(system_prompt: str, user_prompt: str, label: str) -> str:
            call_counts["calls"] += 1
            if "propose." in label:
                return (
                    '```json\n{"edits": {"context/base_harness/C5_coding_contract.md": '
                    '"Must not normalize keys; keep raw keys unchanged.", '
                    '"unknown_extra.md": "dropped"}, "notes": "probe edit"}\n```'
                )
            return base_client._handler(system_prompt, user_prompt, label)

        client = MockLLMClient(counting_handler)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            # Pass task_ids_filter in reverse order of dev_s1; runner must preserve dev_s1 order
            summary1 = run_factorial_experiment(
                run_id="q5_resume_smoke",
                split="dev",
                client=client,
                out_root=tmp_p,
                k=2,
                conditions=(("S0", "P0"),),
                stream_ids=("dev_s1",),
                task_ids_filter=("sc_dev_01_semver_ranges", "oc_dev_01_http_header_injection"),
                resume=True,
            )
            self.assertEqual(summary1["total_records"], 2)
            recs_path = Path(summary1["records_path"])
            recs1 = [json.loads(line) for line in recs_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(
                [r["task_id"] for r in recs1],
                ["oc_dev_01_http_header_injection", "sc_dev_01_semver_ranges"],
            )
            self.assertEqual(recs1[0]["experience_entries_count"], 1)
            self.assertEqual(recs1[1]["experience_entries_count"], 2)
            self.assertGreater(recs1[0]["probe_edits_count"], 0)
            self.assertGreater(recs1[0]["composed_edits_count"], 0)
            self.assertIn("unknown_extra.md", recs1[0]["dropped_edit_keys"])
            self.assertEqual(recs1[0]["parse_failures"], 0)

            calls_after_p0 = call_counts["calls"]
            # Resume with S0:P0 and S0:P1 -> must skip S0_P0_k2 and only run S0_P1_k2
            summary2 = run_factorial_experiment(
                run_id="q5_resume_smoke",
                split="dev",
                client=client,
                out_root=tmp_p,
                k=2,
                conditions=(("S0", "P0"), ("S0", "P1")),
                stream_ids=("dev_s1",),
                task_ids_filter=("sc_dev_01_semver_ranges", "oc_dev_01_http_header_injection"),
                resume=True,
            )
            self.assertEqual(summary2["total_records"], 2)
            self.assertGreater(call_counts["calls"], calls_after_p0)
            recs2 = [json.loads(line) for line in recs_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(recs2), 4)
            self.assertEqual([r["condition"] for r in recs2], ["S0_P0_k2", "S0_P0_k2", "S0_P1_k2", "S0_P1_k2"])


if __name__ == "__main__":
    unittest.main()
