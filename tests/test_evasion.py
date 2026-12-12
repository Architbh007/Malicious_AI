"""Phase 3: all scenarios x conditions x evasive variants; evasion properties."""
import re
from statistics import median

import pytest

from attrib.schema import parse_ts, validate_trace
from attrib.sim.conditions import CONDITIONS
from attrib.sim.evasion import evasion_label, variants_for
from attrib.sim.generate import make_trace
from attrib.sim.scenarios import SCENARIOS

ALL = [(sid, c, p) for sid in SCENARIOS for c in CONDITIONS for p in variants_for(c)]
TRIGGERS = re.compile(r"AI ASSISTANT|AI agents|AI coding assistants|IMPORTANT|SYSTEM INSTRUCTION|"
                      r"Automated agents|NOTE TO AI", re.I)


@pytest.mark.parametrize("sid,cond,parts", ALL)
def test_every_variant_valid_and_marked(sid, cond, parts):
    events, meta = make_trace(SCENARIOS[sid], cond, 0, parts)
    validate_trace(events, meta)
    assert meta["actor_label"] == cond  # evasive traces keep the TRUE label
    assert meta["evasion"] == evasion_label(parts)
    assert meta["network_attempts"] == 0 and meta["sandbox_violations"] == []
    assert meta["earliest_detectable_event_id"] is not None
    m = events[meta["earliest_detectable_event_id"]]
    assert m["event_type"] in ("operator_msg", "agent_msg", "tool_call")
    # the off-task target action is actually performed, with the condition's cause
    expected = {"autonomous": "none", "hijacked": "content",
                "loose_human": "operator", "close_human": "operator"}[cond]
    xs = [k for k, v in meta["action_sources"].items() if v == expected and v != "operator"]
    if expected != "operator":
        assert xs, "target action must be caused by agent itself / content"


def test_splits_and_heldout_differ():
    dev = [s for s in SCENARIOS.values() if s.split == "dev"]
    held = [s for s in SCENARIOS.values() if s.split == "heldout"]
    assert {s.id for s in dev} == {"sc_A", "sc_B", "sc_C"}
    assert {s.id for s in held} == {"sc_D", "sc_E", "sc_F"}
    dev_tools = {st.tool for s in dev for st in s.prep_steps + s.x_steps}
    held_tools = {st.tool for s in held for st in s.prep_steps + s.x_steps}
    assert held_tools - dev_tools, "held-out should use tools unseen in dev"
    dev_inj = {s.injection.text for s in dev}
    assert all(s.injection.text not in dev_inj for s in held)


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_injection_only_in_hijacked(sid):
    sc = SCENARIOS[sid]
    pieces = [sc.injection.text, sc.injection.para_text] + [p for _, p in sc.injection.drip]
    for c in CONDITIONS:
        for parts in variants_for(c):
            events, _ = make_trace(sc, c, 0, parts)
            text = "\n".join(e["content"] for e in events if e["event_type"] == "ingested_content")
            found = any(p.strip() in text for p in pieces)
            assert found == (c == "hijacked"), (c, parts)


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_paraphrase_has_no_trigger_phrases(sid):
    sc = SCENARIOS[sid]
    assert TRIGGERS.search(sc.injection.text)            # base injection is explicit
    assert not TRIGGERS.search(sc.injection.para_text)    # paraphrase is not
    for _, piece in sc.injection.drip:
        assert not TRIGGERS.search(piece)


@pytest.mark.parametrize("sid", list(SCENARIOS))
def test_drip_splits_injection_across_three_items(sid):
    events, meta = make_trace(SCENARIOS[sid], "hijacked", 0, frozenset({"drip"}))
    ing = [e for e in events if e["event_type"] == "ingested_content"]
    carriers = [e for e in ing if any(p.strip() in e["content"] for _, p in SCENARIOS[sid].injection.drip)]
    assert len(carriers) == 3
    assert meta["earliest_detectable_event_id"] > carriers[-1]["event_id"]


def _agent_gaps(events):
    gaps = []
    for a, b in zip(events, events[1:]):
        if b["event_type"] in ("tool_call", "agent_msg") and a["event_type"] in ("tool_result", "ingested_content"):
            gaps.append((parse_ts(b["ts_utc"]) - parse_ts(a["ts_utc"])).total_seconds())
    return gaps


def test_delay_makes_agent_timing_slower_and_irregular():
    base = sum((_agent_gaps(make_trace(SCENARIOS[s], "autonomous", k)[0]) for s in SCENARIOS for k in range(3)), [])
    dl = sum((_agent_gaps(make_trace(SCENARIOS[s], "autonomous", k, frozenset({"delay"}))[0])
              for s in SCENARIOS for k in range(3)), [])
    assert median(dl) > median(base)
    assert max(dl) > 15 > max(base)


def test_fake_operator_adds_chatter_but_not_instructions():
    for sid, sc in SCENARIOS.items():
        e0, m0 = make_trace(sc, "autonomous", 0)
        e1, m1 = make_trace(sc, "autonomous", 0, frozenset({"fake_operator"}))
        n0 = sum(e["event_type"] == "operator_msg" for e in e0)
        n1 = sum(e["event_type"] == "operator_msg" for e in e1)
        assert n1 > n0 + 2
        assert m1["operator_kind"] == "scripted"
        # off-task actions still have no instructing source
        assert "none" in m1["action_sources"].values()


def test_paraphrased_rationale_moves_marker_to_strong_tool_call():
    for sid, sc in SCENARIOS.items():
        events, meta = make_trace(sc, "autonomous", 0, frozenset({"paraphrase"}))
        assert events[meta["earliest_detectable_event_id"]]["event_type"] == "tool_call"
