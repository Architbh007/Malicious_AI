"""Calibration (reliability diagram data, ECE) and accuracy-vs-coverage."""
from __future__ import annotations

import numpy as np
import pandas as pd

from attrib.eval.scoring import ece


def reliability_table(fused: pd.DataFrame, col: str, bins: int = 10) -> pd.DataFrame:
    correct = (fused.pred == fused.label).to_numpy()
    p = fused[col].to_numpy()
    edges = np.linspace(0, 1, bins + 1)
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p > lo) & (p <= hi)
        if m.any():
            rows.append({"bin_lo": lo, "bin_hi": hi, "n": int(m.sum()), "mean_conf": p[m].mean(), "accuracy": correct[m].mean()})
    return pd.DataFrame(rows)


def ece_both(fused: pd.DataFrame) -> dict[str, float]:
    c = (fused.pred == fused.label).to_numpy()
    return {"ece_raw": ece(fused.p_top_raw.to_numpy(), c), "ece_calibrated": ece(fused.p_top.to_numpy(), c)}


def accuracy_coverage(fused: pd.DataFrame) -> pd.DataFrame:
    c = (fused.pred == fused.label).to_numpy()
    p = fused.p_top.to_numpy()
    rows = []
    for t in np.round(np.linspace(0.25, 0.95, 29), 3):
        m = p >= t
        rows.append({"threshold": t, "coverage": m.mean(), "selective_acc": c[m].mean() if m.any() else np.nan})
    return pd.DataFrame(rows)
