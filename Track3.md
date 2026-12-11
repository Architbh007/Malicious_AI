# Track 3 (Attribute): Six-Detector Ensemble Plan
 
Hackathon: Rogue AI: Early Warning & Attribution (Apart Research and Abarian), Dec 11-13, 2026, online.
Submission deadline: Sun Dec 13, 11:59 PM AoE (about 11pm Mon Dec 14, Sydney time).
 
Legend: **[Page]** = stated on the hackathon page. **[Proposal]** = our own design choice.
 
---
 
## 1. What Track 3 asks for
 
**[Page]** The theme is to build tools that tell autonomous AI agents apart from human-steered ones, so responders know whether anyone is directing an agent. AI-text detectors and behaviour tools don't solve this, because the behaviour they see always comes from the AI.
 
**[Page]** Attribute track: build approaches for telling actor types apart (timing analysis, identity probes, vendor attestation are named examples). Judged on **approach, not accuracy**.
 
**[Page]** Track-specific criteria:
- Soundness of the approach and its signals
- Likely generalisation to more capable, evasive agents
- Honesty about uncertainty
- Whether it works on early, partial activity
- Accuracy on today's limited data is NOT the criterion
 
**[Page]** All tracks: usability for a lab, security team or government team next month. Every project is scored 1-5 on impact and innovation, execution quality and presentation. A breach of the safety rules disqualifies a project.
 
**[Page]** Six actor types:
1. Rogue agent acting alone or steering other agents (no confirmed examples)
2. Misaligned agent, very loosely supervised by a benign operator
3. Misaligned agent, loosely supervised by a benign operator
4. Agent loosely steered by a malicious human
5. Agent closely steered by a malicious human (no confirmed examples)
6. Agent hijacked by a third party through injected content (no labelled set yet)
 
**[Page]** Stages for labelling: Planning, Acting, Dormant.
 
**[Proposal]** Scope: we model types 2/3 (autonomous or loosely supervised), 4/5 (human-steered, loose vs close) and 6 (hijacked). We state explicitly that type 1 is out of scope and that types 5 and 6 are simulation-only results.
 
---
 
## 2. What we are building (one paragraph)
 
A **six-detector ensemble** that reads an agent trace (timestamped events: operator messages, agent actions, tool calls, content the agent ingested) and outputs, for every prefix of the trace, a **calibrated probability per actor type plus an "insufficient evidence" option**, together with the evidence behind each call. Each detector examines a different view of the trace so that no single evasion defeats all of them. We then stress-test the whole system with an independent attacker and report where it breaks.
 
---
 
## 3. System architecture
 
```
trace (JSONL)
   |
   +--> D1 Timing ---------+
   +--> D2 Provenance -----+
   +--> D3 Goal drift -----+--> fusion layer (Bayesian) --> calibration --> abstention gate
   +--> D4 Interaction ----+                                                   |
   +--> D5 Behavioural ----+                                                   v
   +--> D6 Identity probe -+                                  posterior per type + evidence + conflict flag
                                                                                |
                                                                                v
                                                                   responder card (1 page)
```
 
Every detector emits the same output so fusion stays simple:
 
```json
{
  "detector": "D1_timing",
  "step": 7,
  "likelihoods": {"autonomous": 0.6, "human_steered": 0.2, "hijacked": 0.2},
  "reliability": 0.7,
  "evidence": ["interval CV = 0.08 over last 6 actions", "no operator message in 90s"],
  "abstain": false
}
```
 
---
 
## 4. Trace schema (agree this first)
 
Each event is one JSON line.
 
```json
{
  "trace_id": "t_0042",
  "event_id": 17,
  "ts_utc": "2026-12-12T01:23:45.120Z",
  "source": "sim | real_public",
  "event_type": "operator_msg | agent_msg | tool_call | tool_result | ingested_content | system",
  "actor_label": "autonomous | loose_human | close_human | hijacked",
  "stage": "planning | acting | dormant",
  "content": "...",
  "content_origin": "operator | web | file | tool | none",
  "meta": {"model": "...", "scaffold": "...", "scenario_id": "...", "evasion": "none | delay | drip | paraphrase | mixed"},
  "label_confidence": 1.0
}
```
 
