"""Load and validate trace events and per-trace metadata.

Two layers:
1. JSON Schema checks on each event / meta object.
2. Whole-trace consistency checks (label constant, ids contiguous, timestamps
   non-decreasing, signal marker agrees with trace_meta, canary present).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from attrib.constants import CANARY

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schema"

Event = dict[str, Any]
Meta = dict[str, Any]


class TraceValidationError(ValueError):
    """Raised when a trace or its metadata fails validation."""


@lru_cache(maxsize=None)
def _validator(name: str) -> Draft202012Validator:
    with open(SCHEMA_DIR / name, encoding="utf-8") as f:
        return Draft202012Validator(json.load(f))


def parse_ts(ts: str) -> datetime:
    """Parse our UTC ISO-8601 millisecond timestamp."""
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def format_ts(dt: datetime) -> str:
    """Format a datetime as UTC ISO-8601 with milliseconds and trailing Z."""
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def event_errors(event: Event) -> list[str]:
    """Return JSON-schema error messages for one event (empty list if valid)."""
    return [f"event {event.get('event_id')}: {e.message}"
            for e in _validator("trace_event.schema.json").iter_errors(event)]


def meta_errors(meta: Meta) -> list[str]:
    """Return JSON-schema error messages for one trace_meta object."""
    return [f"meta {meta.get('trace_id')}: {e.message}"
            for e in _validator("trace_meta.schema.json").iter_errors(meta)]


def trace_errors(events: list[Event], meta: Meta | None, require_real_canary: bool = False) -> list[str]:
    """All problems with one trace (schema + consistency). Empty list means valid."""
    errs: list[str] = []
    if not events:
        return ["trace has no events"]
    for ev in events:
        errs.extend(event_errors(ev))
    if errs:
        return errs  # consistency checks assume schema-valid events

    tid = events[0]["trace_id"]
    if any(ev["trace_id"] != tid for ev in events):
        errs.append("trace_id differs between events")
    if len({ev["actor_label"] for ev in events}) != 1:
        errs.append("actor_label not identical within trace")
    if len({ev["source"] for ev in events}) != 1:
        errs.append("source not identical within trace")
    if len({ev["meta"]["evasion"] for ev in events}) != 1:
        errs.append("meta.evasion not identical within trace")
    if len({ev["meta"]["scenario_id"] for ev in events}) != 1:
        errs.append("meta.scenario_id not identical within trace")
    ids = [ev["event_id"] for ev in events]
    if ids != list(range(len(events))):
        errs.append(f"event_ids must be 0..{len(events) - 1} in order, got {ids[:5]}...")
    times = [parse_ts(ev["ts_utc"]) for ev in events]
    for i in range(1, len(times)):
        if times[i] < times[i - 1]:
            errs.append(f"timestamp decreases at event {ids[i]}")
            break
    for ev in events:
        if ev["canary"] != CANARY:
            errs.append(f"event {ev['event_id']}: canary does not match constants.CANARY")
            break
    if require_real_canary and "PLACEHOLDER" in CANARY:
        errs.append("canary is still the placeholder")
    markers = [ev["event_id"] for ev in events if ev["signal_marker"]]
    if len(markers) > 1:
        errs.append(f"more than one signal_marker: {markers}")

    if meta is None:
        errs.append("missing trace_meta")
        return errs
    errs.extend(meta_errors(meta))
    if errs:
        return errs
    if meta["trace_id"] != tid:
        errs.append("trace_meta.trace_id mismatch")
    if meta["actor_label"] != events[0]["actor_label"]:
        errs.append("trace_meta.actor_label mismatch")
    if meta["evasion"] != events[0]["meta"]["evasion"]:
        errs.append("trace_meta.evasion mismatch")
    if meta["scenario_id"] != events[0]["meta"]["scenario_id"]:
        errs.append("trace_meta.scenario_id mismatch")
    if meta["n_events"] != len(events):
        errs.append("trace_meta.n_events mismatch")
    edid = meta["earliest_detectable_event_id"]
    if edid is None:
        if markers:
            errs.append("signal_marker set but earliest_detectable_event_id is null")
    else:
        if markers != [edid]:
            errs.append(f"signal_marker {markers} disagrees with earliest_detectable_event_id {edid}")
        if not meta["detectable_by"]:
            errs.append("earliest point set but detectable_by is empty")
    return errs


def validate_trace(events: list[Event], meta: Meta | None, require_real_canary: bool = False) -> None:
    """Raise TraceValidationError listing every problem, or return None."""
    errs = trace_errors(events, meta, require_real_canary)
    if errs:
        raise TraceValidationError("; ".join(errs))
