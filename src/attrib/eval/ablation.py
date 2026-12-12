"""Leave-one-detector-out ablation: refit fusion on dev OOF without detector d, apply to held-out."""
from __future__ import annotations

import pandas as pd

from attrib.eval.metrics import final_rows, summarise
from attrib.eval.scoring import Pipeline


def ablation(oof: pd.DataFrame, held_scores: pd.DataFrame, dets: list[str], target_acc: float) -> pd.DataFrame:
    rows = []
    for drop in [None] + dets:
        use = [d for d in dets if d != drop]
        pipe = Pipeline.fit(oof, use, target_acc)
        s = summarise(final_rows(pipe.apply(held_scores)))
        rows.append({"removed": drop or "(none: full ensemble)", **{k: s[k] for k in
                     ("acc_argmax", "coverage", "selective_acc", "acc_coarse_human_vs_machine")}})
    return pd.DataFrame(rows)
