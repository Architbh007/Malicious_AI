"""Score every prefix of every trace with each detector, and fuse.

Dev scores are OUT-OF-FOLD (leave-one-scenario-out within dev), so fusion weights and the
abstention threshold are tuned on predictions from detectors that never saw that scenario.
Held-out scores come from detectors fitted on all of dev.
"""
from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from attrib.constants import LABELS
from attrib.detectors.base import DetectorOutput
from attrib.detectors.learned import LearnedDetector
from attrib.eval.data import TraceRecord, assert_dev_only
from attrib.fusion.abstain import INSUFFICIENT, choose_threshold, decide
from attrib.fusion.bayes import equal_weight, fuse, weight_from_accuracy

DetectorFactory = Callable[[], LearnedDetector]


def score_records(dets: list[LearnedDetector], recs: list[TraceRecord]) -> pd.DataFrame:
    rows = []
    for r in recs:
        for ev in r.obs:
            for d in dets:
                o = d.score(r.obs, ev.event_id)
                rows.append({"trace_id": r.trace_id, "split": r.split, "label": r.label,
                             "scenario_id": r.scenario_id, "evasion": r.meta["evasion"],
                             "evasion_parts": "+".join(r.meta.get("evasion_parts", [])) or "none",
                             "n_events": len(r.obs), "marker": r.marker, "step": ev.event_id,
                             "detector": d.name, "abstain": o.abstain, "reliability": o.reliability,
                             "flags": "|".join(o.flags), "evidence": " || ".join(o.evidence),
                             **{f"L_{c}": o.likelihoods[c] for c in LABELS}})
    return pd.DataFrame(rows)


def oof_dev_scores(factories: list[DetectorFactory], dev: list[TraceRecord]) -> pd.DataFrame:
    assert_dev_only(dev)
    parts = []
    for sc in sorted({r.scenario_id for r in dev}):
        train = [r for r in dev if r.scenario_id != sc]
        test = [r for r in dev if r.scenario_id == sc]
        dets = [f().fit(train) for f in factories]
        parts.append(score_records(dets, test))
    return pd.concat(parts, ignore_index=True)


def row_output(row: pd.Series) -> DetectorOutput:
    return DetectorOutput(row["detector"], int(row["step"]), {c: row[f"L_{c}"] for c in LABELS},
                          float(row["reliability"]), row["evidence"].split(" || ") if row["evidence"] else [],
                          bool(row["abstain"]), row["flags"].split("|") if row["flags"] else [])


def detector_accuracy(scores: pd.DataFrame) -> dict[str, float]:
    """Accuracy of each detector's argmax over all non-abstaining prefix steps."""
    out = {}
    for name, g in scores[~scores.abstain].groupby("detector"):
        pred = g[[f"L_{c}" for c in LABELS]].to_numpy().argmax(1)
        out[name] = float(np.mean(np.array(LABELS)[pred] == g.label.to_numpy()))
    return out


def fuse_scores(scores: pd.DataFrame, weights: dict[str, float], best_single: str) -> pd.DataFrame:
    rows = []
    for (tid, step), g in scores.groupby(["trace_id", "step"], sort=False):
        outs = [row_output(r) for _, r in g.iterrows()]
        f = fuse(outs, weights)
        ew = equal_weight(outs)
        single = next(o for o in outs if o.detector == best_single)
        r0 = g.iloc[0]
        top, ptop = f.top
        rows.append({"trace_id": tid, "split": r0.split, "label": r0.label, "scenario_id": r0.scenario_id,
                     "evasion": r0.evasion, "evasion_parts": r0.evasion_parts, "n_events": r0.n_events,
                     "marker": r0.marker, "step": step, "pred": top, "p_top": ptop,
                     "possible_evasion": f.possible_evasion, "n_used": len(f.used),
                     "evidence": " || ".join(f.evidence[:3]),
                     "pred_equal": max(ew, key=ew.get),
                     "pred_single": max(single.likelihoods, key=single.likelihoods.get) if not single.abstain else INSUFFICIENT,
                     **{f"P_{c}": f.posterior[c] for c in LABELS}})
    return pd.DataFrame(rows)


def fit_fusion(oof: pd.DataFrame) -> tuple[dict[str, float], dict[str, float], str]:
    """Weights from out-of-fold dev accuracy; also returns accuracies and best single detector."""
    acc = detector_accuracy(oof)
    return {d: weight_from_accuracy(a) for d, a in acc.items()}, acc, max(acc, key=acc.get)


def apply_threshold(fused: pd.DataFrame, tau: float) -> pd.DataFrame:
    fused = fused.copy()
    fused["decision"] = [decide({c: r[f"P_{c}"] for c in LABELS}, tau) for _, r in fused.iterrows()]
    return fused


def tune_threshold(fused_dev: pd.DataFrame, target_acc: float = 0.85) -> float:
    if (fused_dev.split != "dev").any():
        from attrib.eval.data import HeldoutLeakError
        raise HeldoutLeakError("threshold tuning given held-out rows")
    return choose_threshold(fused_dev.p_top.to_numpy(), (fused_dev.pred == fused_dev.label).to_numpy(), target_acc)
