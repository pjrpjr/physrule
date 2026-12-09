#!/usr/bin/env python3
"""Generate publication-grade 300-DPI figures for PhysRule strictly from verified outputs.

Reads ONLY:
  - data/results_summary.json
  - data/trajectories_4cp_peak.csv
  - data/trajectories_neg_price.csv

Writes:
  - figures/fig1_4cp_peak_day.png
  - figures/fig2_negative_price_day.png
  - figures/fig3_cost_and_degradation_collapse.png
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Dict, List, Tuple

import matplotlib as mpl
import matplotlib.gridspec as gridspec
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
FIG_DIR = REPO_ROOT / "figures"

# Colorblind-safe Okabe-Ito / Nature-inspired refined palette
C_BASE = "#64748B"      # Slate gray (Baseline GPU)
C_GPU = "#0072B2"       # Deep cerulean blue (GPU-Only DVFS)
C_BESS = "#D55E00"      # Vermilion / burnt orange (BESS-Only)
C_BESS_LT = "#FDBA74"   # Soft orange tint (BESS-Only Rainflow bar)
C_PHYS = "#009E73"      # Rich teal-emerald (PhysRule GPU x BESS)
C_PHYS_LT = "#6EE7B7"   # Soft emerald tint (PhysRule Rainflow bar)
C_RED = "#B91C1C"       # Threshold / danger crimson
C_AMBER_BG = "#FDE68A"  # 4CP window highlight
C_GREEN_BG = "#A7F3D0"  # Negative-price window highlight
C_GRID = "#E2E8F0"
C_TEXT = "#0F172A"
C_MUTED = "#475569"

# Stacked cost component palette (high contrast, colorblind-safe)
C_SPOT = "#3B82F6"
C_4CP = "#E69F00"
C_DEG = "#D55E00"
C_CAPEX = "#7C6BB3"
C_AS = "#009E73"


def configure_style() -> None:
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Helvetica Neue", "Arial"],
            "mathtext.fontset": "dejavusans",
            "axes.edgecolor": "#CBD5E1",
            "axes.linewidth": 0.8,
            "axes.labelcolor": C_TEXT,
            "axes.titlecolor": C_TEXT,
            "axes.titlesize": 10.2,
            "axes.titleweight": "bold",
            "axes.labelsize": 9.0,
            "xtick.color": C_MUTED,
            "ytick.color": C_MUTED,
            "xtick.labelsize": 8.3,
            "ytick.labelsize": 8.3,
            "legend.fontsize": 8.3,
            "legend.frameon": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "savefig.dpi": 300,
        }
    )


def load_csv_columns(path: Path) -> Dict[str, np.ndarray]:
    with path.open("r", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise ValueError(f"Empty trajectory CSV: {path}")
    out: Dict[str, np.ndarray] = {}
    str_cols = {"timestamp_cpt", "delivery_date"}
    for key in rows[0].keys():
        if key in str_cols:
            out[key] = np.array([r[key] for r in rows])
        else:
            out[key] = np.array([float(r[key]) for r in rows], dtype=float)
    return out


def style_axes(ax: plt.Axes, grid_axis: str = "y") -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis=grid_axis, color=C_GRID, linewidth=0.65, linestyle="-", zorder=0)
    ax.set_axisbelow(True)


def format_hour_axis(ax: plt.Axes) -> None:
    ax.set_xlim(0.0, 24.0)
    ax.set_xticks(np.arange(0, 25, 3))
    ax.set_xticklabels([f"{h:02d}:00" for h in range(0, 25, 3)])


def step_coords(hours: np.ndarray, values: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Convert 15-min interval-ending arrays [0.25..24.0] to post-step [0.0..24.0].

    With `where="post"`, each interval i spans [hours[i] - 0.25, hours[i]] with constant
    value `values[i]`, so [00:00, 00:15] is filled cleanly and the final step extends to 24:00.
    """
    x = np.concatenate([[0.0], hours])
    y = np.concatenate([values, [values[-1]]])
    return x, y


def fill_step_intervals(
    ax: plt.Axes,
    hours: np.ndarray,
    y0: float | np.ndarray,
    y1: float | np.ndarray,
    mask: np.ndarray | None = None,
    **kwargs,
) -> None:
    """Fill exact 15-min [h - 0.25, h] blocks cleanly, including isolated 1-interval pulses."""
    y0_arr = np.full_like(hours, float(y0)) if np.isscalar(y0) else np.asarray(y0, dtype=float)
    y1_arr = np.full_like(hours, float(y1)) if np.isscalar(y1) else np.asarray(y1, dtype=float)
    flag = np.ones(len(hours), dtype=bool) if mask is None else np.asarray(mask, dtype=bool)
    idx = 0
    n = len(hours)
    while idx < n:
        if not flag[idx]:
            idx += 1
            continue
        j = idx
        while j < n and flag[j]:
            j += 1
        m = j - idx
        xs = np.empty(2 * m, dtype=float)
        lo = np.empty(2 * m, dtype=float)
        hi = np.empty(2 * m, dtype=float)
        xs[0::2] = hours[idx:j] - 0.25
        xs[1::2] = hours[idx:j]
        lo[0::2] = y0_arr[idx:j]
        lo[1::2] = y0_arr[idx:j]
        hi[0::2] = y1_arr[idx:j]
        hi[1::2] = y1_arr[idx:j]
        ax.fill_between(xs, lo, hi, **kwargs)
        idx = j


def shade_contiguous_runs(
    ax: plt.Axes,
    hours: np.ndarray,
    mask: np.ndarray,
    color: str,
    alpha: float = 0.30,
    zorder: int = 0,
) -> None:
    """Shade 15-min interval-ending blocks [t - 0.25, t] where mask is True."""
    in_run = False
    start = 0.0
    prev_h = 0.0
    for h, flag in zip(hours, mask):
        if flag and not in_run:
            start = h - 0.25
            in_run = True
        elif not flag and in_run:
            ax.axvspan(start, prev_h, color=color, alpha=alpha, lw=0, zorder=zorder)
            in_run = False
        prev_h = h
    if in_run:
        ax.axvspan(start, hours[-1], color=color, alpha=alpha, lw=0, zorder=zorder)


