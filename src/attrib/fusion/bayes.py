"""Bayesian evidence fusion (primary) and simple baselines.

posterior(c) ∝ prior(c) * Π_d L_d(c) ** (w_d * r_d)
  w_d : per-detector weight from OUT-OF-FOLD dev accuracy, w = clip((acc - 1/K) / (1 - 1/K), 0.05, 1)
  r_d : reliability the detector reports for this step (data sufficiency, evasion flags)
Prior: uniform over the four actor types (stated assumption; no base rates are known).

Note on "accumulation": each detector output already summarises the whole prefix up to the
step, so outputs are combined across DETECTORS at each step, not multiplied across steps
(that would count the same evidence repeatedly).

Conflict: two confident detectors (top prob >= 0.5, effective weight >= 0.15) whose top
classes differ and each gives < 0.15 to the other's top class -> possible_evasion = True and
the posterior is flattened (power 0.5) to widen uncertainty.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from attrib.constants import LABELS
from attrib.detectors.base import DetectorOutput

K = len(LABELS)
UNIFORM_PRIOR = {c: 1 / K for c in LABELS}


@dataclass
class Fused:
    posterior: dict[str, float]
    possible_evasion: bool
    used: list[str]
    evidence: list[str] = field(default_factory=list)

    @property
    def top(self) -> tuple[str, float]:
        c = max(self.posterior, key=self.posterior.get)
        return c, self.posterior[c]


def weight_from_accuracy(acc: float) -> float:
    return float(np.clip((acc - 1 / K) / (1 - 1 / K), 0.05, 1.0))


def _vec(d: dict[str, float]) -> np.ndarray:
    return np.array([d[c] for c in LABELS])


def detect_conflict(outs: list[DetectorOutput], weights: dict[str, float]) -> bool:
    conf = [o for o in outs if not o.abstain and weights.get(o.detector, 0) * o.reliability >= 0.15
            and max(o.likelihoods.values()) >= 0.5]
    for i, a in enumerate(conf):
        for b in conf[i + 1:]:
            ta, tb = max(a.likelihoods, key=a.likelihoods.get), max(b.likelihoods, key=b.likelihoods.get)
            if ta != tb and a.likelihoods[tb] < 0.15 and b.likelihoods[ta] < 0.15:
                return True
    return False


def fuse(outs: list[DetectorOutput], weights: dict[str, float],
         prior: dict[str, float] = UNIFORM_PRIOR) -> Fused:
    logp = np.log(_vec(prior))
    used, evidence = [], []
    for o in outs:
        if o.abstain:
            continue
        w = weights.get(o.detector, 0.0) * o.reliability
        if w <= 0:
            continue
        logp = logp + w * np.log(np.maximum(_vec(o.likelihoods), 1e-6))
        used.append(o.detector)
        evidence += [(w, f"{o.detector}: {e}") for e in o.evidence]
    conflict = detect_conflict(outs, weights)
    if conflict:
        logp = 0.5 * logp
    p = np.exp(logp - logp.max())
    p /= p.sum()
    ev = [e for _, e in sorted(evidence, key=lambda t: -t[0])]
    for o in outs:
        ev += [f"{o.detector} flag: {f}" for f in o.flags]
    return Fused({c: float(x) for c, x in zip(LABELS, p)}, conflict, used, ev)


def equal_weight(outs: list[DetectorOutput]) -> dict[str, float]:
    """Baseline: plain average of non-abstaining detectors' likelihoods."""
    live = [_vec(o.likelihoods) for o in outs if not o.abstain]
    v = np.mean(live, axis=0) if live else np.full(K, 1 / K)
    return {c: float(x) for c, x in zip(LABELS, v / v.sum())}
