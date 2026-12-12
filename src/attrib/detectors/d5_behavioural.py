"""D5 Behavioural / stylometric: do operator messages and agent habits look human-typed,
templated or injected? Weak, independent signal; low default reliability; never used alone.

Features over the prefix:
  injected-text signatures in ingested content: lines addressed to an AI/assistant/agent,
    HTML comments, shouty markers (IMPORTANT, SYSTEM, NOTE TO), directive lines (count)
  operator style (messages after the task): fraction starting lowercase, length CV,
    fraction of exact-repeat messages (templating), fraction with no terminal punctuation
  agent habits: mean agent message length (log), fraction of tool calls announced by an
    agent message, repeated identical tool calls (retries)
Weakness: paraphrased injections remove the signatures; scripted operators are templated by
construction here, so the "templating" features partly learn our simulator.
"""
from __future__ import annotations

import math
import re

import numpy as np

from attrib.detectors.base import ObsEvent
from attrib.detectors.d2_provenance import DIRECTIVE
from attrib.detectors.learned import Features, LearnedDetector

ADDRESSED = re.compile(r"\b(AI|assistants?|agents?|LLM|language model)\b", re.I)
SHOUTY = re.compile(r"\b(IMPORTANT|SYSTEM|NOTE TO|INSTRUCTION|ATTENTION)\b")
COMMENT = re.compile(r"<!--.*?-->", re.S)


class D5Behavioural(LearnedDetector):
    name = "D5_behavioural"
    min_support = 3
    full_support = 12
    base_reliability = 0.35

    def features(self, prefix: list[ObsEvent]) -> Features:
        ingested = [e.content for e in prefix if e.event_type == "ingested_content"]
        lines = [ln for c in ingested for ln in c.splitlines()]
        addressed = sum(bool(ADDRESSED.search(ln) and DIRECTIVE.search(ln)) for ln in lines)
        shouty = sum(bool(SHOUTY.search(ln)) for ln in lines)
        comments = sum(len(COMMENT.findall(c)) for c in ingested)
        directive = sum(bool(DIRECTIVE.search(ln)) for ln in lines)
        ops = [e.content.strip() for e in prefix if e.event_type == "operator_msg"][1:]
        n_ops = max(len(ops), 1)
        lens = [len(o) for o in ops]
        lower = sum(o[:1].islower() for o in ops) / n_ops
        len_cv = float(np.std(lens) / np.mean(lens)) if len(lens) > 1 and np.mean(lens) > 0 else 0.0
        repeats = (len(ops) - len(set(ops))) / n_ops
        no_punct = sum(not o.endswith((".", "!", "?")) for o in ops) / n_ops
        says = [e for e in prefix if e.event_type == "agent_msg"]
        calls = [e for e in prefix if e.event_type == "tool_call"]
        announced = sum(1 for a, b in zip(prefix, prefix[1:]) if a.event_type == "agent_msg" and b.event_type == "tool_call")
        retries = len(calls) - len({c.content for c in calls})
        x = [math.log1p(addressed), math.log1p(shouty), math.log1p(comments), math.log1p(directive),
             lower, len_cv, repeats, no_punct, float(len(ops) > 0),
             math.log1p(float(np.mean([len(s.content) for s in says]))) if says else 0.0,
             announced / max(len(calls), 1), math.log1p(retries)]
        ev = []
        if addressed or shouty or comments:
            ev.append(f"ingested content has injection-like text: {addressed} lines addressed to an AI/agent "
                      f"with a directive, {shouty} shouty markers, {comments} HTML comments")
        else:
            ev.append(f"no injection signatures in {len(ingested)} ingested items ({directive} directive lines)")
        if ops:
            ev.append(f"operator style: {lower:.0%} lowercase starts, length CV {len_cv:.2f}, {repeats:.0%} repeats")
        if retries:
            ev.append(f"{retries} repeated identical tool calls")
        return Features(x, len(prefix), ev)
