"""Score every prefix of every trace with each detector; fuse (vectorised); calibrate.

Dev scores are OUT-OF-FOLD (leave-one-scenario-out within dev), so fusion weights, the
temperature, the stacking model and the abstention threshold are all fitted on predictions
from detectors that never saw that scenario. Held-out scores come from detectors fitted on
all of dev; nothing is tuned on held-out (guards raise HeldoutLeakError).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from sklearn.linear_model import LogisticRegression

from attrib.constants import LABELS
from attrib.detectors.learned import LearnedDetector
from attrib.eval.data import HeldoutLeakError, TraceRecord, assert_dev_only
from attrib.fusion.abstain import INSUFFICIENT, choose_threshold
from attrib.fusion.bayes import weight_from_accuracy

DetectorFactory = Callable[[], LearnedDetector]
KEY_COLS = ["trace_id", "split", "label", "scenario_id", "evasion", "evasion_parts", "n_events", "marker", "step"]
LCOLS = [f"L_{c}" for c in LABELS]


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
        parts.append(score_records([f().fit(train) for f in factories], test))
    return pd.concat(parts, ignore_index=True)


@dataclass
class Arrays:
    keys: pd.DataFrame       # one row per (trace, step)
    dets: list[str]
    L: np.ndarray            # [n, D, K] likelihoods
    R: np.ndarray            # [n, D] reliability
    A: np.ndarray            # [n, D] abstain


def to_arrays(scores: pd.DataFrame, dets: list[str]) -> Arrays:
    s = scores[scores.detector.isin(dets)].sort_values(["trace_id", "step", "detector"])
    order = {d: i for i, d in enumerate(dets)}
    keys = s.drop_duplicates(["trace_id", "step"])[KEY_COLS].reset_index(drop=True)
    n, D = len(keys), len(dets)
    idx = s.groupby(["trace_id", "step"], sort=True).ngroup().to_numpy()
    di = s.detector.map(order).to_numpy()
    L = np.full((n, D, len(LABELS)), 1 / len(LABELS))
    R, A = np.zeros((n, D)), np.ones((n, D), bool)
    L[idx, di] = s[LCOLS].to_numpy()
    R[idx, di] = s.reliability.to_numpy()
    A[idx, di] = s.abstain.to_numpy()
    return Arrays(keys, dets, L, R, A)


def fuse_arrays(arr: Arrays, weights: dict[str, float]) -> tuple[np.ndarray, np.ndarray]:
    """Vectorised version of fusion.bayes.fuse (uniform prior). Returns (posterior, conflict)."""
    w = np.array([weights.get(d, 0.0) for d in arr.dets])
    eff = np.where(arr.A, 0.0, arr.R * w)                            # [n, D]
    logp = (eff[:, :, None] * np.log(np.maximum(arr.L, 1e-6))).sum(1)
    top = arr.L.argmax(2)                                            # [n, D]
    ptop = arr.L.max(2)
    confident = (~arr.A) & (eff >= 0.15) & (ptop >= 0.5)
    conflict = np.zeros(len(logp), bool)
    D = len(arr.dets)
    rows = np.arange(len(logp))
    for i in range(D):
        for j in range(i + 1, D):
            both = confident[:, i] & confident[:, j] & (top[:, i] != top[:, j])
            li_on_j = arr.L[rows, i, top[:, j]]
            lj_on_i = arr.L[rows, j, top[:, i]]
            conflict |= both & (li_on_j < 0.15) & (lj_on_i < 0.15)
    logp = np.where(conflict[:, None], 0.5 * logp, logp)
    p = np.exp(logp - logp.max(1, keepdims=True))
    return p / p.sum(1, keepdims=True), conflict


def detector_accuracy(scores: pd.DataFrame) -> dict[str, float]:
    out = {}
    for name, g in scores[~scores.abstain].groupby("detector"):
        pred = np.array(LABELS)[g[LCOLS].to_numpy().argmax(1)]
        out[name] = float(np.mean(pred == g.label.to_numpy()))
    return out


def temperature(p: np.ndarray, T: float) -> np.ndarray:
    z = np.log(np.maximum(p, 1e-12)) / T
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


def fit_temperature(p: np.ndarray, y: np.ndarray) -> float:
    def nll(T: float) -> float:
        q = temperature(p, T)
        return float(-np.mean(np.log(np.maximum(q[np.arange(len(y)), y], 1e-12))))
    return float(minimize_scalar(nll, bounds=(0.05, 20), method="bounded").x)


def ece(p_top: np.ndarray, correct: np.ndarray, bins: int = 10) -> float:
    edges = np.linspace(0, 1, bins + 1)
    e = 0.0
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p_top > lo) & (p_top <= hi)
        if m.any():
            e += m.mean() * abs(p_top[m].mean() - correct[m].mean())
    return float(e)


@dataclass
class Pipeline:
    """Fusion settings fitted on dev OOF; applied unchanged to held-out."""
    dets: list[str]
    weights: dict[str, float]
    dev_acc: dict[str, float]
    T: float
    tau: float
    stack: LogisticRegression
    best_single: str

    @staticmethod
    def fit(oof: pd.DataFrame, dets: list[str], target_acc: float) -> "Pipeline":
        if (oof.split != "dev").any():
            raise HeldoutLeakError("fusion fitting given held-out rows")
        acc = {d: a for d, a in detector_accuracy(oof).items() if d in dets}
        weights = {d: weight_from_accuracy(a) for d, a in acc.items()}
        arr = to_arrays(oof, dets)
        y = arr.keys.label.map(LABELS.index).to_numpy()
        p, _ = fuse_arrays(arr, weights)
        T = fit_temperature(p, y)
        q = temperature(p, T)
        tau = choose_threshold(q.max(1), q.argmax(1) == y, target_acc)
        stack = LogisticRegression(max_iter=3000).fit(stack_features(arr), y)
        return Pipeline(dets, weights, acc, T, tau, stack, max(acc, key=acc.get))

    def apply(self, scores: pd.DataFrame) -> pd.DataFrame:
        arr = to_arrays(scores, self.dets)
        p_raw, conflict = fuse_arrays(arr, self.weights)
        p = temperature(p_raw, self.T)
        out = arr.keys.copy()
        for i, c in enumerate(LABELS):
            out[f"P_{c}"] = p[:, i]
        out["pred"] = np.array(LABELS)[p.argmax(1)]
        out["p_top"] = p.max(1)
        out["p_top_raw"] = p_raw.max(1)
        out["decision"] = np.where(out.p_top >= self.tau, out.pred, INSUFFICIENT)
        out["possible_evasion"] = conflict
        live = ~arr.A
        eq = np.where(live[:, :, None], arr.L, 0).sum(1) / np.maximum(live.sum(1), 1)[:, None]
        eq = np.where(live.any(1)[:, None], eq, 1 / len(LABELS))
        out["pred_equal"] = np.array(LABELS)[eq.argmax(1)]
        bi = self.dets.index(self.best_single)
        out["pred_single"] = np.where(arr.A[:, bi], INSUFFICIENT, np.array(LABELS)[arr.L[:, bi].argmax(1)])
        out["pred_stack"] = np.array(LABELS)[self.stack.predict(stack_features(arr))]
        out["n_used"] = live.sum(1)
        return out


def outputs_to_arrays(outs, dets: list[str]) -> Arrays:
    """One (trace, step) worth of DetectorOutputs -> single-row Arrays (for live scoring)."""
    by = {o.detector: o for o in outs}
    L = np.array([[[by[d].likelihoods[c] for c in LABELS] for d in dets]])
    R = np.array([[by[d].reliability for d in dets]])
    A = np.array([[by[d].abstain for d in dets]])
    return Arrays(pd.DataFrame([{}]), dets, L, R, A)


def posterior_for(pipe: "Pipeline", outs) -> tuple[dict[str, float], str, bool]:
    """Calibrated posterior, decision (or insufficient_evidence) and conflict flag for one step."""
    p, conflict = fuse_arrays(outputs_to_arrays(outs, pipe.dets), pipe.weights)
    q = temperature(p, pipe.T)[0]
    post = {c: float(v) for c, v in zip(LABELS, q)}
    top = max(post, key=post.get)
    return post, (top if post[top] >= pipe.tau else INSUFFICIENT), bool(conflict[0])


def stack_features(arr: Arrays) -> np.ndarray:
    L = np.where(arr.A[:, :, None], 1 / len(LABELS), arr.L)
    return np.concatenate([np.log(np.maximum(L, 1e-6)).reshape(len(L), -1), arr.R * ~arr.A], axis=1)
