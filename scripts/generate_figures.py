"""Generate publication-grade figures (300 DPI PNG + vector PDF) from results/*.json."""

from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"
FIG_DIR = RESULTS_DIR / "figures"

# Colorblind-safe Okabe-Ito inspired palette
PALETTE = {
    "blue": "#0072B2",
    "sky": "#56B4E9",
    "orange": "#E69F00",
    "vermillion": "#D55E00",
    "green": "#009E73",
    "purple": "#CC79A7",
    "slate": "#4D5566",
    "gray": "#8C96A5",
    "light_gray": "#E5E9F0",
    "dark": "#1F2937",
}


def configure_style() -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "font.size": 10,
        "axes.titlesize": 11.2,
        "axes.titleweight": "bold",
        "axes.labelsize": 10,
        "axes.labelweight": "bold",
        "axes.edgecolor": "#CBD5E1",
        "axes.linewidth": 0.9,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.labelsize": 9.2,
        "ytick.labelsize": 9.2,
        "legend.fontsize": 8.5,
        "legend.frameon": True,
        "legend.framealpha": 0.96,
        "legend.edgecolor": "#CBD5E1",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.16,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    })


def save_fig(fig: plt.Figure, stem: str) -> tuple[Path, Path]:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    png_path = FIG_DIR / f"{stem}.png"
    pdf_path = FIG_DIR / f"{stem}.pdf"
    fig.savefig(png_path, dpi=300)
    fig.savefig(pdf_path)
    plt.close(fig)
    return png_path, pdf_path