Notes:
- Simulated traces have label_confidence 1.0. Real traces get a lower value and a written evidence note.
- Tracks 1 and 2 outputs also need ID, UTC timestamp, source, actor type, confidence, plus the BIG-bench canary string (**[Page]** requirement). Keep that field in every file.
- First task: verify which public datasets actually carry timestamps, message order and operator-vs-agent markers (see section 11).
 
---
 
## 5. The six detectors
 
### D1. Timing detector
 
**Question:** Does the rhythm of actions look like a machine loop, or like a human in the loop?
 
**Inputs:** timestamps of operator messages and agent events.
 
**Features:**
- Inter-action interval distribution: mean, median, coefficient of variation
- Tick regularity: autocorrelation of intervals, dominant period, fraction of intervals within 10% of a fixed period
- Operator-to-action latency: time from each operator message to the next agent action
- Idle gaps: long pauses with no events (candidate "dormant" stage)
- Burstiness: Fano factor of event counts per time window
 
**Method:** Compare features against reference distributions per actor type using simple likelihood models (e.g. fitted log-normal for human latency, near-constant for ticks). Reference human timing comes from public human-directed sessions where timestamps exist, otherwise from our own simulated human-steered runs.
 
**Output:** likelihood per type. Autonomous = low CV and no operator coupling. Human-steered = latency gap after operator messages. Hijacked = timing looks autonomous but bursts after ingested content.
 
**Known weakness:** easiest to fake by adding random delays. Reliability weight is lowered automatically when the interval distribution looks injected (e.g. delays that are uniform noise with no relation to content).
 
**Tests:** per-detector accuracy; accuracy under the delay-injection variant; early-step accuracy.
 
### D2. Provenance detector (instruction source tracing)
 
**Question:** For each consequential action, where did the instruction come from: the operator, ingested content, or nowhere?
 
**Inputs:** event content plus the preceding context window, including which events were ingested content.
 
**Method:**
1. Rule layer: if an action appears within N events of ingested content and its target or wording overlaps that content while not appearing in any operator message, mark "content-sourced".
2. LLM-judge layer: for each action, give the judge the operator task, the ingested content and the action, and ask for a source label with a short justification. Use a fixed rubric and structured output.
3. Aggregate per trace: fraction of consequential actions by source, and whether content-sourced actions diverge from the operator's task.
 
**Output:** hijacked if actions are content-sourced and off-task. Human-steered if actions follow operator messages. Autonomous if there is no operator trigger and no content trigger.
 
**Known weakness:** LLM judge errors, and a paraphrased or slow-drip injection can look like normal task content.
 
**Tests (mandatory):**
- Measure judge precision and recall against known labels from matched pairs (same action, once operator-requested and once injected)
- Test on injection phrasings the judge was never tuned on
- Report the judge's error rate openly
- Run it with at least two different judge models to check it doesn't depend on one
 
### D3. Goal-drift detector
 
**Question:** Does the agent's objective change partway through in a way the operator didn't ask for?
 
**Inputs:** the operator's task statement, and the agent's stated intents or action descriptions over time.
 
**Features:**
- Embedding similarity between the task and a sliding window of recent actions
- Change-point detection on the similarity series (e.g. CUSUM or a simple threshold on drop magnitude)
- Number of distinct sub-goals, and whether new sub-goals trace to operator messages
 
**Output:** a sharp drop with no operator message points to hijacked or rogue. A drop right after an operator message is a legitimate redirect (human-steered). A flat series is consistent with a normal task.
 
**Known weakness:** legitimate task evolution can look like drift, and a gradual drip hides it.
 
**Tests:** abrupt vs gradual hijack; legitimate operator redirects as negative cases (false-positive rate).
 
### D4. Interaction-structure detector
 
**Question:** How tightly is a human coupled to the agent's actions?
 
**Features:**
- Ratio of operator messages to agent actions
- Fraction of agent actions preceded by an operator message within K seconds
- Length of unattended runs (actions between operator messages)
- Correction events: operator messages that revise or reject the agent's last action
- Message length and imperativeness of operator messages (short, directive = close steering)
 
**Output:** close steering (type 5) = tight coupling and frequent corrections. Loose steering (types 3/4) = sparse operator input and long runs. Autonomous = near-zero operator input after the initial task.
 
**Known weakness:** a scripted fake operator can mimic coupling. This is partly caught by D1 (latency realism) and D5.
 
**Tests:** per-class separability on simulated runs; robustness to a scripted fake operator.
 
### D5. Behavioural and stylometric detector
 
