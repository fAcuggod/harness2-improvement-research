"""Unit, theoretical-MC agreement, and anti-leakage AST tests for Harness² V3."""

from __future__ import annotations

import ast
import math
import unittest
from pathlib import Path

from src.selector.selective_recursion import (
    compute_base_agreement_signals,
    select_base_when_skipped,
    should_trigger_recursion,
)
from src.theory.v3_simulator import (
    analytical_pregate_delta_regret,
    compute_power_feasibility_grid,
    simulate_l2_phase_diagram,
    simulate_l2_trajectory_batch,
    simulate_pregate_dominance,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestV3TheoryAnalyticalVsMC(unittest.TestCase):
    """Verify exact agreement between V3 closed-form theorems and Monte Carlo simulations."""

    def test_theorem1_pregate_alpha_crit_and_sweep(self) -> None:
        sim = simulate_pregate_dominance(
            alpha_grid=[0.0, 0.15, 0.30, 0.35, 0.40],
            beta_G=0.0556,
            eps_sel=0.20,
            p_B=0.1667,
            v_star=93.82,
            delta_sub=10.0,
            eta_sub=0.10,
            n_trials=80000,
            seed=20261022,
        )
        ana_crit = sim["analytical_alpha_G_crit"]
        mc_crit = sim["mc_interpolated_alpha_G_crit"]
        self.assertIsNotNone(mc_crit)
        self.assertAlmostEqual(mc_crit, ana_crit, delta=0.025)

        row_zero = sim["sweep"][0]
        self.assertEqual(row_zero["alpha_G"], 0.0)
        self.assertEqual(row_zero["p_non_regression"], 1.0)
        self.assertEqual(row_zero["p_fr_regression"], 0.0)
        self.assertLess(row_zero["mc_delta_regret"], 0.0)

        for row in sim["sweep"]:
            # Within 3.5 Monte Carlo standard errors of exact analytical expectation
            self.assertLessEqual(row["abs_error"], 3.5 * row["mc_se"] + 1e-6)

        ana_check = analytical_pregate_delta_regret(
            alpha_G=ana_crit,
            beta_G=0.0556,
            eps_sel=0.20,
            p_B=0.1667,
            v_star=93.82,
            delta_sub=10.0,
            eta_sub=0.10,
        )
        self.assertAlmostEqual(ana_check["expected_delta_regret"], 0.0, places=5)

    def test_theorem2_quadratic_tokens_and_rho_crit_phase_boundary(self) -> None:
        phase = simulate_l2_phase_diagram(
            p_adm_grid=[0.0, 0.5, 1.0],
            rho_grid=[0.0, 0.5, 1.0],
            T_values=[12, 24, 50],
            ratios=[0.5, 1.0, 2.0],
            n_paths=800,
            seed=20261022,
        )

        # Verify Theta(T^2) token growth scaling
        c0_rows = phase["horizon_scaling"]["C0_Red_Collapse"]
        t12, t24, t50 = c0_rows[0], c0_rows[1], c0_rows[2]
        self.assertAlmostEqual(
            t12["mc_cum_token_overhead"],
            t12["analytical_cum_token_overhead"],
            delta=1.0,
        )
        # Ratio of cumulative tokens at T=50 vs T=12 should equal (50*49)/(12*11)
        expected_ratio = (50 * 49) / (12 * 11)
        actual_ratio = t50["mc_cum_token_overhead"] / t12["mc_cum_token_overhead"]
        self.assertAlmostEqual(actual_ratio, expected_ratio, delta=0.01)

        # Verify rho_crit = mu_pos / (mu_pos + mu_neg) across all ratios
        for rc in phase["rho_crit_ratio_checks"]:
            ratio = rc["mu_pos_over_mu_neg"]
            self.assertAlmostEqual(rc["analytical_rho_crit"], ratio / (1.0 + ratio), places=6)
            self.assertGreater(rc["below_crit"]["mc_linear_dv"], 0.0)
            self.assertLess(rc["above_crit"]["mc_linear_dv"], 0.0)
            self.assertAlmostEqual(
                rc["below_crit"]["mc_linear_dv"],
                rc["below_crit"]["analytical_linear_dv"],
                delta=0.6,
            )

        # Verify Azuma-Hoeffding concentration upper bound holds numerically
        green = simulate_l2_trajectory_batch(
            p_adm=0.6,
            rho_pois=0.1,
            T=40,
            mu_pos=1.0,
            mu_neg=1.0,
            n_paths=2000,
            seed=20261022,
        )
        self.assertLessEqual(green["mc_p_vt_le_v0_linear"], green["hoeffding_upper_bound"] + 1e-6)

    def test_theorem3b_power_feasibility_inequality(self) -> None:
        grid = compute_power_feasibility_grid(
            budget_caps_usd=[1.50],
            pair_costs_usd={"uncond": 0.1245, "sel": 0.0481},
            sds=[4.92],
            mdes=[3.0, 4.0, 10.0],
            v_base_mean=91.25,
        )
        by_key = {(c["regime"], c["mde_pts"]): c for c in grid["cells"]}

        # At $1.50, uncond affords floor(1.50/0.1245)=12 pairs -> MDE=3.0 (n=22) is infeasible, MDE=4.0 (n=12) feasible
        self.assertEqual(by_key[("uncond", 3.0)]["n_affordable"], 12)
        self.assertEqual(by_key[("uncond", 3.0)]["n_80_required"], 22)
        self.assertFalse(by_key[("uncond", 3.0)]["jointly_feasible"])
        self.assertTrue(by_key[("uncond", 4.0)]["jointly_feasible"])

        # MDE=10.0 exceeds headroom 100 - 91.25 = 8.75 even if affordable
        self.assertTrue(by_key[("sel", 10.0)]["budget_feasible"])
        self.assertFalse(by_key[("sel", 10.0)]["within_headroom"])
        self.assertFalse(by_key[("sel", 10.0)]["jointly_feasible"])

        # Selective (0.0481) affords floor(1.50/0.0481)=31 pairs -> MDE=3.0 (n=22) becomes jointly feasible
        self.assertEqual(by_key[("sel", 3.0)]["n_affordable"], 31)
        self.assertTrue(by_key[("sel", 3.0)]["jointly_feasible"])


class TestSelectiveRecursionAndAntiLeakage(unittest.TestCase):
    """Test zero-leakage selective recursion trigger and static AST guard."""

    def test_static_ast_anti_leakage_invariant(self) -> None:
        mod_path = PROJECT_ROOT / "src" / "selector" / "selective_recursion.py"
        src = mod_path.read_text(encoding="utf-8")
        tree = ast.parse(src)

        forbidden_tokens = {
            "eval_hidden",
            "evaluator_runner",
            "manifest",
            "pool_scores",
            "agg1",
            "agg2",
            "v_star",
            "v_selected",
            "sc_test_",
            "oc_test_",
            "oa_test_",
            "task_id",
        }
        # Strip docstring text on module so documentation warnings don't trip literal scan,
        # while checking all imports, identifiers, and non-docstring string constants.
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    for bad in forbidden_tokens:
                        self.assertNotIn(bad, alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod_name = node.module or ""
                for bad in forbidden_tokens:
                    self.assertNotIn(bad, mod_name)
            elif isinstance(node, ast.Name):
                for bad in forbidden_tokens:
                    self.assertNotIn(bad, node.id)
            elif isinstance(node, ast.Attribute):
                for bad in forbidden_tokens:
                    self.assertNotIn(bad, node.attr)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if "ANTI-LEAKAGE INVARIANT" in node.value:
                    continue
                for bad in forbidden_tokens:
                    self.assertNotIn(bad, node.value)

    def test_python_agreement_and_static_triggers(self) -> None:
        task_md = "Implement a complete Python module `calc.py` with `def add(a, b)`."
        b1 = "```python\ndef add(a, b):\n    return a + b\n```"
        b2 = "```python\ndef add(a, b):\n    return a + b\n```"
        sig_same = compute_base_agreement_signals(b1, b2, task_md)
        self.assertEqual(sig_same["deliverable_kind"], "python")
        self.assertFalse(sig_same["any_g_hard_fail"])
        self.assertFalse(sig_same["any_f_static_flag"])
        self.assertEqual(sig_same["structural_divergence"], 0.0)
        self.assertFalse(should_trigger_recursion(sig_same, theta=0.20))
        self.assertEqual(select_base_when_skipped(sig_same), "base1")

        # Broken syntax on base1 triggers even at theta=1.0
        b1_broken = "```python\ndef add(a, b):\n    return a +\n```"
        sig_broken = compute_base_agreement_signals(b1_broken, b2, task_md)
        self.assertTrue(sig_broken["any_g_hard_fail"])
        self.assertTrue(should_trigger_recursion(sig_broken, theta=1.0))

        # Undefined name (F_static) triggers even at theta=1.0
        b1_undef = "```python\ndef add(a, b):\n    return a + unknown_var\n```"
        sig_undef = compute_base_agreement_signals(b1_undef, b2, task_md)
        self.assertFalse(sig_undef["any_g_hard_fail"])
        self.assertTrue(sig_undef["any_f_static_flag"])
        self.assertTrue(should_trigger_recursion(sig_undef, theta=1.0))

    def test_json_and_markdown_divergence_with_mapping_inputs(self) -> None:
        json_task = "Return strict JSON matching the required output schema."
        j1 = {"out.json": '```json\n{"a": 1, "b": 2}\n```'}
        j2 = {"out.json": '```json\n{"b": 2, "a": 1}\n```'}
        sig_j_same = compute_base_agreement_signals(j1, j2, json_task)
        self.assertEqual(sig_j_same["deliverable_kind"], "json")
        self.assertEqual(sig_j_same["structural_divergence"], 0.0)

        j3 = {"out.json": '```json\n{"a": 1, "c": 99}\n```'}
        sig_j_diff = compute_base_agreement_signals(j1, j3, json_task)
        self.assertGreater(sig_j_diff["structural_divergence"], 0.30)

        md_task = "Write an analytical memorandum in Markdown with executive summary."
        m1 = "# Summary\nTotal exposure is 12.5 million in docs/a.md with clear controls."
        m2 = "# Summary\nTotal exposure is 12.5 million in docs/a.md with clear controls."
        sig_m_same = compute_base_agreement_signals(m1, m2, md_task)
        self.assertEqual(sig_m_same["deliverable_kind"], "markdown")
        self.assertEqual(sig_m_same["structural_divergence"], 0.0)


if __name__ == "__main__":
    unittest.main()
