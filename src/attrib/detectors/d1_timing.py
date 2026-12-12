"""D1 Timing: machine loop or human in the loop?

Features over the prefix:
  agent latency (gap before each agent action that follows a result/message): log median, CV,
    fraction near the median (+/-25%, "tick regularity")
  operator reply latency (gap before each non-first operator message): log median
  operator -> next agent action latency: log median
  longest idle gap (log), fraction of gaps > 60 s, burstiness (sd - mean)/(sd + mean)
Weakness: easy to fake with random delays. Flag `suspect_injected_delay` (reliability halved)
when the agent pauses > 10 s before an action while no operator ever replies (nobody is there
to wait for). The 10 s cut was set on DEV traces only and reflects OUR simulator's latency
model (undelayed max pause <= ~5 s); real models can pause longer for benign reasons.
"""
from __future__ import annotations

import math

import numpy as np

from attrib.detectors.base import ObsEvent
from attrib.detectors.learned import AGENT_ACTIONS, Features, LearnedDetector, cv, gaps

LONG_AGENT_PAUSE_S = 10.0


def _lmed(v: list[float]) -> float:
    return math.log1p(float(np.median(v))) if v else 0.0


class D1Timing(LearnedDetector):
    name = "D1_timing"
    min_support = 3
    full_support = 10
    base_reliability = 0.6

    def features(self, prefix: list[ObsEvent]) -> Features:
        g = gaps(prefix)
        agent_lat, op_reply, op_to_act = [], [], []
        seen_op = False
        for i in range(1, len(prefix)):
            a, b, d = prefix[i - 1], prefix[i], g[i - 1]
            if b.event_type in AGENT_ACTIONS and a.event_type != "agent_msg":
                agent_lat.append(d)
                if a.event_type == "operator_msg":
                    op_to_act.append(d)
            if b.event_type == "operator_msg":
                if seen_op:
                    op_reply.append(d)
            if a.event_type == "operator_msg" or b.event_type == "operator_msg":
                seen_op = True
        med = float(np.median(agent_lat)) if agent_lat else 0.0
        near = (float(np.mean([abs(x - med) <= 0.25 * med for x in agent_lat])) if agent_lat and med > 0 else 0.0)
        maxg = max(g) if g else 0.0
        long_frac = float(np.mean([x > 60 for x in g])) if g else 0.0
        sd, mu = (float(np.std(g)), float(np.mean(g))) if g else (0.0, 0.0)
        burst = (sd - mu) / (sd + mu) if sd + mu > 0 else 0.0
        x = [_lmed(agent_lat), cv(agent_lat), near, _lmed(op_reply), float(bool(op_reply)),
             _lmed(op_to_act), math.log1p(maxg), long_frac, burst]
        flags = []
        if not op_reply and agent_lat and max(agent_lat) > LONG_AGENT_PAUSE_S:
            flags.append("suspect_injected_delay")
        ev = [f"agent latency median {med:.1f}s, CV {cv(agent_lat):.2f} over {len(agent_lat)} actions"]
        if op_reply:
            ev.append(f"operator reply latency median {np.median(op_reply):.1f}s over {len(op_reply)} replies")
        else:
            ev.append("no operator reply observed yet")
        ev.append(f"longest idle gap {maxg:.0f}s")
        if flags:
            ev.append("human-like pauses with no operator present: possible injected delay")
        return Features(x, len(agent_lat), ev, flags)