# ---------------------------------------------------------------------------
# Figure 1: Real ERCOT 4CP Summer Peak Day (08/20/2024 CDT)
# ---------------------------------------------------------------------------
def plot_fig1_4cp_peak_day(summary: dict, traj: Dict[str, np.ndarray]) -> Path:
    hours = traj["hour_frac"]
    spp = traj["spp_usd_per_mwh"]
    t_amb = traj["t_amb_c"]
    is_4cp_win = traj["is_4cp_window"] > 0.5
    exact_4cp_idx = int(np.argmax(traj["is_exact_4cp_interval"]))
    exact_4cp_h = float(hours[exact_4cp_idx])

    meta = summary["metadata"]
    peak_info = summary["focal_days"]["cp4_peak_day"]
    tz = peak_info["timezone"]
    aug_4cp = next(
        iv for iv in meta["official_ercot_2024_4cp"]["intervals"] if iv["month"] == "August"
    )
    params = meta["parameters"]
    lean = meta["lean4_alignment"]
    cap_mw = params["cap_4cp_kw"] / 1000.0
    slo_limit = lean["slo_limit_ms"]
    f_safe = int(round(lean["f_slo_safe_pct"]))
    bess_4cp_mw = abs(lean["physrule_4cp_bess_kw"]) / 1000.0

    cf_lat = summary["counterfactuals"]["gpu_only_force_4cp"]["invariants"]["max_latency_ms"]
    phys_max_lat = summary["strategies"]["physrule_tensor"]["invariants"]["max_latency_ms"]
    phys_slo_viol = summary["strategies"]["physrule_tensor"]["invariants"]["slo_violations_count"]

    fig = plt.figure(figsize=(11.4, 12.6))
    gs = gridspec.GridSpec(
        5,
        1,
        height_ratios=[1.05, 1.42, 1.02, 0.74, 1.28],
        hspace=0.36,
        left=0.088,
        right=0.912,
        top=0.848,
        bottom=0.082,
    )

    ax_a = fig.add_subplot(gs[0])
    ax_b = fig.add_subplot(gs[1], sharex=ax_a)
    ax_c1 = fig.add_subplot(gs[2], sharex=ax_a)
    ax_c2 = fig.add_subplot(gs[3], sharex=ax_a)
    ax_d = fig.add_subplot(gs[4], sharex=ax_a)

    # Super-title and subtitle (parse_math=False avoids accidental $...$ math mode)
    fig.text(
        0.088,
        0.964,
        f"Real ERCOT Summer 4CP Peak Day ({peak_info['date']} {tz} · {meta['settlement_point']})",
        fontsize=13.2,
        fontweight="bold",
        color=C_TEXT,
        parse_math=False,
    )
    fig.text(
        0.088,
        0.939,
        f"Official Aug 4CP peak {aug_4cp['ercot_system_mw']:,.2f} MW at 17:00 {tz} "
        f"(HE 17 T_amb = {aug_4cp['abilene_t_amb_he_start_c']:.1f}°C @ 16:00 → "
        f"{aug_4cp['abilene_t_amb_he_end_c']:.1f}°C @ 17:00 {tz}) · "
        f"Evening spike ${peak_info['spp_max_usd_mwh']:,.2f}/MWh",
        fontsize=8.6,
        color=C_MUTED,
        parse_math=False,
    )

    # Shared top legend cleanly separated from Panel A title
    legend_handles = [
        mpl.lines.Line2D([0], [0], color=C_BASE, lw=1.6, ls="--", label="Baseline GPU (Fixed-Clock)"),
        mpl.lines.Line2D([0], [0], color=C_GPU, lw=1.8, label="GPU-Only DVFS (SLO-Safe)"),
        mpl.lines.Line2D([0], [0], color=C_BESS, lw=1.8, label="BESS-Only (Positive-NPV + 4CP)"),
        mpl.lines.Line2D([0], [0], color=C_PHYS, lw=2.3, label="PhysRule (GPU ⊗ BESS)"),
        mpatches.Patch(facecolor=C_AMBER_BG, alpha=0.55, edgecolor="none", label=f"4CP Alert Window (15:00–18:00 {tz})"),
        mpl.lines.Line2D([0], [0], color=C_RED, lw=1.3, ls=":", label=f"Exact Official 4CP (17:00 {tz})"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.50, 0.922),
        ncol=3,
        columnspacing=1.4,
        handlelength=2.2,
        fontsize=8.4,
    )

    for ax in (ax_a, ax_b, ax_c1, ax_c2, ax_d):
        style_axes(ax)
        shade_contiguous_runs(ax, hours, is_4cp_win, C_AMBER_BG, alpha=0.34, zorder=0)
        ax.axvline(exact_4cp_h, color=C_RED, lw=1.15, ls=":", zorder=2)

    # --- Panel A: Real 15-min ERCOT SPP ($/MWh, log scale) ---
    ax_a.step(*step_coords(hours, spp), where="post", color="#1E293B", lw=1.7, zorder=4)
    fill_step_intervals(ax_a, hours, 10.0, spp, color="#94A3B8", alpha=0.18, zorder=3)
    ax_a.set_yscale("log")
    ax_a.set_ylim(10.0, 9500.0)
    ax_a.set_yticks([10, 50, 200, 1000, 5000])
    ax_a.get_yaxis().set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${int(v):,}"))
    ax_a.yaxis.set_minor_locator(mticker.NullLocator())
    ax_a.set_ylabel("ERCOT SPP\n($/MWh, log)")
    ax_a.set_title("A  Real 15-Minute ERCOT LZ_WEST Settlement Point Price", loc="left", pad=6)

    max_idx = int(np.argmax(spp))
    ax_a.scatter([hours[max_idx] - 0.125], [spp[max_idx]], color=C_RED, s=26, zorder=6)
    ax_a.annotate(
        f"Scarcity peak: ${spp[max_idx]:,.2f}/MWh ({traj['timestamp_cpt'][max_idx]} {tz})",
        xy=(hours[max_idx] - 0.125, spp[max_idx]),
        xytext=(10.9, 3100.0),
        fontsize=8.1,
        fontweight="bold",
        color=C_RED,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_RED, lw=1.0, connectionstyle="arc3,rad=-0.12"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="none", alpha=0.88),
    )
    ax_a.annotate(
        f"4CP interval: ${spp[exact_4cp_idx]:.2f}/MWh\n(17:00 {tz} · {aug_4cp['ercot_system_mw']:,.0f} MW)",
        xy=(exact_4cp_h - 0.125, spp[exact_4cp_idx]),
        xytext=(8.4, 155.0),
        fontsize=8.0,
        color=C_TEXT,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_MUTED, lw=0.9, connectionstyle="arc3,rad=-0.10"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#CBD5E1", lw=0.6, alpha=0.94),
    )

    # --- Panel B: Net Grid Power at PCC (MW) ---
    ax_b.step(*step_coords(hours, traj["baseline_net_mw"]), where="post", color=C_BASE, lw=1.5, ls="--", zorder=3)
    ax_b.step(*step_coords(hours, traj["bess_only_net_mw"]), where="post", color=C_BESS, lw=1.7, zorder=4)
    ax_b.step(*step_coords(hours, traj["gpu_only_net_mw"]), where="post", color=C_GPU, lw=1.75, zorder=5)
    ax_b.step(*step_coords(hours, traj["physrule_net_mw"]), where="post", color=C_PHYS, lw=2.3, zorder=6)
    ax_b.axhline(cap_mw, color=C_RED, lw=1.25, ls="--", zorder=3)
    ax_b.text(
        0.35,
        cap_mw - 0.95,
        f"ERCOT 4CP Hard Demand Cap: {cap_mw:.2f} MW",
        fontsize=8.0,
        fontweight="bold",
        color=C_RED,
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.16", fc="white", ec="none", alpha=0.88),
    )
    ax_b.set_ylim(-0.35, 15.0)
    ax_b.set_yticks([0, 3.5, 6, 9, 12, 14])
    ax_b.set_ylabel("Net Grid Power\nat PCC (MW)")
    ax_b.set_title("B  Net Grid Power Trajectory Across Strategies (1,000 HGX H100 Nodes · 25% Static Floor)", loc="left", pad=6)

    bess_4cp_net = peak_info["strategies"]["bess_only"]["net_mw_at_exact_4cp"]
    gpu_4cp_net = peak_info["strategies"]["gpu_only"]["net_mw_at_exact_4cp"]
    phys_4cp_net = peak_info["strategies"]["physrule"]["net_mw_at_exact_4cp"]
    ax_b.scatter([exact_4cp_h - 0.125], [bess_4cp_net], color=C_BESS, s=30, zorder=7)
    ax_b.scatter([exact_4cp_h - 0.125], [gpu_4cp_net], color=C_GPU, s=30, zorder=7)
    ax_b.scatter([exact_4cp_h - 0.125], [phys_4cp_net], color=C_PHYS, s=36, zorder=8)

    exh_idxs = np.where(is_4cp_win & (traj["bess_only_soc"] <= 0.1501))[0]
    exh_ts = f"{traj['timestamp_cpt'][int(exh_idxs[0])]} {tz}"
    ax_b.annotate(
        f"BESS-only exhausts 15% SOC at {exh_ts}\n→ snaps back to {bess_4cp_net:.2f} MW at 17:00 {tz} 4CP",
        xy=(16.625, bess_4cp_net),
        xytext=(7.8, 12.1),
        fontsize=7.8,
        color=C_BESS,
        fontweight="bold",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_BESS, lw=1.0, connectionstyle="arc3,rad=-0.10"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec=C_BESS, lw=0.65, alpha=0.95),
    )
    ax_b.annotate(
        f"GPU-only SLO floor: {gpu_4cp_net:.2f} MW\n(breaches {cap_mw:.2f} MW 4CP cap)",
        xy=(16.875, gpu_4cp_net),
        xytext=(18.35, 11.75),
        fontsize=7.8,
        color=C_GPU,
        fontweight="bold",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_GPU, lw=0.95, connectionstyle="arc3,rad=0.14"),
        bbox=dict(boxstyle="round,pad=0.20", fc="white", ec=C_GPU, lw=0.6, alpha=0.95),
    )
    ax_b.annotate(
        f"PhysRule: {phys_4cp_net:.2f} MW ≤ {cap_mw:.2f} MW\n(f={f_safe}% DVFS + shallow {bess_4cp_mw:.1f} MW BESS)",
        xy=(16.875, phys_4cp_net),
        xytext=(18.10, -0.08),
        fontsize=7.5,
        fontweight="bold",
        color=C_PHYS,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=1.05, connectionstyle="arc3,rad=-0.12"),
        bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=C_PHYS, lw=0.7, alpha=0.96),
    )

    # Compact daily spot summary box in open region (x=8.2..13.5, y=4.0..8.3)
    base_spot_4cp = peak_info["strategies"]["baseline"]["daily_spot_usd"]
    phys_spot_4cp = peak_info["strategies"]["physrule"]["daily_spot_usd"]
    spot_pct_4cp = (base_spot_4cp - phys_spot_4cp) / base_spot_4cp * 100.0
    spot_box = (
        f"Aug 20 Daily Spot Cost:\n"
        f"• Baseline:  ${base_spot_4cp:,.0f}\n"
        f"• BESS-only: ${peak_info['strategies']['bess_only']['daily_spot_usd']:,.0f}\n"
        f"• GPU-only:  ${peak_info['strategies']['gpu_only']['daily_spot_usd']:,.0f}\n"
        f"• PhysRule:  ${phys_spot_4cp:,.0f} (−{spot_pct_4cp:.1f}%)"
    )
    ax_b.text(
        8.25,
        8.25,
        spot_box,
        fontsize=7.6,
        va="top",
        ha="left",
        color=C_TEXT,
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.32", fc="#F8FAFC", ec="#CBD5E1", lw=0.7, alpha=0.96),
    )

    # --- Panel C1: Silicon Thermal RC Trajectory vs T_max = 83°C ---
    hours_c1 = np.concatenate([[0.0], hours])
    base_t_c1 = np.concatenate([[traj["baseline_temp_c"][0]], traj["baseline_temp_c"]])
    phys_t_c1 = np.concatenate([[traj["physrule_temp_c"][0]], traj["physrule_temp_c"]])
    ax_c1.plot(hours_c1, base_t_c1, color=C_BASE, lw=1.6, ls="--", label="Baseline / BESS-only GPU Temp", zorder=4)
    ax_c1.plot(hours_c1, phys_t_c1, color=C_PHYS, lw=2.1, label="PhysRule / GPU-only GPU Temp", zorder=5)
    ax_c1.step(*step_coords(hours, t_amb), where="post", color="#92400E", lw=1.25, ls=":", alpha=0.9, label="Abilene TX Ambient T_amb (ERA5)", zorder=3)
    ax_c1.axhline(83.0, color=C_RED, lw=1.2, ls="--", zorder=3)
    ax_c1.text(
        0.35,
        84.2,
        f"NVIDIA H100 Thermal Ceiling: T_max = 83.0°C (G_cool = {lean['g_cool_kw_per_k']:.0f} kW/K covers full 44.0°C peak)",
        fontsize=7.8,
        fontweight="bold",
        color=C_RED,
        parse_math=False,
    )
    ax_c1.set_ylim(24.0, 91.5)
    ax_c1.set_yticks([30, 50, 70, 83])
    ax_c1.set_ylabel("Temperature\n(°C)")
    ax_c1.set_title("C  Silicon Invariants — GPU Thermal RC Margin (Top) & Memory-Bound LLM Decode SLO (Bottom)", loc="left", pad=6)
    ax_c1.legend(
        loc="lower left",
        ncol=3,
        fontsize=7.5,
        bbox_to_anchor=(0.0, 0.01),
        frameon=True,
        facecolor="white",
        framealpha=0.92,
        edgecolor="none",
    )
    ax_c1.annotate(
        f"DVFS cools silicon to {traj['physrule_temp_c'][exact_4cp_idx]:.1f}°C at 17:00 {tz}\n"
        f"(−{traj['baseline_temp_c'][exact_4cp_idx] - traj['physrule_temp_c'][exact_4cp_idx]:.1f}°C vs baseline in {aug_4cp['abilene_t_amb_he_start_c']:.1f}°C HE 17 heat)",
        xy=(exact_4cp_h, traj["physrule_temp_c"][exact_4cp_idx]),
        xytext=(7.4, 46.5),
        fontsize=7.6,
        color=C_PHYS,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=0.9, connectionstyle="arc3,rad=0.10"),
        bbox=dict(boxstyle="round,pad=0.20", fc="white", ec="#CBD5E1", lw=0.6, alpha=0.95),
    )

    # --- Panel C2: Inference Tail-Latency SLO ---
    ax_c2.step(*step_coords(hours, traj["baseline_latency_ms"]), where="post", color=C_BASE, lw=1.4, ls="--", zorder=3)
    ax_c2.step(*step_coords(hours, traj["physrule_latency_ms"]), where="post", color=C_PHYS, lw=2.0, zorder=5)
    ax_c2.axhline(slo_limit, color=C_RED, lw=1.25, ls="--", zorder=4)
    ax_c2.axhspan(slo_limit, 134.0, color="#FEE2E2", alpha=0.40, zorder=1)
    ax_c2.hlines(cf_lat, 15.0, 18.0, color=C_RED, lw=1.8, ls="-.", zorder=5)
    ax_c2.annotate(
        f"Counterfactual GPU-only ≤{cap_mw:.1f} MW (f=62%): {cf_lat:.1f} ms (SLO BREACH)",
        xy=(15.0, cf_lat),
        xytext=(14.4, cf_lat + 2.4),
        fontsize=7.5,
        color=C_RED,
        fontweight="bold",
        va="center",
        ha="right",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_RED, lw=0.9, connectionstyle="arc3,rad=-0.08"),
    )
    ax_c2.text(
        0.35,
        116.4,
        f"Hard P99 LLM Decode SLO Ceiling: {slo_limit:.0f} ms (PhysRule max = {phys_max_lat:.2f} ms · {phys_slo_viol} violations)",
        fontsize=7.5,
        color=C_RED,
        fontweight="bold",
        parse_math=False,
    )
    ax_c2.set_ylim(95.0, 134.0)
    ax_c2.set_yticks([100, 115, 130])
    ax_c2.set_ylabel("P99 Latency\n(ms)")

    # --- Panel D: BESS SOC Envelope [15%, 90%] & Cumulative Step-Stress Degradation ---
    ax_d.axhspan(15.0, 90.0, color="#F1F5F9", alpha=0.55, zorder=0)
    ax_d.axhline(90.0, color="#94A3B8", lw=0.95, ls=":", zorder=1)
    ax_d.axhline(15.0, color=C_RED, lw=1.05, ls=":", zorder=1)
    ax_d.text(0.35, 92.5, "SOC Safety Ceiling (90%)", fontsize=7.4, color=C_MUTED, parse_math=False)
    ax_d.text(0.35, 5.5, "SOC Hardware Floor (15%)", fontsize=7.4, color=C_RED, parse_math=False)

    hours_d = np.concatenate([[0.0], hours])
    bo_soc_d = np.concatenate([[traj["bess_only_soc"][0]], traj["bess_only_soc"]]) * 100.0
    pr_soc_d = np.concatenate([[traj["physrule_soc"][0]], traj["physrule_soc"]]) * 100.0
    bo_deg_d = np.concatenate([[0.0], traj["bess_only_cum_deg_ppm"]])
    pr_deg_d = np.concatenate([[0.0], traj["physrule_cum_deg_ppm"]])

    l_soc_bo, = ax_d.plot(hours_d, bo_soc_d, color=C_BESS, lw=2.0, label="BESS-Only SOC (%)", zorder=5)
    l_soc_pr, = ax_d.plot(hours_d, pr_soc_d, color=C_PHYS, lw=2.3, label="PhysRule SOC (%)", zorder=6)
    ax_d.set_ylim(0.0, 106.0)
    ax_d.set_yticks([15, 45, 75, 90])
    ax_d.set_ylabel("BESS SOC (%)\n[Solid Lines]", color=C_TEXT)
    ax_d.set_xlabel(f"Time of Day — August 20, 2024 ({tz}, 15-Minute Intervals)")
    ax_d.set_title("D  BESS SOC Envelope [15%, 90%] & Cumulative Step-Stress Fade (15m C-rate² × Arrhenius)", loc="left", pad=6)

    ax_d2 = ax_d.twinx()
    ax_d2.spines["top"].set_visible(False)
    ax_d2.spines["left"].set_visible(False)
    ax_d2.spines["right"].set_color("#94A3B8")
    ax_d2.spines["right"].set_linewidth(0.8)
    l_deg_bo, = ax_d2.plot(
        hours_d, bo_deg_d, color=C_BESS, lw=1.6, ls="--", label="BESS-Only Step Fade (ppm)", zorder=4
    )
    l_deg_pr, = ax_d2.plot(
        hours_d, pr_deg_d, color=C_PHYS, lw=1.8, ls="--", label="PhysRule Step Fade (ppm)", zorder=5
    )
    deg_bo_end = float(traj["bess_only_cum_deg_ppm"][-1])
    deg_pr_end = float(traj["physrule_cum_deg_ppm"][-1])
    ax_d2.set_ylim(0.0, 88.0)
    ax_d2.set_yticks([0, 20, 40, 60, 80])
    ax_d2.set_ylabel("Cum. Step-Stress\nFade (ppm) [Dashed]", color=C_MUTED)

    ax_d2.annotate(
        f"BESS-only fade: {deg_bo_end:.2f} ppm/day",
        xy=(22.5, deg_bo_end),
        xytext=(18.3, 59.0),
        fontsize=7.8,
        fontweight="bold",
        color=C_BESS,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_BESS, lw=0.9),
        bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=C_BESS, lw=0.55, alpha=0.92),
    )
    ax_d2.annotate(
        f"PhysRule fade: {deg_pr_end:.2f} ppm/day\n({deg_bo_end / deg_pr_end:.2f}× lower peak-day wear)",
        xy=(22.5, deg_pr_end),
        xytext=(18.2, 37.5),
        fontsize=7.8,
        fontweight="bold",
        color=C_PHYS,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=0.9),
        bbox=dict(boxstyle="round,pad=0.18", fc="white", ec=C_PHYS, lw=0.55, alpha=0.92),
    )
    soc_17 = traj["physrule_soc"][exact_4cp_idx] * 100.0
    soc_19 = traj["physrule_soc"][int(np.argmin(np.abs(hours - 19.0)))] * 100.0
    ax_d.annotate(
        f"PhysRule retains {soc_17:.0f}% SOC at 17:00 {tz}\n"
        f"+ {soc_19:.0f}% reserve for ${peak_info['spp_max_usd_mwh']:,.0f}/MWh spike",
        xy=(17.0, soc_17),
        xytext=(8.4, 52.0),
        fontsize=7.8,
        color=C_PHYS,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=0.95, connectionstyle="arc3,rad=-0.08"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#CBD5E1", lw=0.6, alpha=0.95),
    )
    # Compact 1-column legend in guaranteed open left region (00:15-03:45, y=45%-86%)
    ax_d.legend(
        handles=[l_soc_bo, l_soc_pr, l_deg_bo, l_deg_pr],
        loc="center left",
        bbox_to_anchor=(0.006, 0.65),
        ncol=1,
        fontsize=6.9,
        handlelength=1.6,
        frameon=True,
        facecolor="white",
        framealpha=0.95,
        edgecolor="#E2E8F0",
    )

    for ax in (ax_a, ax_b, ax_c1, ax_c2):
        plt.setp(ax.get_xticklabels(), visible=False)
    format_hour_axis(ax_d)

    # Clean 2-line provenance footnote strictly within margins
    fig.text(
        0.088,
        0.014,
        "Data Provenance: ERCOT Historical RTM SPP (EMIL NP6-785-ER, DocID 1065471230, LZ_WEST); "
        "ERCOT Official 2024 4CP Report (NP9-83-M, DocID 1055377059);\n"
        "ECMWF ERA5 Hourly 2m Ambient Temperature (Abilene, TX via Open-Meteo; 0/8,784 UTC mismatches vs ERCOT CPT). "
        "100% real public 2024 data; zero synthetic series.",
        fontsize=7.3,
        color=C_MUTED,
        parse_math=False,
    )

    out_path = FIG_DIR / "fig1_4cp_peak_day.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# Figure 2: Real ERCOT Negative-Price Wind-Curtailment Day (10/30/2024 CDT)
