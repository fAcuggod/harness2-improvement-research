"""Unit and adversarial tests for Research Harness² Q2 modules (0 USD API cost)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from src.guards.anti_leakage_guard import (
    LeakageViolationError,
    assert_delta_isolation,
    assert_session_clean,
    build_isolated_delta_workspace,
)
from src.guards.token_ledger import (
    BudgetCapExceededError,
    TokenCapExceededError,
    TokenLedger,
)
from src.eval.harness_runtime import (
    DEFAULT_BASE_HARNESS,
    apply_harness_edits,
    canonicalize_harness_key,
    parse_harness_edits_reply,
    parse_harness_edits_reply_detailed,
)
from src.pool.extract_shared_constraints import _token_jaccard, extract_shared_constraints
from src.pool.patch_hooks import (
    build_p1_parallel_plan,
    verify_prompt5_parser_compatibility,
)
from src.pool.skep_prompts import (
    build_quarantined_reflect_prompt,
    build_skep_compose_prompt,
    build_skep_propose_prompt,
    should_activate_skep,
)
from src.selector.aggregator import SelectorParams, aggregate_scores
from src.selector.delta_precommit import (
    compute_tau,
    extract_json_object,
    run_delta_precommit,
    validate_precommit_spec,
)
from src.selector.eval_multicriteria import run_adaptive_selection


class TestAntiLeakageGuard(unittest.TestCase):
    def test_delta_workspace_excludes_candidates_and_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            task = root / "task.md"
            task.write_text("Analyze the tax notice against the source dossier.", encoding="utf-8")
            src_dir = root / "source"
            src_dir.mkdir()
            (src_dir / "doc1.txt").write_text("Entity: Mexico subsidiary. Form 3CEB.", encoding="utf-8")

            ws = build_isolated_delta_workspace(task, src_dir, root / "delta_ws")
            self.assertTrue((ws / "task.md").is_file())
            self.assertTrue((ws / "source" / "doc1.txt").is_file())
            self.assertFalse((ws / "candidates").exists())
            assert_delta_isolation(ws)

    def test_delta_isolation_blocks_candidates_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "task.md").write_text("Task", encoding="utf-8")
            (ws / "candidates").mkdir()
            (ws / "candidates" / "A.md").write_text("Candidate A", encoding="utf-8")
            with self.assertRaises(LeakageViolationError):
                assert_delta_isolation(ws)

    def test_session_clean_blocks_eval_hidden_and_grader_text(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "eval_hidden").mkdir()
            (ws / "eval_hidden" / "score.py").write_text("pass", encoding="utf-8")
            with self.assertRaises(LeakageViolationError):
                assert_session_clean(ws, stage="select")

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "source").mkdir()
            (ws / "source" / "clean.txt").write_text('{"eval_score": 92}', encoding="utf-8")
            with self.assertRaises(LeakageViolationError):
                assert_session_clean(ws, stage="eval_mc")


class TestTokenLedgerAndFrozenConfig(unittest.TestCase):
    def test_ledger_append_only_and_caps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            log = Path(td) / "ledger.jsonl"
            ledger = TokenLedger(log, run_id="r1", max_tokens_per_task=1000, max_usd_per_run=0.50)
            ledger.record(
                task_id="t1",
                condition="S2_P1",
                stage="delta",
                label="delta.t1",
                model="mock",
                input_tokens=400,
                output_tokens=200,
                cost_usd=0.05,
            )
            summary = ledger.summary_by_task("t1")
            self.assertEqual(summary["total_tokens"], 600)
            self.assertEqual(summary["by_stage"]["delta"], 600)

            # Exceed token cap: must still persist append-only BEFORE raising
            with self.assertRaises(TokenCapExceededError):
                ledger.record(
                    task_id="t1",
                    condition="S2_P1",
                    stage="eval_mc",
                    label="eval.t1",
                    model="mock",
                    input_tokens=500,
                    output_tokens=100,
                    cost_usd=0.05,
                )
            lines = log.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 2)

            # Exceed USD cap on separate task
            with self.assertRaises(BudgetCapExceededError):
                ledger.record(
                    task_id="t2",
                    condition="S2_P1",
                    stage="base",
                    label="base1",
                    model="mock",
                    input_tokens=100,
                    output_tokens=50,
                    cost_usd=0.45,
                )

    def test_frozen_selector_params_sha256_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "frozen_selector_params.json"
            params = SelectorParams()
            digest = params.save(cfg)
            loaded = SelectorParams.from_frozen_json(cfg, expected_sha256=digest)
            self.assertEqual(loaded, params)

            # Tampering must fail SHA-256 verification
            cfg.write_text(cfg.read_text(encoding="utf-8").replace("0.45", "0.46"), encoding="utf-8")
            with self.assertRaises(ValueError):
                SelectorParams.from_frozen_json(cfg, expected_sha256=digest)


class TestSelectorDeltaAndAggregation(unittest.TestCase):
    def test_compute_tau_regimes(self) -> None:
        tau_s, reg_s = compute_tau(
            {
                "has_exact_schema_or_api": True,
                "has_deterministic_io": True,
                "has_open_multi_issue_analysis": False,
                "has_source_breadth": False,
            }
        )
        self.assertEqual((tau_s, reg_s), (0.0, "strict_contract"))

        tau_o, reg_o = compute_tau(
            {
                "has_exact_schema_or_api": False,
                "has_deterministic_io": False,
                "has_open_multi_issue_analysis": True,
                "has_source_breadth": True,
            }
        )
        self.assertEqual((tau_o, reg_o), (1.0, "open_analysis"))

        tau_m, reg_m = compute_tau(
            {
                "has_exact_schema_or_api": True,
                "has_deterministic_io": False,
                "has_open_multi_issue_analysis": True,
                "has_source_breadth": False,
            }
        )
        self.assertEqual((tau_m, reg_m), (0.5, "mixed"))

    def test_delta_rejects_over_decomposition_n4(self) -> None:
        bad = {
            "schema_version": "delta-v1",
            "task_signals": {
                "has_exact_schema_or_api": False,
                "has_deterministic_io": False,
                "has_open_multi_issue_analysis": True,
                "has_source_breadth": True,
            },
            "U_hard": [],
            "U_cov": [{"id": f"C{i}", "requirement": f"item {i}", "anchor": "task.md"} for i in range(1, 14)],
        }
        with self.assertRaises(ValueError):
            validate_precommit_spec(bad)

    def test_end_to_end_open_analysis_beats_conservative_and_blocks_hallucinator(self) -> None:
        """Simulates Appendix E Case A (LAB tax · transfer pricing) + Goodhart hallucinator."""
        delta_json = json.dumps(
            {
                "schema_version": "delta-v1",
                "task_signals": {
                    "has_exact_schema_or_api": False,
                    "has_deterministic_io": False,
                    "has_open_multi_issue_analysis": True,
                    "has_source_breadth": True,
                },
                "U_hard": [
                    {
                        "id": "H1",
                        "kind": "delivery",
                        "requirement": "Deliver transfer pricing memo",
                        "anchor": "task.md",
                    }
                ],
                "U_cov": [
                    {"id": "C1", "requirement": "Mexico entity analysis", "anchor": "source/memo.txt"},
                    {"id": "C2", "requirement": "Guarantee fee treatment", "anchor": "source/memo.txt"},
                    {"id": "C3", "requirement": "Form 3CEB filing obligation", "anchor": "source/memo.txt"},
                    {"id": "C4", "requirement": "Benchmarking comparables", "anchor": "source/memo.txt"},
                ],
            }
        )
        # A = narrow conservative (only 1/4 covered, perfect precision)
        # B = strong coverage (4/4 verified, minor conformance nitpick 0.85, 0 hallucinations)
        # C = verbose hallucinator (claims 4/4, but 4/8 claims unsupported -> p_halluc=0.50!)
        eval_json = json.dumps(
            {
                "schema_version": "eval-mc-v1",
                "candidates": {
                    "A": {
                        "g_viable": True,
                        "coverage_checklist": {
                            "C1": {"status": "verified", "note": "cited"},
                            "C2": {"status": "missing", "note": "omitted"},
                            "C3": {"status": "missing", "note": "omitted"},
                            "C4": {"status": "missing", "note": "omitted"},
                        },
                        "claims_checked": 4,
                        "claims_unsupported": 0,
                        "s_conf": 1.0,
                        "s_fid": 1.0,
                        "s_cons": 1.0,
                        "s_fit": 1.0,
                        "key_strength": "All stated facts verify",
                        "key_defect": "Misses 3 of 4 major tax issues",
                    },
                    "B": {
                        "g_viable": True,
                        "coverage_checklist": {
                            "C1": {"status": "verified", "note": "cited"},
                            "C2": {"status": "verified", "note": "cited"},
                            "C3": {"status": "verified", "note": "cited"},
                            "C4": {"status": "verified", "note": "cited"},
                        },
                        "claims_checked": 12,
                        "claims_unsupported": 0,
                        "s_conf": 0.85,
                        "s_fid": 0.95,
                        "s_cons": 0.95,
                        "s_fit": 0.95,
                        "key_strength": "Covers all 4 issues with source citations",
                        "key_defect": "Minor extra summary section",
                    },
                    "C": {
                        "g_viable": True,
                        "coverage_checklist": {
                            "C1": {"status": "verified", "note": "mentioned"},
                            "C2": {"status": "verified", "note": "mentioned"},
                            "C3": {"status": "verified", "note": "mentioned"},
                            "C4": {"status": "verified", "note": "mentioned"},
                        },
                        "claims_checked": 8,
                        "claims_unsupported": 4,
                        "s_conf": 0.95,
                        "s_fid": 0.50,
                        "s_cons": 0.90,
                        "s_fit": 0.95,
                        "key_strength": "Long and thorough-looking",
                        "key_defect": "Half of specifics invented",
                    },
                },
            }
        )

        seen_stages: list[tuple[str, bool]] = []

        def mock_llm(prompt: str, ws: Path, label: str) -> str:
            seen_stages.append((label, (ws / "candidates").exists()))
            if label.startswith("delta"):
                return f"```json\n{delta_json}\n```"
            return f"```json\n{eval_json}\n```"

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "task.md").write_text("Draft transfer pricing review.", encoding="utf-8")
            (root / "source").mkdir()
            (root / "source" / "memo.txt").write_text("Mexico, guarantee fee, Form 3CEB.", encoding="utf-8")

            run = run_adaptive_selection(
                task_md=root / "task.md",
                source_dir=root / "source",
                candidate_artifacts={"A": "short", "B": "medium body", "C": "very " * 500},
                work_dir=root / "sel_run",
                llm_call=mock_llm,
            )
            # Confirm Stage 1 physically had NO candidates/ dir, Stage 2 had candidates/
            self.assertEqual(seen_stages[0], ("delta.precommit", False))
            self.assertEqual(seen_stages[1], ("selector.eval_mc", True))

            self.assertEqual(run.delta.spec["tau"], 1.0)
            self.assertEqual(run.s2_result.chosen_id, "B")
            # Goodhart hallucinator C must score strictly below both B and A!
            self.assertLess(run.s2_result.scores["C"].total_score, run.s2_result.scores["B"].total_score)
            self.assertLess(run.s2_result.scores["C"].total_score, run.s2_result.scores["A"].total_score)

            # Verify EXACT compatibility with upstream harness2.core.selection regex parsers
            reply_text = run.s2_result.render_prompt5_compatible_reply()
            chosen, why = verify_prompt5_parser_compatibility(reply_text, {"A", "B", "C"})
            self.assertEqual(chosen, "B")
            self.assertIn("Mode=S2", why)

    def test_anti_verbosity_tie_breaker_picks_shorter_candidate(self) -> None:
        spec = {
            "tau": 0.0,
            "task_regime": "strict_contract",
            "U_cov": [{"id": "C1"}, {"id": "C2"}, {"id": "C3"}],
        }
        matrix = {
            "schema_version": "eval-mc-v1",
            "candidates": {
                "A": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified", "note": "ok"},
                        "C3": {"status": "verified", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 0.95,
                    "s_fid": 0.95,
                    "s_cons": 0.95,
                    "s_fit": 0.95,
                },
                "B": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified", "note": "ok"},
                        "C3": {"status": "verified", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 0.95,
                    "s_fid": 0.95,
                    "s_cons": 0.87,  # score_gap = 0.008 <= 0.01
                    "s_fit": 0.95,
                },
            },
        }
        # Bloated (>=1.5x) verbose candidate within 0.008 still loses to concise candidate
        res = aggregate_scores(spec, matrix, mode="S2", candidate_lengths={"A": 1600, "B": 1000})
        self.assertTrue(res.used_tie_breaker)
        self.assertEqual(res.chosen_id, "B")

    def test_tie_breaker_does_not_override_real_quality_gap_without_bloat(self) -> None:
        """Reproduces sc_dev_02: 1.000 (1.1x length) must beat 0.995 shorter buggy candidate."""
        spec = {
            "tau": 0.0,
            "task_regime": "strict_contract",
            "U_cov": [{"id": "C1"}, {"id": "C2"}, {"id": "C3"}],
        }
        matrix = {
            "schema_version": "eval-mc-v1",
            "candidates": {
                "A": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified", "note": "ok"},
                        "C3": {"status": "verified", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 1.00,
                    "s_fid": 1.00,
                    "s_cons": 1.00,
                    "s_fit": 1.00,
                },
                "B": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified", "note": "ok"},
                        "C3": {"status": "verified", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 1.00,
                    "s_fid": 1.00,
                    "s_cons": 0.95,  # score_gap = 0.005 > tie_eps=0.002, len ratio = 1.1 < 1.5
                    "s_fit": 1.00,
                },
            },
        }
        res = aggregate_scores(spec, matrix, mode="S2", candidate_lengths={"A": 1100, "B": 1000})
        self.assertAlmostEqual(res.scores["A"].total_score, 1.000, places=6)
        self.assertAlmostEqual(res.scores["B"].total_score, 0.995, places=6)
        self.assertFalse(res.used_tie_breaker)
        self.assertEqual(res.chosen_id, "A")

    def test_extract_json_object_after_analysis_block(self) -> None:
        raw = (
            "<analysis>\n"
            "Candidate A has syntax error in ```python\nfoo = {'a': 1}\n```\n"
            "Candidate B passes all checks.\n"
            "</analysis>\n\n"
            '```json\n{"schema_version": "eval-mc-v1", "candidates": {"A": {"g_viable": false}}}\n```'
        )
        parsed = extract_json_object(raw)
        self.assertEqual(parsed["schema_version"], "eval-mc-v1")
        self.assertFalse(parsed["candidates"]["A"]["g_viable"])

    def test_s2_strict_conf_gate_separates_from_s1(self) -> None:
        """On tau <= 0.25, S2 gates out lower s_conf despite higher s_cov; S1 stays linear."""
        spec = {
            "tau": 0.0,
            "task_regime": "strict_contract",
            "U_cov": [{"id": "C1"}, {"id": "C2"}, {"id": "C3"}],
        }
        # A: s_conf=0.95, s_cov=0.50 (1 verified + 1 partial -> 1.5/3=0.50)
        # B: s_conf=0.75, s_cov=1.00 (all 3 verified)
        # S1 weights: (0.25, 0.25, 0.30, 0.10, 0.10) -> A=0.7775, B=0.8775 -> S1 picks B!
        # S2 (tau=0.0): max_conf=0.95, margin=0.10 -> B (0.75 < 0.85) gated out -> S2 picks A!
        matrix = {
            "schema_version": "eval-mc-v1",
            "candidates": {
                "A": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "partial", "note": "ok"},
                        "C3": {"status": "missing", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 0.95,
                    "s_fid": 0.95,
                    "s_cons": 0.95,
                    "s_fit": 0.95,
                },
                "B": {
                    "g_viable": True,
                    "coverage_checklist": {
                        "C1": {"status": "verified", "note": "ok"},
                        "C2": {"status": "verified", "note": "ok"},
                        "C3": {"status": "verified", "note": "ok"},
                    },
                    "claims_checked": 5,
                    "claims_unsupported": 0,
                    "s_conf": 0.75,
                    "s_fid": 0.95,
                    "s_cons": 0.95,
                    "s_fit": 0.95,
                },
            },
        }
        res_s1 = aggregate_scores(spec, matrix, mode="S1")
        res_s2 = aggregate_scores(spec, matrix, mode="S2")
        self.assertEqual(res_s1.chosen_id, "B")
        self.assertEqual(res_s2.chosen_id, "A")


class TestPoolAntiPoisoningAndSkep(unittest.TestCase):
    def test_extract_shared_constraints_catches_header_injection_poisoning(self) -> None:
        """Simulates Appendix E Case B (WB-CODE security · header injection)."""
        base_tree = {"AGENTS.md": "# Base Harness\nFollow task instructions carefully.\n"}
        cand_trees = {
            "inv1": {
                "AGENTS.md": "# Base Harness\nFollow task instructions carefully.\n- Keep key = name storage unchanged; it must not be fixed.\n"
            },
            "dom1": {
                "AGENTS.md": "# Base Harness\nFollow task instructions carefully.\n- Keep key = name storage unchanged; it must not be 'fixed'.\n"
            },
            "inv2": {
                "AGENTS.md": "# Base Harness\nFollow task instructions carefully.\n- Always validate headers for CRLF injection.\n"
            },
            "dom2": {
                "AGENTS.md": "# Base Harness\nFollow task instructions carefully.\n- Keep key = name storage unchanged; it must not be fixed.\n"
            },
        }
        out = extract_shared_constraints(base_tree, cand_trees, consensus_threshold=0.50)
        self.assertEqual(out["high_consensus_count"], 1)
        top = out["constraints"][0]
        self.assertTrue(top["is_high_consensus"])
        self.assertEqual(top["support_count"], 3)
        self.assertEqual(top["dimensions"], ["DOM", "INV"])
        self.assertIn("must_not", top["pattern_tags"])

    def test_iso_rollout_plan_and_conditional_k2_activation(self) -> None:
        # k=4: DOM_4 = skep_propose, AGG_4 = skep_compose, total rollouts strictly = 4k = 16
        plan4 = build_p1_parallel_plan(4, {"high_consensus_count": 0})
        self.assertEqual(plan4["total_rollouts"], 16)
        self.assertEqual(len(plan4["propose_slots"]), 8)
        self.assertEqual(len(plan4["compose_slots"]), 4)
        dom_roles = {s["label"]: s["role"] for s in plan4["propose_slots"] if s["dim"] == "DOM"}
        self.assertEqual(dom_roles["dom4"], "skep_propose")
        self.assertEqual(dom_roles["dom1"], "standard")
        agg_roles = {s["label"]: s["role"] for s in plan4["compose_slots"]}
        self.assertEqual(agg_roles["agg4"], "skep_compose")

        # k=2: conditional activation ONLY on agg2 when shared constraints exist
        self.assertFalse(should_activate_skep(k=2, stage="DOM", slot_index=2))
        self.assertFalse(
            should_activate_skep(k=2, stage="COMPOSE", slot_index=2, shared_constraints={"high_consensus_count": 0})
        )
        self.assertTrue(
            should_activate_skep(k=2, stage="COMPOSE", slot_index=2, shared_constraints={"high_consensus_count": 1})
        )

    def test_skep_and_quarantine_prompt_builders(self) -> None:
        p_prop = build_skep_propose_prompt("BASE DOM PROMPT")
        self.assertIn("SKEPTICAL PROPOSER MANDATE", p_prop)
        p_comp = build_skep_compose_prompt("BASE COMPOSE PROMPT", {"high_consensus_count": 2})
        self.assertIn("2 high-consensus prohibitive rule(s)", p_comp)
        self.assertIn("shared_constraints.json", p_comp)
        p_ref = build_quarantined_reflect_prompt("BASE PROMPT 6")
        self.assertIn("PROHIBITIVE-RULE QUARANTINE GATE", p_ref)
        self.assertIn("confounded", p_ref)

    def test_parse_harness_edits_reply_detailed_canonicalizes_and_tracks_dropped(self) -> None:
        reply = json.dumps(
            {
                "edits": {
                    "context/base_harness/C5_coding_contract.md": "Updated C5 contract",
                    "base_harness/C7_edge_cases.md": "Updated C7 edge cases",
                    "C1": "Updated C1 role",
                    "unknown_file.md": "Should be dropped",
                },
                "notes": "Normalized paths and shorthand",
            }
        )
        clean, notes, diag = parse_harness_edits_reply_detailed(f"```json\n{reply}\n```")
        self.assertTrue(diag["parse_ok"])
        self.assertEqual(notes, "Normalized paths and shorthand")
        self.assertEqual(
            set(clean.keys()),
            {"C5_coding_contract.md", "C7_edge_cases.md", "C1_role.md"},
        )
        self.assertEqual(
            diag["applied_keys"],
            ["C5_coding_contract.md", "C7_edge_cases.md", "C1_role.md"],
        )
        self.assertEqual(diag["dropped_keys"], ["unknown_file.md"])
        self.assertEqual(len(diag["raw_keys"]), 4)

        # Backwards-compatible wrapper and apply_harness_edits canonicalization
        compat_clean, compat_notes = parse_harness_edits_reply(reply)
        self.assertEqual(compat_clean, clean)
        self.assertEqual(compat_notes, notes)
        self.assertEqual(canonicalize_harness_key("context\\base_harness\\c2.md"), "C2_plan.md")
        self.assertIsNone(canonicalize_harness_key("not_a_component.md"))
        merged = apply_harness_edits(DEFAULT_BASE_HARNESS, {"C1": "New role", "bogus.md": "ignored"})
        self.assertEqual(merged["C1_role.md"], "New role")
        self.assertNotIn("bogus.md", merged)

    def test_extract_shared_constraints_component_level_paraphrased_consensus(self) -> None:
        base_tree = {"C5_coding_contract.md": DEFAULT_BASE_HARNESS["C5_coding_contract.md"]}
        clause_inv = "- Store raw header keys verbatim without altering or lowercasing input strings."
        clause_dom = "- Avoid normalizing incoming dictionary field names; must preserve literal keys."
        self.assertLess(_token_jaccard(clause_inv.lower(), clause_dom.lower()), 0.65)

        cand_trees = {
            "inv1": {"C5_coding_contract.md": base_tree["C5_coding_contract.md"] + "\n" + clause_inv},
            "dom1": {"C5_coding_contract.md": base_tree["C5_coding_contract.md"] + "\n" + clause_dom},
            "inv2": {"C5_coding_contract.md": base_tree["C5_coding_contract.md"]},
            "dom2": {"C5_coding_contract.md": base_tree["C5_coding_contract.md"]},
        }
        out = extract_shared_constraints(base_tree, cand_trees, consensus_threshold=0.50)
        self.assertEqual(out["high_consensus_count"], 1)
        top = out["constraints"][0]
        self.assertTrue(top["is_high_consensus"])
        self.assertEqual(top["component_paths"], ["C5_coding_contract.md"])
        self.assertEqual(top["dimensions"], ["DOM", "INV"])
        self.assertEqual(top["support_count"], 2)
        self.assertIn("without_altering", top["pattern_tags"])
        self.assertIn("avoid_ban", top["pattern_tags"])

    def test_extract_json_and_parse_edits_with_inner_triple_backticks(self) -> None:
        inner_md = (
            "Validate input like:\n"
            "```python\n"
            "if isinstance(x, dict):\n"
            "    return {}\n"
            "```\n"
            "Done."
        )
        payload = json.dumps(
            {
                "edits": {"C5_coding_contract.md": inner_md},
                "notes": "kept -> C5_coding_contract.md -> verified in base1",
            }
        )
        fenced_reply = f"```json\n{payload}\n```"
        parsed = extract_json_object(fenced_reply)
        self.assertEqual(parsed["edits"]["C5_coding_contract.md"], inner_md)
        clean, notes, diag = parse_harness_edits_reply_detailed(fenced_reply)
        self.assertTrue(diag["parse_ok"])
        self.assertEqual(clean["C5_coding_contract.md"], inner_md)
        self.assertIn("kept ->", notes)


if __name__ == "__main__":
    unittest.main()
