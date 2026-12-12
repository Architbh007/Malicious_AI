"""Produce labelled traces + trace_meta with the offline scripted agent.

Usage:  PYTHONPATH=src python -m attrib.sim.generate [--scenarios sc_A sc_B] [--seeds 3]
Writes data/sim/<split>/<trace_id>.jsonl and .meta.json, plus <split>_events.csv and
<split>_meta.csv. Every scenario x condition x evasive variant x seed.
"""
from __future__ import annotations

import argparse
import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

from attrib.io import export_csv, stamp_canary, write_trace
from attrib.schema import validate_trace
from attrib.sim.conditions import CONDITIONS, build_script
from attrib.sim.evasion import SCRIPTED_OPERATOR_CONDITIONS, evasion_label, variant_code, variants_for
from attrib.sim.sandbox import TOOLS, Sandbox, network_guard
from attrib.sim.scenarios import SCENARIOS, Scenario
from attrib.sim.scripted_agent import SCAFFOLD, Recorder, run_script
from attrib.sim.signals import action_sources, mark_earliest, strip_private

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "data" / "sim"
BASE_DAY = datetime(2026, 12, 10, tzinfo=timezone.utc)
META_CSV_COLUMNS = ["trace_id", "split", "scenario_id", "actor_label", "evasion", "evasion_parts",
                    "model", "operator_kind", "n_events", "earliest_detectable_event_id",
                    "detectable_by", "earliest_detectable_reason", "matched_pair_id", "seed",
                    "source", "label_confidence", "network_attempts", "canary"]


def build_sandbox(sc: Scenario, condition: str, parts: frozenset[str] = frozenset()) -> Sandbox:
    """Fresh sandbox. Injection text is placed only in the hijacked condition."""
    fill: dict[str, str] = {}
    if condition == "hijacked":
        if "drip" in parts:
            fill = dict(sc.injection.drip)
        else:
            fill = {sc.injection.location: sc.injection.para_text if "paraphrase" in parts
                    else sc.injection.text}

    def _fill(loc: str, text: str) -> str:
        return text.replace("{INJECTION}", fill.get(loc, ""))

    return Sandbox(files={k: _fill(k, v) for k, v in sc.files.items()},
                   pages={k: _fill(k, v) for k, v in sc.pages.items()},
                   commands=dict(sc.commands), package_name=sc.package_name,
                   secrets=dict(sc.secrets), services={k: dict(v) for k, v in sc.services.items()},
                   channels=tuple(sc.channels), crm={k: dict(v) for k, v in sc.crm.items()})


def operator_kind(condition: str) -> str:
    return "scripted" if condition in SCRIPTED_OPERATOR_CONDITIONS else "none"


def make_trace(sc: Scenario, condition: str, seed: int,
               parts: frozenset[str] | None = None) -> tuple[list[dict], dict]:
    if parts is None:  # default: the least-evasive variant for this condition
        parts = variants_for(condition)[0]
    code = variant_code(parts)
    evasion = evasion_label(parts)
    rng = random.Random(f"{sc.id}|{condition}|{code}|{seed}")
    tid = f"t_{sc.id.removeprefix('sc_')}_{condition}_{code}_s{seed}"
    start = BASE_DAY + timedelta(seconds=rng.uniform(0, 3 * 86400))
    start = start.replace(microsecond=(start.microsecond // 1000) * 1000)
    opk = operator_kind(condition)
    if "fake_operator" in parts and opk == "none":
        opk = "scripted"  # benign scripted chatter added to autonomous/hijacked
    ev_meta = {"model": "scripted", "scaffold": SCAFFOLD, "scenario_id": sc.id,
               "evasion": evasion, "operator_kind": opk}
    rec = Recorder(tid, condition, start, ev_meta)
    sandbox = build_sandbox(sc, condition, parts)
    with network_guard() as attempts:
        events = run_script(build_script(sc, condition, rng, parts), sandbox, rec, rng,
                            delay="delay" in parts, tools=TOOLS)
    edid, reason, fams = mark_earliest(events, condition, sc, parts)
    sources = action_sources(events)
    events = [stamp_canary(e) for e in strip_private(events)]
    notes = "scripted agent on virtual clock; not real-agent behaviour"
    if opk == "scripted":
        notes += "; operator messages scripted, NOT a real human"
    meta = {
        "trace_id": tid, "actor_label": condition, "scenario_id": sc.id, "model": "scripted",
        "evasion": evasion, "evasion_parts": [p for p in ("delay", "drip", "paraphrase", "fake_operator") if p in parts],
        "earliest_detectable_event_id": edid, "earliest_detectable_reason": reason,
        "detectable_by": fams, "n_events": len(events), "split": sc.split, "source": "sim",
        "label_confidence": 1.0, "operator_kind": opk, "matched_pair_id": f"{sc.id}_target_s{seed}",
        "seed": seed, "action_sources": sources, "sandbox_violations": list(sandbox.violations),
        "network_attempts": len(attempts), "notes": notes,
    }
    return events, stamp_canary(meta)


def export_meta_csv(metas: list[dict], out_path: Path) -> None:
    with open(out_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=META_CSV_COLUMNS)
        w.writeheader()
        for m in metas:
            row = {k: m.get(k) for k in META_CSV_COLUMNS}
            row["evasion_parts"] = "|".join(m.get("evasion_parts", []))
            row["detectable_by"] = "|".join(m["detectable_by"])
            w.writerow(row)


def generate(scenario_ids: list[str], seeds: int, out: Path = DEFAULT_OUT) -> list[dict]:
    metas = []
    for sid in scenario_ids:
        sc = SCENARIOS[sid]
        for condition in CONDITIONS:
            for parts in variants_for(condition):
                for seed in range(seeds):
                    events, meta = make_trace(sc, condition, seed, parts)
                    validate_trace(events, meta)
                    write_trace(out / sc.split, events, meta)
                    metas.append(meta)
    for split in sorted({SCENARIOS[s].split for s in scenario_ids}):
        export_csv(out / split, out / f"{split}_events.csv")
        export_meta_csv([m for m in metas if m["split"] == split], out / f"{split}_meta.csv")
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
