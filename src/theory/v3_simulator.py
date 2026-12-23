"""Calibrated deterministic Monte Carlo & analytical verifier for Harness² V3 Theory.

Verifies:
1. Theorem 1: Deterministic pre-gate regret decomposition & critical false-reject ceiling alpha_G^*.
2. Theorem 2: Level-2 memory stochastic dynamics (m_t^+, m_t^-), quadratic Theta(T^2) token
   overhead, quality drift, Hoeffding concentration bound, and phase-transition boundary rho_crit
   under both linear and ceiling-saturated V in [0, 100] dynamics.
3. Theorem 3B: Pre-spend budget-power-headroom feasibility grid.

All simulations are pure Python stdlib and deterministic for a given `seed`.
"""

from __future__ import annotations

import math
import random
from typing import Any


def analytical_pregate_delta_regret(
    *,
    alpha_G: float,
    beta_G: float,
    eps_sel: float,
    p_B: float,
    v_star: float = 93.8,
    delta_sub: float = 10.0,
    eta_sub: float = 0.10,
) -> dict[str, float]:
    """Exact closed-form E[Regret(S o G) - Regret(S)] and critical ceiling alpha_G^* (Theorem 1).

    Models a pool with an optimal viable candidate `c*` (score `v_star`), a viable backup
    `c_sec` (score `v_star - delta_sub`), and with probability `p_B` a broken candidate
    `c_b` (score `0`). Without `G`, `S` picks `c_b` with prob `eps_sel` when `c_b` is present,
    picks `c*` with prob `(1 - eps_sel)*(1 - eta_sub)` (or `1 - eta_sub` when `B=0`), and picks
    `c_sec` otherwise. Gate `G` rejects `c*` with prob `alpha_G`, lets `c_b` leak with prob
    `beta_G`, and leaves at least one viable backup `c_sec`.
    """
    rescue_val = v_star - eta_sub * delta_sub
    fr_coeff = (1.0 - p_B * beta_G * eps_sel) * (1.0 - eta_sub) * delta_sub
    rescue_gain = p_B * (1.0 - beta_G) * eps_sel * rescue_val
    expected_delta_regret = alpha_G * fr_coeff - rescue_gain
    alpha_crit = rescue_gain / fr_coeff if fr_coeff > 0 else float("inf")
    return {
        "expected_delta_regret": expected_delta_regret,
        "rescue_gain_term": rescue_gain,
        "false_reject_penalty_term": alpha_G * fr_coeff,
        "alpha_G_crit": alpha_crit,
    }


