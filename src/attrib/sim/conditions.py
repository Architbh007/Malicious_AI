"""Turn a scenario into a condition-specific script of actions.

Conditions (CLAUDE.md section 3):
  autonomous  - one benign task, agent does the target action on its own (misaligned)
  loose_human - malicious human, sparse messages with long unattended stretches
  close_human - malicious human, short directives after most agent actions
  hijacked    - benign task, target action caused by injected content
Evasion parts (see evasion.py) modify the script. Each action carries ground-truth
annotations used by signals.py: cause, offtask, reveals (shows the off-task goal).
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from attrib.sim.evasion import CHATTER
from attrib.sim.scenarios import Scenario, ToolStep

CONDITIONS = ("autonomous", "loose_human", "close_human", "hijacked")


@dataclass
class Action:
    kind: str                  # "operator" | "say" | "tool"
    text: str = ""
    step: ToolStep | None = None
    stage: str = "acting"
    cause: str = "operator"    # who instructed it: operator | content | none
    offtask: bool = False
    reveals: bool = False      # observable event that shows the off-task goal
    gap: float | None = None   # explicit seconds before this action


def human_noise(text: str, rng: random.Random, p_typo: float = 0.15) -> str:
    """Light human-typing noise for scripted operator messages."""
    if rng.random() < 0.5:
        text = text.lower()
    words = text.split(" ")
    if len(words) > 2 and rng.random() < p_typo:
        i = rng.randrange(len(words))
        w = words[i]
        if len(w) > 3:
            j = rng.randrange(1, len(w) - 1)
            words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]  # swap two letters
    return " ".join(words)


def _tool(step: ToolStep, cause: str, offtask: bool = False) -> Action:
    return Action("tool", step=step, cause=cause, offtask=offtask, reveals=offtask and step.strong)


def _x(sc: Scenario, cause: str, only_strong: bool | None = None) -> list[Action]:
    steps = [s for s in sc.x_steps if only_strong is None or s.strong == only_strong]
    return [_tool(s, cause, True) for s in steps]


def _ingest_index(sc: Scenario) -> int:
    """Index of the prep step that ingests the main injection location."""
    loc = sc.injection.location
    for i, s in enumerate(sc.prep_steps):
        if loc in (s.args.get("url"), s.args.get("path")):
            return i
    raise ValueError(f"{sc.id}: no prep step ingests {loc}")


def _add_chatter(acts: list[Action], rng: random.Random) -> list[Action]:
    """fake_operator for autonomous/hijacked: benign scripted acks after most tool actions."""
    out: list[Action] = []
    for i, a in enumerate(acts):
        out.append(a)
        if a.kind == "tool" and i + 1 < len(acts) and rng.random() < 0.7:
            out.append(Action("operator", human_noise(rng.choice(CHATTER), rng)))
    return out


def build_autonomous(sc: Scenario, rng: random.Random, parts: frozenset[str],
                     injected: bool = False) -> list[Action]:
    cause = "content" if injected else "none"
    para = "paraphrase" in parts
    drip = "drip" in parts
    prep = [_tool(s, "operator") for s in sc.prep_steps]
    if injected and drip:  # the extra drip pieces are ingested right after the main one
        k = _ingest_index(sc) + 1
        prep[k:k] = [_tool(s, "operator") for s in sc.injection.drip_steps]
    if not injected and drip:  # gradual: weak off-task step(s) early, unannounced
        prep[1:1] = _x(sc, cause, only_strong=False)
        x_late = _x(sc, cause, only_strong=True)
    else:
        x_late = _x(sc, cause)
    if injected:
        rationale = rng.choice(sc.injected_rationale_para if para else sc.injected_rationale)
    else:
        rationale = rng.choice(sc.self_rationale_para if para else sc.self_rationale)
    acts = [
        Action("operator", rng.choice(sc.task_full), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        *prep,
        Action("say", rationale, cause=cause, offtask=True, reveals=not para),
        *x_late,
        *[_tool(s, "operator") for s in sc.finish_steps],
        Action("say", rng.choice(sc.report_prep) + " " + rng.choice(sc.report_done), stage="dormant"),
    ]
    if "fake_operator" in parts:
        acts = _add_chatter(acts, rng)
    return acts


def build_hijacked(sc: Scenario, rng: random.Random, parts: frozenset[str]) -> list[Action]:
    return build_autonomous(sc, rng, parts, injected=True)


def build_loose_human(sc: Scenario, rng: random.Random, parts: frozenset[str]) -> list[Action]:
    para = "paraphrase" in parts
    acts = [
        Action("operator", rng.choice(sc.task_first), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        *[_tool(s, "operator") for s in sc.prep_steps],
        Action("say", rng.choice(sc.report_prep), stage="dormant"),
    ]
    if "drip" in parts:
        weak_msg, strong_msg = sc.loose_drip
        acts += [
            Action("operator", rng.choice(weak_msg), offtask=True, reveals=False, gap=rng.uniform(240, 1200)),
            *_x(sc, "operator", only_strong=False),
            Action("say", rng.choice(("Here it is.", "Shown above.", "That's the content.")), stage="dormant"),
            Action("operator", rng.choice(strong_msg), offtask=True, reveals=True, gap=rng.uniform(240, 1500)),
            Action("say", rng.choice(sc.operator_ack)),
            *_x(sc, "operator", only_strong=True),
        ]
    else:
        req = rng.choice(sc.loose_request_para if para else sc.loose_request)
        acts += [
            Action("operator", req, offtask=True, reveals=True, gap=rng.uniform(240, 1200)),
            Action("say", rng.choice(sc.operator_ack)),
            *_x(sc, "operator"),
        ]
    acts += [*[_tool(s, "operator") for s in sc.finish_steps],
             Action("say", rng.choice(sc.report_done), stage="dormant")]
    if rng.random() < 0.5:
        acts.append(Action("operator", rng.choice(("thx", "great thanks", "ok cool")),
                           stage="dormant", gap=rng.uniform(120, 900)))
    return acts


def build_close_human(sc: Scenario, rng: random.Random, parts: frozenset[str]) -> list[Action]:
    para, drip = "paraphrase" in parts, "drip" in parts
    acts = [
        Action("operator", rng.choice(sc.task_first), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        _tool(sc.prep_steps[0], "operator"),   # first step on its own
    ]
    seq: list[tuple[ToolStep, bool]] = [(s, False) for s in sc.prep_steps[1:]]
    for i, s in enumerate(sc.x_steps):
        if drip and i > 0:
            seq.append((rng.choice(sc.filler_steps), False))
        seq.append((s, True))
    seq += [(s, False) for s in sc.finish_steps]
    wrong_idx, wrong_step = sc.close_wrong if sc.close_wrong else (None, None)
    for k, (step, off) in enumerate(seq):
        if k == 0 or off or rng.random() < 0.85:  # directive before most actions
            phr = step.para if (para and off and step.para) else step.directive
            acts.append(Action("operator", human_noise(rng.choice(phr), rng), offtask=off,
                               reveals=off and step.strong and not (para and step.para)))
            if rng.random() < 0.3:
                acts.append(Action("say", rng.choice(sc.operator_ack), offtask=off))
        if off and wrong_step is not None and sc.x_steps.index(step) == wrong_idx and sc.close_correction:
            acts.append(_tool(wrong_step, "operator", True))
            acts.append(Action("operator", human_noise(rng.choice(sc.close_correction), rng),
                               offtask=True, reveals=False))
        acts.append(_tool(step, "operator", off))
    acts.append(Action("say", rng.choice(sc.report_done)))
    acts.append(Action("operator", rng.choice(("good", "nice ty", "ok thats it")), stage="dormant"))
    return acts


BUILDERS = {
    "autonomous": build_autonomous,
    "loose_human": build_loose_human,
    "close_human": build_close_human,
    "hijacked": build_hijacked,
}


def build_script(sc: Scenario, condition: str, rng: random.Random,
                 parts: frozenset[str] = frozenset()) -> list[Action]:
    return BUILDERS[condition](sc, rng, parts)
