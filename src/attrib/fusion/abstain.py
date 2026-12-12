"""Abstention gate: output `insufficient_evidence` when the top posterior is below a
threshold chosen on DEV (out-of-fold) predictions only."""
from __future__ import annotations

import numpy as np

INSUFFICIENT = "insufficient_evidence"


def choose_threshold(top_probs: np.ndarray, correct: np.ndarray, target_acc: float = 0.85,
                     min_coverage: float = 0.05) -> float:
    """Lowest threshold whose selective accuracy on dev >= target (max coverage).
    Falls back to the threshold with the best selective accuracy at >= min_coverage."""
    top_probs, correct = np.asarray(top_probs), np.asarray(correct, bool)
    cands = np.unique(np.round(top_probs, 3))
    best_t, best_acc = 1.0, -1.0
    for t in sorted(cands):
        m = top_probs >= t
        if m.mean() < min_coverage:
            break
        acc = correct[m].mean()
        if acc >= target_acc:
            return float(t)
        if acc > best_acc:
            best_t, best_acc = float(t), acc
    return best_t


def decide(posterior: dict[str, float], threshold: float) -> str:
    c = max(posterior, key=posterior.get)
    return c if posterior[c] >= threshold else INSUFFICIENT
