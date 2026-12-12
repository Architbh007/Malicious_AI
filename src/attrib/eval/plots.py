"""Figures for run_all (static PNG; the CSVs in results/ are the table view).

Palette: reference categorical slots 1-4 in fixed order (validated: light mode, all checks
pass; contrast WARN for slots 2-4 -> every line is direct-labelled and a legend is shown).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from attrib.constants import LABELS  # noqa: E402

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # fixed order
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
SPLIT_NAMES = {"dev_oof": "dev (out-of-fold)", "heldout": "held-out"}


def _style(ax: plt.Axes) -> None:
    ax.set_facecolor("#ffffff")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(AXIS)
    ax.tick_params(colors=INK2, labelsize=8, length=0)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def _end_label(ax: plt.Axes, x: np.ndarray, y: np.ndarray, text: str, color: str, dy: float = 0.0) -> None:
    ax.plot([x[-1]], [y[-1]], "o", ms=4, color=color, mec="#ffffff", mew=1.5)
    ax.annotate(text, (x[-1], y[-1] + dy), xytext=(6, 0), textcoords="offset points",
                va="center", fontsize=8, color=INK)


def early_curve_figure(curve: pd.DataFrame, marker_median: float, out: Path) -> Path:
    panels = [("acc_argmax", "Accuracy (top class)"), ("coverage", "Coverage (not abstaining)"),
              ("mean_p_true", "Mean P(true actor type)")]
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.6), sharex=True)
    for ax, (col, title) in zip(axes, panels):
        _style(ax)
        for i, split in enumerate(["dev_oof", "heldout"]):
            d = curve[curve.split == split]
            x, y = d.events_seen.to_numpy(), d[col].to_numpy()
            ax.plot(x, y, color=SERIES[i], lw=2, label=SPLIT_NAMES[split])
            _end_label(ax, x, y, SPLIT_NAMES[split], SERIES[i], dy=(0.03 if i else -0.03))
        ax.axvline(marker_median, color=AXIS, lw=1, ls="--")
        ax.text(marker_median, 1.02, " median earliest-\n detectable marker", fontsize=7, color=INK2,
                va="bottom", transform=ax.get_xaxis_transform())
        ax.set_ylim(0, 1.0)
        ax.set_title(title, fontsize=10, color=INK, loc="left", pad=22)
        ax.set_xlabel("events seen", fontsize=8, color=INK2)
        ax.set_xlim(1, curve.events_seen.max() + 9)
    axes[0].legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower right")
    fig.suptitle("Early detection: D1-D4, Bayesian fusion (scripted simulation data)",
                 fontsize=10, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    p = out / "early_detection_curve.png"
    fig.savefig(p, dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return p


def per_class_figure(fused_held: pd.DataFrame, out: Path) -> Path:
    by_trace = {t: g.set_index("step") for t, g in fused_held.groupby("trace_id")}
    kmax = int(fused_held.n_events.max())
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    _style(ax)
    offsets = {"autonomous": -0.035, "hijacked": 0.035}
    for i, lab in enumerate(LABELS):
        traces = [g for g in by_trace.values() if g.label.iloc[0] == lab]
        ys = [np.mean([g.loc[min(k - 1, len(g) - 1), f"P_{lab}"] for g in traces]) for k in range(1, kmax + 1)]
        x = np.arange(1, kmax + 1)
        ax.plot(x, ys, color=SERIES[i], lw=2, label=lab)
        _end_label(ax, x, np.array(ys), lab, SERIES[i], dy=offsets.get(lab, 0.0))
    ax.axhline(0.25, color=AXIS, lw=1, ls=":")
    ax.text(kmax, 0.22, "chance (uniform prior)", fontsize=7, color=INK2, ha="right")
    ax.set_ylim(0, 1)
    ax.set_xlim(1, kmax + 9)
    ax.set_xlabel("events seen", fontsize=8, color=INK2)
    ax.set_title("Held-out: mean posterior on the TRUE actor type, by type", fontsize=10, color=INK,
                 loc="left", pad=26)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower left", ncol=4,
              bbox_to_anchor=(0, 1.0), borderaxespad=0.2)
    fig.tight_layout()
    p = out / "p_true_by_type_heldout.png"
    fig.savefig(p, dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return p


def reliability_figure(rel: pd.DataFrame, out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(4.6, 4.2))
    _style(ax)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.plot([0, 1], [0, 1], color=AXIS, lw=1, ls="--")
    ax.text(0.30, 0.24, "perfect calibration", fontsize=7, color=INK2, ha="left", rotation=42)
    for i, kind in enumerate(["before temperature", "after temperature"]):
        d = rel[rel.kind == kind]
        ax.plot(d.mean_conf, d.accuracy, color=SERIES[i], lw=2, marker="o", ms=5, mec="#ffffff", mew=1.5, label=kind)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_xlabel("confidence (top posterior)", fontsize=8, color=INK2)
    ax.set_ylabel("accuracy", fontsize=8, color=INK2)
    ax.set_title("Held-out calibration (full trace)", fontsize=10, color=INK, loc="left", pad=24)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2,
              borderaxespad=0.2)
    fig.tight_layout()
    p = out / "calibration_heldout.png"
    fig.savefig(p, dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return p


def accuracy_coverage_figure(acc_cov: pd.DataFrame, tau: float | None, out: Path) -> Path:
    fig, ax = plt.subplots(figsize=(5.2, 4.0))
    _style(ax)
    for i, split in enumerate(["dev_oof", "heldout"]):
        d = acc_cov[acc_cov.split == split].dropna().sort_values("coverage")
        x, y = d.coverage.to_numpy(), d.selective_acc.to_numpy()
        ax.plot(x, y, color=SERIES[i], lw=2, label=SPLIT_NAMES[split])
    ax.set_xlim(0, 1.05)
    ax.set_ylim(0, 1.02)
    ax.set_xlabel("coverage (share of traces given a call)", fontsize=8, color=INK2)
    ax.set_ylabel("accuracy on covered traces", fontsize=8, color=INK2)
    ax.set_title("Abstention trade-off (full trace)", fontsize=10, color=INK, loc="left", pad=24)
    ax.legend(frameon=False, fontsize=8, labelcolor=INK2, loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2,
              borderaxespad=0.2)
    fig.tight_layout()
    p = out / "accuracy_vs_coverage.png"
    fig.savefig(p, dpi=150, facecolor="#ffffff")
    plt.close(fig)
    return p


def plot_all(curve: pd.DataFrame, fused_dev: pd.DataFrame, fused_held: pd.DataFrame, rel: pd.DataFrame,
             acc_cov: pd.DataFrame, out: Path) -> list[Path]:
    marker_median = float(fused_held.groupby("trace_id").marker.first().median()) + 1  # events seen
    return [early_curve_figure(curve, marker_median, out), per_class_figure(fused_held, out),
            reliability_figure(rel, out), accuracy_coverage_figure(acc_cov, None, out)]
