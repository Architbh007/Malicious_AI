"""Shared machinery for feature-based detectors (D1, D4).

Per-class likelihood model: multinomial logistic regression on standardised prefix features,
fitted on DEV traces cut at many prefix lengths (so it works on early, partial activity).
Likelihood = P(class | x) / P_train(class), renormalised (removes the training prior so
fusion can apply its own stated prior).
"""
from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from attrib.constants import LABELS
from attrib.detectors.base import Detector, DetectorOutput, ObsEvent, normalise, uniform
from attrib.eval.data import TraceRecord, assert_dev_only

AGENT_ACTIONS = ("tool_call", "agent_msg")


class Features:
    def __init__(self, x: list[float], support: int, evidence: list[str], flags: list[str] | None = None):
        self.x, self.support, self.evidence, self.flags = np.asarray(x, float), support, evidence, flags or []


class LearnedDetector(Detector):
    min_support: int = 3          # below this: abstain with uniform likelihoods
    full_support: int = 10        # reliability ramps up to 1 at this support
    base_reliability: float = 0.7
    cut_every: int = 2
    min_cut: int = 3

    def __init__(self) -> None:
        self.model = None
        self.class_prior = np.full(len(LABELS), 1 / len(LABELS))

    def features(self, prefix: list[ObsEvent]) -> Features:  # pragma: no cover
        raise NotImplementedError

    def fit(self, records: list[TraceRecord]) -> "LearnedDetector":
        assert_dev_only(records)
        X, y = [], []
        for r in records:
            for k in range(self.min_cut, len(r.obs) + 1, self.cut_every):
                f = self.features(r.obs[:k])
                if f.support >= self.min_support:
                    X.append(f.x)
                    y.append(LABELS.index(r.label))
        X, y = np.array(X), np.array(y)
        self.model = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=2000))
        self.model.fit(X, y)
        counts = np.bincount(y, minlength=len(LABELS)).astype(float)
        self.class_prior = counts / counts.sum()
        return self

    def _score(self, prefix: list[ObsEvent]) -> DetectorOutput:
        f = self.features(prefix)
        if self.model is None or f.support < self.min_support:
            return DetectorOutput(self.name, -1, uniform(), 0.0,
                                  [f"too little data (support {f.support} < {self.min_support})"],
                                  abstain=True, flags=f.flags)
        p = np.zeros(len(LABELS))
        p[self.model.classes_] = self.model.predict_proba(f.x.reshape(1, -1))[0]
        lik = normalise(p / np.maximum(self.class_prior, 1e-6))
        rel = self.base_reliability * min(1.0, f.support / self.full_support)
        if "suspect_injected_delay" in f.flags:
            rel *= 0.5
        return DetectorOutput(self.name, -1, lik, round(rel, 3), f.evidence, abstain=False, flags=f.flags)


def gaps(prefix: list[ObsEvent]) -> list[float]:
    return [b.t - a.t for a, b in zip(prefix, prefix[1:])]


def cv(v: list[float]) -> float:
    return float(np.std(v) / np.mean(v)) if len(v) > 1 and np.mean(v) > 0 else 0.0