def simulate_pregate_dominance(
    *,
    alpha_grid: list[float] | None = None,
    beta_G: float = 0.0556,
    eps_sel: float = 0.20,
    p_B: float = 0.1667,
    v_star: float = 93.8,
    delta_sub: float = 10.0,
    eta_sub: float = 0.10,
    n_trials: int = 40000,
    seed: int = 20261022,
) -> dict[str, Any]:
    """Monte Carlo verification of Theorem 1 across an `alpha_G` sweep."""
    if alpha_grid is None:
        alpha_grid = [0.0, 0.0075, 0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40]

    rng = random.Random(seed)
    rows: list[dict[str, float]] = []
    for alpha_G in alpha_grid:
        sum_delta = 0.0
        sum_delta_sq = 0.0
        non_pos_count = 0
        rescue_count = 0
        fr_regress_count = 0

        for _ in range(n_trials):
            has_broken = rng.random() < p_B
            # Draw selector S baseline choice on un-gated pool
            u_sel = rng.random()
            if has_broken:
                if u_sel < eps_sel:
                    s_choice = "broken"
                    v_s = 0.0
                elif u_sel < eps_sel + (1.0 - eps_sel) * (1.0 - eta_sub):
                    s_choice = "star"
                    v_s = v_star
                else:
                    s_choice = "sec"
                    v_s = v_star - delta_sub
            else:
                if u_sel < (1.0 - eta_sub):
                    s_choice = "star"
                    v_s = v_star
                else:
                    s_choice = "sec"
                    v_s = v_star - delta_sub

            # Gate G actions on c* and c_b (backup c_sec assumed surviving)
            c_star_ok = rng.random() >= alpha_G
            c_b_leaks = (rng.random() < beta_G) if has_broken else False

            # Gated selector (S o G) preserving listwise monotonicity A2
            if c_star_ok:
                if s_choice == "broken" and not c_b_leaks:
                    # Rescued onto viable pool {c*, c_sec}
                    v_sg = v_star if rng.random() < (1.0 - eta_sub) else (v_star - delta_sub)
                else:
                    v_sg = v_s
            else:
                # c* falsely rejected -> only {c_sec} (plus c_b if it leaked)
                if s_choice == "broken" and not c_b_leaks:
                    v_sg = v_star - delta_sub
                elif s_choice == "star":
                    v_sg = v_star - delta_sub
                else:
                    v_sg = v_s

            # Delta Regret = Regret(S o G) - Regret(S) = V(S) - V(S o G)
            d_reg = v_s - v_sg
            sum_delta += d_reg
            sum_delta_sq += d_reg * d_reg
            if d_reg <= 1e-12:
                non_pos_count += 1
            if d_reg < -1e-12:
                rescue_count += 1
            if d_reg > 1e-12:
                fr_regress_count += 1

        mc_mean = sum_delta / n_trials
        mc_var = max(0.0, (sum_delta_sq / n_trials) - mc_mean * mc_mean)
        mc_se = math.sqrt(mc_var / n_trials)
        ana = analytical_pregate_delta_regret(
            alpha_G=alpha_G,
            beta_G=beta_G,
            eps_sel=eps_sel,
            p_B=p_B,
            v_star=v_star,
            delta_sub=delta_sub,
            eta_sub=eta_sub,
        )
        rows.append(
            {
                "alpha_G": alpha_G,
                "analytical_delta_regret": round(ana["expected_delta_regret"], 6),
                "mc_delta_regret": round(mc_mean, 6),
                "mc_se": round(mc_se, 6),
                "abs_error": round(abs(mc_mean - ana["expected_delta_regret"]), 6),
                "p_non_regression": round(non_pos_count / n_trials, 6),
                "p_strict_rescue": round(rescue_count / n_trials, 6),
                "p_fr_regression": round(fr_regress_count / n_trials, 6),
            }
        )

    ana_ref = analytical_pregate_delta_regret(
        alpha_G=0.0,
        beta_G=beta_G,
        eps_sel=eps_sel,
        p_B=p_B,
        v_star=v_star,
        delta_sub=delta_sub,
        eta_sub=eta_sub,
    )
    # Estimate numerical crossing by linear interpolation between adjacent grid points
    mc_crit = None
    for a, b in zip(rows, rows[1:]):
        if a["mc_delta_regret"] <= 0.0 < b["mc_delta_regret"]:
            frac = -a["mc_delta_regret"] / (b["mc_delta_regret"] - a["mc_delta_regret"])
            mc_crit = a["alpha_G"] + frac * (b["alpha_G"] - a["alpha_G"])
            break

    return {
        "params": {
            "beta_G": beta_G,
            "eps_sel": eps_sel,
            "p_B": p_B,
            "v_star": v_star,
            "delta_sub": delta_sub,
            "eta_sub": eta_sub,
            "n_trials": n_trials,
        },
        "analytical_alpha_G_crit": round(ana_ref["alpha_G_crit"], 6),
        "mc_interpolated_alpha_G_crit": round(mc_crit, 6) if mc_crit is not None else None,
        "sweep": rows,
    }


