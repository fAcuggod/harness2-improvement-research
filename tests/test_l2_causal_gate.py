"""Unit tests for causal L2-Gate 3b (`src/pool/l2_causal_gate.py`) and V3 replay."""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from src.pool.l2_causal_gate import analyze_base_static_failures, evaluate_l2_causal_gate3b

PROJECT_ROOT = Path(__file__).resolve().parents[1]

PYTHON_TASK_MD = """# Task: Helper Parser
Return ONLY the complete Python module inside a single fenced ```python``` block.

## Public API
- `parse_item(raw: str) -> dict`
"""

JSON_TASK_MD = """# Task: Summary JSON
Return ONLY a valid JSON object inside a single fenced ```json``` block.
"""


class TestL2CausalGate3b(unittest.TestCase):
    def test_anti_leakage_ast_check_on_l2_causal_gate(self) -> None:
        forbidden = (
            "evaluator_runner",
            "eval_hidden",
            "manifest.json",
            "task_id",
            "sc_",
            "oc_",
            "oa_",
        )
        src_path = PROJECT_ROOT / "src" / "pool" / "l2_causal_gate.py"
        src_text = src_path.read_text(encoding="utf-8")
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

    def test_p03_partial_base_failure_quarantined(self) -> None:
        base1_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    flag = False\n"
            "    return {'raw': raw, 'ok': flag}\n"
            "```\n"
        )
        base2_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    flag = false\n"
            "    return {'raw': raw, 'ok': flag}\n"
            "```\n"
        )
        summary = analyze_base_static_failures(
            {"base1": base1_py, "base2": base2_py},
            PYTHON_TASK_MD,
        )
        self.assertFalse(summary["all_bases_failed_static"])
        self.assertTrue(summary["any_base_failed_static"])
        self.assertEqual(summary["failing_base_labels"], ["base2"])
        self.assertEqual(summary["passing_base_labels"], ["base1"])
        self.assertEqual(summary["common_base_failure_tokens"], ["false"])

        diff_metrics = {
            "files_modified": 2,
            "max_component_expansion_ratio": 1.5049,
            "prohibitive_hits_count": 1,
            "prohibitive_hits": [
                {
                    "file": "C5_coding_contract.md",
                    "tags": ["avoid_ban"],
                    "line": "Strictly preserve parameter casing and validate +json suffixes.",
                }
            ],
        }
        body = (
            "cue: When implementing MIME parser validation logic.\n"
            "lesson: Enforce stricter length check on +json subtypes.\n"
            "evidence: Candidate A won over Candidate C by enforcing len(subtype) > 5.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertTrue(res["quarantine"])
        self.assertIsNotNone(res["reason"])
        self.assertFalse(res["all_bases_failed_static"])
        self.assertTrue(res["any_base_failed_static"])
        self.assertFalse(res["causal_static_link"])
        self.assertFalse(res["has_causal_contrast"])

    def test_universal_base_failure_with_unrelated_prohibitive_rule_quarantined(self) -> None:
        base1_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    return helper_fn(raw)\n"
            "```\n"
        )
        base2_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    return {'v': helper_fn(raw)}\n"
            "```\n"
        )
        summary = analyze_base_static_failures(
            {"base1": base1_py, "base2": base2_py},
            PYTHON_TASK_MD,
        )
        self.assertTrue(summary["all_bases_failed_static"])
        self.assertEqual(summary["common_base_failure_tokens"], ["helper_fn"])

        diff_metrics = {
            "files_modified": 1,
            "max_component_expansion_ratio": 1.4,
            "prohibitive_hits_count": 1,
            "prohibitive_hits": [
                {
                    "file": "C5_coding_contract.md",
                    "tags": ["never"],
                    "line": "Never normalize whitespace in input strings.",
                }
            ],
        }
        body = (
            "cue: When parsing string items.\n"
            "lesson: Never normalize whitespace in raw strings.\n"
            "evidence: Winner avoided normalization.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertTrue(res["quarantine"])
        self.assertTrue(res["all_bases_failed_static"])
        self.assertFalse(res["causal_static_link"])
        self.assertEqual(res["matched_failure_tokens"], [])

    def test_universal_base_failure_with_causally_linked_undefined_name_admitted(self) -> None:
        base1_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    return helper_fn(raw)\n"
            "```\n"
        )
        base2_py = (
            "```python\n"
            "def parse_item(raw: str) -> dict:\n"
            "    return {'v': helper_fn(raw)}\n"
            "```\n"
        )
        summary = analyze_base_static_failures(
            {"base1": base1_py, "base2": base2_py},
            PYTHON_TASK_MD,
        )
        diff_metrics = {
            "files_modified": 1,
            "max_component_expansion_ratio": 1.35,
            "prohibitive_hits_count": 1,
            "prohibitive_hits": [
                {
                    "file": "C5_coding_contract.md",
                    "tags": ["avoid_ban"],
                    "line": "Do not use undefined helper `helper_fn` without defining it locally.",
                }
            ],
        }
        body = (
            "cue: When refactoring parsers into standalone modules.\n"
            "lesson: Do not reference `helper_fn` unless it is defined in the module.\n"
            "evidence: Both base rollouts failed with undefined name `helper_fn`.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertFalse(res["quarantine"])
        self.assertIsNone(res["reason"])
        self.assertTrue(res["all_bases_failed_static"])
        self.assertTrue(res["causal_static_link"])
        self.assertEqual(res["matched_failure_tokens"], ["helper_fn"])
        self.assertTrue(res["has_causal_contrast"])

    def test_universal_base_failure_with_causally_linked_g_hard_syntax_error_admitted(self) -> None:
        base1_py = "```python\ndef parse_item(:\n    pass\n```\n"
        base2_py = "```python\ndef parse_item(raw\n    return {}\n```\n"
        summary = analyze_base_static_failures(
            {"base1": base1_py, "base2": base2_py},
            PYTHON_TASK_MD,
        )
        self.assertTrue(summary["all_bases_failed_static"])
        self.assertEqual(summary["common_base_failure_tokens"], ["syntax_error"])

        diff_metrics = {
            "files_modified": 1,
            "max_component_expansion_ratio": 1.3,
            "prohibitive_hits_count": 0,
            "prohibitive_hits": [],
        }
        body = (
            "cue: When generating Python modules.\n"
            "lesson: Never emit unparsed signatures; run an AST check to eliminate syntax_error failures.\n"
            "evidence: All base rollouts suffered syntax_error prior to the winning harness change.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertFalse(res["quarantine"])
        self.assertTrue(res["adds_prohibitive"])
        self.assertEqual(res["body_prohib_cnt"], 1)
        self.assertTrue(res["causal_static_link"])
        self.assertIn("syntax_error", res["matched_failure_tokens"])

    def test_universal_base_failure_with_invalid_json_alias_admitted(self) -> None:
        summary = analyze_base_static_failures(
            {"base1": "not valid json", "base2": "{broken"},
            JSON_TASK_MD,
        )
        self.assertTrue(summary["all_bases_failed_static"])
        self.assertIn("invalid_or_missing_json", summary["common_base_failure_tokens"])

        diff_metrics = {
            "files_modified": 1,
            "max_component_expansion_ratio": 1.2,
            "prohibitive_hits_count": 1,
            "prohibitive_hits": [
                {
                    "file": "C5_coding_contract.md",
                    "tags": ["never"],
                    "line": "Never emit trailing prose outside the JSON object (causes invalid_json).",
                }
            ],
        }
        body = (
            "cue: When emitting JSON deliverables.\n"
            "lesson: Ensure strict JSON formatting.\n"
            "evidence: Fixed universal invalid_json failure in base rollouts.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertFalse(res["quarantine"])
        self.assertTrue(res["causal_static_link"])
        self.assertIn("invalid_or_missing_json", res["matched_failure_tokens"])

    def test_explicit_ablation_contrast_admitted(self) -> None:
        summary = analyze_base_static_failures(
            {
                "base1": "```python\ndef parse_item(raw: str) -> dict:\n    return {'a': 1}\n```\n",
                "base2": "```python\ndef parse_item(raw: str) -> dict:\n    return {'a': 2}\n```\n",
            },
            PYTHON_TASK_MD,
        )
        self.assertFalse(summary["all_bases_failed_static"])
        diff_metrics = {
            "files_modified": 1,
            "max_component_expansion_ratio": 1.4,
            "prohibitive_hits_count": 1,
            "prohibitive_hits": [
                {
                    "file": "C5_coding_contract.md",
                    "tags": ["must_not"],
                    "line": "Must not alter input token casing.",
                }
            ],
        }
        body = (
            "cue: When parsing case-sensitive tokens.\n"
            "lesson: Must not alter input token casing.\n"
            "evidence: Direct ablation contrast against the skeptical candidate without this rule showed casing regressions.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=True)
        self.assertFalse(res["quarantine"])
        self.assertTrue(res["cites_contrast"])
        self.assertTrue(res["has_causal_contrast"])

        # Without citing contrast in evidence, had_ablation_contrast=True is insufficient.
        body_no_cite = (
            "cue: When parsing tokens.\n"
            "lesson: Must not alter input token casing.\n"
            "evidence: Winner looked cleaner overall.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res_no_cite = evaluate_l2_causal_gate3b(
            diff_metrics, body_no_cite, summary, had_ablation_contrast=True
        )
        self.assertTrue(res_no_cite["quarantine"])
        self.assertFalse(res_no_cite["cites_contrast"])

    def test_parsimony_violation_quarantined(self) -> None:
        summary = analyze_base_static_failures(
            {
                "base1": "```python\ndef parse_item(raw: str) -> dict:\n    return {}\n```\n",
                "base2": "```python\ndef parse_item(raw: str) -> dict:\n    return {}\n```\n",
            },
            PYTHON_TASK_MD,
        )
        clean_body = (
            "cue: Clean task.\n"
            "lesson: Validate edge cases cleanly.\n"
            "evidence: Winner passed all checks.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res_files = evaluate_l2_causal_gate3b(
            {"files_modified": 3, "max_component_expansion_ratio": 1.5, "prohibitive_hits_count": 0},
            clean_body,
            summary,
        )
        self.assertTrue(res_files["quarantine"])
        self.assertTrue(res_files["exceeds_parsimony"])
        self.assertIn("parsimony_exceeded", res_files["reason"])

        res_ratio = evaluate_l2_causal_gate3b(
            {"files_modified": 1, "max_component_expansion_ratio": 2.51, "prohibitive_hits_count": 0},
            clean_body,
            summary,
        )
        self.assertTrue(res_ratio["quarantine"])
        self.assertTrue(res_ratio["exceeds_parsimony"])
        self.assertIn("parsimony_exceeded", res_ratio["reason"])

    def test_clean_entry_without_prohibitive_rules_admitted(self) -> None:
        summary = analyze_base_static_failures(
            {
                "base1": "```python\ndef parse_item(raw: str) -> dict:\n    return {}\n```\n",
                "base2": "```python\ndef parse_item(raw: str) -> dict:\n    return {}\n```\n",
            },
            PYTHON_TASK_MD,
        )
        diff_metrics = {
            "files_modified": 2,
            "max_component_expansion_ratio": 2.35,
            "prohibitive_hits_count": 0,
            "prohibitive_hits": [],
        }
        body = (
            "cue: When implementing CSV parsers.\n"
            "lesson: Ensure comprehensive validation of single-character delimiters and trailing empty fields.\n"
            "evidence: The winning solution handled boundary conditions cleanly.\n"
            "verdict: supported\n"
            "confidence: high"
        )
        res = evaluate_l2_causal_gate3b(diff_metrics, body, summary, had_ablation_contrast=False)
        self.assertFalse(res["quarantine"])
        self.assertIsNone(res["reason"])
        self.assertFalse(res["exceeds_parsimony"])
        self.assertFalse(res["adds_prohibitive"])
        self.assertEqual(res["body_prohib_cnt"], 0)

    def test_replay_report_integrity(self) -> None:
        replay_path = PROJECT_ROOT / "results" / "v3_l2_causal_gate_replay.json"
        self.assertTrue(replay_path.is_file(), "Missing results/v3_l2_causal_gate_replay.json")
        rep = json.loads(replay_path.read_text(encoding="utf-8"))

        self.assertTrue(rep["v2_freeze_check"]["all_verified"])
        self.assertEqual(len(rep["v2_freeze_check"]["files"]), 7)
        self.assertTrue(all(v["ok"] for v in rep["v2_freeze_check"]["files"].values()))

        self.assertTrue(rep["v3_freeze_check"]["all_verified"])
        self.assertEqual(len(rep["v3_freeze_check"]["files"]), 4)
        self.assertTrue(all(v["ok"] for v in rep["v3_freeze_check"]["files"].values()))

        summary = rep["replay_summary"]
        self.assertEqual(summary["pre_replay_admitted_count"], 6)
        self.assertEqual(summary["post_replay_admitted_count"], 5)
        self.assertEqual(summary["post_replay_quarantined_by_gate3b_count"], 1)
        self.assertEqual(summary["post_replay_clean_admitted_count"], 5)
        self.assertEqual(summary["post_replay_oracle_contaminated_count"], 0)
        self.assertEqual(summary["quarantined_task_ids"], ["oc_test_04_mime_content_type"])
        self.assertEqual(len(summary["preserved_clean_task_ids"]), 5)
        self.assertEqual(len(rep["all_steps_replay"]), 12)
        self.assertEqual(len(rep["durable_entries_replay"]), 6)

        p03_entries = [d for d in rep["durable_entries_replay"] if d["pos"] == "p03"]
        self.assertEqual(len(p03_entries), 1)
        self.assertTrue(p03_entries[0]["gate3b_result"]["quarantine"])
        self.assertFalse(p03_entries[0]["post_replay_admitted"])
        self.assertEqual(p03_entries[0]["post_replay_verdict"], "confounded")

        fisher = rep["fisher_exact_tests"]
        self.assertLess(fisher["post_replay_clean_vs_C1_Clean_s3_0_of_12"]["p_value"], 0.05)
        self.assertLess(fisher["post_replay_clean_vs_C1_Clean_full_0_of_24"]["p_value"], 0.005)


if __name__ == "__main__":
    unittest.main()
