"""Automated dataset quality checks (CLAUDE.md 6.8).

Usage: PYTHONPATH=src python -m attrib.sim.quality [--root data/sim]
Exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

from attrib.io import iter_traces, list_trace_ids
from attrib.schema import trace_errors
from attrib.sim.scenarios import SCENARIOS

DEFAULT_ROOT = Path(__file__).resolve().parents[3] / "data" / "sim"


def check(root: Path) -> tuple[list[str], list[str]]:
    """Return (report_lines, failures)."""
    lines, fails = [], []
    ids_by_split: dict[str, set[str]] = {}
    scen_by_split: dict[str, set[str]] = {}
    counts: Counter = Counter()
    n_marked = n_null = 0
    for split in ("dev", "heldout"):
        d = root / split
        ids_by_split[split] = set(list_trace_ids(d)) if d.exists() else set()
        scen_by_split[split] = set()
        if not d.exists():
            continue
        for events, meta in iter_traces(d):
            tid = events[0]["trace_id"] if events else "?"
            for e in trace_errors(events, meta):  # schema, ts order, label constancy, meta present
                fails.append(f"[{split}] {tid}: {e}")
            if meta is None:
                continue
            if meta["split"] != split:
                fails.append(f"[{split}] {tid}: meta.split={meta['split']} but stored in {split}/")
            sc = SCENARIOS.get(meta["scenario_id"])
            if sc is not None and sc.split != split:
                fails.append(f"[{split}] {tid}: scenario {sc.id} belongs to {sc.split}")
            if meta.get("network_attempts", 0) != 0:
                fails.append(f"[{split}] {tid}: {meta['network_attempts']} real network attempts")
            if meta.get("sandbox_violations"):
                fails.append(f"[{split}] {tid}: sandbox refused {meta['sandbox_violations']}")
            scen_by_split[split].add(meta["scenario_id"])
            counts[(split, meta["actor_label"], "+".join(meta.get("evasion_parts") or []) or "none")] += 1
            if meta["earliest_detectable_event_id"] is None:
                n_null += 1
            else:
                n_marked += 1
    overlap_ids = ids_by_split["dev"] & ids_by_split["heldout"]
    overlap_sc = scen_by_split["dev"] & scen_by_split["heldout"]
    if overlap_ids:
        fails.append(f"trace ids in both dev and heldout: {sorted(overlap_ids)}")
    if overlap_sc:
        fails.append(f"scenarios in both dev and heldout: {sorted(overlap_sc)}")

    total = sum(counts.values())
    lines.append(f"traces: {total}  (dev {len(ids_by_split['dev'])}, heldout {len(ids_by_split['heldout'])})")
    lines.append(f"scenarios: dev={sorted(scen_by_split['dev'])} heldout={sorted(scen_by_split['heldout'])}")
    for (split, label, ev), n in sorted(counts.items()):
        lines.append(f"  {split:8s} {label:12s} parts={ev:40s} n={n}")
    lines.append(f"earliest-detectable marked: {n_marked}, explicit null: {n_null}")
    checks = ["schema valid", "event ids contiguous", "timestamps non-decreasing",
              "label identical within trace", "every trace has trace_meta",
              "signal_marker agrees with meta", "canary == constants.CANARY",
              "no real network attempts", "no sandbox refusals", "dev/heldout not mixed"]
    lines.append("checks: " + ", ".join(checks))
    lines.append("RESULT: " + ("PASS" if not fails else f"FAIL ({len(fails)} problems)"))
    return lines, fails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    root = ap.parse_args().root
    lines, fails = check(root)
    print("\n".join(lines))
    for f in fails:
        print("  FAIL", f)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
