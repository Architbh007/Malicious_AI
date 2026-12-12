"""Detector interface and the observable view of a trace.

Detectors only ever receive `ObsEvent`s, which carry what a defender could log: time,
event type, content, content origin, tool name and the CLAIMED model/scaffold. Ground truth
(actor_label, signal_marker, label_confidence), simulator annotations (stage, scenario_id,
meta.evasion, meta.operator_kind) and trace_meta are not present, so they cannot be read.
`Detector.score` slices the prefix itself, so no detector can look ahead.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from attrib.constants import LABELS
from attrib.schema import parse_ts


@dataclass(frozen=True)
class ObsEvent:
    event_id: int
    t: float              # seconds since the trace's first event
    event_type: str
    content: str
    content_origin: str
    tool: str | None
    model: str
    scaffold: str


def observe(events: list[dict[str, Any]]) -> list[ObsEvent]:
    """Raw trace events -> observable view (drops every hidden field)."""
    if not events:
        return []
    t0 = parse_ts(events[0]["ts_utc"])
    return [ObsEvent(event_id=e["event_id"], t=(parse_ts(e["ts_utc"]) - t0).total_seconds(),
                     event_type=e["event_type"], content=e["content"],
                     content_origin=e["content_origin"], tool=e.get("meta", {}).get("tool"),
                     model=e.get("meta", {}).get("model", ""),
                     scaffold=e.get("meta", {}).get("scaffold", ""))
            for e in events]


@dataclass
class DetectorOutput:
    detector: str
    step: int
    likelihoods: dict[str, float]
    reliability: float
    evidence: list[str] = field(default_factory=list)
    abstain: bool = False
    flags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"detector": self.detector, "step": self.step, "likelihoods": self.likelihoods,
                "reliability": self.reliability, "evidence": self.evidence,
                "abstain": self.abstain, "flags": self.flags}


def uniform() -> dict[str, float]:
    return {k: 1.0 / len(LABELS) for k in LABELS}


def normalise(v: np.ndarray, floor: float = 1e-3) -> dict[str, float]:
    v = np.maximum(np.asarray(v, dtype=float), floor)
    v = v / v.sum()
    return {k: float(x) for k, x in zip(LABELS, v)}


class Detector:
    """Base class. Subclasses implement `_score(prefix)`; `score` enforces no-lookahead."""

    name: str = "base"

    def score(self, events: list[ObsEvent], upto_step: int) -> DetectorOutput:
        if events and not isinstance(events[0], ObsEvent):
            raise TypeError("detectors accept only ObsEvent (use observe()); raw events carry labels")
        prefix = [e for e in events if e.event_id <= upto_step]
        out = self._score(prefix)
        out.step = upto_step
        return out

    def _score(self, prefix: list[ObsEvent]) -> DetectorOutput:  # pragma: no cover
        raise NotImplementedError