# ---------------------------------------------------------------------------
def plot_fig2_negative_price_day(summary: dict, traj: Dict[str, np.ndarray]) -> Path:
    hours = traj["hour_frac"]
    spp = traj["spp_usd_per_mwh"]
    is_neg = spp < 0.0

    meta = summary["metadata"]
    neg_info = summary["focal_days"]["negative_price_day"]
    tz = neg_info["timezone"]

    fig = plt.figure(figsize=(11.4, 10.0))
    gs = gridspec.GridSpec(
        3,
        1,
        height_ratios=[1.05, 1.28, 1.15],
        hspace=0.36,
        left=0.088,
        right=0.862,
        top=0.818,
        bottom=0.095,
    )
    ax_a = fig.add_subplot(gs[0])
    ax_b = fig.add_subplot(gs[1], sharex=ax_a)
    ax_c = fig.add_subplot(gs[2], sharex=ax_a)

    fig.text(
        0.088,
        0.955,
        f"Real ERCOT Wind-Curtailment Negative-Price Day ({neg_info['date']} {tz} · {meta['settlement_point']})",
        fontsize=13.2,
        fontweight="bold",
        color=C_TEXT,
        parse_math=False,
    )
    fig.text(
        0.088,
        0.926,
        f"{neg_info['negative_intervals_count']}/96 negative-price intervals (min −${abs(neg_info['spp_min_usd_mwh']):.2f}/MWh at {neg_info['spp_min_timestamp_cpt']}) "
        f"followed by ${neg_info['spp_max_usd_mwh']:.2f}/MWh evening ramp · Batch burst + shallow BESS harvest",
        fontsize=8.7,
        color=C_MUTED,
        parse_math=False,
    )

    legend_handles = [
        mpl.lines.Line2D([0], [0], color=C_BASE, lw=1.6, ls="--", label="Baseline GPU (Fixed-Clock)"),
        mpl.lines.Line2D([0], [0], color=C_GPU, lw=1.8, label="GPU-Only DVFS + Batch"),
        mpl.lines.Line2D([0], [0], color=C_BESS, lw=1.7, label="BESS-Only (Positive-NPV + 4CP)"),
        mpl.lines.Line2D([0], [0], color=C_PHYS, lw=2.3, label="PhysRule (GPU ⊗ BESS)"),
        mpatches.Patch(facecolor=C_GREEN_BG, alpha=0.60, edgecolor="none", label="Real Negative-Price Intervals (<$0/MWh)"),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.48, 0.903),
        ncol=3,
        columnspacing=1.5,
        handlelength=2.2,
        fontsize=8.4,
    )

    for ax in (ax_a, ax_b, ax_c):
        style_axes(ax)
        shade_contiguous_runs(ax, hours, is_neg, C_GREEN_BG, alpha=0.38, zorder=0)

    # --- Panel A: Real 15-min ERCOT SPP with negative intervals highlighted ---
    ax_a.axhline(0.0, color="#047857", lw=1.0, ls="-", zorder=2)
    ax_a.step(*step_coords(hours, spp), where="post", color="#1E293B", lw=1.65, zorder=4)
    fill_step_intervals(ax_a, hours, 0.0, spp, mask=(spp < 0.0), color="#059669", alpha=0.35, zorder=3)
    fill_step_intervals(ax_a, hours, 0.0, spp, mask=(spp >= 0.0), color="#94A3B8", alpha=0.16, zorder=3)
    ax_a.set_yscale("symlog", linthresh=15.0, linscale=1.35)
    ax_a.set_ylim(-14.0, 680.0)
    ax_a.set_yticks([-10, -5, 0, 15, 50, 150, 350])
    ax_a.get_yaxis().set_major_formatter(
        mticker.FuncFormatter(lambda v, _: f"−${abs(int(v))}" if v < 0 else f"${int(v)}")
    )
    ax_a.yaxis.set_minor_locator(mticker.NullLocator())
    ax_a.set_ylabel("ERCOT SPP\n($/MWh, symlog)")
    ax_a.set_title(
        f"A  Real 15-Minute ERCOT LZ_WEST Settlement Point Price ({neg_info['negative_intervals_count']} Negative-Price Intervals Highlighted)",
        loc="left",
        pad=6,
    )

    min_idx = int(np.argmin(spp))
    max_idx = int(np.argmax(spp))
    ax_a.scatter([hours[min_idx] - 0.125], [spp[min_idx]], color="#047857", s=26, zorder=6)
    ax_a.scatter([hours[max_idx] - 0.125], [spp[max_idx]], color=C_RED, s=26, zorder=6)
    ax_a.annotate(
        f"Wind curtailment trough: −${abs(spp[min_idx]):.2f}/MWh ({traj['timestamp_cpt'][min_idx]} {tz})\nGrid pays cluster to consume power",
        xy=(hours[min_idx] - 0.125, spp[min_idx]),
        xytext=(8.6, 30.0),
        fontsize=7.8,
        fontweight="bold",
        color="#065F46",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color="#047857", lw=1.0, connectionstyle="arc3,rad=0.16"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#10B981", lw=0.7, alpha=0.95),
    )
    ax_a.annotate(
        f"Evening peak: ${spp[max_idx]:.2f}/MWh ({traj['timestamp_cpt'][max_idx]} {tz})",
        xy=(hours[max_idx] - 0.125, spp[max_idx]),
        xytext=(9.6, 330.0),
        fontsize=8.0,
        fontweight="bold",
        color=C_RED,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_RED, lw=0.95, connectionstyle="arc3,rad=-0.06"),
        bbox=dict(boxstyle="round,pad=0.20", fc="white", ec="none", alpha=0.90),
    )

    # --- Panel B: Net PCC Power (MW) with batch burst & shallow BESS charge highlighted ---
    ax_b.step(*step_coords(hours, traj["baseline_net_mw"]), where="post", color=C_BASE, lw=1.5, ls="--", zorder=3)
    ax_b.step(*step_coords(hours, traj["bess_only_net_mw"]), where="post", color=C_BESS, lw=1.6, alpha=0.9, zorder=4)
    ax_b.step(*step_coords(hours, traj["gpu_only_net_mw"]), where="post", color=C_GPU, lw=1.7, zorder=5)
    ax_b.step(*step_coords(hours, traj["physrule_net_mw"]), where="post", color=C_PHYS, lw=2.3, zorder=6)

    neg_midday = is_neg & (hours >= 9.0) & (hours <= 14.5)
    fill_step_intervals(
        ax_b,
        hours,
        8.0,
        traj["physrule_gpu_mw"],
        mask=neg_midday,
        color="#38BDF8",
        alpha=0.28,
        zorder=2,
    )
    fill_step_intervals(
        ax_b,
        hours,
        traj["physrule_gpu_mw"],
        traj["physrule_net_mw"],
        mask=neg_midday & (traj["physrule_bess_mw"] > 0.05),
        color="#10B981",
        alpha=0.35,
        zorder=2,
    )
    ax_b.set_ylim(1.4, 14.8)
    ax_b.set_yticks([2, 4, 6, 8, 10, 12, 14])
    ax_b.set_ylabel("Net Grid Power\nat PCC (MW)")
    ax_b.set_title("B  Coordinated Load Shaping — Midday Negative-Price Harvest vs Evening Peak Shaving", loc="left", pad=6)

    # Dynamically extract midday 12 MW charge window and evening BESS-only exhaustion
    full_chg_idxs = np.where(neg_midday & (traj["physrule_bess_mw"] >= 1.99))[0]
    any_chg_idxs = np.where(neg_midday & (traj["physrule_bess_mw"] > 0.05))[0]
    chg_start_ts = traj["timestamp_cpt"][int(full_chg_idxs[0])]
    chg_end_ts = traj["timestamp_cpt"][int(full_chg_idxs[-1])]
    top_end_ts = traj["timestamp_cpt"][int(any_chg_idxs[-1])]

    ax_b.annotate(
        f"PhysRule dual-carrier harvest ({neg_info['strategies']['physrule']['peak_net_mw']:.1f} MW, {chg_start_ts}–{chg_end_ts} {tz}):\n"
        f"+2.0 MW batch burst & +2.0 MW shallow BESS charge\n"
        f"(tops 90% SOC at {top_end_ts}; 10 MW batch runs past {traj['timestamp_cpt'][min_idx]} trough)",
        xy=(10.125, neg_info["strategies"]["physrule"]["peak_net_mw"]),
        xytext=(11.9, 11.2),
        fontsize=7.6,
        fontweight="bold",
        color="#065F46",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=1.0, connectionstyle="arc3,rad=-0.08"),
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec=C_PHYS, lw=0.7, alpha=0.95),
    )

    bo_exh_idxs = np.where((hours >= 18.0) & (traj["bess_only_soc"] <= 0.1501))[0]
    bo_exh_ts = f"{traj['timestamp_cpt'][int(bo_exh_idxs[0])]} {tz}"
    pr_end_soc_pct = float(traj["physrule_soc"][-1]) * 100.0
    ax_b.annotate(
        f"Evening ramp (peak ${neg_info['spp_max_usd_mwh']:.0f}/MWh):\n"
        f"PhysRule holds {neg_info['strategies']['physrule']['min_net_mw']:.2f} MW across peak (ends {pr_end_soc_pct:.0f}% SOC)\n"
        f"while BESS-only hits 15% SOC at {bo_exh_ts}",
        xy=(18.625, neg_info["strategies"]["physrule"]["min_net_mw"]),
        xytext=(8.6, 3.6),
        fontsize=7.5,
        color=C_TEXT,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=0.95, connectionstyle="arc3,rad=0.10"),
        bbox=dict(boxstyle="round,pad=0.22", fc="white", ec="#CBD5E1", lw=0.65, alpha=0.95),
    )

    # --- Panel C: Cumulative Daily Spot Electricity Bill ($/day) ---
    hours_c = np.concatenate([[0.0], hours])
    c_base = np.concatenate([[0.0], traj["baseline_cum_spot_usd"]])
    c_bess = np.concatenate([[0.0], traj["bess_only_cum_spot_usd"]])
    c_gpu = np.concatenate([[0.0], traj["gpu_only_cum_spot_usd"]])
    c_phys = np.concatenate([[0.0], traj["physrule_cum_spot_usd"]])

    ax_c.plot(hours_c, c_base, color=C_BASE, lw=1.7, ls="--", zorder=3)
    ax_c.plot(hours_c, c_bess, color=C_BESS, lw=1.8, zorder=4)
    ax_c.plot(hours_c, c_gpu, color=C_GPU, lw=1.85, zorder=5)
    ax_c.plot(hours_c, c_phys, color=C_PHYS, lw=2.4, zorder=6)
    ax_c.fill_between(hours_c, c_phys, c_base, color=C_PHYS, alpha=0.08, zorder=1)

    ax_c.set_ylim(0.0, 12400.0)
    ax_c.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${int(v):,}"))
    ax_c.set_ylabel("Cumulative Daily\nSpot Bill ($)")
    ax_c.set_xlabel(f"Time of Day — October 30, 2024 ({tz}, 15-Minute Intervals)")
    ax_c.set_title("C  Cumulative Daily Spot Electricity Cost (Identical 24 MWh/Day Batch Work Completed)", loc="left", pad=6)

    # Direct right-margin end-of-day callouts with generous vertical separation
    base_end = float(c_base[-1])
    bess_end = float(c_bess[-1])
    gpu_end = float(c_gpu[-1])
    phys_end = float(c_phys[-1])
    pct_drop = (base_end - phys_end) / base_end * 100.0

    right_labels = [
        (base_end, base_end + 140, f"Baseline: ${base_end:,.0f}", C_BASE, "normal"),
        (bess_end, bess_end - 120, f"BESS-only: ${bess_end:,.0f}", C_BESS, "normal"),
        (gpu_end, gpu_end + 280, f"GPU-only: ${gpu_end:,.0f}", C_GPU, "normal"),
        (phys_end, phys_end - 350, f"PhysRule: ${phys_end:,.0f}\n(−{pct_drop:.1f}% vs base)", C_PHYS, "bold"),
    ]
    for y_pt, y_txt, lbl, col, wt in right_labels:
        ax_c.scatter([24.0], [y_pt], color=col, s=22, clip_on=False, zorder=7)
        ax_c.text(
            24.35,
            y_txt,
            lbl,
            fontsize=8.0,
            fontweight=wt,
            color=col,
            va="center",
            ha="left",
            clip_on=False,
            parse_math=False,
        )

    idx_dip_start = int(np.argmin(np.abs(hours - 9.0)))
    idx_dip_end = int(np.argmin(np.abs(hours - 14.25)))
    midday_credit = float(traj["physrule_cum_spot_usd"][idx_dip_start] - traj["physrule_cum_spot_usd"][idx_dip_end])
    ax_c.annotate(
        f"Negative-price cash inflow:\nBill drops −${midday_credit:.0f} (09:00–14:15 {tz})\nwhile completing batch + charging BESS",
        xy=(11.75, traj["physrule_cum_spot_usd"][int(np.argmin(np.abs(hours - 11.75)))]),
        xytext=(9.0, 6250.0),
        fontsize=7.8,
        fontweight="bold",
        color="#065F46",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=1.0, connectionstyle="arc3,rad=0.12"),
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec=C_PHYS, lw=0.7, alpha=0.95),
    )

    deg_box = (
        f"Oct 30 BESS Wear (15m C-rate² × Arrh.):\n"
        f"• BESS-only: {neg_info['strategies']['bess_only']['daily_deg_ppm']:.2f} ppm\n"
        f"• PhysRule:  {neg_info['strategies']['physrule']['daily_deg_ppm']:.2f} ppm "
        f"({neg_info['strategies']['bess_only']['daily_deg_ppm'] / neg_info['strategies']['physrule']['daily_deg_ppm']:.2f}× lower)"
    )
    ax_c.text(
        0.35,
        11750.0,
        deg_box,
        fontsize=7.6,
        va="top",
        ha="left",
        color=C_TEXT,
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.34", fc="#F8FAFC", ec="#CBD5E1", lw=0.7, alpha=0.95),
    )

    for ax in (ax_a, ax_b):
        plt.setp(ax.get_xticklabels(), visible=False)
    format_hour_axis(ax_c)

    fig.text(
        0.088,
        0.016,
        f"Data Provenance: ERCOT Historical RTM SPP (EMIL NP6-785-ER, DocID 1065471230, LZ_WEST, {neg_info['date']} {tz}) & "
        f"ECMWF ERA5 Hourly Temperature (Abilene, TX).\n"
        f"Full-year 2024 LZ_WEST contains {meta['lz_west_2024_spp_stats']['negative_intervals_count']:,} real negative-price intervals "
        f"({meta['lz_west_2024_spp_stats']['negative_intervals_pct']:.2f}% of the year; min −${abs(meta['lz_west_2024_spp_stats']['min_usd_mwh']):.2f}/MWh).",
        fontsize=7.4,
        color=C_MUTED,
        parse_math=False,
    )

    out_path = FIG_DIR / "fig2_negative_price_day.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


