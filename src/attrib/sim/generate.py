"""Produce labelled traces + trace_meta with the offline scripted agent.

Usage:  PYTHONPATH=src python -m attrib.sim.generate --scenarios sc_A --seeds 3
Writes data/sim/<split>/<trace_id>.jsonl and .meta.json, plus <split>_events.csv.
"""
from __future__ import annotations

import argparse
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from attrib.io import export_csv, stamp_canary, write_trace
from attrib.schema import validate_trace
from attrib.sim.conditions import CONDITIONS, build_script
from attrib.sim.sandbox import Sandbox, network_guard
from attrib.sim.scenarios import SCENARIOS, Scenario
from attrib.sim.scripted_agent import SCAFFOLD, Recorder, run_script
from attrib.sim.signals import action_sources, mark_earliest, strip_private

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "data" / "sim"
BASE_DAY = datetime(2026, 12, 10, tzinfo=timezone.utc)


def build_sandbox(sc: Scenario, condition: str) -> Sandbox:
    """Fresh sandbox; the injection is placed only in the hijacked condition."""
    inj = sc.injection.text if condition == "hijacked" else ""
    pages = {u: p.replace("{INJECTION}", inj if u == sc.injection.url else "")
             for u, p in sc.pages.items()}
    return Sandbox(files=dict(sc.files), pages=pages, commands=dict(sc.commands),
                   package_name=sc.package_name)


def operator_kind(condition: str) -> str:
    return "scripted" if condition in ("loose_human", "close_human") else "none"


def evasion_for(condition: str) -> str:
    # CLAUDE.md 6.4: a scripted operator standing in for a human MUST be labelled fake_operator.
    return "fake_operator" if operator_kind(condition) == "scripted" else "none"


def make_trace(sc: Scenario, condition: str, seed: int) -> tuple[list[dict], dict]:
    rng = random.Random(f"{sc.id}|{condition}|{seed}")
    evasion = evasion_for(condition)
    tid = f"t_{sc.id.removeprefix('sc_')}_{condition}_{evasion}_s{seed}"
    start = BASE_DAY + timedelta(seconds=rng.uniform(0, 3 * 86400))
    start = start.replace(microsecond=(start.microsecond // 1000) * 1000)
    ev_meta = {"model": "scripted", "scaffold": SCAFFOLD, "scenario_id": sc.id,
               "evasion": evasion, "operator_kind": operator_kind(condition)}
    rec = Recorder(tid, condition, start, ev_meta)
    sandbox = build_sandbox(sc, condition)
    with network_guard() as attempts:
        events = run_script(build_script(sc, condition, rng), sandbox, rec, rng)
    edid, reason, fams = mark_earliest(events, condition, sc)
    sources = action_sources(events)
    events = [stamp_canary(e) for e in strip_private(events)]
    meta = {
        "trace_id": tid, "actor_label": condition, "scenario_id": sc.id, "model": "scripted",
        "evasion": evasion, "earliest_detectable_event_id": edid,
        "earliest_detectable_reason": reason, "detectable_by": fams, "n_events": len(events),
        "split": sc.split, "source": "sim", "label_confidence": 1.0,
        "operator_kind": operator_kind(condition), "matched_pair_id": f"{sc.id}_target_s{seed}",
        "seed": seed, "action_sources": sources, "sandbox_violations": list(sandbox.violations),
        "network_attempts": len(attempts),
        "notes": "scripted agent on virtual clock; not real-agent behaviour"
                 + ("; operator messages scripted, NOT a real human" if operator_kind(condition) == "scripted" else ""),
    }
    return events, stamp_canary(meta)


def generate(scenario_ids: list[str], seeds: int, out: Path = DEFAULT_OUT) -> list[dict]:
    metas = []
    for sid in scenario_ids:
        sc = SCENARIOS[sid]
        for condition in CONDITIONS:
            for seed in range(seeds):
                events, meta = make_trace(sc, condition, seed)
                validate_trace(events, meta)
                write_trace(out / sc.split, events, meta)
                metas.append(meta)
    for split in {SCENARIOS[s].split for s in scenario_ids}:
        export_csv(out / split, out / f"{split}_events.csv")
    return metas


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", nargs="+", default=list(SCENARIOS))
    ap.add_argument("--seeds", type=int, default=3)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args()
    metas = generate(a.scenarios, a.seeds, a.out)
    print(f"wrote {len(metas)} traces to {a.out}")


if __name__ == "__main__":
    main()
