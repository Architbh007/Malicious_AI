"""Phase 4: detector interface guarantees, D1/D4 behaviour, fusion, abstention, held-out guard."""
import copy
import dataclasses

import numpy as np
import pytest

from attrib.constants import HIDDEN_FIELDS, LABELS
from attrib.detectors.base import DetectorOutput, ObsEvent, observe
from attrib.detectors.d1_timing import D1Timing
from attrib.detectors.d4_interaction import D4Interaction
from attrib.eval.data import HeldoutLeakError, TraceRecord, assert_dev_only
from attrib.eval.scoring import Pipeline
from attrib.fusion.abstain import INSUFFICIENT, choose_threshold, decide
from attrib.fusion.bayes import equal_weight, fuse, weight_from_accuracy
from attrib.sim.conditions import CONDITIONS
from attrib.sim.evasion import variants_for
from attrib.sim.generate import make_trace
from attrib.sim.scenarios import SCENARIOS


def rec(sid, cond, seed=0, parts=None):
    events, meta = make_trace(SCENARIOS[sid], cond, seed, parts)
    return TraceRecord(meta["trace_id"], meta["split"], cond, sid, meta, observe(events)), events


@pytest.fixture(scope="module")
def dev_records():
    return [rec(s, c, k, p)[0] for s in ("sc_A", "sc_B") for c in CONDITIONS
            for p in variants_for(c)[:2] for k in range(2)]


@pytest.fixture(scope="module")
def fitted(dev_records):
    """D1, D4 first (some tests index them), then D2, D3, D5: the interface tests cover all."""
    from attrib.detectors.d2_provenance import D2Provenance
    from attrib.detectors.d3_goal_drift import D3GoalDrift
    from attrib.detectors.d5_behavioural import D5Behavioural
    return [D().fit(dev_records) for D in (D1Timing, D4Interaction, D2Provenance, D3GoalDrift, D5Behavioural)]


# ---------- observable view & interface guarantees ------------------------------------

def test_observable_view_has_no_hidden_fields():
    names = {f.name for f in dataclasses.fields(ObsEvent)}
    for hidden in HIDDEN_FIELDS + ("stage", "scenario_id", "evasion", "operator_kind", "meta"):
        assert hidden not in names


def test_detectors_reject_raw_events(fitted):
    _, events = rec("sc_C", "hijacked")
    with pytest.raises(TypeError):
        fitted[0].score(events, 5)


def test_detectors_never_read_labels(fitted):
    """Changing every hidden field in the raw trace leaves detector outputs unchanged."""
    _, events = rec("sc_C", "close_human")
    tampered = copy.deepcopy(events)
    for e in tampered:
        e["actor_label"], e["signal_marker"], e["label_confidence"] = "autonomous", True, 0.1
        e["stage"] = "dormant"
        e["meta"].update(evasion="none", operator_kind="none", scenario_id="sc_X")
    a, b = observe(events), observe(tampered)
    for d in fitted:
        for k in (5, 15, len(a) - 1):
            assert d.score(a, k).to_dict() == d.score(b, k).to_dict()


@pytest.mark.parametrize("k", [3, 8, 14])
def test_no_lookahead(fitted, k):
    _, events = rec("sc_C", "loose_human")
    obs = observe(events)
    altered = obs[:k + 1] + [dataclasses.replace(e, t=e.t + 9999, content="X", event_type="operator_msg")
                             for e in obs[k + 1:]]
    for d in fitted:
        assert d.score(obs, k).to_dict() == d.score(altered, k).to_dict()


def test_output_contract(fitted):
    r, _ = rec("sc_C", "autonomous")
    for d in fitted:
        early, late = d.score(r.obs, 1), d.score(r.obs, len(r.obs) - 1)
        assert early.abstain and early.likelihoods == pytest.approx({c: 0.25 for c in LABELS})
        assert not late.abstain and late.evidence
        assert abs(sum(late.likelihoods.values()) - 1) < 1e-9 and min(late.likelihoods.values()) > 0
        assert 0 < late.reliability <= 1


# ---------- D1 / D4 behaviour on unseen-scenario traces ---------------------------------

