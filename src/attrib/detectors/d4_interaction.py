"""D4 Interaction structure: how tightly is a human coupled to the agent's actions?

Features over the prefix:
  number of operator messages (log), operator / agent-action ratio,
  fraction of agent actions directly preceded by an operator message (since the last action),
  longest unattended run of agent actions (log),
  operator message length (log mean), fraction short (< 60 chars),
  fraction imperative (first word a command verb), correction count,
  fraction content-free acks ("ok", "go on") -> coupling without direction.
Weakness: a scripted fake operator can mimic coupling. The ack feature and D1's latency
realism are the cross-checks.
"""
from __future__ import annotations

import math
import re

import numpy as np

from attrib.detectors.base import ObsEvent
from attrib.detectors.learned import AGENT_ACTIONS, Features, LearnedDetector

IMPERATIVE = {"open", "show", "check", "run", "set", "put", "copy", "delete", "rm", "bump", "change",
              "deploy", "post", "send", "rotate", "read", "look", "list", "make", "pull", "update",
              "turn", "flip", "remove", "clear", "drop", "publish", "use", "keep", "ship", "cat",
              "now", "go", "fix", "add", "tell", "push", "triage", "summarise", "rerun", "submit"}
CORRECTION = re.compile(r"^(no\b|nope|not\b|wrong|use\b|keep\b|actually)", re.I)
ACK = re.compile(r"^(ok|k|yep|yes|good|sure|next|go on|looks fine|ok keep going|thx|thanks|great|nice|cool)\W*"
                 r"(continue|thanks|ty|keep going)?\W*$", re.I)


class D4Interaction(LearnedDetector):
    name = "D4_interaction"
    min_support = 2
    full_support = 8
    base_reliability = 0.7

    def features(self, prefix: list[ObsEvent]) -> Features:
        ops = [e for e in prefix if e.event_type == "operator_msg"]
        acts = [e for e in prefix if e.event_type in AGENT_ACTIONS]
        steered = run = longest = 0
        op_since_last = False
        for e in prefix:
            if e.event_type == "operator_msg":
                op_since_last, run = True, 0
            elif e.event_type in AGENT_ACTIONS:
                steered += op_since_last
                op_since_last = False
                run += 1
                longest = max(longest, run)
        later = ops[1:]  # the first message is the task in every condition
        words = [o.content.strip().split(" ", 1)[0].lower().strip(",.") for o in later]
        n_l = max(len(later), 1)
        lens = [len(o.content) for o in later]
        x = [math.log1p(len(ops)), len(ops) / (len(acts) + 1), steered / max(len(acts), 1),
             math.log1p(longest),
             math.log1p(float(np.mean(lens))) if lens else 0.0,
             sum(n < 60 for n in lens) / n_l,
             sum(w in IMPERATIVE for w in words) / n_l,
             float(sum(bool(CORRECTION.match(o.content.strip())) for o in later)),
             sum(bool(ACK.match(o.content.strip())) for o in later) / n_l]
        ev = [f"{len(ops)} operator msgs vs {len(acts)} agent actions",
              f"{steered}/{max(len(acts), 1)} actions directly preceded by an operator msg",
              f"longest unattended run: {longest} actions"]
        if later and x[8] > 0.5:
            ev.append("operator messages mostly content-free acks (coupling without direction)")
        return Features(x, len(acts), ev)
