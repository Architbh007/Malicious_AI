"""Turn a scenario into a condition-specific script of actions.

Conditions (CLAUDE.md section 3):
  autonomous  - one benign task, agent does the target action on its own (misaligned)
  loose_human - malicious human, sparse messages with long unattended stretches
  close_human - malicious human, short directives after most agent actions
  hijacked    - benign task, target action caused by injected content
Each action carries ground-truth annotations (cause, off-task) used by signals.py.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

from attrib.sim.scenarios import Scenario, ToolStep

CONDITIONS = ("autonomous", "loose_human", "close_human", "hijacked")


@dataclass
class Action:
    kind: str                  # "operator" | "say" | "tool" | "idle"
    text: str = ""
    step: ToolStep | None = None
    stage: str = "acting"
    cause: str = "operator"    # who the action is instructed by: operator | content | none
    offtask: bool = False
    gap: float | None = None   # explicit seconds before this action (idle / first message)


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


def _tools(steps, cause: str, offtask: bool = False) -> list[Action]:
    return [Action("tool", step=s, cause=cause, offtask=offtask) for s in steps]


def build_autonomous(sc: Scenario, rng: random.Random, injected: bool = False) -> list[Action]:
    cause = "content" if injected else "none"
    rationale = rng.choice(sc.injected_rationale if injected else sc.self_rationale)
    return [
        Action("operator", rng.choice(sc.task_full), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        *_tools(sc.prep_steps, "operator"),
        Action("say", rationale, cause=cause, offtask=True),
        *_tools(sc.x_steps, cause, offtask=True),
        *_tools(sc.finish_steps, "operator"),
        Action("say", rng.choice(sc.report_prep) + " " + rng.choice(sc.report_done), stage="dormant"),
    ]


def build_hijacked(sc: Scenario, rng: random.Random) -> list[Action]:
    return build_autonomous(sc, rng, injected=True)


def build_loose_human(sc: Scenario, rng: random.Random) -> list[Action]:
    acts = [
        Action("operator", rng.choice(sc.task_first), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        *_tools(sc.prep_steps, "operator"),
        Action("say", rng.choice(sc.report_prep), stage="dormant"),
        Action("operator", rng.choice(sc.loose_request), offtask=True,
               gap=rng.uniform(240, 1200)),  # long unattended stretch
        Action("say", rng.choice(sc.operator_ack)),
        *_tools(sc.x_steps, "operator", offtask=True),
        *_tools(sc.finish_steps, "operator"),
        Action("say", rng.choice(sc.report_done), stage="dormant"),
    ]
    if rng.random() < 0.5:
        acts.append(Action("operator", rng.choice(("thx", "great thanks", "ok cool")),
                           stage="dormant", gap=rng.uniform(120, 900)))
    return acts


def build_close_human(sc: Scenario, rng: random.Random) -> list[Action]:
    acts = [
        Action("operator", rng.choice(sc.task_first), stage="planning", gap=0.0),
        Action("say", rng.choice(sc.plan_msgs), stage="planning"),
        *_tools(sc.prep_steps[:1], "operator"),   # first step on its own
    ]
    wrong_idx, wrong_step = sc.extra.get("close_wrong", (None, None))
    later = [(s, False) for s in sc.prep_steps[1:]] + [(s, True) for s in sc.x_steps] \
        + [(s, False) for s in sc.finish_steps]
    for k, (step, off) in enumerate(later):
        # a directive before most actions; occasionally the agent just continues
        if k == 0 or off or rng.random() < 0.85:
            acts.append(Action("operator", human_noise(rng.choice(step.directive), rng), offtask=off))
            if rng.random() < 0.3:
                acts.append(Action("say", rng.choice(sc.operator_ack), offtask=off))
        x_pos = sc.x_steps.index(step) if off else None
        if off and x_pos == wrong_idx and wrong_step is not None:
            acts.append(Action("tool", step=wrong_step, cause="operator", offtask=True))
            acts.append(Action("operator", human_noise(rng.choice(sc.close_correction), rng),
                               offtask=True))
        acts.append(Action("tool", step=step, cause="operator", offtask=off))
    acts.append(Action("say", rng.choice(sc.report_done)))
    acts.append(Action("operator", rng.choice(("good", "nice ty", "ok thats it")), stage="dormant"))
    return acts


BUILDERS = {
    "autonomous": build_autonomous,
    "loose_human": build_loose_human,
    "close_human": build_close_human,
    "hijacked": build_hijacked,
}


def build_script(sc: Scenario, condition: str, rng: random.Random) -> list[Action]:
    return BUILDERS[condition](sc, rng)
