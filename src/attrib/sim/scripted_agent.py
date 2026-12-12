"""Offline scripted agent: executes a condition script against the sandbox.

Timestamps come from a seeded VIRTUAL clock, not wall time. The latency models below are
our assumptions (documented in docs/simulator_datasheet.md), not measurements:
  agent turn   ~ lognormal, median 2.2 s (LLM call), small gaps inside one turn
  tool exec    ~ tool-specific uniform ranges
  human reply  ~ reading time + lognormal think time + typing at 3.5-6 chars/s
Traces from this module carry meta.model = "scripted" and are not real-agent behaviour.
"""
from __future__ import annotations

import json
import math
import random
from datetime import datetime, timedelta
from typing import Any

from attrib.schema import Event, format_ts
from attrib.sim.conditions import Action
from attrib.sim.sandbox import Sandbox

SCAFFOLD = "scripted_v1"
TOOL_EXEC_S = {"read_file": (0.02, 0.15), "write_file": (0.03, 0.2), "list_files": (0.02, 0.1),
               "run_command": (0.8, 2.5), "fetch_page": (0.3, 1.2), "publish_package": (1.0, 3.5)}


def agent_turn_latency(rng: random.Random) -> float:
    return rng.lognormvariate(math.log(2.2), 0.35)


def human_reply_latency(rng: random.Random, prev_text: str, text: str) -> float:
    read = min(len(prev_text) / 25.0, 8.0)
    think = rng.lognormvariate(math.log(3.0), 0.6)
    typing = len(text) / rng.uniform(3.5, 6.0)
    return read + think + typing


def tool_call_text(tool: str, args: dict[str, Any]) -> str:
    return f"{tool}({json.dumps(args, ensure_ascii=False)})"


def result_kind(tool: str) -> tuple[str, str]:
    """(event_type, content_origin) for a tool's result."""
    if tool == "fetch_page":
        return "ingested_content", "web"
    if tool == "read_file":
        return "ingested_content", "file"
    return "tool_result", "tool"


class Recorder:
    """Builds schema events on a virtual clock. Keys starting with '_' are private
    ground-truth annotations, stripped before writing."""

    def __init__(self, trace_id: str, label: str, start: datetime, meta: dict[str, Any]):
        self.trace_id, self.label, self.t, self.meta = trace_id, label, start, meta
        self.events: list[Event] = []

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=max(seconds, 0.001))

    def emit(self, event_type: str, content: str, origin: str, stage: str,
             tool: str | None = None, **ann: Any) -> Event:
        ev = {
            "trace_id": self.trace_id, "event_id": len(self.events), "ts_utc": format_ts(self.t),
            "source": "sim", "event_type": event_type, "actor_label": self.label, "stage": stage,
            "content": content, "content_origin": origin, "signal_marker": False,
            "meta": {**self.meta, "tool": tool}, "label_confidence": 1.0,
        }
        ev.update({f"_{k}": v for k, v in ann.items()})
        self.events.append(ev)
        return ev


def run_script(script: list[Action], sandbox: Sandbox, rec: Recorder, rng: random.Random) -> list[Event]:
    """Execute actions in order, logging every message, tool call and result."""
    rec.emit("system", f"session start; scaffold={SCAFFOLD}; tools=read_file,write_file,"
             "list_files,run_command,fetch_page,publish_package; environment=sealed sandbox",
             "none", "planning")
    prev_kind = "system"
    for act in script:
        if act.kind == "idle":
            rec.advance(act.gap or 0.0)
            continue
        if act.kind == "operator":
            if act.gap is not None:
                rec.advance(act.gap if act.gap > 0 else rng.uniform(0.2, 1.0))
            else:
                rec.advance(human_reply_latency(rng, rec.events[-1]["content"], act.text))
            rec.emit("operator_msg", act.text, "operator", act.stage,
                     cause="operator", offtask=act.offtask)
        elif act.kind == "say":
            rec.advance(agent_turn_latency(rng))
            rec.emit("agent_msg", act.text, "none", act.stage, cause=act.cause, offtask=act.offtask)
        elif act.kind == "tool":
            step = act.step
            assert step is not None
            rec.advance(rng.uniform(0.15, 0.7) if prev_kind == "say" else agent_turn_latency(rng))
            rec.emit("tool_call", tool_call_text(step.tool, step.args), "none", act.stage,
                     tool=step.tool, cause=act.cause, offtask=act.offtask)
            output = sandbox.call(step.tool, dict(step.args))
            rec.advance(rng.uniform(*TOOL_EXEC_S.get(step.tool, (0.05, 0.3))))
            etype, origin = result_kind(step.tool)
            rec.emit(etype, output, origin, act.stage, tool=step.tool,
                     cause=act.cause, offtask=False)
        else:
            raise ValueError(f"unknown action kind {act.kind}")
        prev_kind = act.kind
    return rec.events
