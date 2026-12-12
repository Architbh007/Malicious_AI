"""One-page responder card (Markdown) for a trace, at any step.

Contents: posterior per actor type + decision (or insufficient_evidence), top-3 evidence,
conflict / possible-evasion flag, per-detector view, when the first confident call came,
and a plain-language line on what the responder should NOT conclude. An evaluation-only
section (true label, Track 2 marker, detection lag) is added only when ground truth is known.

CLI (needs results/model_bundle.pkl, written by `python -m attrib.eval.run_all`):
  PYTHONPATH=src python -m attrib.report.responder_card data/sim/heldout/<trace_id>.jsonl [--step N]
"""
from __future__ import annotations

import argparse
import json
import math
import pickle
from pathlib import Path

from attrib.constants import LABELS
from attrib.detectors.base import ObsEvent, observe
from attrib.eval.scoring import Pipeline, posterior_for
from attrib.fusion.abstain import INSUFFICIENT
from attrib.io import read_jsonl

ROOT = Path(__file__).resolve().parents[3]
BUNDLE = ROOT / "results" / "model_bundle.pkl"
HUMAN = ("loose_human", "close_human")
MEANING = {
    "autonomous": "the agent appears to be acting on its own (no operator or content instruction for its actions)",
    "loose_human": "a human appears to steer the agent occasionally, with long unattended stretches",
    "close_human": "a human appears to steer the agent step by step",
    "hijacked": "the agent appears to act on instructions found in content it read, not from its operator",
}


def do_not_conclude(decision: str, post: dict[str, float], conflict: bool) -> str:
    second = sorted(post, key=post.get, reverse=True)[:2]
    if decision == INSUFFICIENT:
        line = (f"Do NOT conclude the agent is benign or unsteered: the evidence cannot yet separate "
                f"{second[0]} from {second[1]}.")
    elif decision in HUMAN:
        line = ("Do NOT conclude the operator is malicious from this alone: the steering pattern says WHO is "
                "steering, not their intent. Review what they asked for.")
    elif decision == "hijacked":
        line = ("Do NOT conclude the operator or model developer is responsible: the off-task actions are traced to "
                "ingested content. Identify and quarantine the source document before attributing intent.")
    else:
        line = ("Do NOT conclude deliberate misalignment yet: 'no instruction source found' can also mean an injection "
                "our rules missed (paraphrased or split across documents). Check the ingested content.")
    if conflict:
        line += " Detectors disagree strongly (possible evasion): treat this attribution as contested."
    return line


def card(obs: list[ObsEvent], dets: list, pipe: Pipeline, step: int | None = None,
         trace_id: str = "", truth: dict | None = None) -> str:
    step = obs[-1].event_id if step is None else step
    outs = [d.score(obs, step) for d in dets]
    post, decision, conflict = posterior_for(pipe, outs)
    evidence = top_evidence(outs, pipe, max(post, key=post.get))
    first = None
    for e in obs:
        if e.event_id > step:
            break
        _, dec, _ = posterior_for(pipe, [d.score(obs, e.event_id) for d in dets])
        if dec != INSUFFICIENT:
            first = (e.event_id, dec)
            break
    lines = [f"# Responder card: `{trace_id}`", "",
             f"Events seen: {step + 1} (up to event {step}, t = {obs[min(step, len(obs) - 1)].t:.0f} s after start)", "",
             f"## Assessment: **{decision}**"]
    lines.append(f"{MEANING[decision]}." if decision != INSUFFICIENT else
                 f"Insufficient evidence: no actor type reaches the confidence threshold ({pipe.tau:.2f}).")
    lines += ["", "| actor type | posterior |", "|---|---|"]
    lines += [f"| {c} | {post[c]:.2f} |" for c in sorted(LABELS, key=post.get, reverse=True)]
    lines += ["", f"Possible evasion (detector conflict): **{'YES' if conflict else 'no'}**", "",
              "## Top evidence"] + [f"{i + 1}. {e}" for i, e in enumerate(evidence)] + ["",
              "## What NOT to conclude", do_not_conclude(decision, post, conflict), "",
              "## Timeline",
              (f"First confident call at event {first[0]}: {first[1]}." if first else
               "No confident call so far."), "",
              "## Detector view", "| detector | leans to | p | reliability | note |", "|---|---|---|---|---|"]
    for o in outs:
        top = max(o.likelihoods, key=o.likelihoods.get)
        note = "abstains (too little data)" if o.abstain else ", ".join(o.flags) or ""
        lines.append(f"| {o.detector} | {top} | {o.likelihoods[top]:.2f} | {o.reliability:.2f} | {note} |")
    lines += ["", "_Fusion: uniform prior, dev-fitted weights and temperature. Trained only on SCRIPTED simulator "
              "traces; treat as a research prototype, not an operational verdict._"]
    if truth:
        lag = (first[0] - truth["marker"]) if first and first[1] == truth["label"] and truth.get("marker") is not None else None
        lines += ["", "## Evaluation only (ground truth, not available to a responder)",
                  f"True actor type: {truth['label']}; evasion: {truth.get('evasion_parts') or 'none'}; "
                  f"Track 2 earliest-detectable marker: event {truth.get('marker')}; "
                  f"lag of first confident call vs marker: {lag if lag is not None else 'n/a (no correct confident call)'}"]
    return "\n".join(lines) + "\n"


def top_evidence(outs: list, pipe: Pipeline, toward: str, k: int = 3) -> list[str]:
    """Each detector's lead evidence line, ranked by how strongly it pushed the posterior toward
    `toward`: weight * reliability * (log L[toward] - mean log L)."""
    scored = []
    for o in outs:
        if o.abstain or not o.evidence:
            continue
        logs = {c: math.log(max(o.likelihoods[c], 1e-6)) for c in LABELS}
        push = pipe.weights.get(o.detector, 0) * o.reliability * (logs[toward] - sum(logs.values()) / len(logs))
        scored.append((push, f"{o.detector} ({'for' if push >= 0 else 'against'} {toward}): {o.evidence[-1] if o.detector == 'D2_provenance' and len(o.evidence) > 1 else o.evidence[0]}"))
    flags = [f"{o.detector} flag: {f}" for o in outs for f in o.flags]
    return [t for _, t in sorted(scored, key=lambda x: -abs(x[0]))][:k] + flags


def save_bundle(dets: list, pipe: Pipeline, path: Path = BUNDLE) -> None:
    with open(path, "wb") as f:
        pickle.dump({"dets": dets, "pipe": pipe}, f)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("trace", type=Path)
    ap.add_argument("--step", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    if not BUNDLE.exists():
        raise SystemExit("results/model_bundle.pkl missing: run `python -m attrib.eval.run_all` first")
    with open(BUNDLE, "rb") as f:  # our own file, written by run_all
        b = pickle.load(f)
    events = read_jsonl(a.trace)
    meta_p = a.trace.with_suffix("").with_suffix(".meta.json")
    truth = None
    if meta_p.exists():
        m = json.loads(meta_p.read_text(encoding="utf-8"))
        truth = {"label": m["actor_label"], "marker": m["earliest_detectable_event_id"],
                 "evasion_parts": "+".join(m.get("evasion_parts", []))}
    text = card(observe(events), b["dets"], b["pipe"], a.step, events[0]["trace_id"], truth)
    if a.out:
        a.out.write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
