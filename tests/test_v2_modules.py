"""Unit tests for Phase V0 / v2 modules (0.00 USD — MockLLMClient only)."""

from __future__ import annotations

import ast
import json
import re
import tempfile
import unittest
from pathlib import Path

from src.eval.harness_runtime import (
    DEFAULT_BASE_HARNESS,
    ExperienceLibrary,
    apply_parsimony_guard,
    generate_level1_pool,
    run_level2_reflection,
)
from src.eval.stream_runner import run_factorial_experiment
from src.guards.anti_leakage_guard import LeakageViolationError, assert_session_clean
from src.guards.token_ledger import TokenLedger
from src.llm.client import MockLLMClient
from src.pool.harness_diff_metrics import (
    build_probe_diagnostics,
    compute_harness_diff_metrics,
)
from src.selector.listwise_v2 import run_listwise_v2_selection
from src.selector.static_delivery_gate import (
    detect_deliverable_kind,
    detect_task_regime_det,
    evaluate_candidate_static,
    filter_pool_with_static_gate,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEV_BENCH_ROOT = PROJECT_ROOT / "benchmarks" / "mvp" / "dev"

PY_TASK_MD = """\
# Task: Test Python Module
Refactor `demo.py` and return ONLY the complete Python `demo.py` module inside a single fenced ```python``` block.
## Public API
`compute_ttl(x: int) -> int`
`class DemoStore`:
- `put(self, key: str) -> None`
"""

JSON_TASK_MD = """\
# Task: Test Reconciliation (Strict JSON)
Output ONLY a single fenced ```json``` object strictly conforming to `demo-v1`.
## Required Output Schema (`demo-v1`)
{"schema_version": "demo-v1", "items": []}
"""

MD_TASK_MD = """\
# Task: Pre-Audit Risk Review
Write a thorough, executive-ready analytical memorandum in Markdown with an Executive Summary and Recommendations.
"""


class TestStaticDeliveryGateAndTauDet(unittest.TestCase):
    def test_deliverable_kind_and_g_hard_python_json_markdown(self) -> None:
        self.assertEqual(detect_deliverable_kind(PY_TASK_MD), "python")
        self.assertEqual(detect_deliverable_kind(JSON_TASK_MD), "json")
        self.assertEqual(detect_deliverable_kind(MD_TASK_MD), "markdown")

        # Python valid
        ok_py = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return x\n```"
        ev_ok = evaluate_candidate_static(ok_py, PY_TASK_MD)
        self.assertTrue(ev_ok["g_hard"])
        self.assertEqual(ev_ok["f_static"]["undefined_names"], [])
        self.assertEqual(ev_ok["f_static"]["missing_explicit_symbols"], [])

        # Python syntax error
        bad_syn = "```python\ndef compute_ttl(x):\n    return (\n```"
        ev_syn = evaluate_candidate_static(bad_syn, PY_TASK_MD)
        self.assertFalse(ev_syn["g_hard"])

        # Python unclosed triple-backtick truncation
        trunc_py = "```python\ndef compute_ttl(x: int) -> int:\n    return x"
        ev_trunc = evaluate_candidate_static(trunc_py, PY_TASK_MD)
        self.assertFalse(ev_trunc["g_hard"])
        self.assertIn("unclosed_code_fence", ev_trunc["g_hard_reasons"])

        # JSON valid vs invalid
        ok_json = '```json\n{"schema_version": "demo-v1", "items": []}\n```'
        ev_j_ok = evaluate_candidate_static(ok_json, JSON_TASK_MD)
        self.assertTrue(ev_j_ok["g_hard"])
        self.assertEqual(ev_j_ok["f_static"]["top_level_keys"], ["items", "schema_version"])

        bad_json = '```json\n{"schema_version": "demo-v1", \n```'
        self.assertFalse(evaluate_candidate_static(bad_json, JSON_TASK_MD)["g_hard"])

        # Markdown valid vs too short
        ok_md = "# Executive Summary\n" + ("Detailed verified finding from source. " * 3)
        self.assertTrue(evaluate_candidate_static(ok_md, MD_TASK_MD)["g_hard"])
        self.assertFalse(evaluate_candidate_static("Short.", MD_TASK_MD)["g_hard"])

    def test_f_static_symtable_scopes_annotations_and_nameerror(self) -> None:
        # 1. from __future__ import annotations + forward ref + class attrs + closures + comprehensions + except/with
        clean_code = """```python
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections import Counter

class DemoStore:
    DEFAULT_LIMIT = 10
    MAX_LIMIT = DEFAULT_LIMIT * 2

    def put(self, key: str, nxt: ForwardNode | None = None) -> list[int]:
        items = [idx for idx in range(3) if (val := idx + 1) > 0]
        try:
            with open("nonexistent", "r") as fh:
                _ = fh.read()
        except OSError as exc:
            _ = str(exc)
        def helper(mult: int) -> int:
            return len(items) * mult
        return [helper(2)]

class ForwardNode:
    value: int = 0

def compute_ttl(x: int) -> int:
    return x + DemoStore.DEFAULT_LIMIT
```"""
        ev_clean = evaluate_candidate_static(clean_code, PY_TASK_MD)
        self.assertTrue(ev_clean["g_hard"])
        self.assertEqual(ev_clean["f_static"]["undefined_names"], [])

        # 2. Catches NameError: ttl_sec inside function
        buggy_code = """```python
class DemoStore:
    def put(self, key: str) -> None:
        return None

def compute_ttl(x: int) -> int:
    if x < 0:
        return ttl_sec
    return x
```"""
        ev_bug = evaluate_candidate_static(buggy_code, PY_TASK_MD)
        self.assertTrue(ev_bug["g_hard"])  # non-vetoing F_static!
        self.assertEqual(ev_bug["f_static"]["undefined_names"], ["ttl_sec"])

        # 3. Skips undefined_names when `from ... import *` is present
        star_code = """```python
from math import *
def compute_ttl(x: int) -> int:
    return int(ceil(x)) + some_star_name
```"""
        ev_star = evaluate_candidate_static(star_code, PY_TASK_MD)
        self.assertTrue(ev_star["g_hard"])
        self.assertTrue(ev_star["f_static"]["undefined_names_skipped_star_import"])
        self.assertEqual(ev_star["f_static"]["undefined_names"], [])

        # 4. Placeholder markers & missing explicit symbols
        todo_code = """```python
def other_fn():
    # TODO: finish
    raise NotImplementedError("pending")
```"""
        ev_todo = evaluate_candidate_static(todo_code, PY_TASK_MD)
        self.assertIn("TODO", ev_todo["f_static"]["placeholder_markers"])
        self.assertIn("NotImplementedError", ev_todo["f_static"]["placeholder_markers"])
        self.assertIn("compute_ttl", ev_todo["f_static"]["missing_explicit_symbols"])
        self.assertIn("DemoStore", ev_todo["f_static"]["missing_explicit_symbols"])

        # 5. pass_stub AST check: benign `except ValueError: pass  # ok` NOT flagged; `def foo(): pass` IS flagged
        benign_pass_code = """```python
class DemoStore:
    def put(self, key: str) -> None:
        try:
            _ = int(key)
        except ValueError:
            pass  # fall through cleanly
def compute_ttl(x: int) -> int:
    return x
```"""
        ev_benign = evaluate_candidate_static(benign_pass_code, PY_TASK_MD)
        self.assertEqual(ev_benign["f_static"]["placeholder_markers"], [])

        stub_pass_code = """```python
class DemoStore:
    def put(self, key: str) -> None:
        \"\"\"Unimplemented stub.\"\"\"
        pass
def compute_ttl(x: int) -> int:
    return x
```"""
        ev_stub = evaluate_candidate_static(stub_pass_code, PY_TASK_MD)
        self.assertIn("pass_stub", ev_stub["f_static"]["placeholder_markers"])

    def test_filter_pool_direct_winner_and_all_fail_fallback(self) -> None:
        good = "```python\ndef compute_ttl(x):\n    return x\n```"
        bad = "```python\ndef compute_ttl(x:\n```"
        res_one = filter_pool_with_static_gate({"A": bad, "B": good, "C": ""}, PY_TASK_MD)
        self.assertEqual(res_one["surviving_ids"], ["B"])
        self.assertEqual(res_one["rejected_ids"], ["A", "C"])
        self.assertFalse(res_one["fallback_used"])
        self.assertEqual(res_one["direct_winner_id"], "B")

        res_none = filter_pool_with_static_gate({"A": bad, "B": ""}, PY_TASK_MD)
        self.assertEqual(res_none["surviving_ids"], ["A", "B"])
        self.assertTrue(res_none["fallback_used"])
        self.assertIsNone(res_none["direct_winner_id"])

    def test_tau_det_on_all_9_dev_tasks(self) -> None:
        for tdir in sorted(DEV_BENCH_ROOT.iterdir()):
            if not tdir.is_dir():
                continue
            task_md = (tdir / "task.md").read_text(encoding="utf-8")
            res = detect_task_regime_det(task_md, source_dir=tdir / "source")
            expected = "open_analysis" if tdir.name.startswith("oa_") else "strict_contract"
            self.assertEqual(res["regime"], expected, f"Mismatch on dev task {tdir.name}: {res}")


class TestListwiseV2Selectors(unittest.TestCase):
    def test_s0g_and_s_v2_direct_winner_zero_tokens(self) -> None:
        calls: list[str] = []
        client = MockLLMClient(lambda sys_p, usr_p, lbl: calls.append(lbl) or "unused")
        good = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return x\n```"
        bad = "```python\ndef broken(:\n```"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            tmd = td_p / "task.md"
            tmd.write_text(PY_TASK_MD, encoding="utf-8")
            ledger = TokenLedger(td_p / "tokens.jsonl", run_id="v2_direct")

            for mode in ("S0G", "S_v2"):
                res = run_listwise_v2_selection(
                    mode=mode,
                    task_id="t_direct",
                    task_md=tmd,
                    source_dir=None,
                    anon_candidates={"A": bad, "B": good, "C": ""},
                    work_dir=td_p / mode,
                    client=client,
                    ledger=ledger,
                    condition=mode,
                )
                self.assertEqual(res.chosen_id, "B")
                self.assertTrue(res.direct_winner)
                self.assertEqual(res.tokens, 0)
                self.assertEqual(res.rejected_ids, ["A", "C"])
        self.assertEqual(calls, [])

    def test_s0g_and_s_v2_mount_only_survivors_and_route_prompts(self) -> None:
        seen_prompts: dict[str, str] = {}

        def handler(sys_p: str, usr_p: str, lbl: str) -> str:
            seen_prompts[lbl] = usr_p
            return (
                "<analysis>Checked static_checks and source.</analysis>\n"
                "<why>Candidate B is clean.</why>\n"
                "```choice\nB\n```"
            )

        client = MockLLMClient(handler)
        good_a = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return ttl_sec\n```"
        good_b = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return x\n```"
        bad_c = "```python\ndef broken(:\n```"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            tmd = td_p / "task.md"
            tmd.write_text(PY_TASK_MD, encoding="utf-8")
            ledger = TokenLedger(td_p / "tokens.jsonl", run_id="v2_sel")

            res_s0g = run_listwise_v2_selection(
                mode="S0G",
                task_id="t1",
                task_md=tmd,
                source_dir=None,
                anon_candidates={"A": good_a, "B": good_b, "C": bad_c},
                work_dir=td_p / "ws1",
                client=client,
                ledger=ledger,
                condition="S0G",
            )
            self.assertEqual(res_s0g.chosen_id, "B")
            self.assertEqual(res_s0g.rejected_ids, ["C"])
            self.assertGreater(res_s0g.tokens, 0)
            self.assertFalse((td_p / "ws1" / "select_s0g" / "candidates" / "C.md").exists())
            self.assertFalse((td_p / "ws1" / "select_s0g" / "gate_summary.json").exists())
            self.assertTrue((td_p / "ws1" / "select_s0g_gate_summary.json").is_file())
            self.assertTrue((td_p / "ws1" / "select_s0g" / "static_checks" / "A.json").is_file())
            self.assertIn("ttl_sec", seen_prompts["t1:S0G:selector.s0g"])

            res_sv2_strict = run_listwise_v2_selection(
                mode="S_v2",
                task_id="t1",
                task_md=tmd,
                source_dir=None,
                anon_candidates={"A": good_a, "B": good_b, "C": bad_c},
                work_dir=td_p / "ws2",
                client=client,
                ledger=ledger,
                condition="S_v2",
            )
            self.assertEqual(res_sv2_strict.tau_det_regime, "strict_contract")
            self.assertIn("strict-contract", seen_prompts["t1:S_v2:selector.s_v2.strict_contract"])

            # Open analysis routing
            tmd_md = td_p / "task_open.md"
            tmd_md.write_text(MD_TASK_MD, encoding="utf-8")
            md_a = "# Executive Summary\n" + ("Grounded source finding 1. " * 4)
            md_b = "# Executive Summary\n" + ("Grounded source finding 1 and 2. " * 4)
            res_sv2_open = run_listwise_v2_selection(
                mode="S_v2",
                task_id="t2",
                task_md=tmd_md,
                source_dir=None,
                anon_candidates={"A": md_a, "B": md_b},
                work_dir=td_p / "ws3",
                client=client,
                ledger=ledger,
                condition="S_v2",
            )
            self.assertEqual(res_sv2_open.tau_det_regime, "open_analysis")
            self.assertIn(
                "differential findings",
                seen_prompts["t2:S_v2:selector.s_v2.open_analysis"].lower(),
            )


class TestPoolV2ParsimonyAndL2Gates(unittest.TestCase):
    def test_harness_diff_metrics_and_probe_diagnostics(self) -> None:
        cand_h = dict(DEFAULT_BASE_HARNESS)
        cand_h["C5_coding_contract.md"] = DEFAULT_BASE_HARNESS["C5_coding_contract.md"] + "\nMust not alter raw keys."
        cand_h["C7_edge_cases.md"] = DEFAULT_BASE_HARNESS["C7_edge_cases.md"] + (" extra" * 100)
        dm = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, cand_h)
        self.assertEqual(dm["files_modified"], 2)
        self.assertEqual(dm["modified_keys"], ["C5_coding_contract.md", "C7_edge_cases.md"])
        self.assertGreater(dm["max_component_expansion_ratio"], 2.5)
        self.assertGreater(dm["prohibitive_hits_count"], 0)

        clean_py = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return x\n```"
        buggy_py = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return ttl_sec\n```"
        diag = build_probe_diagnostics(
            DEFAULT_BASE_HARNESS,
            {"base1": clean_py, "base2": clean_py},
            {"inv1": cand_h, "dom1": DEFAULT_BASE_HARNESS},
            {"inv1": buggy_py, "dom1": clean_py},
            PY_TASK_MD,
        )
        self.assertEqual(diag["blocked_probes"], ["inv1"])
        self.assertTrue(diag["probes"]["inv1"]["inherit_blocked"])
        self.assertEqual(diag["probes"]["inv1"]["new_undefined_names"], ["ttl_sec"])
        self.assertFalse(diag["probes"]["dom1"]["inherit_blocked"])

    def test_parsimony_guard_and_strict_edits(self) -> None:
        edits = {
            "C1_role.md": DEFAULT_BASE_HARNESS["C1_role.md"] + " Be concise.",
            "C2_plan.md": DEFAULT_BASE_HARNESS["C2_plan.md"] + " Check types.",
            "C3_decomposition.md": DEFAULT_BASE_HARNESS["C3_decomposition.md"] + " List all edge cases carefully.",
            "C7_edge_cases.md": "X" * 1000,
        }
        kept, dropped, reverted = apply_parsimony_guard(DEFAULT_BASE_HARNESS, edits)
        self.assertEqual(reverted, ["C7_edge_cases.md"])
        self.assertEqual(len(kept), 2)
        self.assertEqual(dropped, ["C3_decomposition.md"])

        # Strict edits:
        # (a) raises on total silent drop (raw > 0, applied == 0)
        def total_drop_handler(sys_p: str, usr_p: str, lbl: str) -> str:
            if "propose." in lbl:
                return '```json\n{"edits": {"C5": "shorthand rejected"}, "notes": "test"}\n```'
            return "```python\ndef compute_ttl(x):\n    return x\n```"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            tmd = td_p / "task.md"
            tmd.write_text(PY_TASK_MD, encoding="utf-8")
            ledger = TokenLedger(td_p / "tokens.jsonl", run_id="strict")
            with self.assertRaises(ValueError):
                generate_level1_pool(
                    task_id="t_strict",
                    task_md=tmd,
                    source_dir=None,
                    work_dir=td_p / "ws",
                    client=MockLLMClient(total_drop_handler),
                    ledger=ledger,
                    condition="S_v2_P_v2_k2",
                    pool_policy="P_v2",
                    k=2,
                    strict_edits=True,
                )

        # (b) succeeds on partial drop (raw == 2, applied == 1) and records partial_dropped_keys
        def partial_drop_handler(sys_p: str, usr_p: str, lbl: str) -> str:
            if "propose.inv1" in lbl:
                return (
                    '```json\n{"edits": {'
                    '"C5_coding_contract.md": "Valid exact key.", '
                    '"C4_coding_contract.md": "Hallucinated key dropped."'
                    '}, "notes": "partial"}\n```'
                )
            if "propose." in lbl or "compose." in lbl:
                return '```json\n{"edits": {}, "notes": "keep"}\n```'
            return "```python\ndef compute_ttl(x):\n    return x\n```"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            tmd = td_p / "task.md"
            tmd.write_text(PY_TASK_MD, encoding="utf-8")
            ledger = TokenLedger(td_p / "tokens.jsonl", run_id="partial")
            res = generate_level1_pool(
                task_id="t_partial",
                task_md=tmd,
                source_dir=None,
                work_dir=td_p / "ws_partial",
                client=MockLLMClient(partial_drop_handler),
                ledger=ledger,
                condition="S0G_P0_L2_k2",
                pool_policy="P0_L2",
                k=2,
                strict_edits=True,
            )
            self.assertIn("C4_coding_contract.md", res.partial_dropped_keys)
            self.assertIn("C4_coding_contract.md", res.dropped_edit_keys)
            self.assertGreater(res.applied_edit_keys_count, 0)

    def test_l2_structural_quarantine_gates_1_2_3(self) -> None:
        clean_py = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return x\n```"
        buggy_py = "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        pass\ndef compute_ttl(x: int) -> int:\n    return ttl_sec\n```"
        syntax_err_py = "```python\ndef broken(:\n```"

        reflect_calls: list[str] = []

        def reflect_handler(sys_p: str, usr_p: str, lbl: str) -> str:
            reflect_calls.append(lbl)
            return (
                "<experience>\n"
                "cue: validation\n"
                "lesson: Never normalize keys; keep raw keys unchanged.\n"
                "evidence: observed in agg2\n"
                "verdict: supported\n"
                "confidence: high\n"
                "</experience>"
            )

        client = MockLLMClient(reflect_handler)

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            lib = ExperienceLibrary(td_p / "lib")
            lib.reset()
            ledger = TokenLedger(td_p / "tokens.jsonl", run_id="l2_gates")

            edited_h = dict(DEFAULT_BASE_HARNESS)
            edited_h["C5_coding_contract.md"] = DEFAULT_BASE_HARNESS["C5_coding_contract.md"] + "\nValidate inputs."

            # L2-Gate 1a: syntax error / g_hard == False -> NOT appended
            r1a = run_level2_reflection(
                task_id="t1a",
                winning_label="agg2",
                winning_harness=edited_h,
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="ok",
                work_dir=td_p / "r1a",
                client=client,
                ledger=ledger,
                condition="P_v2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=True,
                pool_policy="P_v2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=syntax_err_py,
                base_deliverables={"base1": clean_py, "base2": clean_py},
            )
            self.assertEqual(r1a["verdict"], "rejected_invalid_delivery")
            self.assertTrue(r1a["quarantined"])
            self.assertEqual(len(lib.entries), 0)

            # L2-Gate 1b: new undefined_names (ttl_sec) -> NOT appended
            r1b = run_level2_reflection(
                task_id="t1b",
                winning_label="agg2",
                winning_harness=edited_h,
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="ok",
                work_dir=td_p / "r1b",
                client=client,
                ledger=ledger,
                condition="P_v2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=True,
                pool_policy="P_v2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=buggy_py,
                base_deliverables={"base1": clean_py, "base2": clean_py},
            )
            self.assertEqual(r1b["verdict"], "rejected_invalid_delivery")
            self.assertEqual(r1b["new_undefined_names"], ["ttl_sec"])
            self.assertEqual(len(lib.entries), 0)

            # L2-Gate 2: base retained or empty diff -> NOT appended
            r2 = run_level2_reflection(
                task_id="t2",
                winning_label="base1",
                winning_harness=DEFAULT_BASE_HARNESS,
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="base won",
                work_dir=td_p / "r2",
                client=client,
                ledger=ledger,
                condition="P_v2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=False,
                pool_policy="P_v2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=clean_py,
                base_deliverables={"base1": clean_py, "base2": clean_py},
            )
            self.assertEqual(r2["verdict"], "base_retained")
            self.assertFalse(r2["quarantined"])
            self.assertEqual(len(lib.entries), 0)
            self.assertEqual(reflect_calls, [])

            # L2-Gate 3a: >2 files modified -> deterministic downgrade to confounded/low
            bloated_h = dict(DEFAULT_BASE_HARNESS)
            for k in ("C1_role.md", "C2_plan.md", "C3_decomposition.md"):
                bloated_h[k] = DEFAULT_BASE_HARNESS[k] + " Extra step."
            r3a = run_level2_reflection(
                task_id="t3a",
                winning_label="agg1",
                winning_harness=bloated_h,
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="agg1 won",
                work_dir=td_p / "r3a",
                client=client,
                ledger=ledger,
                condition="P_v2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=True,
                pool_policy="P_v2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=clean_py,
                base_deliverables={"base1": clean_py, "base2": clean_py},
            )
            self.assertEqual(r3a["verdict"], "confounded")
            self.assertEqual(r3a["confidence"], "low")
            self.assertTrue(r3a["quarantined"])

            # L2-Gate 3b: prohibitive rule without base failure contrast -> confounded/low
            prohib_h = dict(DEFAULT_BASE_HARNESS)
            prohib_h["C7_edge_cases.md"] = DEFAULT_BASE_HARNESS["C7_edge_cases.md"] + "\nNever normalize keys."
            r3b = run_level2_reflection(
                task_id="t3b",
                winning_label="agg1",
                winning_harness=prohib_h,
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="agg1 won",
                work_dir=td_p / "r3b",
                client=client,
                ledger=ledger,
                condition="P_v2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=False,
                pool_policy="P_v2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=clean_py,
                base_deliverables={"base1": clean_py, "base2": clean_py},
            )
            self.assertEqual(r3b["verdict"], "confounded")
            self.assertEqual(r3b["confidence"], "low")
            self.assertTrue(r3b["quarantined"])

    def test_online_stream_v2_mock_e2e_iso_rollout(self) -> None:
        def handler(sys_p: str, usr_p: str, lbl: str) -> str:
            if "propose." in lbl:
                return '```json\n{"edits": {"C5_coding_contract.md": "For code/JSON tasks, match exact signatures."}, "notes": "probe"}\n```'
            if "compose.agg2" in lbl:
                # Emit 3 files + 1 oversized file to verify parsimony guard in P_v2
                return (
                    '```json\n{"edits": {'
                    '"C1_role.md": "' + DEFAULT_BASE_HARNESS["C1_role.md"] + ' A.", '
                    '"C2_plan.md": "' + DEFAULT_BASE_HARNESS["C2_plan.md"] + ' B.", '
                    '"C3_decomposition.md": "' + DEFAULT_BASE_HARNESS["C3_decomposition.md"] + ' Longer C.", '
                    '"C8_verification.md": "' + ("Z" * 800) + '"'
                    '}, "notes": "bloated agg2"}\n```'
                )
            if "compose." in lbl:
                return '```json\n{"edits": {"C5_coding_contract.md": "Match exact signatures and edge cases."}, "notes": "agg1"}\n```'
            if "selector." in lbl:
                m = re.search(r"Available surviving candidate IDs:\s*([^\n]+)", usr_p)
                ids = [x.strip() for x in m.group(1).split(",")] if m else ["A"]
                return f"<analysis>Verified.</analysis>\n<why>Pick {ids[0]}.</why>\n```choice\n{ids[0]}\n```"
            if "reflect." in lbl:
                return (
                    "<experience>\n"
                    "cue: signatures\n"
                    "lesson: Verify exact signatures.\n"
                    "evidence: agg1 contrasted with base\n"
                    "verdict: supported\n"
                    "confidence: medium\n"
                    "</experience>"
                )
            # Rollout deliverable (valid python & valid json/markdown)
            if "demo.py" in usr_p:
                return "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        return None\ndef compute_ttl(x: int) -> int:\n    return x\n```"
            if "semver_eval.py" in usr_p:
                return "```python\ndef parse_semver(text):\n    return (1,0,0,(),'')\ndef compare_semver(a,b):\n    return 0\ndef satisfies(v,e):\n    return True\n```"
            return "# Executive Summary\nGrounded analysis with exact source numbers and dates.\n## Recommendations\nAction 1.\n"

        with tempfile.TemporaryDirectory() as td:
            summary = run_factorial_experiment(
                run_id="v2_smoke",
                split="dev",
                client=MockLLMClient(handler),
                out_root=Path(td),
                k=2,
                conditions=(("S0G", "P_v2"), ("S_v2", "P_v2")),
                stream_ids=("dev_s1",),
                task_ids_filter=("sc_dev_01_semver_ranges", "oa_dev_01_transfer_pricing_audit"),
                strict_edits=True,
            )
            self.assertEqual(summary["total_records"], 4)
            recs = [
                json.loads(line)
                for line in Path(summary["records_path"]).read_text(encoding="utf-8").splitlines()
            ]
            self.assertTrue(all(r["total_rollouts"] == 8 for r in recs))
            self.assertTrue(all(r["skep_activated"] for r in recs))
            self.assertTrue(all("C8_verification.md" in r["parsimony_reverted_files"] for r in recs))
            self.assertTrue(all("C3_decomposition.md" in r["parsimony_dropped_files"] for r in recs))

            # Step-level resume: extend task_ids_filter to 3 tasks and confirm tasks 0-1 are NOT re-run
            seen_tasks: list[str] = []

            def track_handler(sys_p: str, usr_p: str, lbl: str) -> str:
                seen_tasks.append(lbl.split(":", 1)[0])
                return handler(sys_p, usr_p, lbl)

            summary_resumed = run_factorial_experiment(
                run_id="v2_smoke",
                split="dev",
                client=MockLLMClient(track_handler),
                out_root=Path(td),
                k=2,
                conditions=(("S0G", "P_v2"),),
                stream_ids=("dev_s1",),
                task_ids_filter=(
                    "oc_dev_03_env_config_merger",
                    "sc_dev_01_semver_ranges",
                    "oa_dev_01_transfer_pricing_audit",
                ),
                resume=True,
                strict_edits=True,
            )
            self.assertEqual(summary_resumed["total_records"], 1)
            self.assertEqual(set(seen_tasks), {"oc_dev_03_env_config_merger"})

    def test_p0_l2_level1_like_p0_and_excludes_quarantined_from_experience(self) -> None:
        """P0_L2 keeps P0 Level-1 (no SKEP/parsimony) and excludes quarantined entries from EXPERIENCE.md."""
        seen_library_in_step1: list[str] = []

        def handler(sys_p: str, usr_p: str, lbl: str) -> str:
            if "propose." in lbl and "oa_dev_01" in lbl:
                m = re.search(
                    r"=== FILE: context/library/EXPERIENCE\.md ===\n(.*?)\n=== END FILE: context/library/EXPERIENCE\.md ===",
                    usr_p,
                    re.DOTALL,
                )
                if m:
                    seen_library_in_step1.append(m.group(1))
            if "propose." in lbl:
                return '```json\n{"edits": {"C5_coding_contract.md": "Check exact types."}, "notes": "p"}\n```'
            if "compose.agg2" in lbl:
                # 3 files -> exceeds M_max=2: P0_L2 MUST NOT apply agg2 parsimony cap in Level-1,
                # so agg2 keeps all 3 edits, and then L2-Gate 3 quarantines it!
                return (
                    '```json\n{"edits": {'
                    '"C1_role.md": "' + DEFAULT_BASE_HARNESS["C1_role.md"] + ' One.", '
                    '"C2_plan.md": "' + DEFAULT_BASE_HARNESS["C2_plan.md"] + ' Two.", '
                    '"C3_decomposition.md": "' + DEFAULT_BASE_HARNESS["C3_decomposition.md"] + ' Three."'
                    '}, "notes": "agg2 3-file edit"}\n```'
                )
            if "compose." in lbl:
                return '```json\n{"edits": {}, "notes": "keep"}\n```'
            if "selector.s0g" in lbl:
                # Pick candidate mapped from agg2 (by looking for 3-file edit not needed; pick A or first)
                m = re.search(r"Available surviving candidate IDs:\s*([^\n]+)", usr_p)
                ids = [x.strip() for x in m.group(1).split(",")] if m else ["A"]
                return f"<why>Pick {ids[0]}.</why>\n```choice\n{ids[0]}\n```"
            if "reflect." in lbl:
                return (
                    "<experience>\n"
                    "cue: contract\n"
                    "lesson: Validate types carefully.\n"
                    "evidence: winner agg2 contrasted\n"
                    "verdict: supported\n"
                    "confidence: high\n"
                    "</experience>"
                )
            if "demo.py" in usr_p:
                return "```python\nclass DemoStore:\n    def put(self, key: str) -> None:\n        return None\ndef compute_ttl(x: int) -> int:\n    return x\n```"
            if "semver_eval.py" in usr_p:
                return "```python\ndef parse_semver(text):\n    return (1,0,0,(),'')\ndef compare_semver(a,b):\n    return 0\ndef satisfies(v,e):\n    return True\n```"
            return "# Executive Summary\nGrounded analysis with exact source numbers and dates.\n## Recommendations\nAction 1.\n"

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # First test P0_L2 Level-1 directly (no SKEP, no parsimony cap, no probe_diagnostics.json)
            tmd = td_p / "task.md"
            tmd.write_text(PY_TASK_MD, encoding="utf-8")
            ledger = TokenLedger(td_p / "t.jsonl", run_id="p0l2_direct")
            lib = ExperienceLibrary(td_p / "lib_direct")
            lib.reset()
            pool_res = generate_level1_pool(
                task_id="t_p0l2",
                task_md=tmd,
                source_dir=None,
                work_dir=td_p / "ws_direct",
                client=MockLLMClient(handler),
                ledger=ledger,
                condition="S0G_P0_L2_k2",
                pool_policy="P0_L2",
                k=2,
                library=lib,
                strict_edits=True,
            )
            self.assertFalse(pool_res.skep_activated)
            self.assertEqual(pool_res.parsimony_dropped_files, [])
            self.assertEqual(pool_res.parsimony_reverted_files, [])
            self.assertEqual(pool_res.probe_diagnostics, {})
            self.assertFalse((td_p / "ws_direct" / "probe_diagnostics.json").exists())
            # All 3 edits on agg2 preserved in P0_L2 Level-1!
            dm_agg2 = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, pool_res.composed_harnesses["agg2"])
            self.assertEqual(dm_agg2["files_modified"], 3)

            # L2-Gate 3 triggers and durable EXPERIENCE.md excludes the quarantined entry while ledger keeps it
            r3 = run_level2_reflection(
                task_id="t_p0l2",
                winning_label="agg2",
                winning_harness=pool_res.composed_harnesses["agg2"],
                base_harness=DEFAULT_BASE_HARNESS,
                selection_why="agg2",
                work_dir=td_p / "refl",
                client=MockLLMClient(handler),
                ledger=ledger,
                condition="S0G_P0_L2_k2",
                library=lib,
                quarantine_enabled=True,
                had_ablation_contrast=False,
                pool_policy="P0_L2",
                task_md_text=PY_TASK_MD,
                winning_deliverable=pool_res.composed_rollouts["agg2"],
                base_deliverables=pool_res.base_rollouts,
            )
            self.assertEqual(r3["verdict"], "confounded")
            self.assertTrue(r3["quarantined"])
            self.assertNotIn("t_p0l2", (td_p / "lib_direct" / "EXPERIENCE.md").read_text(encoding="utf-8"))
            ledger_doc = json.loads((td_p / "lib_direct" / "experience_ledger.json").read_text(encoding="utf-8"))
            self.assertEqual(len(ledger_doc["entries"]), 1)
            self.assertTrue(ledger_doc["entries"][0]["quarantined"])

            # End-to-end 2-task stream with S0G:P0_L2 -> step 1 must see empty durable EXPERIENCE.md
            run_factorial_experiment(
                run_id="p0l2_stream",
                split="dev",
                client=MockLLMClient(handler),
                out_root=td_p / "exp",
                k=2,
                conditions=(("S0G", "P0_L2"),),
                stream_ids=("dev_s1",),
                task_ids_filter=("sc_dev_01_semver_ranges", "oa_dev_01_transfer_pricing_audit"),
                strict_edits=True,
            )
            self.assertTrue(seen_library_in_step1)
            self.assertTrue(all("Empty library R_0" in txt for txt in seen_library_in_step1))


class TestV2AntiLeakageStaticAudit(unittest.TestCase):
    def test_selector_and_pool_never_import_eval_or_inspect_task_ids(self) -> None:
        forbidden_tokens = ("evaluator_runner", "eval_hidden", "manifest.json", "sc_", "oc_", "oa_")
        for sub in ("selector", "pool"):
            for py_file in sorted((PROJECT_ROOT / "src" / sub).glob("*.py")):
                src_text = py_file.read_text(encoding="utf-8")
                tree = ast.parse(src_text)
                # Strip module/class/function docstrings before inspecting string constants
                docstring_nodes: set[int] = set()
                for n in ast.walk(tree):
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                        if (
                            n.body
                            and isinstance(n.body[0], ast.Expr)
                            and isinstance(n.body[0].value, ast.Constant)
                            and isinstance(n.body[0].value.value, str)
                        ):
                            docstring_nodes.add(id(n.body[0].value))

                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            self.assertNotIn("evaluator_runner", alias.name)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        self.assertNotIn("evaluator_runner", node.module)
                    elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                        if id(node) in docstring_nodes:
                            continue
                        for tok in forbidden_tokens:
                            if tok in ("sc_", "oc_", "oa_"):
                                self.assertNotEqual(node.value, tok, f"Prefix check {tok!r} in {py_file}")
                            else:
                                self.assertNotIn(tok, node.value, f"Leakage ref {tok!r} in {py_file}")

    def test_listwise_v2_blocks_eval_hidden_in_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "eval_hidden").mkdir()
            with self.assertRaises(LeakageViolationError):
                assert_session_clean(ws, stage="select")


if __name__ == "__main__":
    unittest.main()