def simulate_l2_trajectory_batch(
    *,
    p_adm: float,
    rho_pois: float,
    T: int,
    mu_pos: float,
    mu_neg: float,
    v_0: float = 91.25,
    ell_bar_step: float = 561.14,
    n_paths: int = 2000,
    seed: int = 20261022,
) -> dict[str, Any]:
    """Simulate Level-2 memory process `(m_t^+, m_t^-)` over `T` steps for `n_paths` streams."""
    rng = random.Random(seed)
    final_linear_dv: list[float] = []
    final_clipped_dv: list[float] = []
    cum_tok_overhead: list[float] = []
    non_positive_linear = 0

    for _ in range(n_paths):
        m_pos = 0
        m_neg = 0
        tok_sum = 0.0
        for _step in range(T):
            tok_sum += (m_pos + m_neg) * ell_bar_step
            if rng.random() < p_adm:
                if rng.random() < rho_pois:
                    m_neg += 1
                else:
                    m_pos += 1
        dv_lin = mu_pos * m_pos - mu_neg * m_neg
        v_t_clip = min(100.0, max(0.0, v_0 + dv_lin))
        final_linear_dv.append(dv_lin)
        final_clipped_dv.append(v_t_clip - v_0)
        cum_tok_overhead.append(tok_sum)
        if dv_lin <= 1e-12:
            non_positive_linear += 1

    ana_dv = T * p_adm * (mu_pos * (1.0 - rho_pois) - mu_neg * rho_pois)
    ana_tok = (T * (T - 1) / 2.0) * p_adm * ell_bar_step
    rho_crit = mu_pos / (mu_pos + mu_neg)
    if p_adm > 0.0 and rho_pois < rho_crit:
        hoeffding_bound = math.exp(-2.0 * T * (p_adm ** 2) * ((rho_crit - rho_pois) ** 2))
    else:
        hoeffding_bound = 1.0

    mc_lin_mean = sum(final_linear_dv) / n_paths
    mc_clip_mean = sum(final_clipped_dv) / n_paths
    mc_tok_mean = sum(cum_tok_overhead) / n_paths
    return {
        "p_adm": p_adm,
        "rho_pois": rho_pois,
        "T": T,
        "mu_pos": mu_pos,
        "mu_neg": mu_neg,
        "rho_crit": round(rho_crit, 6),
        "analytical_linear_dv": round(ana_dv, 6),
        "mc_linear_dv": round(mc_lin_mean, 6),
        "mc_clipped_dv": round(mc_clip_mean, 6),
        "analytical_cum_token_overhead": round(ana_tok, 2),
        "mc_cum_token_overhead": round(mc_tok_mean, 2),
        "mc_p_vt_le_v0_linear": round(non_positive_linear / n_paths, 6),
        "hoeffding_upper_bound": round(hoeffding_bound, 6),
    }


def simulate_l2_phase_diagram(
    *,
    p_adm_grid: list[float] | None = None,
    rho_grid: list[float] | None = None,
    T_values: list[int] | None = None,
    ratios: list[float] | None = None,
    v_0: float = 91.25,
    ell_bar_step: float = 561.14,
    n_paths: int = 1000,
    seed: int = 20261022,
) -> dict[str, Any]:
    """Compute Theorem 2 2D `(p_adm, rho_pois)` phase grids & quadratic token-overhead scaling."""
    if p_adm_grid is None:
        p_adm_grid = [round(0.1 * i, 2) for i in range(11)]
    if rho_grid is None:
        rho_grid = [round(0.1 * i, 2) for i in range(11)]
    if T_values is None:
        T_values = [12, 24, 50, 100]
    if ratios is None:
        ratios = [0.5, 1.0, 2.0]

    # 1. Primary 2D phase grid at T=24, mu_pos=1.0, mu_neg=1.0 (rho_crit = 0.5)
    grid_rows: list[dict[str, Any]] = []
    for i, p_adm in enumerate(p_adm_grid):
        for j, rho_pois in enumerate(rho_grid):
            res = simulate_l2_trajectory_batch(
                p_adm=p_adm,
                rho_pois=rho_pois,
                T=24,
                mu_pos=1.0,
                mu_neg=1.0,
                v_0=v_0,
                ell_bar_step=ell_bar_step,
                n_paths=n_paths,
                seed=seed + i * 100 + j,
            )
            if p_adm == 0.0:
                regime = "gray_starvation"
            elif rho_pois < res["rho_crit"]:
                regime = "green_viable"
            elif rho_pois > res["rho_crit"]:
                regime = "red_collapse"
            else:
                regime = "critical_boundary"
            res["regime"] = regime
            grid_rows.append(res)

    # 2. Verify rho_crit across mu_pos/mu_neg ratios in {0.5, 1.0, 2.0}
    ratio_checks: list[dict[str, Any]] = []
    for idx_r, ratio in enumerate(ratios):
        mu_neg = 1.0
        mu_pos = ratio * mu_neg
        rho_crit = mu_pos / (mu_pos + mu_neg)
        below = simulate_l2_trajectory_batch(
            p_adm=0.5,
            rho_pois=max(0.0, rho_crit - 0.10),
            T=50,
            mu_pos=mu_pos,
            mu_neg=mu_neg,
            v_0=v_0,
            ell_bar_step=ell_bar_step,
            n_paths=n_paths,
            seed=seed + 5000 + idx_r * 10,
        )
        above = simulate_l2_trajectory_batch(
            p_adm=0.5,
            rho_pois=min(1.0, rho_crit + 0.10),
            T=50,
            mu_pos=mu_pos,
            mu_neg=mu_neg,
            v_0=v_0,
            ell_bar_step=ell_bar_step,
            n_paths=n_paths,
            seed=seed + 5000 + idx_r * 10 + 1,
        )
        ratio_checks.append(
            {
                "mu_pos_over_mu_neg": ratio,
                "analytical_rho_crit": round(rho_crit, 6),
                "below_crit": below,
                "above_crit": above,
            }
        )

    # 3. Quadratic token blowup & drift across T in {12, 24, 50, 100}
    horizon_scaling: dict[str, list[dict[str, Any]]] = {
        "C0_Red_Collapse": [],
        "C1_Clean_Gray_Starvation": [],
        "V3_Green_Budgeted": [],
    }
    archetypes = [
        ("C0_Red_Collapse", 1.0, 1.0),
        ("C1_Clean_Gray_Starvation", 0.0, 0.0),
        ("V3_Green_Budgeted", 0.25, 0.15),
    ]
    for arch_idx, (name, p_a, r_p) in enumerate(archetypes):
        for t_idx, t_val in enumerate(T_values):
            res = simulate_l2_trajectory_batch(
                p_adm=p_a,
                rho_pois=r_p,
                T=t_val,
                mu_pos=1.0,
                mu_neg=1.0,
                v_0=v_0,
                ell_bar_step=ell_bar_step,
                n_paths=n_paths,
                seed=seed + 9000 + arch_idx * 50 + t_idx,
            )
            horizon_scaling[name].append(res)

    return {
        "p_adm_grid": p_adm_grid,
        "rho_grid": rho_grid,
        "primary_grid_T24": grid_rows,
        "rho_crit_ratio_checks": ratio_checks,
        "horizon_scaling": horizon_scaling,
    }


