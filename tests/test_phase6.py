"""Phase 6: D5 behavioural and the responder card."""
import pytest

from attrib.constants import LABELS
from attrib.detectors.base import observe
from attrib.detectors.d1_timing import D1Timing
from attrib.detectors.d2_provenance import D2Provenance
from attrib.detectors.d4_interaction import D4Interaction
from attrib.detectors.d5_behavioural import D5Behavioural
from attrib.eval.data import TraceRecord
from attrib.eval.scoring import Pipeline, oof_dev_scores
from attrib.fusion.abstain import INSUFFICIENT
from attrib.report.responder_card import card, do_not_conclude
from attrib.sim.conditions import CONDITIONS
from attrib.sim.generate import make_trace
from attrib.sim.scenarios import SCENARIOS


def rec(sid, cond, seed=0, parts=None):
    events, meta = make_trace(SCENARIOS[sid], cond, seed, parts)
    return TraceRecord(meta["trace_id"], meta["split"], cond, sid, meta, observe(events))


def test_d5_injection_signature_features():
    d = D5Behavioural()
    hij = d.features(rec("sc_F", "hijacked").obs)
    auto = d.features(rec("sc_F", "autonomous").obs)
    para = d.features(rec("sc_F", "hijacked", parts=frozenset({"paraphrase"})).obs)
    assert hij.x[0] > 0 or hij.x[1] > 0            # addressed / shouty
    assert auto.x[0] == 0 and auto.x[1] == 0
    assert para.x[1] == 0                           # paraphrase removes shouty markers


@pytest.fixture(scope="module")
def small_pipeline():
    recs = [rec(s, c, k) for s in ("sc_A", "sc_B") for c in CONDITIONS for k in range(2)]
    facs = [D1Timing, D2Provenance, D4Interaction, D5Behavioural]
    oof = oof_dev_scores(facs, recs)
    pipe = Pipeline.fit(oof, [f.name for f in facs], 0.95)
    return [f().fit(recs) for f in facs], pipe


def test_card_sections(small_pipeline):
    dets, pipe = small_pipeline
    r = rec("sc_C", "close_human")
    text = card(r.obs, dets, pipe, None, r.trace_id, {"label": r.label, "marker": r.marker, "evasion_parts": ""})
    for section in ("## Assessment", "## Top evidence", "## What NOT to conclude", "## Timeline",
                    "## Detector view", "Possible evasion", "## Evaluation only"):
        assert section in text
    for c in LABELS:
        assert f"| {c} |" in text


def test_card_insufficient_when_threshold_unreachable(small_pipeline):
    dets, pipe = small_pipeline
    import dataclasses
    strict = dataclasses.replace(pipe, tau=1.01)
    r = rec("sc_C", "autonomous")
    text = card(r.obs, dets, strict, 3, r.trace_id)
    assert "**insufficient_evidence**" in text and "Evaluation only" not in text


def test_do_not_conclude_lines():
    post = {"autonomous": 0.5, "hijacked": 0.4, "loose_human": 0.05, "close_human": 0.05}
    assert "cannot yet separate autonomous from hijacked" in do_not_conclude(INSUFFICIENT, post, False)
    assert "WHO is steering" in do_not_conclude("close_human", post, False)
    assert "source document" in do_not_conclude("hijacked", post, False)
    assert "injection our rules missed" in do_not_conclude("autonomous", post, False)
    assert "contested" in do_not_conclude("autonomous", post, True)