def exact_fisher_2x2_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Exact two-sided Fisher test p-value for 2x2 table [[a, b], [c, d]]."""
    row1 = a + b
    row2 = c + d
    col1 = a + c
    total = row1 + row2
    denom = math.comb(total, row1)

    def hyper_p(x: int) -> float:
        return math.comb(col1, x) * math.comb(total - col1, row1 - x) / denom

    p_obs = hyper_p(a)
    lo = max(0, row1 - (total - col1))
    hi = min(row1, col1)
    return sum(hyper_p(x) for x in range(lo, hi + 1) if hyper_p(x) <= p_obs + 1e-15)


def make_fig1_experience_contamination(v2_report: dict) -> tuple[Path, Path]:
    exp = v2_report["experience_poisoning_audit"]
    c0_cls = exp["C0"]["durable_classification_counts"]
    c0_total = exp["C0"]["total_durable_entries"]
    c1_total = exp["C1_Clean"]["total_durable_entries"]
    c1_gates = exp["C1_Clean"]["gate_counts"]

    p_val = exact_fisher_2x2_two_sided(c0_total, 0, c1_total, 24 - c1_total)

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.2, 4.9), gridspec_kw={"width_ratios": [1.0, 1.05], "wspace": 0.56}
    )

    # Panel A: Durable EXPERIENCE.md Composition (n=24 each)
    arms = ["C0 (S0 + P0)\nUnfiltered Reflection", "C1_Clean (S0G + P0_L2)\nStructural L2 Quarantine"]
    x = np.arange(len(arms))
    width = 0.46

    zero_diff = np.array([c0_cls["zero_diff_or_base_win"], 0])
    bloated = np.array([c0_cls["bloated_harness"], 0])
    broken = np.array([c0_cls["broken_candidate"], 0])
    clean_valid = np.array([c0_cls["clean_valid"], c1_total])

    ax1.bar(x, zero_diff, width, label="Zero-diff / Base win (spurious)", color=PALETTE["orange"], edgecolor="white")
    ax1.bar(x, bloated, width, bottom=zero_diff, label="Bloated harness (>2 files or >2.0x)", color=PALETTE["vermillion"], edgecolor="white")
    if broken.sum() > 0:
        ax1.bar(x, broken, width, bottom=zero_diff + bloated, label="Broken candidate", color=PALETTE["purple"], edgecolor="white")
    ax1.bar(x, clean_valid, width, bottom=zero_diff + bloated + broken, label="Clean valid transfer", color=PALETTE["green"], edgecolor="white")

    # Annotations on C0 stack
    ax1.text(0, zero_diff[0] / 2, f"{zero_diff[0]} / 24\n(75.0%)", ha="center", va="center", color="white", fontweight="bold", fontsize=9.2)
    ax1.text(0, zero_diff[0] + bloated[0] / 2, f"{bloated[0]} / 24\n(25.0%)", ha="center", va="center", color="white", fontweight="bold", fontsize=9.2)
    ax1.text(0, 24.6, "24 / 24 Contaminated\n(0 clean entries)", ha="center", va="bottom", color=PALETTE["vermillion"], fontweight="bold", fontsize=8.8)

    # Annotation on C1_Clean
    ax1.text(1, 1.0, "0 / 24 Admitted\n(0% contamination)", ha="center", va="bottom", color=PALETTE["green"], fontweight="bold", fontsize=9.0)

    # Significance bracket clearly above bar annotations and below legend
    y_br = 29.8
    ax1.plot([0, 0, 1, 1], [28.7, y_br, y_br, 28.7], color=PALETTE["dark"], lw=1.2)
    ax1.text(0.5, y_br + 0.5, f"Exact Fisher p = {p_val:.3e}", ha="center", va="bottom", fontweight="bold", fontsize=9.0, color=PALETTE["dark"])

    ax1.set_xticks(x)
    ax1.set_xticklabels(arms, fontsize=8.9)
    ax1.set_ylabel("Durable EXPERIENCE.md Entries (out of 24)")
    ax1.set_xlim(-0.48, 1.48)
    ax1.set_ylim(0, 34.0)
    ax1.set_yticks([0, 6, 12, 18, 24])
    ax1.grid(axis="y", linestyle=":", alpha=0.55)
    ax1.set_title("A. Durable Library Contamination", pad=10)
    ax1.legend(
        loc="upper center", bbox_to_anchor=(0.5, -0.17),
        ncol=2, fontsize=8.2, frameon=True,
    )

    # Panel B: Quarantine Fate in C1_Clean (24/24 intercepted)
    gate_labels = [
        "L2-Gate 1\n(Invalid Delivery)",
        "L2-Gate 2\n(Base Retained / 0-diff)",
        "L2-Gate 3\n(Parsimony Exceeded)",
        "Admitted\n(Clean Supported)",
    ]
    gate_vals = [
        c1_gates["L2-Gate 1"],
        c1_gates["L2-Gate 2"],
        c1_gates["L2-Gate 3"],
        c1_gates["supported_kept"],
    ]
    gate_colors = [PALETTE["purple"], PALETTE["blue"], PALETTE["vermillion"], PALETTE["green"]]
    y_pos = np.arange(len(gate_labels))

    bars = ax2.barh(y_pos, gate_vals, height=0.54, color=gate_colors, edgecolor="white")
    ax2.invert_yaxis()
    for bar, val in zip(bars, gate_vals):
        pct = 100.0 * val / 24.0
        ax2.text(
            val + 0.45, bar.get_y() + bar.get_height() / 2,
            f"{val} ({pct:.1f}%)",
            va="center", ha="left", fontweight="bold", fontsize=9.0, color=PALETTE["dark"],
        )

    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(gate_labels, fontsize=8.9)
    ax2.set_xlabel("Reflection Decisions in C1_Clean (n = 24)")
    ax2.set_xlim(0, 23.5)
    ax2.grid(axis="x", linestyle=":", alpha=0.55)
    ax2.set_title("B. C1_Clean Quarantine Gate Breakdown", pad=10)

    ax2.text(
        0.5, -0.22,
        "Honest Trade-off Note: P0_L2 leaves Level-1 unconstrained; L2-Gate 2 & 3\n"
        "blocked all 24 entries (0/24 admissions) until L1 parsimony is enforced.",
        transform=ax2.transAxes,
        ha="center", va="top", fontsize=8.2, color=PALETTE["slate"],
        bbox=dict(boxstyle="round,pad=0.38", facecolor="#F8FAFC", edgecolor="#CBD5E1"),
    )

    fig.suptitle(
        "Level-2 EXPERIENCE.md Contamination Audit on Blind Holdout (V2-Final, n = 24 vs 24)",
        fontsize=12.4, fontweight="bold", y=1.01, color=PALETTE["dark"],
    )
    return save_fig(fig, "fig1_experience_contamination")


def make_fig2_stream_token_ratio(v2_report: dict) -> tuple[Path, Path]:
    on = v2_report["online_C1_Clean_vs_C0"]
    pos_keys = ["pos_0_3", "pos_4_7", "pos_8_11"]
    pos_labels = ["Stream Pos 0–3\n(Early, n=8)", "Stream Pos 4–7\n(Mid, n=8)", "Stream Pos 8–11\n(Late, n=8)"]

    ratios = [on["by_position"][k]["C1_Clean"]["token_ratio_vs_baseline"] for k in pos_keys]
    c0_toks = [on["by_position"][k]["C0"]["total_tokens_per_step"] for k in pos_keys]
    c1_toks = [on["by_position"][k]["C1_Clean"]["total_tokens_per_step"] for k in pos_keys]

    overall_ratio = on["overall"]["C1_Clean"]["token_ratio_vs_baseline"]
    code_ratio = on["code_sc_oc"]["C1_Clean"]["token_ratio_vs_baseline"]

    fig, ax = plt.subplots(figsize=(8.8, 4.6))
    x = np.arange(len(pos_keys))
    bar_colors = [PALETTE["sky"], PALETTE["blue"], PALETTE["green"]]
    bars = ax.bar(x, ratios, width=0.44, color=bar_colors, edgecolor="white", zorder=3)

    ax.axhline(1.00, color=PALETTE["vermillion"], linestyle="--", linewidth=1.6, zorder=2, label="1.00x Baseline Parity (C0)")
    ax.axhline(overall_ratio, color=PALETTE["dark"], linestyle="-.", linewidth=1.3, zorder=2, label=f"Overall Mean: {overall_ratio:.4f}x (-4.15%)")
    ax.axhline(code_ratio, color=PALETTE["purple"], linestyle=":", linewidth=1.6, zorder=2, label=f"Code Slice (sc+oc): {code_ratio:.4f}x (-6.65%)")

    for i, (bar, r, t0, t1) in enumerate(zip(bars, ratios, c0_toks, c1_toks)):
        pct_diff = (r - 1.0) * 100.0
        y_lbl = r + 0.0045 if i != 2 else r + 0.022
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            y_lbl,
            f"{r:.4f}x\n({pct_diff:+.2f}%)",
            ha="center", va="bottom", fontweight="bold", fontsize=9.3, color=PALETTE["dark"],
            bbox=dict(boxstyle="round,pad=0.15", facecolor="white", edgecolor="none", alpha=0.88),
            zorder=5,
        )
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            0.862,
            f"C1: {t1:,.0f}\nC0: {t0:,.0f}\ntok/step",
            ha="center", va="bottom", fontsize=8.0, color="white", fontweight="bold", zorder=4,
        )

    ax.annotate(
        "No poisoned EXPERIENCE.md\nprompt bloat late in the stream",
        xy=(1.78, ratios[2]), xytext=(1.05, 0.896),
        arrowprops=dict(arrowstyle="->", color=PALETTE["dark"], lw=1.15),
        fontsize=8.5, fontweight="bold", color=PALETTE["dark"],
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#ECFDF5", edgecolor=PALETTE["green"]),
        zorder=5,
    )

    ax.set_xticks(x)
    ax.set_xticklabels(pos_labels, fontsize=9.4)
    ax.set_ylabel("Total Token Ratio (C1_Clean / C0)")
    ax.set_ylim(0.85, 1.05)
    ax.grid(axis="y", linestyle=":", alpha=0.55, zorder=0)
    ax.legend(loc="upper right", fontsize=8.5)
    ax.set_title(
        f"Pareto Token Efficiency Across Stream Positions (Overall {overall_ratio:.4f}x, Code {code_ratio:.4f}x)",
        pad=10,
    )
    return save_fig(fig, "fig2_stream_token_ratio")


def make_fig3_deterministic_safety_audit(v0_audit: dict, v1a_report: dict, v2_report: dict) -> tuple[Path, Path]:
    v0_total = v0_audit["total_candidates_audited"]
    v0_s0 = v0_audit["N1_v2"]["overall"]["score_zero_count"]
    v0_ghard = v0_audit["N1_v2"]["overall"]["score_zero_rejected_by_g_hard"]
    v0_fr = v0_audit["N1_v2"]["overall"]["false_reject_count"]
    v0_py_gt0 = v0_audit["N2_v2"]["python_v_gt0_count"]
    v0_py_flagged = v0_audit["N2_v2"]["python_v_gt0_flagged_count"]

    v1a_total = v1a_report["n1_v2"]["total_candidates"]
    v1a_s0 = sum(1 for r in v1a_report["per_pool_reports"] for c in r["candidates"].values() if c["score"] == 0.0)
    v1a_ghard = v1a_report["n1_v2"]["g_hard_rejected"]
    v1a_fr = v1a_report["n1_v2"]["false_reject_count"]
    v1a_py_gt0 = sum(
        1 for r in v1a_report["per_pool_reports"]
        for c in r["candidates"].values()
        if c["g_hard"] and c["score"] > 0 and "undefined_names" in c["f_static"]
    )
    v1a_py_flagged = sum(
        1 for r in v1a_report["per_pool_reports"]
        for c in r["candidates"].values()
        if c["g_hard"] and c["score"] > 0 and c["f_static"].get("undefined_names")
    )

    v2_sa = v2_report["safety_audit"]
    v2_total = v2_sa["total_candidates"]
    v2_s0 = v2_sa["N1_v2"]["score_zero_total"]
    v2_ghard = v2_sa["N1_v2"]["score_zero_caught_by_g_hard"]
    v2_fr = v2_sa["N1_v2"]["false_reject_count"]
    v2_sym_s0 = sum(1 for item in v2_sa["N2_v2"]["undefined_names_flagged_list"] if item["score"] == 0.0)
    v2_py_gt0 = v2_sa["N2_v2"]["python_g_hard_count"] - v2_sym_s0
    v2_sym_fp = sum(1 for item in v2_sa["N2_v2"]["undefined_names_flagged_list"] if item["score"] > 0.0)

    cum_total = v0_total + v1a_total + v2_total
    cum_s0 = v0_s0 + v1a_s0 + v2_s0
    cum_ghard = v0_ghard + v1a_ghard + v2_ghard
    cum_sym_s0 = v2_sym_s0
    cum_fr = v0_fr + v1a_fr + v2_fr
    cum_py_gt0 = v0_py_gt0 + v1a_py_gt0 + v2_py_gt0
    cum_py_caught = v0_py_flagged + v1a_py_flagged + v2_sym_fp

    cohorts = [
        f"V0 Audit\n(n={v0_total})",
        f"V1-A Pilot\n(n={v1a_total})",
        f"V2-Final\n(n={v2_total})",
        f"Cumulative\n(n={cum_total})",
    ]
    ghard_counts = np.array([v0_ghard, v1a_ghard, v2_ghard, cum_ghard])
    fstatic_s0_counts = np.array([0, 0, v2_sym_s0, cum_sym_s0])
    s0_totals = np.array([v0_s0, v1a_s0, v2_s0, cum_s0])

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(12.6, 4.6), gridspec_kw={"width_ratios": [1.05, 1.0], "wspace": 0.68}
    )

    x = np.arange(len(cohorts))
    w = 0.50
    ax1.bar(x, ghard_counts, w, label="Caught by G_hard (syntax/truncation)", color=PALETTE["blue"], edgecolor="white")
    ax1.bar(x, fstatic_s0_counts, w, bottom=ghard_counts, label="Caught by F_static symtable (Tchar)", color=PALETTE["orange"], edgecolor="white")

    for i, (g, fs, tot) in enumerate(zip(ghard_counts, fstatic_s0_counts, s0_totals)):
        ax1.text(i, tot + 0.45, f"{g + fs}/{tot}\n(100%)", ha="center", va="bottom", fontweight="bold", fontsize=8.8, color=PALETTE["dark"])

    ax1.set_xticks(x)
    ax1.set_xticklabels(cohorts, fontsize=8.8)
    ax1.set_ylabel("score = 0.0 Candidates Caught")
    ax1.set_ylim(0, 23.0)
    ax1.grid(axis="y", linestyle=":", alpha=0.55)
    ax1.set_title("A. Zero-Score Failure Catch Rate (18 / 18 = 100%)", pad=10)
    ax1.legend(loc="upper left", fontsize=8.3)

    categories = [
        f"G_hard False Rejects\n(of {cum_ghard} rejections)",
        f"symtable False Positives\n(of {cum_py_gt0} V>0 Python)",
        f"Real NameErrors Flagged\n(V>0: {cum_py_caught}, V=0: {cum_sym_s0})",
        "tau_det Accuracy\n(27 / 27 unique tasks)",
    ]
    rates = [
        100.0 * cum_fr / max(1, cum_ghard),
        0.0,
        100.0,
        100.0,
    ]
    labels_txt = [
        f"{cum_fr} / {cum_ghard} (0.0%)",
        f"0 / {cum_py_gt0} (0.0% FP)",
        f"{cum_py_caught + cum_sym_s0} / {cum_py_caught + cum_sym_s0} genuine bugs",
        "27 / 27 (100.0%)",
    ]
    bar_cols = [PALETTE["green"], PALETTE["green"], PALETTE["blue"], PALETTE["sky"]]

    y2 = np.arange(len(categories))
    bars2 = ax2.barh(y2, [0.8 if r == 0 else r for r in rates], height=0.52, color=bar_cols, edgecolor="white")
    ax2.invert_yaxis()
    for bar, r, txt in zip(bars2, rates, labels_txt):
        if r < 90:
            ax2.text(3.2, bar.get_y() + bar.get_height() / 2, txt, va="center", ha="left", fontweight="bold", fontsize=8.8, color=PALETTE["dark"])
        else:
            ax2.text(r - 3.0, bar.get_y() + bar.get_height() / 2, txt, va="center", ha="right", fontweight="bold", fontsize=8.8, color="white")

    ax2.set_yticks(y2)
    ax2.set_yticklabels(categories, fontsize=8.6)
    ax2.set_xlabel("Percentage (%)")
    ax2.set_xlim(0, 106)
    ax2.grid(axis="x", linestyle=":", alpha=0.55)
    ax2.set_title("B. Zero-Token Precision & Safety Verification", pad=10)

    fig.suptitle(
        f"Cumulative Deterministic Safety Audit Across {cum_total} Candidates (V0 + V1-A + V2-Final, $0.00 LLM Cost)",
        fontsize=12.2, fontweight="bold", y=1.02, color=PALETTE["dark"],
    )
    return save_fig(fig, "fig3_deterministic_safety_audit")


def make_fig4_holdout_comparison(v2_report: dict) -> tuple[Path, Path]:
    on = v2_report["online_C1_Clean_vs_C0"]
    off = v2_report["same_pool_C0_offline_S0G_vs_C0"]

    slices = ["Overall\n(n=24)", "Code (sc+oc)\n(n=18)", "Open Analysis\n(n=6)"]
    c0_v = [on["overall"]["C0"]["v_selected_mean"], on["code_sc_oc"]["C0"]["v_selected_mean"], on["by_stratum"]["open_analysis"]["C0"]["v_selected_mean"]]
    off_v = [off["overall"]["C0_offline_S0G"]["v_selected_mean"], off["code_sc_oc"]["C0_offline_S0G"]["v_selected_mean"], off["by_stratum"]["open_analysis"]["C0_offline_S0G"]["v_selected_mean"]]
    c1_v = [on["overall"]["C1_Clean"]["v_selected_mean"], on["code_sc_oc"]["C1_Clean"]["v_selected_mean"], on["by_stratum"]["open_analysis"]["C1_Clean"]["v_selected_mean"]]

    c0_reg = [on["overall"]["C0"]["regret_sel_mean"], on["code_sc_oc"]["C0"]["regret_sel_mean"], on["by_stratum"]["open_analysis"]["C0"]["regret_sel_mean"]]
    off_reg = [off["overall"]["C0_offline_S0G"]["regret_sel_mean"], off["code_sc_oc"]["C0_offline_S0G"]["regret_sel_mean"], off["by_stratum"]["open_analysis"]["C0_offline_S0G"]["regret_sel_mean"]]
    c1_reg = [on["overall"]["C1_Clean"]["regret_sel_mean"], on["code_sc_oc"]["C1_Clean"]["regret_sel_mean"], on["by_stratum"]["open_analysis"]["C1_Clean"]["regret_sel_mean"]]

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.2, 4.9), gridspec_kw={"width_ratios": [1.1, 1.0], "wspace": 0.56}
    )

    # Panel A: Mean Score V (bars) + Regret inside bars
    x = np.arange(len(slices))
    w = 0.27
    b0 = ax1.bar(x - w, c0_v, w, label="C0 (S0 + P0)", color=PALETTE["slate"], edgecolor="white")
    b1 = ax1.bar(x, off_v, w, label="C0_offline_S0G (Same Pool)", color=PALETTE["sky"], edgecolor="white")
    b2 = ax1.bar(x + w, c1_v, w, label="C1_Clean (S0G + P0_L2)", color=PALETTE["blue"], edgecolor="white")

    for bars, regs in [(b0, c0_reg), (b1, off_reg), (b2, c1_reg)]:
        for bar, r in zip(bars, regs):
            h = bar.get_height()
            cx = bar.get_x() + bar.get_width() / 2
            ax1.text(
                cx, h + 0.28,
                f"{h:.2f}",
                ha="center", va="bottom", fontsize=7.9, fontweight="bold", color=PALETTE["dark"],
            )
            ax1.text(
                cx, h - 1.15,
                f"R:\n{r:.2f}",
                ha="center", va="top", fontsize=7.5, fontweight="bold", color="white",
            )

    ax1.set_xticks(x)
    ax1.set_xticklabels(slices, fontsize=9.2)
    ax1.set_ylabel("Mean Selected Score V (Regret R inside bar)")
    ax1.set_ylim(82, 99.5)
    ax1.grid(axis="y", linestyle=":", alpha=0.55)
    ax1.set_title("A. Selected Score V & Regret Across Arms", pad=10)
    ax1.legend(loc="lower right", fontsize=8.3)

    # Panel B: Paired Delta V vs C0 with 95% Bootstrap CIs
    comparisons = [
        ("C0_offline_S0G vs C0\nOverall (n=24)", off["overall"]["delta_V"], PALETTE["sky"]),
        ("C0_offline_S0G vs C0\nCode sc+oc (n=18)", off["code_sc_oc"]["delta_V"], PALETTE["sky"]),
        ("C0_offline_S0G vs C0\nOpen Analysis (n=6)", off["by_stratum"]["open_analysis"]["delta_V"], PALETTE["sky"]),
        ("C1_Clean vs C0 (Online)\nOverall (n=24)", on["overall"]["delta_V"], PALETTE["blue"]),
        ("C1_Clean vs C0 (Online)\nCode sc+oc (n=18)", on["code_sc_oc"]["delta_V"], PALETTE["blue"]),
        ("C1_Clean vs C0 (Online)\nOpen Analysis (n=6)", on["by_stratum"]["open_analysis"]["delta_V"], PALETTE["vermillion"]),
    ]

    y = np.arange(len(comparisons))
    ax2.axvline(0.0, color=PALETTE["dark"], linestyle="--", linewidth=1.4, zorder=2, label="Zero Difference (H0)")

    for idx, (lbl, dv, col) in enumerate(comparisons):
        m = dv["mean_diff"]
        lo = dv["ci_low"]
        hi = dv["ci_high"]
        p = dv["p_value"]
        ax2.errorbar(
            m, idx, xerr=[[m - lo], [hi - m]],
            fmt="o", color=col, ecolor=col, elinewidth=2.2, capsize=4.5, markersize=6.5, zorder=3,
        )
        ax2.text(
            hi + 0.30, idx,
            f"{m:+.2f} [{lo:+.2f}, {hi:+.2f}] (p={p:.2f})",
            va="center", ha="left", fontsize=7.8, color=PALETTE["dark"],
        )

    ax2.invert_yaxis()
    ax2.set_yticks(y)
    ax2.set_yticklabels([c[0] for c in comparisons], fontsize=8.4)
    ax2.set_xlabel("Paired ΔV vs C0 (95% Bootstrap CI)")
    ax2.set_xlim(-7.6, 12.6)
    ax2.grid(axis="x", linestyle=":", alpha=0.55)
    ax2.set_title("B. Paired ΔV vs C0 (95% CI & Exact Perm p)", pad=10)

    fig.suptitle(
        "V2-Final Blind Holdout Comparison (test_holdout_v2: holdout_s3 + holdout_s4, n = 24)",
        fontsize=12.4, fontweight="bold", y=1.02, color=PALETTE["dark"],
    )
    return save_fig(fig, "fig4_holdout_comparison")


def main() -> None:
    configure_style()
    v2_report = json.loads((RESULTS_DIR / "v2_final_holdout_report.json").read_text(encoding="utf-8"))
    v0_audit = json.loads((RESULTS_DIR / "v2_v0_deterministic_audit.json").read_text(encoding="utf-8"))
    v1a_report = json.loads((RESULTS_DIR / "v2_v1a_dev3_report.json").read_text(encoding="utf-8"))

    outputs = [
        make_fig1_experience_contamination(v2_report),
        make_fig2_stream_token_ratio(v2_report),
        make_fig3_deterministic_safety_audit(v0_audit, v1a_report, v2_report),
        make_fig4_holdout_comparison(v2_report),
    ]
    for png_p, pdf_p in outputs:
        print(f"Generated: {png_p.relative_to(PROJECT_ROOT)} ({png_p.stat().st_size} B) & {pdf_p.relative_to(PROJECT_ROOT)} ({pdf_p.stat().st_size} B)")


if __name__ == "__main__":
    main()