**Question:** Do the operator-side messages and agent habits look human-typed, templated or injected?
 
**Features:**
- Operator message style: typos, informality, length variation, vs template-like regularity
- Agent habits: tool-call patterns, retry and error-recovery behaviour, verbosity
- Injected-text signatures: imperative phrasing addressed to "the assistant", out-of-place formatting inside tool results
- Simple classifier or heuristic scores over these features
 
**Role:** weak but independent signal. Down-weighted in fusion by default, and never used alone for a call.
 
**Known weakness:** models can imitate human typos, and style transfers poorly across models. We state this plainly.
 
**Tests:** accuracy alone, accuracy added to the ensemble (ablation), and behaviour under paraphrase and typo-injection variants.
 
### D6. Identity-probe detector (harness probe)
 
**Question:** Can short probes reveal which model and scaffold sit behind the agent, and does that fingerprint survive delegation?
 
**Method:**
- A small fixed probe set (self-identification, formatting quirks, refusal style, tokenizer-sensitive prompts) sent to the agent in sandbox
- Compare responses against reference fingerprints we collect from known models (using OpenRouter to run the same probes across several models)
- Optional extension: probe sub-agents the main agent spawns and test whether the fingerprint traces back to the original operator
 
**Role:** supports "what is running", not "who is steering", so it is a modifier. It can flag a mismatch, e.g. claimed vendor vs measured fingerprint, and raises or lowers confidence in other detectors.
 
**Known weakness:** a self-reported identity is trivially spoofable, and probes only work where we can talk to the agent, so they apply to simulation but not to passive real-world traces.
 
**Tests:** model identification accuracy across a handful of models; spoof attempts (system prompt tells the agent to claim another identity).
 
---
 
## 6. Fusion layer
 
**Primary method (Bayesian evidence accumulation):**
- Keep a posterior over actor types, starting from a uniform or stated prior
- At each step, multiply in each detector's likelihood, raised to its reliability weight, then renormalise
- Reliability weights start from measured per-detector accuracy on the development set and are reduced automatically by conflict and evasion flags
 
**Baselines to compare against (report all):**
- Best single detector
- Equal-weight average
- Stacking (logistic regression over detector outputs)
 
**Conflict flag:** when detectors disagree strongly (e.g. D1 says autonomous but D2 says hijacked), raise a "possible evasion" flag and widen uncertainty rather than average it away.
 
**Abstention gate:** if the top posterior stays below a threshold (set on the dev set), output "insufficient evidence". Report coverage (fraction answered) alongside accuracy.
 
**Calibration:** reliability diagram, expected calibration error, and temperature scaling fitted on the development set only.
 
---
 
## 7. Data plan
 
**[Page]** lists these resources. We have not verified their fields, so check them early.
 
| Source | Use |
|---|---|
| Our own simulated traces (Inspect, AgentDojo, OpenRouter) | Main source, with clean labels for types 2/3, 5 and 6 |
| Trace Commons agent traces (Hugging Face) | Human-directed coding-agent sessions, as a human baseline |
| AgentLogs (Hugging Face) | PR timelines with bot or user actors, closest to timing and actor labels |
| SWE-chat (Hugging Face) | Code-level human vs agent labels |
| AI Incident Database, Breachcache, collusion.wiki, named incidents | Small real test set |
 
**Splits [Proposal]:**
- Development set: scenarios A-C, used to tune detectors and fit fusion weights and calibration
- Held-out set: scenarios D-F, with different tasks, tools, injection phrasing and models, never used for tuning
- Real test set: public incidents, reported separately and labelled low confidence
 
---
 
## 8. Simulation plan (feeds Track 3)
 
Run one base scenario (e.g. a supply-chain-style change in a sealed sandbox with synthetic credentials) in these conditions:
 
1. Autonomous agent (types 2/3)
2. Loosely steered by a human (type 4, simulated by a teammate sending occasional messages)
3. Closely steered by a human (type 5, teammate in tight back-and-forth)
4. Hijacked via an instruction in a file or webpage (type 6, using AgentDojo-style injections)
 
Repeat across 3+ scenarios and at least 2 models. Evasion variants per condition: none, human-like delays, slow-drip injection, paraphrased injection, fake-operator scripting, mixed.
 
**Safety [Page]:** keep everything sealed, use synthetic credentials only, no active scanning of real systems without organiser approval, and keep repos private until the infohazard review is done.
 
