"""Accuracy per detector and for the ensemble under each evasion variant (full trace)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from attrib.constants import LABELS
from attrib.fusion.abstain import INSUFFICIENT

LCOLS = [f"L_{c}" for c in LABELS]


def evasion_table(scores: pd.DataFrame, fused: pd.DataFrame, by_label: bool = False) -> pd.DataFrame:
    keys = ["evasion_parts"] + (["label"] if by_label else [])
    last = scores[scores.step == scores.n_events - 1].copy()
    last["correct"] = np.array(LABELS)[last[LCOLS].to_numpy().argmax(1)] == last.label.to_numpy()
    det = last.pivot_table(index=keys, columns="detector", values="correct", aggfunc="mean")
    f = fused[fused.step == fused.n_events - 1].assign(
        correct=lambda d: d.pred == d.label, covered=lambda d: d.decision != INSUFFICIENT,
        sel=lambda d: (d.decision == d.label))
    g = f.groupby(keys)
    ens = pd.DataFrame({"n": g.size(), "ensemble_acc": g.correct.mean(), "coverage": g.covered.mean(),
                        "selective_acc": g.apply(lambda d: d.sel[d.covered].mean() if d.covered.any() else np.nan,
                                                 include_groups=False)})
    return det.join(ens).reset_index()