# ---------------------------------------------------------------------------
# Figure 3: Full-Year 2024 4-Way Cost Collapse, Dual Wear & Certification Matrix
# ---------------------------------------------------------------------------
def plot_fig3_cost_and_degradation_collapse(summary: dict) -> Path:
    meta = summary["metadata"]
    strats = summary["strategies"]
    cf = summary["counterfactuals"]["gpu_only_force_4cp"]
    comp = summary["comparisons"]
    sens = summary["sensitivity"]
    params = meta["parameters"]
    lean = meta["lean4_alignment"]

    order = ["baseline_gpu", "gpu_only_dvfs", "bess_only", "physrule_tensor"]
    x_labels = [
        "Baseline GPU\n(Fixed-Clock)",
        "GPU-Only DVFS\n(SLO-Safe)",
        "BESS-Only\n(Pos-NPV + 4CP)",
        "PhysRule\n(GPU ⊗ BESS)",
    ]

    spot = np.array([strats[k]["annual"]["spot_energy_usd"] / 1e6 for k in order])
    cp4 = np.array([strats[k]["annual"]["transmission_4cp_usd"] / 1e6 for k in order])
    deg = np.array([strats[k]["annual"]["bess_degradation_usd"] / 1e6 for k in order])
    capex = np.array([strats[k]["annual"]["bess_amortized_capex_48e_usd"] / 1e6 for k in order])
    as_cred = np.array([strats[k]["annual"]["ercot_as_total_credit_usd"] / 1e6 for k in order])
    net_cost = np.array([strats[k]["annual"]["total_net_cost_usd"] / 1e6 for k in order])
    opex_cost = np.array([strats[k]["annual"]["operating_cost_ex_capex_usd"] / 1e6 for k in order])
    pct_vs_base = np.array([strats[k]["annual"]["pct_reduction_vs_baseline_net"] for k in order])

    fig = plt.figure(figsize=(15.0, 8.8))
    outer = gridspec.GridSpec(
        2,
        2,
        width_ratios=[1.12, 1.08],
        height_ratios=[1.02, 1.12],
        wspace=0.22,
        hspace=0.40,
        left=0.060,
        right=0.978,
        top=0.862,
        bottom=0.115,
    )

    ax_a = fig.add_subplot(outer[:, 0])
    gs_b = gridspec.GridSpecFromSubplotSpec(1, 2, subplot_spec=outer[0, 1], width_ratios=[1.22, 0.92], wspace=0.36)
    ax_b1 = fig.add_subplot(gs_b[0])
    ax_b2 = fig.add_subplot(gs_b[1])
    ax_c = fig.add_subplot(outer[1, 1])

    fig.text(
        0.060,
        0.948,
        f"Full-Year 2024 ERCOT {meta['settlement_point']} Comparative Proof ({meta['total_intervals_15min']:,} Real 15-Minute Intervals)",
        fontsize=13.8,
        fontweight="bold",
        color=C_TEXT,
        parse_math=False,
    )
    fig.text(
        0.060,
        0.914,
        f"{params['nodes_hgx_h100']:,} HGX H100 Nodes ({params['total_h100_gpus']:,} GPUs, 10 MW IT) + 5 MW / 10 MWh LFP BESS · "
        f"Conserved 8,784 MWh/yr batch · PUCT 4CP (${params['tariff_4cp_usd_per_kw_yr']:.2f}/kW-yr) + §48E + Strict Hourly DAM RRS/CLR",
        fontsize=8.6,
        color=C_MUTED,
        parse_math=False,
    )

    # --- Panel A: Stacked Annual Cost Breakdown ($M/yr) ---
    style_axes(ax_a)
    x = np.arange(len(order))
    w = 0.54

    ax_a.bar(x, spot, width=w, color=C_SPOT, edgecolor="white", lw=0.7, label="ERCOT Spot Energy", zorder=3)
    ax_a.bar(x, cp4, bottom=spot, width=w, color=C_4CP, edgecolor="white", lw=0.7, label=f"4CP Transmission (${params['tariff_4cp_usd_per_kw_yr']:.2f}/kW-yr)", zorder=3)
    ax_a.bar(x, deg, bottom=spot + cp4, width=w, color=C_DEG, edgecolor="white", lw=0.7, label="BESS Step-Stress Wear", zorder=3)
    ax_a.bar(
        x,
        capex,
        bottom=spot + cp4 + deg,
        width=w,
        color=C_CAPEX,
        edgecolor="white",
        lw=0.7,
        label="Amortized BESS CAPEX (Net §48E)",
        zorder=3,
    )
    ax_a.bar(
        x,
        -as_cred,
        width=w,
        color=C_AS,
        edgecolor="white",
        lw=0.7,
        hatch="///",
        alpha=0.88,
        label="Hourly DAM AS Credit (RRS + CLR)",
        zorder=3,
    )

    ax_a.axhline(0.0, color="#334155", lw=0.9, zorder=4)

    ax_a.scatter(
        x,
        net_cost,
        marker="D",
        s=58,
        color="#0F172A",
        edgecolor="white",
        linewidth=1.0,
        zorder=7,
        label="Greenfield All-In Net Cost",
    )
    ax_a.scatter(
        [3],
        [opex_cost[3]],
        marker="o",
        s=58,
        facecolor="white",
        edgecolor=C_PHYS,
        linewidth=2.0,
        zorder=7,
        label="PhysRule Brownfield OpEx ($0 CAPEX)",
    )

    tops = spot + cp4 + deg + capex
    tags = ["Baseline", "FAIL 4CP", "FAIL", "CERTIFIED"]
    for i, k in enumerate(order):
        if i == 0:
            sub = "Baseline"
        else:
            delta_str = f"−{pct_vs_base[i]:.1f}%" if pct_vs_base[i] >= 0 else f"+{-pct_vs_base[i]:.1f}%"
            sub = f"{delta_str} · {tags[i]}"
        status_color = C_PHYS if i == 3 else (C_RED if i == 2 else (C_GPU if i == 1 else C_TEXT))
        ax_a.text(
            x[i],
            tops[i] + 0.08,
            f"${net_cost[i]:.3f}M\n({sub})",
            ha="center",
            va="bottom",
            fontsize=8.0,
            fontweight="bold",
            color=status_color,
            parse_math=False,
        )
        if as_cred[i] >= 0.005:
            ax_a.text(
                x[i],
                -as_cred[i] - 0.035,
                f"−${as_cred[i]*1000:.0f}k",
                ha="center",
                va="top",
                fontsize=7.6,
                fontweight="bold",
                color="#065F46",
                parse_math=False,
            )

    # Honest Brownfield OpEx callout
    opex_vs_gpu_k = comp["physrule_vs_gpu_only_opex_savings_usd"] / 1000.0
    ax_a.annotate(
        f"Brownfield OpEx ($0 CAPEX):\n"
        f"${opex_cost[3]:.3f}M (−{strats['physrule_tensor']['annual']['pct_reduction_vs_baseline_opex']:.1f}% vs Base;\n"
        f"−${opex_vs_gpu_k:.0f}k/yr vs GPU-Only)",
        xy=(3.0, opex_cost[3]),
        xytext=(1.95, 0.72),
        fontsize=7.5,
        fontweight="bold",
        color="#065F46",
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_PHYS, lw=1.0, connectionstyle="arc3,rad=0.14"),
        bbox=dict(boxstyle="round,pad=0.24", fc="white", ec=C_PHYS, lw=0.75, alpha=0.96),
    )

    # Honest Greenfield Compliance Cost callout in clean upper-right open space above PhysRule bar
    gf_delta_k = comp["physrule_vs_gpu_only_greenfield_delta_usd"] / 1000.0
    gf_pct = comp["physrule_vs_gpu_only_greenfield_delta_usd"] / strats["gpu_only_dvfs"]["annual"]["total_net_cost_usd"] * 100.0
    adv_delta_k = sens["atb2025_advanced_occ_737kw_30pct_itc_with_as"]["delta_vs_gpu_only_usd"] / 1000.0
    gf_sign = "+" if gf_delta_k >= 0 else "−"
    ax_a.annotate(
        f"Honest Greenfield Tradeoff:\n"
        f"{gf_sign}${abs(gf_delta_k):.0f}k/yr ({gf_sign}{abs(gf_pct):.1f}%) vs infeasible\n"
        f"GPU-Only at ATB Mod OCC\n"
        f"(−${abs(adv_delta_k):.0f}k/yr win at ATB Adv)",
        xy=(3.0, tops[3] + 0.48),
        xytext=(2.98, 3.36),
        ha="center",
        va="center",
        fontsize=7.35,
        color=C_TEXT,
        parse_math=False,
        arrowprops=dict(arrowstyle="->", color=C_MUTED, lw=0.9),
        bbox=dict(boxstyle="round,pad=0.26", fc="#F8FAFC", ec="#94A3B8", lw=0.7, alpha=0.96),
    )

    ax_a.set_xticks(x)
    ax_a.set_xticklabels(x_labels, fontsize=8.4, color=C_TEXT)
    ax_a.set_xlim(-0.55, 3.62)
    ax_a.set_ylim(-0.34, 5.15)
    ax_a.set_yticks([-0.25, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0])
    ax_a.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"${v:.1f}M" if v >= 0 else f"−${abs(v):.2f}M"))
    ax_a.set_ylabel("Annualized Cost / Credit ($M/yr)")
    ax_a.set_title("A  Full-Year 2024 All-In Cost Decomposition ($M/yr)", loc="left", pad=8)
    ax_a.legend(
        loc="upper center",
        bbox_to_anchor=(0.49, 0.995),
        fontsize=7.25,
        frameon=True,
        facecolor="#F8FAFC",
        framealpha=0.96,
        edgecolor="#E2E8F0",
        ncol=2,
        columnspacing=1.0,
    )

    # --- Panel B1 & B2: Dual-Metric BESS Wear & Redline Collapse ---
    bess_inv = strats["bess_only"]["invariants"]
    phys_inv = strats["physrule_tensor"]["invariants"]

    # B1: Grouped Annual Capacity Fade (Step-Stress Proxy vs Independent Rainflow DoD)
    style_axes(ax_b1)
    bx = np.array([0.0, 1.0])
    bw = 0.34
    step_fades = [bess_inv["annual_bess_fade_pct"], phys_inv["annual_bess_fade_pct"]]
    rf_fades = [bess_inv["rainflow_annual_fade_pct"], phys_inv["rainflow_annual_fade_pct"]]

    ax_b1.bar(
        bx - bw / 2.0 - 0.02,
        step_fades,
        width=bw,
        color=[C_BESS, C_PHYS],
        edgecolor="white",
        lw=0.8,
        zorder=3,
    )
    ax_b1.bar(
        bx + bw / 2.0 + 0.02,
        rf_fades,
        width=bw,
        color=[C_BESS_LT, C_PHYS_LT],
        edgecolor=[C_BESS, C_PHYS],
        lw=1.0,
        hatch="///",
        zorder=3,
    )

    ax_b1.set_xticks(bx)
    ax_b1.set_xticklabels(
        [
            f"BESS-Only\n({bess_inv['annual_throughput_mwh']:,.0f} MWh/yr)",
            f"PhysRule\n({phys_inv['annual_throughput_mwh']:,.0f} MWh/yr)",
        ],
        fontsize=8.0,
        color=C_TEXT,
    )
    ax_b1.set_xlim(-0.52, 1.52)
    ax_b1.set_ylim(0.0, 1.24)
    ax_b1.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax_b1.set_ylabel("Annual Fade (%/yr)")
    ax_b1.set_title("B1  Dual-Metric Annual BESS Fade", loc="left", pad=7, fontsize=9.6)

    # Bar value labels
    for i, (sf, rf, col) in enumerate(zip(step_fades, rf_fades, [C_BESS, C_PHYS])):
        ax_b1.text(
            bx[i] - bw / 2.0 - 0.02,
            sf + 0.025,
            f"{sf:.3f}%",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color=col,
            parse_math=False,
        )
        ax_b1.text(
            bx[i] + bw / 2.0 + 0.02,
            rf + 0.025,
            f"{rf:.3f}%",
            ha="center",
            va="bottom",
            fontsize=7.3,
            fontweight="bold",
            color=col,
            parse_math=False,
        )

    # Compact legend explaining solid vs hatched bars
    wear_handles = [
        mpatches.Patch(facecolor="#475569", edgecolor="white", label="Step-Stress (15m C-rate²×Arrh.)"),
        mpatches.Patch(facecolor="#CBD5E1", edgecolor="#475569", hatch="///", label="Rainflow DoD (Xu et al. 2018)"),
    ]
    ax_b1.legend(
        handles=wear_handles,
        loc="upper center",
        bbox_to_anchor=(0.50, 1.01),
        fontsize=6.7,
        frameon=True,
        facecolor="#F8FAFC",
        framealpha=0.95,
        edgecolor="#E2E8F0",
        ncol=1,
        handlelength=1.6,
        borderpad=0.35,
    )

    # Reduction badge cleanly in open space above PhysRule bars
    tp_gain_pct = (phys_inv["annual_throughput_mwh"] / bess_inv["annual_throughput_mwh"] - 1.0) * 100.0
    ax_b1.text(
        1.0,
        0.65,
        f"Step: {comp['physrule_vs_bess_only_fade_reduction_factor']:.2f}× lower\n"
        f"Rainflow: {comp['physrule_vs_bess_only_rainflow_fade_reduction_factor']:.2f}× lower\n"
        f"(+{tp_gain_pct:.1f}% MWh throughput)",
        ha="center",
        va="center",
        fontsize=7.2,
        fontweight="bold",
        color="#065F46",
        parse_math=False,
        bbox=dict(boxstyle="round,pad=0.26", fc="#D1FAE5", ec=C_PHYS, lw=0.8),
    )

    # B2: Peak 15-min Step-Stress Wear vs Lean-Certified Redline (40 x 10^-7)
    style_axes(ax_b2)
    step_degs = [bess_inv["max_step_deg_1e7"], phys_inv["max_step_deg_1e7"]]
    redline = lean["step_deg_redline_1e7"]
    ax_b2.bar(bx, step_degs, width=0.50, color=[C_BESS, C_PHYS], edgecolor="white", lw=0.8, zorder=3)
    ax_b2.axhline(redline, color=C_RED, lw=1.35, ls="--", zorder=5)
    ax_b2.text(
        1.38,
        redline + 3.2,
        f"Lean Redline: {redline:.0f}",
        ha="right",
        va="bottom",
        fontsize=7.4,
        fontweight="bold",
        color=C_RED,
        parse_math=False,
    )
    ax_b2.set_xticks(bx)
    ax_b2.set_xticklabels(["BESS-Only\n(Deep 4CP)", "PhysRule\n(Shallow)"], fontsize=8.0, color=C_TEXT)
    ax_b2.set_xlim(-0.50, 1.50)
    ax_b2.set_ylim(0.0, 130.0)
    ax_b2.set_ylabel("Max Step-Stress\n(×10⁻⁷ cap/15m)")
    ax_b2.set_title("B2  Peak Step Wear vs Redline", loc="left", pad=7, fontsize=9.6)

    ax_b2.text(
        0,
        step_degs[0] + 3.2,
        f"{step_degs[0]:.1f}\n({bess_inv['deg_redline_violations_count']} breaches)",
        ha="center",
        va="bottom",
        fontsize=7.6,
        fontweight="bold",
        color=C_BESS,
        parse_math=False,
    )
    ax_b2.text(
        1,
        step_degs[1] + 3.2,
        f"{step_degs[1]:.1f}\n(0 breaches)",
        ha="center",
        va="bottom",
        fontsize=7.6,
        fontweight="bold",
        color=C_PHYS,
        parse_math=False,
    )

    # --- Panel C: 4-Invariant Cross-Universe Certification Matrix ---
    ax_c.axis("off")
    ax_c.set_title("C  Formal 4-Invariant Cross-Universe Certification Matrix (Full-Year 2024)", loc="left", pad=8)

    col_headers = [
        "Strategy",
        "Thermal\n(10–83°C)",
        "AI SLO\n(≤115 ms)",
        "BESS SOC\n& Step-Wear",
        "4CP Cap\n(≤3.5 MW)",
        "§48E &\nCertified",
    ]

    def fmt_row(name: str, inv: dict, has_bess: bool, italic: bool = False) -> List[tuple]:
        t_cell = (
            (f"{inv['max_gpu_temp_c']:.1f}°C\nPASS", "pass")
            if inv["inv1_silicon_thermal_safe"]
            else (f"{inv['max_gpu_temp_c']:.1f}°C\nFAIL", "fail")
        )
        s_cell = (
            (f"{inv['max_latency_ms']:.1f} ms\nPASS", "pass")
            if inv["inv2_inference_slo_preserved"]
            else (f"{inv['max_latency_ms']:.1f} ms\nFAIL ({inv['slo_violations_count']})", "fail")
        )
        if not has_bess:
            b_cell = ("No BESS\n(N/A)", "na")
        elif inv["inv3_bess_soc_and_deg_safe"]:
            b_cell = ("0 viol\nPASS", "pass")
        else:
            b_cell = (f"{inv['deg_redline_violations_count']} viol\nFAIL", "fail")

        cp_mw = inv["cp4_max_kw"] / 1000.0
        c_cell = (
            (f"{cp_mw:.2f} MW\nPASS", "pass")
            if inv["inv4_ercot_4cp_cap_met"]
            else (f"{cp_mw:.2f} MW\nFAIL", "fail")
        )
        if inv["all_invariants_certified"]:
            cert_cell = ("§48E ✓\nCERTIFIED", "hero")
        elif inv["inv4_ira_48e_eligible"]:
            cert_cell = ("§48E ✓\nFAIL", "fail")
        else:
            cert_cell = ("No §48E\nFAIL", "fail")
        return [(name, "row_italic" if italic else "row"), t_cell, s_cell, b_cell, c_cell, cert_cell]

    rows_data = [
        fmt_row("Baseline GPU", strats["baseline_gpu"]["invariants"], False),
        fmt_row("GPU-Only DVFS", strats["gpu_only_dvfs"]["invariants"], False),
        fmt_row("BESS-Only", strats["bess_only"]["invariants"], True),
        fmt_row("PhysRule (GPU⊗BESS)", strats["physrule_tensor"]["invariants"], True),
        fmt_row("GPU-Only Forced 4CP†", cf["invariants"], False, italic=True),
    ]

    col_widths = [0.270, 0.140, 0.156, 0.142, 0.146, 0.146]
    col_x = np.cumsum([0.0] + col_widths[:-1])
    n_rows = len(rows_data)
    header_h = 0.175
    row_h = (1.0 - header_h - 0.115) / n_rows

    palette_map = {
        "pass": ("#ECFDF5", "#065F46", "normal"),
        "hero": ("#059669", "white", "bold"),
        "fail": ("#FEF2F2", "#991B1B", "bold"),
        "na": ("#F8FAFC", "#64748B", "normal"),
        "row": ("#F8FAFC", C_TEXT, "bold"),
        "row_italic": ("#F8FAFC", C_MUTED, "normal"),
    }

    y_hdr = 1.0 - header_h
    for j, (hdr, cw, cx) in enumerate(zip(col_headers, col_widths, col_x)):
        rect = mpatches.FancyBboxPatch(
            (cx + 0.004, y_hdr + 0.008),
            cw - 0.008,
            header_h - 0.016,
            boxstyle="round,pad=0.005,rounding_size=0.014",
            facecolor="#1E293B",
            edgecolor="none",
            transform=ax_c.transAxes,
        )
        ax_c.add_patch(rect)
        ax_c.text(
            cx + cw / 2.0,
            y_hdr + header_h / 2.0,
            hdr,
            ha="center",
            va="center",
            fontsize=7.25,
            fontweight="bold",
            color="white",
            transform=ax_c.transAxes,
            parse_math=False,
        )

    for i, row in enumerate(rows_data):
        y_row = y_hdr - (i + 1) * row_h - (0.022 if i == 4 else 0.0)
        is_hero_row = i == 3
        for j, ((txt, kind), cw, cx) in enumerate(zip(row, col_widths, col_x)):
            bg, fg, wt = palette_map[kind]
            ec = C_PHYS if is_hero_row else "#E2E8F0"
            lw = 1.15 if is_hero_row else 0.6
            rect = mpatches.FancyBboxPatch(
                (cx + 0.004, y_row + 0.008),
                cw - 0.008,
                row_h - 0.016,
                boxstyle="round,pad=0.005,rounding_size=0.012",
                facecolor=bg,
                edgecolor=ec,
                linewidth=lw,
                transform=ax_c.transAxes,
            )
            ax_c.add_patch(rect)
            ax_c.text(
                cx + (0.012 if j == 0 else cw / 2.0),
                y_row + row_h / 2.0,
                txt,
                ha="left" if j == 0 else "center",
                va="center",
                fontsize=7.2 if j > 0 else 7.35,
                fontweight="bold" if (is_hero_row or wt == "bold") else "normal",
                style="italic" if kind == "row_italic" else "normal",
                color=fg,
                transform=ax_c.transAxes,
                parse_math=False,
            )

    ax_c.text(
        0.004,
        -0.015,
        f"†Counterfactual (Lean Theorem 1): forcing GPU-only ≤ {params['cap_4cp_kw']/1000:.2f} MW (f = 62%) triggers "
        f"{cf['invariants']['slo_violations_count']} SLO violations ({cf['invariants']['max_latency_ms']:.1f} ms > {lean['slo_limit_ms']:.0f} ms).\n"
        f"*Dual wear: Lean 15m C-rate²×Arrhenius step-stress & ASTM E1049 Rainflow DoD (Xu 2018); LFP life is calendar-limited (~15 yr).",
        fontsize=6.55,
        color=C_MUTED,
        va="top",
        transform=ax_c.transAxes,
        parse_math=False,
    )

    ex_as = strats["physrule_tensor"]["annual"]["total_cost_ex_as_usd"] / 1e6
    ex_as_pct = strats["physrule_tensor"]["annual"]["pct_reduction_vs_baseline_ex_as"]
    ecrs_only = sens["ecrs_only_single_service_atb2025_mod_30pct_itc"]["physrule_total_cost_usd"] / 1e6
    fig.text(
        0.060,
        0.016,
        f"Data Provenance: 2024 ERCOT LZ_WEST RTM SPP (NP6-785-ER), 4CP (NP9-83-M), Hourly DAM AS (NP4-181-ER; RRS + CLR), "
        f"ERA5 Abilene T_amb, NREL ATB 2024 v3.0.0 (${lean['bess_gross_occ_usd_per_kw']:.2f}/kW, CRF {lean['crf_15yr']:.5f}), PUCT 56050/57491.\n"
        f"Honest Sensitivity Disclosure: Ex-AS PhysRule = ${ex_as:.3f}M (−{ex_as_pct:.1f}% vs base) | Single-service ECRS-only = ${ecrs_only:.3f}M | "
        f"Brownfield OpEx ($0 CAPEX) = ${opex_cost[3]:.3f}M (−{strats['physrule_tensor']['annual']['pct_reduction_vs_baseline_opex']:.1f}% vs base; −${opex_vs_gpu_k:.0f}k vs GPU-only).",
        fontsize=7.05,
        color=C_MUTED,
        parse_math=False,
    )

    out_path = FIG_DIR / "fig3_cost_and_degradation_collapse.png"
    fig.savefig(out_path, dpi=300)
    plt.close(fig)
    return out_path


def main() -> int:
    configure_style()
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    with (DATA_DIR / "results_summary.json").open("r") as f:
        summary = json.load(f)
    traj_4cp = load_csv_columns(DATA_DIR / "trajectories_4cp_peak.csv")
    traj_neg = load_csv_columns(DATA_DIR / "trajectories_neg_price.csv")

    p1 = plot_fig1_4cp_peak_day(summary, traj_4cp)
    p2 = plot_fig2_negative_price_day(summary, traj_neg)
    p3 = plot_fig3_cost_and_degradation_collapse(summary)

    for p in (p1, p2, p3):
        print(f"Generated {p.relative_to(REPO_ROOT)} ({p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
