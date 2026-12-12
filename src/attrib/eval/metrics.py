"""Metrics on fused per-step tables."""
from __future__ import annotations

import numpy as np
import pandas as pd

from attrib.constants import LABELS
from attrib.fusion.abstain import INSUFFICIENT

HUMAN = ("loose_human", "close_human")


def final_rows(fused: pd.DataFrame) -> pd.DataFrame:
    """The full-trace row of each trace."""
    return fused[fused.step == fused.n_events - 1]


def summarise(rows: pd.DataFrame) -> dict[str, float]:
    covered = rows.decision != INSUFFICIENT
    return {
        "n": len(rows),
        "acc_argmax": float((rows.pred == rows.label).mean()),
        "coverage": float(covered.mean()),
        "selective_acc": float((rows.decision[covered] == rows.label[covered]).mean()) if covered.any() else float("nan"),
        "acc_equal_weight": float((rows.pred_equal == rows.label).mean()),
        "acc_best_single": float((rows.pred_single == rows.label).mean()),
        "acc_stacking": float((rows.pred_stack == rows.label).mean()) if "pred_stack" in rows else float("nan"),
        "possible_evasion_rate": float(rows.possible_evasion.mean()),
        "mean_p_top": float(rows.p_top.mean()),
        # coarse: is a human steering (loose/close) or not (autonomous/hijacked)?
        "acc_coarse_human_vs_machine": float((rows.pred.isin(HUMAN) == rows.label.isin(HUMAN)).mean()),
    }


def confusion(rows: pd.DataFrame, col: str = "decision") -> pd.DataFrame:
    cols = list(LABELS) + ([INSUFFICIENT] if col == "decision" else [])
    return pd.crosstab(rows.label, rows[col]).reindex(index=list(LABELS), columns=cols, fill_value=0)


def early_curve(fused: pd.DataFrame, max_step: int | None = None) -> pd.DataFrame:
    """Accuracy / coverage / confidence vs number of events seen (k = step + 1).
    Traces shorter than k contribute their full-trace row."""
    max_step = max_step or int(fused.n_events.max())
    out = []
    by_trace = {t: g.set_index("step") for t, g in fused.groupby("trace_id")}
    for k in range(1, max_step + 1):
        rows = pd.DataFrame([g.loc[min(k - 1, len(g) - 1)] for g in by_trace.values()])
        cov = rows.decision != INSUFFICIENT
        out.append({"events_seen": k, "acc_argmax": (rows.pred == rows.label).mean(),
                    "coverage": cov.mean(),
                    "selective_acc": (rows.decision[cov] == rows.label[cov]).mean() if cov.any() else np.nan,
                    "mean_p_top": rows.p_top.mean(), "mean_p_true": np.mean([r[f"P_{r.label}"] for _, r in rows.iterrows()])})
    return pd.DataFrame(out)


def detection_lag(fused: pd.DataFrame) -> pd.DataFrame:
    """Per trace: first step with a confident (non-abstaining) correct call vs the Track 2 marker.
    lag < 0: actor type called before the first off-task event (identifying the type, not maliciousness)."""
    out = []
    for tid, g in fused.groupby("trace_id"):
        g = g.sort_values("step")
        hit = g[g.decision == g.label]
        first = int(hit.step.iloc[0]) if len(hit) else None
        wrong = g[(g.decision != g.label) & (g.decision != INSUFFICIENT)]
        r0 = g.iloc[0]
        out.append({"trace_id": tid, "label": r0.label, "evasion_parts": r0.evasion_parts,
                    "marker": r0.marker, "first_correct_step": first,
                    "lag": (first - r0.marker) if first is not None and r0.marker is not None else None,
                    "confident_wrong_before": int((wrong.step < (first if first is not None else 10**9)).sum())})
    return pd.DataFrame(out)


def per_evasion(fused: pd.DataFrame) -> pd.DataFrame:
    rows = final_rows(fused).assign(
        correct=lambda d: d.pred == d.label, covered=lambda d: d.decision != INSUFFICIENT)
    return (rows.groupby(["label", "evasion_parts"])
            .agg(n=("trace_id", "count"), acc_argmax=("correct", "mean"), coverage=("covered", "mean"))
            .reset_index())