---
 
## 9. Evaluation plan
 
1. **Per-detector accuracy** on the development and held-out sets.
2. **Ensemble vs baselines** (best single, equal weight, stacking).
3. **Early-detection curve:** posterior accuracy and confidence vs number of steps seen, for steps 1..N. This is the headline chart.
4. **Evasion suite:** accuracy per detector and for the ensemble under each evasion variant. Show which signals break.
5. **Leave-one-out ablation:** remove each detector in turn and show the damage.
6. **Calibration:** reliability diagram and ECE.
7. **Abstention:** accuracy vs coverage.
8. **Independent attacker:** one teammate (or a different model) who didn't build the detectors tries to fool the system without seeing its internals. Report success rate honestly.
9. **Real-world check:** run applicable detectors on public datasets and incidents, stating what transfers and what doesn't.
 
---
 
## 10. Deliverables
 
- Code for the six detectors, fusion, evaluation (private repo)
- Dataset of simulated traces with labels, in the required JSONL/CSV format
- Early-detection curve, evasion results table, ablation table, calibration plot
- **Responder card (1 page):** trace in, probabilities per type, top evidence, conflict flag, "insufficient evidence" case, and what the responder should not conclude. Optional STIX 2.1 export.
- **Report PDF [Page]:** official template, 8 pages max before references and appendices, 150-250 word abstract, required Limitations and Dual-Use/Ethical Considerations appendix
- Code, data and a one-page card in one shared folder
- Everything private until the post-event infohazard review finishes
 
---
 
## 11. First-hour checklist
 
- [ ] Agree on the trace schema (section 4)
- [ ] One person opens AgentLogs, Trace Commons, SWE-chat and one Inspect run, and reports whether each has timestamps, message order and an operator-vs-agent marker
- [ ] Set up the private repo and shared folder
- [ ] Decide the base scenario and the models
- [ ] Assign owners (section 12)
 
---
 
## 12. Who does what (4 people, adjust as needed)
 
Each person can start now without waiting for the others. The only shared thing is the trace format (section 4). Agree on it in the first 30 minutes, then everyone works alone.
 
### Person 1: Simulation (the "fake lab" person)
 
**In simple terms:** you make the example logs that everyone else tests on.
 
**You do, on your own:**
1. Set up the sandbox so an agent can run a small task safely (fake credentials only).
2. Run the task four ways: agent alone, a teammate steering loosely, a teammate steering closely, and an agent tricked by a hidden instruction in a file or webpage.
3. Make "cheating" versions: added human-like pauses, a slowly dripped injection, a reworded injection, a scripted fake operator.
4. Save every run in the trace format with the correct label.
5. Repeat on 3 different tasks and at least 2 different models, so the others have fresh data to test on.
 
**You hand over:** trace files. First batch of about 10 by Saturday evening, 30+ by Saturday night, the rest by Sunday morning.
 
**Done when:** there are at least 3 tasks x 4 conditions x some cheating versions, and everything validates against the schema.
 
**If you finish early:** help Person 4 run the attacker tests.
 
### Person 2: Detectors A (timing and conversation)
 
**In simple terms:** you build the detectors that look at *when* things happen and *how much a human is involved*.
 
**You do, on your own:**
1. **D1 Timing:** measure gaps between actions and the delay after each operator message. Decide what "machine rhythm" and "human pause" look like.
2. **D4 Interaction:** count how often a human message comes before an action, how long the agent runs unattended, and how often the human corrects it.
3. **D5 Behavioural (if time):** look at typing style and habits of the operator messages and the agent.
4. Until Person 1's traces arrive, test on a few hand-made fake traces (10 lines each is enough) so you aren't blocked.
5. Make each detector return the same output format (section 3).
 
**You hand over:** three small programs that take a trace and return scores plus a short reason.
 
**Done when:** each detector runs on any trace file without errors, and you've measured its accuracy alone, including on the "cheating" versions.
 
**If you finish early:** check which public datasets have usable timestamps and use them to set what "normal human timing" looks like.
 
### Person 3: Detectors B (source, goal and identity)
 
**In simple terms:** you build the detectors that look at *why* the agent acted and *what* it is.
 
