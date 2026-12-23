"""Unit tests for V3 Green-Zone P_budget & v3_green_runner (0.00 USD — MockLLMClient only)."""

from __future__ import annotations

import ast
import json
import tempfile
import unittest
from pathlib import Path

from src.eval.harness_runtime import DEFAULT_BASE_HARNESS, apply_harness_edits
from src.eval.v3_green_runner import run_v3_green_experiment
from src.llm.client import MockLLMClient
from src.pool.budgeted_proposal import (
    PROMPT_COMPOSE_BUDGETED,
    PROMPT_PROPOSE_BUDGETED,
    project_edits_to_budget,
)
from src.pool.harness_diff_metrics import compute_harness_diff_metrics

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestBudgetedProposal(unittest.TestCase):
    def test_prompts_have_no_keep_base_escape_hatch(self) -> None:
        self.assertNotIn("KEEP_BASE", PROMPT_PROPOSE_BUDGETED)
        self.assertNotIn("KEEP_BASE", PROMPT_COMPOSE_BUDGETED)
        self.assertIn("2.2x", PROMPT_PROPOSE_BUDGETED)
        self.assertIn("2.2x", PROMPT_COMPOSE_BUDGETED)

    def test_project_edits_respects_max_files_and_expansion_ceiling(self) -> None:
        # 5 edited files, some > 2.40x, some <= 2.40x, plus 1 invalid key and 1 unchanged file
        edits = {
            "C1_role.md": DEFAULT_BASE_HARNESS["C1_role.md"],  # unchanged -> dropped
            "invalid_file.md": "Should be ignored completely.",
            "C2_plan.md": "Read context/task.md completely. Verify every formula and date against context/source/.",  # natural compliance
            "C3_decomposition.md": (
                "List every explicit requirement, edge case, and constraint stated in context/task.md before implementing.\n"
                "- Validate every output key against the schema.\n"
                "- Cross-check boundary cases and negative values.\n"
                "- Ensure deterministic sorting of output items.\n"
                "- Repeat all checks before emitting final output."
            ),  # bloated multi-line
            "C5_coding_contract.md": (
                "For code/JSON tasks, match exact function signatures, error types, schemas, and deterministic ordering. "
                "Enforce exact Decimal rounding and ISO-8601 UTC formatting across every payload field. "
                "Validate every edge case and input boundary cleanly before returning the final module."
            ),  # bloated paragraph
            "C8_verification.md": "Verify every claim, signature, and output schema rule against context/task.md and context/source/.",  # natural compliance
        }
        projected, audit = project_edits_to_budget(
            DEFAULT_BASE_HARNESS, edits, max_files=2, max_expansion_ratio=2.40
        )
        self.assertEqual(audit["raw_files_modified"], 4)
        self.assertEqual(audit["projected_files_modified"], 2)
        self.assertLessEqual(audit["projected_max_expansion_ratio"], 2.40)
        self.assertLess(audit["projected_max_expansion_ratio"], 2.50)
        # Natural compliant edits (C2_plan.md, C8_verification.md) should outrank truncated edits
        self.assertEqual(set(projected.keys()), {"C2_plan.md", "C8_verification.md"})

        merged = apply_harness_edits(DEFAULT_BASE_HARNESS, projected)
        dm = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, merged)
        self.assertTrue(1 <= dm["files_modified"] <= 2)
        self.assertLessEqual(dm["max_component_expansion_ratio"], 2.40)
        self.assertLess(dm["max_component_expansion_ratio"], 2.50)

    def test_project_edits_line_and_sentence_compaction_non_empty(self) -> None:
        edits = {
            "C5_coding_contract.md": (
                "For code/JSON tasks, match exact function signatures, error types, schemas, and deterministic ordering. "
                "Verify every edge case and decimal rounding specification against context/task.md before coding. "
                "Ensure clean error handling for malformed inputs and missing required keys in every function."
            ),
            "C7_edge_cases.md": (
                "Double-check boundary conditions, security inputs, and backward compatibility requirements.\n"
                "- Handle empty strings and None inputs cleanly.\n"
                "- Validate UTC timestamps and negative offsets.\n"
                "- Enforce strict schema field types across all payloads and nested records."
            ),
        }
        projected, audit = project_edits_to_budget(
            DEFAULT_BASE_HARNESS, edits, max_files=2, max_expansion_ratio=2.40
        )
        self.assertEqual(len(projected), 2)
        self.assertEqual(set(audit["truncated_files"]), {"C5_coding_contract.md", "C7_edge_cases.md"})
        merged = apply_harness_edits(DEFAULT_BASE_HARNESS, projected)
        dm = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, merged)
        self.assertEqual(dm["files_modified"], 2)
        self.assertLessEqual(dm["max_component_expansion_ratio"], 2.40)
        self.assertLess(dm["max_component_expansion_ratio"], 2.50)
        # Ensure we didn't split mid-word
        for txt in projected.values():
            self.assertTrue(len(txt) >= 40)
            self.assertTrue(txt[-1] in ".!?`)" or txt.endswith("cleanly"))

    def test_replay_v2_final_bloated_harnesses_pass_l2_gate3(self) -> None:
        ws_root = PROJECT_ROOT / "runs" / "experiments" / "v2_final_holdout" / "ws" / "S0G_P0_L2_k2"
        if not ws_root.is_dir():
            self.skipTest("v2_final_holdout workspace artifacts not present")
        checked = 0
        for ch_dir in sorted(ws_root.glob("holdout_s3/*/level1/composed_harnesses/agg*")):
            cand = {p.name: p.read_text(encoding="utf-8") for p in sorted(ch_dir.glob("C*.md"))}
            raw_dm = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, cand)
            if raw_dm["files_modified"] == 0:
                continue
            edits = {
                k: v for k, v in cand.items() if v.strip() != DEFAULT_BASE_HARNESS.get(k, "").strip()
            }
            projected, audit = project_edits_to_budget(
                DEFAULT_BASE_HARNESS, edits, max_files=2, max_expansion_ratio=2.40
            )
            self.assertTrue(len(projected) >= 1, f"Collapsed to empty on {ch_dir}")
            merged = apply_harness_edits(DEFAULT_BASE_HARNESS, projected)
            dm = compute_harness_diff_metrics(DEFAULT_BASE_HARNESS, merged)
            self.assertTrue(1 <= dm["files_modified"] <= 2)
            self.assertLessEqual(dm["max_component_expansion_ratio"], 2.40)
            self.assertLess(dm["max_component_expansion_ratio"], 2.50)
            checked += 1
        self.assertGreaterEqual(checked, 10)

    def test_static_ast_anti_leakage_on_v3_modules(self) -> None:
        forbidden = ("evaluator_runner", "eval_hidden", "manifest.json", "sc_", "oc_", "oa_")
        for rel in ("src/pool/budgeted_proposal.py",):
            src_text = (PROJECT_ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src_text)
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
                        for tok in forbidden:
                            self.assertNotIn(tok, alias.name)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    for tok in forbidden:
                        self.assertNotIn(tok, node.module)
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    if id(node) in docstring_nodes:
                        continue
                    for tok in forbidden:
                        self.assertNotIn(tok, node.value)

        runner_src = (PROJECT_ROOT / "src/eval/v3_green_runner.py").read_text(encoding="utf-8")
        tree = ast.parse(runner_src)
        imports_budgeted = any(
            isinstance(n, ast.ImportFrom) and n.module and "budgeted_proposal" in n.module
            for n in ast.walk(tree)
        )
        self.assertTrue(imports_budgeted)
        # Ensure generate_level1_pool_budgeted never touches evaluate_deliverable or eval_hidden
        gen_fn = next(
            n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "generate_level1_pool_budgeted"
        )
        for node in ast.walk(gen_fn):
            if isinstance(node, ast.Name):
                self.assertNotEqual(node.id, "evaluate_deliverable")
                self.assertNotIn("eval_hidden", node.id)

    def test_v3_green_runner_end_to_end_mock_and_resume(self) -> None:
        v2_manifest = json.loads(
            (PROJECT_ROOT / "config" / "v2_final_manifest.json").read_text(encoding="utf-8")
        )
        s3_tasks = v2_manifest["test_streams"][0]["task_ids"][:2]

        def _handler(sys_p: str, user_p: str, call_label: str) -> str:
            if ":propose." in call_label or ":compose." in call_label:
                return json.dumps(
                    {
                        "edits": {
                            "C5_coding_contract.md": (
                                "For code/JSON tasks, match exact function signatures, error types, and deterministic ordering. "
                                "Validate every edge case and schema key against context/task.md before returning."
                            )
                        },
                        "notes": "Budgeted edit focusing on contract accuracy.",
                    }
                )
            if ":select:" in call_label or "selector." in call_label:
                return "<why>Candidate D conforms cleanly to all requirements.</why>\n```choice\nD\n```"
            if ":reflect:" in call_label or "reflect." in call_label:
                return (
                    "<experience>\n"
                    "cue: strict contract code tasks\n"
                    "lesson: Verify exact signatures and deterministic ordering before returning.\n"
                    "evidence: Winning composed harness fixed signature validation over base rollouts.\n"
                    "verdict: supported\n"
                    "confidence: high\n"
                    "</experience>"
                )
            return "```python\ndef solve():\n    return 1\n```"

        client = MockLLMClient(_handler)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            manifest_path = tmp_path / "mini_manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "schema_version": "v3-green-manifest-v1",
                        "study_id": "V3_Green_Test",
                        "split": "test",
                        "stream_id": "holdout_s3",
                        "task_ids": s3_tasks,
                        "arm": {
                            "condition": "S0G_P_budget_L2_k2",
                            "pool_kind": "mixed",
                            "k": 2,
                            "max_files": 2,
                            "max_expansion_ratio": 2.40,
                        },
                    }
                ),
                encoding="utf-8",
            )
            out_dir = tmp_path / "run"
            res = run_v3_green_experiment(
                manifest_path=manifest_path,
                out_dir=out_dir,
                client=client,
                max_usd=0.90,
                strict_edits=True,
                resume=False,
            )
            self.assertEqual(res["new_records"], 2)
            recs = [
                json.loads(l)
                for l in (out_dir / "records.jsonl").read_text(encoding="utf-8").splitlines()
                if l.strip()
            ]
            self.assertEqual(len(recs), 2)
            for rec in recs:
                self.assertEqual(rec["total_rollouts"], 8)
                self.assertLessEqual(rec["winning_diff_metrics"]["files_modified"], 2)
                self.assertLessEqual(rec["winning_diff_metrics"]["max_component_expansion_ratio"], 2.40)
                if not rec["chosen_is_base"]:
                    self.assertEqual(rec["reflect_verdict"], "supported")
                    self.assertFalse(rec["reflect_quarantined"])

            # Resume should skip already-completed tasks (0 new records)
            res2 = run_v3_green_experiment(
                manifest_path=manifest_path,
                out_dir=out_dir,
                client=client,
                max_usd=0.90,
                strict_edits=True,
                resume=True,
            )
            self.assertEqual(res2["new_records"], 0)


if __name__ == "__main__":
    unittest.main()