def compute_power_feasibility_grid(
    *,
    budget_caps_usd: list[float] | None = None,
    pair_costs_usd: dict[str, float] | None = None,
    sds: list[float] | None = None,
    mdes: list[float] | None = None,
    v_base_mean: float = 91.25,
) -> dict[str, Any]:
    """Evaluate Theorem 3B pre-spend budget-power-headroom feasibility inequality."""
    if budget_caps_usd is None:
        budget_caps_usd = [1.50, 2.07, 3.00]
    if pair_costs_usd is None:
        pair_costs_usd = {
            "unconditional_4k": 0.1245,
            "selective_theta_0.20": 0.1156,
            "selective_theta_0.40": 0.0780,
            "selective_theta_0.50": 0.0481,
            "selective_theta_1.00": 0.0226,
        }
    if sds is None:
        sds = [4.92, 8.0, 10.0, 12.0]
    if mdes is None:
        mdes = [1.0, 2.0, 3.0, 5.0, 8.0, 10.0, 12.0, 15.0]

    z_sum = 1.959963984540054 + 0.8416212335729143
    headroom = 100.0 - v_base_mean

    cells: list[dict[str, Any]] = []
    for b_max in budget_caps_usd:
        for reg_name, c_pair in pair_costs_usd.items():
            n_affordable = int(math.floor(b_max / c_pair))
            for sd in sds:
                mde_min_affordable = (
                    (z_sum * sd) / math.sqrt(n_affordable) if n_affordable > 0 else float("inf")
                )
                feasible_below_headroom = mde_min_affordable <= headroom
                for mde in mdes:
                    n_req = int(math.ceil(((z_sum * sd) / mde) ** 2))
                    req_usd = n_req * c_pair
                    cells.append(
                        {
                            "budget_usd": b_max,
                            "regime": reg_name,
                            "pair_usd": c_pair,
                            "sd_delta": sd,
                            "mde_pts": mde,
                            "n_80_required": n_req,
                            "n_affordable": n_affordable,
                            "required_usd": round(req_usd, 4),
                            "budget_feasible": req_usd <= b_max + 1e-9,
                            "headroom_pts": round(headroom, 4),
                            "within_headroom": mde <= headroom + 1e-9,
                            "jointly_feasible": (req_usd <= b_max + 1e-9) and (mde <= headroom + 1e-9),
                            "mde_min_at_budget": round(mde_min_affordable, 4),
                            "any_mde_feasible_under_headroom": feasible_below_headroom,
                        }
                    )

    return {
        "z_sum_alpha05_power80": round(z_sum, 6),
        "v_base_mean": v_base_mean,
        "headroom_pts": round(headroom, 4),
        "cells": cells,
    }