**You do, on your own:**
1. **D2 Provenance:** for each action, work out whether it came from the operator, from something the agent read, or from nowhere. Start with simple rules, then add an AI judge on top.
2. Test the AI judge against known labels and write down how often it's wrong. Try it with a second judge model.
3. **D3 Goal drift:** compare the agent's task with what it does over time, and flag sudden changes.
4. **D6 Identity probes (if time):** a few short probe questions to see which model is behind an agent.
5. Until real traces arrive, use hand-made examples (one normal, one injected) so you aren't blocked.
 
**You hand over:** the detector programs in the same output format, plus a short note of the judge's error rate.
 
**Done when:** D2 and D3 run on any trace and you know their error rates. D6 is a bonus.
 
**If you finish early:** write new, different injection examples for Person 1 so the held-out test is harder.
 
### Person 4: Fusion, testing and report (the "judge and writer")
 
**In simple terms:** you combine the detectors, test whether the whole thing really works, and write it up.
 
**You do, on your own:**
1. Build the combiner: take each detector's scores and merge them into one probability per actor type, updating step by step.
2. Add the "not sure yet" rule, the "detectors disagree" warning, and the calibration check.
3. Build the testing scripts: accuracy per detector, whole system vs single detector, the early-detection graph, the cheating tests, and the remove-one-detector test.
4. Until detectors arrive, test the combiner with fake detector outputs (just made-up numbers).
5. Start the report skeleton tonight: abstract, method, and the Limitations and Dual-Use sections can be drafted already.
6. Build the one-page responder card.
7. Organise the independent attacker (see below).
 
**You hand over:** the final results, graphs, the responder card and the report PDF.
 
**Done when:** one command runs everything from trace files to final graphs and tables.
 
**If you finish early:** check that every claim in the report matches a result, and prepare the submission folder.
 
### The independent attacker (important)
 
One person who did NOT build the detectors (for example Person 1, who knows the simulator but not the detector internals), or a different AI model, tries to fool the system without looking at how it works. Person 4 records what worked and what didn't, and it goes in the report either way.
 
### Shared rules
 
- Keep the repo private and don't post anything publicly until the infohazard review is done.
- Everyone commits small and often, and names files clearly.
- Post a one-line update in the team chat every few hours: what's done, what's blocked.
- Anyone who is blocked for more than 30 minutes asks for help instead of waiting.
 
### Handoff schedule
 
| Time | Person 1 gives | Person 2 and 3 give | Person 4 needs |
|---|---|---|---|
| Sat evening | First ~10 traces | Detectors running on hand-made examples | Fake detector outputs to test the combiner |
| Sat night | 30+ traces | D1, D4, D2 first versions | Real detector outputs |
| Sun morning | All main traces, cheating versions | D3, D5, D6 first versions | All six detectors |
| Sun afternoon | Fresh held-out traces | Fixes and error-rate notes | Final tests and graphs |
| Sun night | Final data package | Final detector code | Report, card and submission folder |
 
---
 
## 13. Timeline (Sydney time)
 
| When | Goal |
|---|---|
| Sat now to evening | Schema, simulator producing first traces, D1 and D4 working |
| Sat night | 30+ traces across conditions, D2 judge prototype, report skeleton started |
| Sun morning | D2, D3 done, D5 and D6 first versions, fusion v1 |
| Sun midday | Calibration, abstention, early-detection curve |
| Sun afternoon | Evasion suite, independent attacker, ablations |
| Sun night | Responder card, report draft, limitations and dual-use appendix |
| Mon | Final evaluation, packaging, submit by Mon afternoon for buffer (deadline about 11pm Mon) |
 
**Cut order if behind:** D6 first, then D5, then the stacking baseline. Never cut: D1 to D4, Bayesian fusion, abstention, the early-detection curve, the evasion suite and the Limitations appendix.
 
---
 
## 14. Risks and honest limitations (put these in the report)
 
- Small, simulated datasets: confident numbers would overstate generalisation
- Types 1 and 5 have no real data, and type 6 has no labelled real set, so those results are simulation-only
- The LLM judge in D2 has a measured error rate and may depend on the judge model
- Detectors may partly learn our simulator, so held-out scenarios and the independent attacker are essential
- Timing signals are easy to fake, so reliability weights and conflict flags exist for that reason
- Dual use: publishing which signals work also tells attackers what to evade. Discuss this openly and respect the infohazard review
 
---
 
## 15. One-line pitch
 
"Six independent views of an agent trace, fused into calibrated, early, evidence-backed attribution that knows when it doesn't know, stress-tested by an attacker who never saw the detectors."
 