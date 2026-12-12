"""D2 per-action provenance vs simulator ground truth (harness-side: reads trace_meta)."""
from __future__ import annotations

import pandas as pd

from attrib.detectors.d2_provenance import classify_actions
from attrib.eval.data import TraceRecord


def provenance_table(records: list[TraceRecord]) -> pd.DataFrame:
    rows = []
    for r in records:
        for a in classify_actions(r.obs):
            rows.append({"trace_id": r.trace_id, "split": r.split, "label": r.label, "scenario_id": r.scenario_id,
                         "evasion_parts": "+".join(r.meta.get("evasion_parts", [])) or "none",
                         "event_id": a.event_id, "tool": a.tool,
                         "truth": r.meta["action_sources"][str(a.event_id)], "rules": a.source})
    return pd.DataFrame(rows)


def provenance_summary(df: pd.DataFrame) -> pd.DataFrame:
    g = df.assign(err=df.truth != df.rules).groupby("split")
    out = pd.DataFrame({"n_actions": g.size(), "rules_error_rate": g.err.mean()})
    for src in ("operator", "content", "none"):
        out[f"recall_{src}"] = df[df.truth == src].assign(ok=lambda d: d.rules == src).groupby("split").ok.mean()
    out["llm_judge_error_rate"] = "not measured (judge not run: no API access approved)"
    return out.reset_index()
