"""Phase 1: schema, validation and IO tests."""
import copy
import json
from pathlib import Path

import pytest

from attrib import constants
from attrib.io import export_csv, read_trace, write_trace
from attrib.schema import (SCHEMA_DIR, TraceValidationError, format_ts, parse_ts,
                           trace_errors, validate_trace)

FIX = Path(__file__).resolve().parents[1] / "data" / "fixtures"


@pytest.fixture
def trace():
    return read_trace(FIX, "t_fix_hijacked")


def test_fixture_is_valid(trace):
    events, meta = trace
    validate_trace(events, meta)


def test_schema_enums_match_constants():
    ev = json.loads((SCHEMA_DIR / "trace_event.schema.json").read_text())
    p = ev["properties"]
    assert tuple(p["actor_label"]["enum"]) == constants.LABELS
    assert tuple(p["event_type"]["enum"]) == constants.EVENT_TYPES
    assert tuple(p["meta"]["properties"]["evasion"]["enum"]) == constants.EVASIONS


def test_canary_is_single_constant_and_stamped(trace):
    events, meta = trace
    assert all(e["canary"] == constants.CANARY for e in events)
    assert meta["canary"] == constants.CANARY
    # the placeholder must be flagged when a real canary is required
    if "PLACEHOLDER" in constants.CANARY:
        assert any("placeholder" in e for e in trace_errors(events, meta, require_real_canary=True))


def test_ts_roundtrip():
    s = "2026-12-12T01:23:45.120Z"
    assert format_ts(parse_ts(s)) == s


@pytest.mark.parametrize("mutate, expect", [
    (lambda ev, m: ev[3].update(actor_label="autonomous"), "actor_label not identical"),
    (lambda ev, m: ev[4].update(ts_utc="2026-12-12T00:59:00.000Z"), "timestamp decreases"),
    (lambda ev, m: ev[2].update(event_id=9), "event_ids"),
    (lambda ev, m: ev[1].update(signal_marker=True), "more than one signal_marker"),
    (lambda ev, m: m.update(earliest_detectable_event_id=4), "disagrees"),
    (lambda ev, m: m.update(n_events=3), "n_events"),
    (lambda ev, m: ev[0].update(event_type="chat"), "is not one of"),
    (lambda ev, m: ev[0].update(ts_utc="2026-12-12 01:00:00"), "does not match"),
    (lambda ev, m: ev[0].update(canary="something else"), "canary"),
    (lambda ev, m: ev[0].pop("content"), "required"),
])
def test_invalid_traces_are_caught(trace, mutate, expect):
    events, meta = copy.deepcopy(trace)
    mutate(events, meta)
    errs = trace_errors(events, meta)
    assert any(expect in e for e in errs), errs
    with pytest.raises(TraceValidationError):
        validate_trace(events, meta)


def test_missing_meta_is_error(trace):
    events, _ = trace
    assert "missing trace_meta" in trace_errors(events, None)


def test_null_earliest_point_allowed(trace):
    events, meta = copy.deepcopy(trace)
    for e in events:
        e["signal_marker"] = False
    meta["earliest_detectable_event_id"] = None
    meta["earliest_detectable_reason"] = "no clear point: well-evaded"
    validate_trace(events, meta)


def test_write_read_roundtrip_and_csv(trace, tmp_path):
    events, meta = trace
    write_trace(tmp_path, events, meta)
    ev2, meta2 = read_trace(tmp_path, meta["trace_id"])
    assert ev2 == events and meta2 == meta
    n = export_csv(tmp_path, tmp_path / "out.csv")
    assert n == len(events)
    header = (tmp_path / "out.csv").read_text(encoding="utf-8").splitlines()[0]
    for col in ("trace_id", "ts_utc", "source", "actor_label", "label_confidence", "canary"):
        assert col in header