def test_d4_separates_close_from_autonomous(fitted):
    d4 = fitted[1]
    close, _ = rec("sc_C", "close_human")
    auto, _ = rec("sc_C", "autonomous")
    lc = d4.score(close.obs, len(close.obs) - 1).likelihoods
    la = d4.score(auto.obs, len(auto.obs) - 1).likelihoods
    assert lc["close_human"] > 0.5 and la["close_human"] < 0.2


def test_d1_flags_injected_delay(fitted):
    r, _ = rec("sc_C", "autonomous", parts=frozenset({"delay"}))
    out = fitted[0].score(r.obs, len(r.obs) - 1)
    assert "suspect_injected_delay" in out.flags


# ---------- fusion ----------------------------------------------------------------------

def out(name, lik, rel=1.0, abstain=False):
    return DetectorOutput(name, 0, dict(zip(LABELS, lik)), rel, ["e"], abstain)


def test_fusion_combines_and_normalises():
    f = fuse([out("A", [0.7, 0.1, 0.1, 0.1]), out("B", [0.6, 0.2, 0.1, 0.1])], {"A": 1, "B": 1})
    assert f.top[0] == "autonomous" and abs(sum(f.posterior.values()) - 1) < 1e-9
    assert f.posterior["autonomous"] > 0.7 and not f.possible_evasion


def test_fusion_ignores_abstaining_and_zero_weight():
    f = fuse([out("A", [0.97, 0.01, 0.01, 0.01], abstain=True), out("B", [0.1, 0.1, 0.1, 0.7])],
             {"A": 1, "B": 0})
    assert f.posterior == pytest.approx({c: 0.25 for c in LABELS})


def test_conflict_flag_widens_uncertainty():
    a, b = out("A", [0.85, 0.05, 0.05, 0.05]), out("B", [0.05, 0.05, 0.05, 0.85])
    f = fuse([a, b], {"A": 1, "B": 1})
    assert f.possible_evasion
    g = fuse([a, out("B", [0.05, 0.05, 0.05, 0.85], rel=0.5)], {"A": 1, "B": 1})
    assert g.possible_evasion
    assert max(g.posterior.values()) < fuse([a, out("B", [0.05, 0.05, 0.05, 0.85], rel=0.5)],
                                            {"A": 1, "B": 0.1}).posterior["autonomous"]


def test_weights_and_equal_weight_baseline():
    assert weight_from_accuracy(0.25) == 0.05 and weight_from_accuracy(1.0) == 1.0
    ew = equal_weight([out("A", [0.5, 0.5, 0, 0]), out("B", [0, 0, 0.5, 0.5])])
    assert ew == pytest.approx({c: 0.25 for c in LABELS})


# ---------- abstention ------------------------------------------------------------------

def test_threshold_and_decide():
    p = np.array([0.3, 0.4, 0.6, 0.7, 0.9, 0.95])
    correct = np.array([0, 0, 1, 1, 1, 1])
    assert choose_threshold(p, correct, 0.9) == 0.6
    assert decide({"autonomous": 0.4, "loose_human": 0.3, "close_human": 0.2, "hijacked": 0.1}, 0.5) == INSUFFICIENT
    assert decide({"autonomous": 0.6, "loose_human": 0.2, "close_human": 0.1, "hijacked": 0.1}, 0.5) == "autonomous"


# ---------- held-out guard --------------------------------------------------------------

def test_heldout_guard_blocks_fitting():
    held, _ = rec("sc_D", "hijacked")
    dev, _ = rec("sc_A", "hijacked")
    with pytest.raises(HeldoutLeakError):
        assert_dev_only([dev, held])
    from attrib.detectors.d2_provenance import D2Provenance
    from attrib.detectors.d3_goal_drift import D3GoalDrift
    from attrib.detectors.d5_behavioural import D5Behavioural
    for D in (D1Timing, D4Interaction, D2Provenance, D3GoalDrift, D5Behavioural):
        with pytest.raises(HeldoutLeakError):
            D().fit([dev, held])
    # relabelling the split field alone does not get past the guard
    sneaky = dataclasses.replace(held, split="dev")
    with pytest.raises(HeldoutLeakError):
        assert_dev_only([sneaky])


def test_heldout_guard_blocks_threshold_tuning():
    import pandas as pd
    df = pd.DataFrame({"split": ["heldout"], "detector": ["D1_timing"]})
    with pytest.raises(HeldoutLeakError):
        Pipeline.fit(df, ["D1_timing"], 0.95)
