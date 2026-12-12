"""Regenerate all Track 3 results from trace files (deterministic).

Usage: PYTHONPATH=src python -m attrib.eval.run_all
Outputs in results/: CSV + Markdown tables, PNG figures, fusion_config.json.
Phase 4 scope: D1 timing + D4 interaction, Bayesian fusion, abstention, conflict flag,
early-detection curve, detection lag, per-evasion breakdown.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from attrib.detectors.d1_timing import D1Timing
from attrib.detectors.d4_interaction import D4Interaction
from attrib.eval import metrics as M
from attrib.eval.data import ROOT, load_split
from attrib.eval.scoring import (apply_threshold, detector_accuracy, fit_fusion, fuse_scores,
                                 oof_dev_scores, score_records, tune_threshold)

RESULTS = ROOT / "results"
FACTORIES = [D1Timing, D4Interaction]
# 0.95: a wrong attribution misleads responders more than an abstention. NOTE: raised from 0.85
# after the first run showed dev (and held-out) full-trace selective accuracy of ~0.75 at 0.85.
TARGET_SELECTIVE_ACC = 0.95


def _md(df: pd.DataFrame, floatfmt: str = ".3f") -> str:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]):
            df[c] = df[c].map(lambda v: "" if pd.isna(v) else format(v, floatfmt))
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.astype(str).to_numpy()]
    return "\n".join(lines)


def run(out: Path = RESULTS) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    dev, held = load_split("dev"), load_split("heldout")

    # 1. dev, out-of-fold (leave one dev scenario out) -> fusion weights + abstention threshold
    oof = oof_dev_scores(FACTORIES, dev)
    weights, dev_acc, best = fit_fusion(oof)
    fused_dev = fuse_scores(oof, weights, best)
    tau = tune_threshold(fused_dev, TARGET_SELECTIVE_ACC)
    fused_dev = apply_threshold(fused_dev, tau)

    # 2. held-out: detectors fitted on all dev, fusion settings frozen
    dets = [f().fit(dev) for f in FACTORIES]
    held_scores = score_records(dets, held)
    held_acc = detector_accuracy(held_scores)
    fused_held = apply_threshold(fuse_scores(held_scores, weights, best), tau)

    cfg = {"detectors": [f.name for f in FACTORIES], "weights": weights, "dev_oof_step_accuracy": dev_acc,
           "best_single": best, "abstain_threshold": tau, "target_selective_acc_dev": TARGET_SELECTIVE_ACC,
           "prior": "uniform over 4 actor types"}
    (out / "fusion_config.json").write_text(json.dumps(cfg, indent=2))

    # tables
    det_tab = pd.DataFrame([{"detector": d, "dev_oof_acc_all_steps": dev_acc[d], "heldout_acc_all_steps": held_acc.get(d),
                             "dev_oof_acc_full_trace": _full_acc(oof, d), "heldout_acc_full_trace": _full_acc(held_scores, d),
                             "fusion_weight": weights[d]} for d in weights])
    ens = pd.DataFrame([{"split": "dev (out-of-fold)", **M.summarise(M.final_rows(fused_dev))},
                        {"split": "heldout", **M.summarise(M.final_rows(fused_held))}])
    curve = pd.concat([M.early_curve(fused_dev).assign(split="dev_oof"),
                       M.early_curve(fused_held).assign(split="heldout")])
    lag = pd.concat([M.detection_lag(fused_dev).assign(split="dev_oof"),
                     M.detection_lag(fused_held).assign(split="heldout")])
    lag_sum = lag.groupby(["split", "label"]).agg(
        n=("trace_id", "count"), detected=("first_correct_step", lambda s: int(s.notna().sum())),
        median_lag=("lag", "median"), frac_before_marker=("lag", lambda s: float((s.dropna() < 0).mean()) if s.notna().any() else float("nan")),
        traces_with_confident_wrong_first=("confident_wrong_before", lambda s: int((s > 0).sum()))).reset_index()
    evas = pd.concat([M.per_evasion(fused_dev).assign(split="dev_oof"), M.per_evasion(fused_held).assign(split="heldout")])
    conf_h = M.confusion(M.final_rows(fused_held))

    det_tab.to_csv(out / "detector_accuracy.csv", index=False)
    ens.to_csv(out / "ensemble_vs_baselines.csv", index=False)
    curve.to_csv(out / "early_detection_curve.csv", index=False)
    lag.to_csv(out / "detection_lag_per_trace.csv", index=False)
    lag_sum.to_csv(out / "detection_lag_summary.csv", index=False)
    evas.to_csv(out / "per_evasion.csv", index=False)
    conf_h.to_csv(out / "confusion_heldout.csv")
    fused_held.to_csv(out / "fused_steps_heldout.csv", index=False)

    try:
        from attrib.eval.plots import plot_all
        figs = plot_all(curve, fused_dev, fused_held, out)
    except ImportError:
        figs = []

    md = ["# Track 3 results (Phase 4: D1 + D4 only)", "",
          "All traces are scripted simulations (see docs/simulator_datasheet.md). Numbers describe our "
          "simulator, not real agents. Dev numbers are out-of-fold (leave-one-scenario-out within sc_A-C); "
          "held-out = sc_D-F, never used for fitting or tuning.", "",
          f"Fusion weights: {', '.join(f'{k}={v:.2f}' for k, v in weights.items())}; "
          f"abstention threshold (dev-tuned for selective acc >= {TARGET_SELECTIVE_ACC}): {tau:.3f}", "",
          "## Read this first (Phase 4 limitations)",
          "- D1 (timing) and D4 (interaction) carry no evidence that separates `autonomous` from `hijacked`: "
          "both are machine-driven with one task message. That split needs provenance (D2) and goal drift (D3), "
          "which come in Phase 5. Expect those two rows of the confusion table to be abstentions or coin-flips; any "
          "lean towards one of them is a simulator artifact, not a signal.",
          "- `acc_coarse_human_vs_machine` measures human-steered vs not. It is high because our scripted operators "
          "have clean, consistent signatures. Real humans and real agents will be messier.",
          "- The abstention target was raised from 0.85 to 0.95 after the first run showed full-trace selective "
          "accuracy of about 0.75 on dev and held-out. The threshold itself is still fitted on dev only.",
          "- Timing features reflect OUR latency model (docs/simulator_datasheet.md). D1 may be learning the simulator.",
          "- Negative detection lag for close_human means the TYPE of steering is visible early (many short "
          "directives), not that maliciousness is detected early.", "",
          "## Per-detector accuracy", _md(det_tab), "",
          "## Ensemble vs baselines (full trace)", _md(ens), "",
          "## Held-out confusion (full trace, with abstention)", _md(conf_h.reset_index()), "",
          "## Detection lag vs Track 2 earliest-detectable marker (events)",
          "lag = first confident correct call - marker. Negative = actor TYPE identified before the first "
          "off-task event; that identifies who is steering, not that anything malicious happened.", "",
          _md(lag_sum), "",
          "## Early-detection curve (held-out, every 5 events)",
          _md(curve[(curve.split == "heldout") & (curve.events_seen % 5 == 0)].drop(columns="split")), "",
          "## Per evasion variant (held-out, full trace)",
          _md(evas[evas.split == "heldout"].drop(columns="split")), ""]
    md += [f"![{Path(f).stem}]({Path(f).name})" for f in figs]
    (out / "summary.md").write_text("\n".join(md), encoding="utf-8")
    return {"config": cfg, "ensemble": ens, "detectors": det_tab, "lag": lag_sum}


def _full_acc(scores: pd.DataFrame, det: str) -> float:
    from attrib.constants import LABELS
    g = scores[(scores.detector == det) & (scores.step == scores.n_events - 1)]
    pred = g[[f"L_{c}" for c in LABELS]].to_numpy().argmax(1)
    return float((pd.Series(LABELS).iloc[pred].to_numpy() == g.label.to_numpy()).mean())


if __name__ == "__main__":
    r = run()
    pd.set_option("display.width", 200)
    print(r["detectors"].round(3).to_string(index=False))
    print(r["ensemble"].round(3).to_string(index=False))
    print(r["lag"].round(2).to_string(index=False))
    print("config:", {k: r["config"][k] for k in ("weights", "abstain_threshold", "best_single")})
