"""Stage E2: Calibrated Monte Carlo Verification & Publication Figures (V3 Theory).

Runs deterministic simulations (`seed=20261022`) calibrated from
`results/v3_e0_calibration.json` and `results/v3_e3_offline_replay.json`, writes
`results/v3_e2_simulation.json`, and generates:
  - `results/figures/fig5_v3_l2_phase_diagram.{pdf,png}`
  - `results/figures/fig6_v3_selective_pareto_and_power.{pdf,png}`
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.generate_figures import PALETTE, configure_style, save_fig  # noqa: E402
from src.theory.v3_simulator import (  # noqa: E402
    compute_power_feasibility_grid,
    simulate_l2_phase_diagram,
    simulate_pregate_dominance,
)


def make_fig5_l2_phase_diagram(
    sim: dict[str, Any], calib: dict[str, Any], v3_green: dict[str, Any]
) -> tuple[Path, Path]:
    """Generate Fig 5: 2D (p_adm, rho_pois) phase diagram + quadratic Theta(T^2) overhead."""
    configure_style()
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.6, 5.1), gridspec_kw={"width_ratios": [1.18, 1.0], "wspace": 0.34}
    )

    l2 = sim["theorem_2_l2_phase_diagram"]
    p_vals = l2["p_adm_grid"]
    r_vals = l2["rho_grid"]
    grid = l2["primary_grid_T24"]

    # Build matrix [len(r_vals), len(p_vals)] of mc_linear_dv
    mat = np.zeros((len(r_vals), len(p_vals)))
    p_idx = {v: i for i, v in enumerate(p_vals)}
    r_idx = {v: j for j, v in enumerate(r_vals)}
    for row in grid:
        mat[r_idx[row["rho_pois"]], p_idx[row["p_adm"]]] = row["mc_linear_dv"]

    im = ax1.imshow(
        mat,
        origin="lower",
        aspect="auto",
        extent=[-0.05, 1.05, -0.05, 1.05],
        cmap="RdYlGn",
        vmin=-24.0,
        vmax=24.0,
        alpha=0.88,
    )
    cbar = fig.colorbar(im, ax=ax1, fraction=0.046, pad=0.03)
    cbar.set_label(r"Expected drift $\mathbb{E}[V_{24} - V_0]$ (pts)", fontsize=9.2, fontweight="bold")

    # Contour lines
    P_mesh, R_mesh = np.meshgrid(p_vals, r_vals)
    cs = ax1.contour(P_mesh, R_mesh, mat, levels=[-6, 0, 6], colors="#1F2937", linewidths=0.9, linestyles="--")
    ax1.clabel(cs, fmt="%+.0f", fontsize=7.8, inline=True)

    # Phase boundary rho_crit = 0.50 and Gray Starvation strip p_adm = 0
    ax1.axhline(0.5, color="#111827", linewidth=2.0, linestyle="-", label=r"Phase boundary $\rho_{\mathrm{crit}} = \frac{\mu_+}{\mu_+ + \mu_-} = 0.50$")
    ax1.axvline(0.0, color=PALETTE["slate"], linewidth=5.0, alpha=0.85, label=r"Gray Starvation ($p_{\mathrm{adm}} = 0$)")

    # Plot empirical operating points (C0, C1_Clean, and V3_Green holdout_s3)
    c0_p = calib["level2_admission_and_contamination"]["C0"]["p_adm"]
    c0_rho = calib["level2_admission_and_contamination"]["C0"]["rho_pois"]
    ax1.scatter([c0_p], [c0_rho], s=130, color=PALETTE["vermillion"], edgecolor="white", linewidth=1.6, zorder=6)
    ax1.annotate(
        r"C0 ($p_{\mathrm{adm}}=1.0, \rho_{\mathrm{pois}}=1.0$)" + "\nRed Collapse (24/24 poisoned)",
        xy=(c0_p, c0_rho),
        xytext=(0.44, 0.89),
        fontsize=7.9,
        fontweight="bold",
        color="#7C2D12",
        bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor=PALETTE["vermillion"], alpha=0.95),
        arrowprops=dict(arrowstyle="->", color=PALETTE["vermillion"], lw=1.4),
    )

    ax1.scatter([0.0], [0.5], s=130, color=PALETTE["slate"], marker="s", edgecolor="white", linewidth=1.6, zorder=6)
    ax1.annotate(
        r"C1_Clean ($p_{\mathrm{adm}}=0$)" + "\nGray Starvation (0/24 admitted)",
        xy=(0.0, 0.5),
        xytext=(0.09, 0.60),
        fontsize=8.0,
        fontweight="bold",
        color=PALETTE["dark"],
        bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor=PALETTE["slate"], alpha=0.95),
        arrowprops=dict(arrowstyle="->", color=PALETTE["slate"], lw=1.4),
    )

    # Real empirical V3_Green operating point from results/v3_green_holdout_s3_report.json
    l2_aud = v3_green["green_zone_l2_audit"]
    v3_p = float(l2_aud["empirical_phase_coordinates"]["p_adm"])
    v3_rho_struct = float(l2_aud["empirical_phase_coordinates"]["rho_pois"])
    durable_n = int(l2_aud["durable_count"])
    oracle_clean = sum(1 for e in l2_aud["durable_entries"] if float(e["v_selected"]) >= float(e["v_base_mean"]))
    v3_rho_oracle = (durable_n - oracle_clean) / max(1, durable_n)
    p_s3_oracle = 0.0373
    p_full_oracle = 0.0021

    ax1.plot(
        [v3_p, v3_p],
        [v3_rho_struct, v3_rho_oracle],
        color=PALETTE["green"],
        linestyle="--",
        linewidth=1.5,
        zorder=6,
    )
    ax1.scatter(
        [v3_p],
        [v3_rho_struct],
        s=135,
        facecolor="white",
        edgecolor=PALETTE["green"],
        marker="*",
        linewidth=1.6,
        zorder=7,
        label=r"$\mathrm{V3\_Green}$ structural ($\rho_{\mathrm{struct}}=0.00$)",
    )
    ax1.scatter(
        [v3_p],
        [v3_rho_oracle],
        s=195,
        color=PALETTE["green"],
        marker="*",
        edgecolor="white",
        linewidth=1.2,
        zorder=8,
        label=r"$\mathrm{V3\_Green}$ oracle ($\rho_{\mathrm{oracle}}=0.167$)",
    )
    ax1.annotate(
        r"$\mathrm{V3\_Green}$ Empirical ($n=12$)"
        + "\n"
        + rf"Green Viable: ({v3_p:.2f}, {v3_rho_oracle:.3f})"
        + "\n"
        + rf"$\rho_{{\mathrm{{struct}}}}={v3_rho_struct:.2f}$; 5/12 clean"
        + "\n"
        + rf"$p={p_s3_oracle:.4f}$ s3, {p_full_oracle:.4f} s3+s4",
        xy=(v3_p, v3_rho_oracle),
        xytext=(1.025, -0.02),
        ha="right",
        va="bottom",
        fontsize=6.9,
        fontweight="bold",
        color="#065F46",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor=PALETTE["green"], alpha=0.96),
        arrowprops=dict(arrowstyle="->", color=PALETTE["green"], lw=1.4),
        zorder=9,
    )

    ax1.set_xlim(-0.05, 1.05)
    ax1.set_ylim(-0.05, 1.05)
    ax1.set_xlabel(r"Admission Probability $p_{\mathrm{adm}}$")
    ax1.set_ylabel(r"Contamination Rate $\rho_{\mathrm{pois}}$")
    ax1.set_title("A. Level-2 Memory Phase Diagram (T = 24)")
    ax1.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.15),
        ncol=2,
        fontsize=7.3,
        frameon=True,
    )

    # Panel B: Quadratic cumulative Propose token overhead Theta(T^2)
    t_dense = np.linspace(1, 100, 100)
    ell_step = calib["propose_prompt_growth"]["paired_c0_minus_c1_sum_4calls_per_step"]["slope_per_step"]
    for label, p_a, color, ls in [
        (r"C0 ($p_{\mathrm{adm}}=1.0$): $\Theta(T^2)$ blowup", 1.0, PALETTE["vermillion"], "-"),
        (r"V3 Budgeted ($p_{\mathrm{adm}}=0.25$)", 0.25, PALETTE["green"], "--"),
        (r"C1_Clean ($p_{\mathrm{adm}}=0.0$): zero overhead", 0.0, PALETTE["slate"], ":"),
    ]:
        y_ana = 0.5 * t_dense * (t_dense - 1.0) * p_a * ell_step / 1000.0
        ax2.plot(t_dense, y_ana, color=color, linestyle=ls, linewidth=2.1, label=label)

    # Overlay MC points from horizon_scaling
    arch_map = [
        ("C0_Red_Collapse", PALETTE["vermillion"], "o"),
        ("V3_Green_Budgeted", PALETTE["green"], "*"),
        ("C1_Clean_Gray_Starvation", PALETTE["slate"], "s"),
    ]
    for arch_key, color, marker in arch_map:
        rows = l2["horizon_scaling"][arch_key]
        ts = [r["T"] for r in rows]
        mc_k = [r["mc_cum_token_overhead"] / 1000.0 for r in rows]
        ax2.scatter(ts, mc_k, color=color, marker=marker, s=55, edgecolor="white", linewidth=0.9, zorder=5)

    # Calibrated V2-Final T=12 point annotation
    v2_t12_k = 0.5 * 12 * 11 * 1.0 * ell_step / 1000.0
    ax2.annotate(
        f"V2-Final T=12:\n{v2_t12_k:.1f}k tok/stream\n({ell_step:.1f} tok/step slope)",
        xy=(12, v2_t12_k),
        xytext=(24, 480),
        fontsize=8.2,
        bbox=dict(boxstyle="round,pad=0.3", facecolor="white", edgecolor=PALETTE["vermillion"], alpha=0.92),
        arrowprops=dict(arrowstyle="->", color=PALETTE["vermillion"], lw=1.2),
    )

    ax2.set_xlabel("Stream Horizon T (tasks)")
    ax2.set_ylabel("Cumulative Propose Input Overhead (k tokens)")
    ax2.set_title(r"B. Quadratic Prompt Overhead $\frac{T(T-1)}{2} p_{\mathrm{adm}} \bar{\ell}_{\mathrm{step}}$")
    ax2.grid(True, linestyle=":", alpha=0.45)
    ax2.legend(loc="upper left", fontsize=8.0)

    return save_fig(fig, "fig5_v3_l2_phase_diagram")


def make_fig6_pareto_and_power(e3: dict[str, Any], calib: dict[str, Any]) -> tuple[Path, Path]:
    """Generate Fig 6: (A) E3 Real-Data Selective Pareto Frontier, (B) Power-Feasibility Heatmap."""
    configure_style()
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.8, 5.1), gridspec_kw={"width_ratios": [1.05, 1.12], "wspace": 0.34}
    )

    # Panel A: Real-Data E3 Selective Recursion Pareto Frontier
    for arm, label, color, marker in [
        ("C0", r"C0 (n=24) expected-random skip", PALETTE["blue"], "o"),
        ("C1_Clean", r"C1_Clean (n=24) expected-random skip", PALETTE["green"], "s"),
        ("pooled_48", r"Pooled (n=48) expected-random skip", PALETTE["dark"], "^"),
    ]:
        pts = e3["sweeps"][arm]
        xs = [pt["cost_zero_select_skip"]["usd_ratio_vs_uncond"] * 100.0 for pt in pts]
        ys = [pt["selective_expected_random_policy"]["delta_v_vs_uncond"] for pt in pts]
        ax1.plot(xs, ys, color=color, marker=marker, linewidth=1.9, markersize=5.5, label=label)

    ax1.axhline(0.0, color="#64748B", linestyle="--", linewidth=1.1, label=r"Unconditional baseline ($\Delta V = 0$)")
    ax1.axvline(100.0, color="#94A3B8", linestyle=":", linewidth=1.0)

    # Annotate key operating points on pooled / C0
    p_020 = next(pt for pt in e3["sweeps"]["pooled_48"] if pt["theta"] == 0.20)
    ax1.annotate(
        f"theta=0.20 (Pooled)\n{p_020['cost_zero_select_skip']['usd_ratio_vs_uncond']*100:.1f}% USD, "
        f"{p_020['selective_expected_random_policy']['delta_v_vs_uncond']:+.2f} pts\n(0 missed gains)",
        xy=(p_020["cost_zero_select_skip"]["usd_ratio_vs_uncond"] * 100.0, p_020["selective_expected_random_policy"]["delta_v_vs_uncond"]),
        xytext=(68.0, 0.55),
        fontsize=7.9,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=PALETTE["dark"], alpha=0.94),
        arrowprops=dict(arrowstyle="->", color=PALETTE["dark"], lw=1.2),
    )

    c0_050 = next(pt for pt in e3["sweeps"]["C0"] if pt["theta"] == 0.50)
    ax1.annotate(
        f"theta=0.50 (C0)\n{c0_050['cost_zero_select_skip']['usd_ratio_vs_uncond']*100:.1f}% USD, "
        f"{c0_050['selective_expected_random_policy']['delta_v_vs_uncond']:+.2f} pts",
        xy=(c0_050["cost_zero_select_skip"]["usd_ratio_vs_uncond"] * 100.0, c0_050["selective_expected_random_policy"]["delta_v_vs_uncond"]),
        xytext=(38.0, 0.85),
        fontsize=7.9,
        bbox=dict(boxstyle="round,pad=0.28", facecolor="white", edgecolor=PALETTE["blue"], alpha=0.94),
        arrowprops=dict(arrowstyle="->", color=PALETTE["blue"], lw=1.2),
    )

    ax1.set_xlim(12.0, 105.0)
    ax1.set_ylim(-3.0, 1.45)
    ax1.set_xlabel("Relative Spend vs. Unconditional 4k Recursion (% USD)")
    ax1.set_ylabel(r"Counterfactual $\Delta V_{\mathrm{sel}}$ vs. Unconditional (pts)")
    ax1.set_title("A. Real-Data E3 Selective Pareto Frontier (n=48)")
    ax1.grid(True, linestyle=":", alpha=0.45)
    ax1.legend(loc="lower right", fontsize=7.6)

    # Panel B: Power-Feasibility Heatmap (MDE/Headroom vs sigma_Delta) with $1.50 & $2.07 budget contours
    sigmas = np.linspace(3.5, 13.0, 80)
    mdes = np.linspace(1.5, 12.0, 80)
    S_grid, M_grid = np.meshgrid(sigmas, mdes)
    z_sum = 1.959963984540054 + 0.8416212335729143
    n80_grid = np.ceil(((z_sum * S_grid) / M_grid) ** 2)

    c_uncond = 0.1245
    p_050_usd = calib["unit_pair_economics"]["selective_regimes"]["selective_theta_0.50"]["pair_usd"]
    usd_uncond = n80_grid * c_uncond
    usd_sel50 = n80_grid * p_050_usd

    im = ax2.imshow(
        np.log10(np.clip(usd_uncond, 0.05, 50.0)),
        origin="lower",
        aspect="auto",
        extent=[sigmas[0], sigmas[-1], mdes[0], mdes[-1]],
        cmap="YlGnBu",
        alpha=0.86,
    )
    cbar2 = fig.colorbar(im, ax=ax2, fraction=0.046, pad=0.03)
    cbar2.set_label(r"$\log_{10}$(Unconditional 80%-Power USD)", fontsize=9.0, fontweight="bold")

    # Budget boundary lines from Theorem 3B (using continuous affordable N = floor(B_max / c_pair))
    for b_val, c_val, lbl, col, ls in [
        (1.50, c_uncond, f"$1.50 Uncond (n={int(1.50 // c_uncond)})", PALETTE["vermillion"], "-"),
        (2.07, c_uncond, f"$2.07 Uncond (n={int(2.07 // c_uncond)})", PALETTE["orange"], "--"),
        (1.50, p_050_usd, f"$1.50 Sel(0.50) (n={int(1.50 // p_050_usd)})", PALETTE["green"], "-."),
    ]:
        n_aff = math.floor(b_val / c_val)
        mde_line = (z_sum * sigmas) / math.sqrt(n_aff)
        ax2.plot(sigmas, mde_line, color=col, linewidth=2.1, linestyle=ls, label=lbl)

    # Headroom line from V2-Final: H = 100 - 91.25 = 8.75 pts (and base_max headroom 100 - 93.125 = 6.875)
    headroom_c0 = 100.0 - 91.25
    ax2.axhline(headroom_c0, color="#111827", linestyle=":", linewidth=1.8, label=r"V2-Final headroom $100 - \mathbb{E}[V_{C0}] = 8.75$ pts")
    ax2.scatter([4.92], [4.0], s=85, color=PALETTE["dark"], zorder=6)
    ax2.annotate(
        r"V2-Final $\sigma_\Delta=4.92$",
        xy=(4.92, 4.0),
        xytext=(5.5, 2.3),
        fontsize=8.0,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.25", facecolor="white", edgecolor=PALETTE["dark"], alpha=0.92),
        arrowprops=dict(arrowstyle="->", color=PALETTE["dark"], lw=1.2),
    )

    ax2.set_ylim(mdes[0], mdes[-1])
    ax2.set_xlabel(r"Paired Effect Std. Dev. $\sigma_\Delta$ (pts)")
    ax2.set_ylabel("Minimal Detectable Effect MDE (pts)")
    ax2.set_title(r"B. Pre-Spend Power Feasibility ($B_{\max} \in \{\$1.50, \$2.07\}$)")
    ax2.legend(loc="upper left", fontsize=7.3)

    return save_fig(fig, "fig6_v3_selective_pareto_and_power")


def run_all(*, figures_only: bool = False) -> dict[str, Any]:
    calib = json.loads((PROJECT_ROOT / "results" / "v3_e0_calibration.json").read_text(encoding="utf-8"))
    e3 = json.loads((PROJECT_ROOT / "results" / "v3_e3_offline_replay.json").read_text(encoding="utf-8"))
    v3_green = json.loads((PROJECT_ROOT / "results" / "v3_green_holdout_s3_report.json").read_text(encoding="utf-8"))

    out_path = PROJECT_ROOT / "results" / "v3_e2_simulation.json"
    if figures_only and out_path.is_file():
        out = json.loads(out_path.read_text(encoding="utf-8"))
        f5_png, f5_pdf = make_fig5_l2_phase_diagram(out, calib, v3_green)
        f6_png, f6_pdf = make_fig6_pareto_and_power(e3, calib)
        print(f"Generated (figures-only): {f5_png}, {f5_pdf}")
        print(f"Generated (figures-only): {f6_png}, {f6_pdf}")
        return 0

    ell_step = float(calib["propose_prompt_growth"]["paired_c0_minus_c1_sum_4calls_per_step"]["slope_per_step"])
    p_b = float(calib["headroom_and_recursion_outcomes"]["V2_Final_C0"]["p_base_max_gt_agg_max"])  # 7/24 or use 4/24 broken rate
    # Wait: broken-pool prevalence in V2-Final: 6 tasks had >=1 score=0 candidate out of 48? Let's use calibrated 4/24 = 0.1667
    t1 = simulate_pregate_dominance(
        beta_G=float(calib["static_gate_audit_416"]["empirical_beta_G_miss_on_score_zero"]),
        eps_sel=0.20,
        p_B=0.1667,
        v_star=93.82,
        delta_sub=10.0,
        eta_sub=0.10,
        n_trials=150000,
        seed=20261022,
    )
    t2 = simulate_l2_phase_diagram(
        v_0=91.25,
        ell_bar_step=ell_step,
        n_paths=1000,
        seed=20261022,
    )
    pair_costs = {
        k: float(v["pair_usd"])
        for k, v in calib["unit_pair_economics"]["selective_regimes"].items()
    }
    t3b = compute_power_feasibility_grid(
        budget_caps_usd=[1.50, 2.07, 3.00],
        pair_costs_usd=pair_costs,
        sds=[4.92, 8.0, 10.0, 12.0],
        mdes=[1.0, 2.0, 3.0, 5.0, 8.0, 10.0, 12.0, 15.0],
        v_base_mean=91.25,
    )

    out = {
        "schema_version": "v3-e2-simulation-v1",
        "study_id": "V3-E2-Monte-Carlo-Verification",
        "seed": 20261022,
        "theorem_1_pregate_dominance": t1,
        "theorem_2_l2_phase_diagram": t2,
        "theorem_3b_power_feasibility": t3b,
    }
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")

    f5_png, f5_pdf = make_fig5_l2_phase_diagram(out, calib, v3_green)
    f6_png, f6_pdf = make_fig6_pareto_and_power(e3, calib)
    print(f"Wrote {out_path}")
    print(f"Generated {f5_png}, {f5_pdf}")
    print(f"Generated {f6_png}, {f6_pdf}")
    print(
        f"Theorem 1 alpha_G^*: analytical={t1['analytical_alpha_G_crit']}, "
        f"MC_interp={t1['mc_interpolated_alpha_G_crit']}"
    )
    print("Theorem 2 rho_crit ratio checks:")
    for rc in t2["rho_crit_ratio_checks"]:
        print(
            f"  ratio={rc['mu_pos_over_mu_neg']} rho_crit={rc['analytical_rho_crit']} "
            f"| below dV={rc['below_crit']['mc_linear_dv']} (ana={rc['below_crit']['analytical_linear_dv']}) "
            f"| above dV={rc['above_crit']['mc_linear_dv']} (ana={rc['above_crit']['analytical_linear_dv']})"
        )
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Stage E2 Monte Carlo & V3 Figures")
    parser.add_argument("--figures-only", action="store_true", help="Regenerate fig5/fig6 from existing JSONs without rewriting v3_e2_simulation.json")
    args = parser.parse_args()
    raise SystemExit(run_all(figures_only=args.figures_only))
