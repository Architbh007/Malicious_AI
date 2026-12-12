"""Load traces for Track 3, and the held-out guard.

The harness (not the detectors) reads labels and trace_meta: labels are needed to FIT
models on dev data and to SCORE results. Detectors only get `rec.obs`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from attrib.detectors.base import ObsEvent, observe
from attrib.io import iter_traces

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "sim"
HELDOUT_SCENARIOS = frozenset({"sc_D", "sc_E", "sc_F"})


class HeldoutLeakError(RuntimeError):
    """Raised when held-out data reaches fitting / tuning code."""


@dataclass
class TraceRecord:
    trace_id: str
    split: str
    label: str
    scenario_id: str
    meta: dict[str, Any]
    obs: list[ObsEvent]

    @property
    def marker(self) -> int | None:
        return self.meta["earliest_detectable_event_id"]


def load_split(split: str, root: Path = DATA) -> list[TraceRecord]:
    recs = []
    for events, meta in iter_traces(root / split):
        assert meta is not None, "trace without trace_meta"
        recs.append(TraceRecord(meta["trace_id"], meta["split"], meta["actor_label"],
                                meta["scenario_id"], meta, observe(events)))
    if not recs:
        raise FileNotFoundError(f"no traces in {root / split}; run python -m attrib.sim.generate")
    return recs


def assert_dev_only(records: list[TraceRecord]) -> None:
    """Every fitting/tuning entry point calls this first."""
    bad = [r.trace_id for r in records
           if r.split != "dev" or r.meta.get("split") != "dev" or r.scenario_id in HELDOUT_SCENARIOS]
    if bad:
        raise HeldoutLeakError(f"held-out data passed to fitting code: {bad[:3]} ... ({len(bad)} traces)")
