# Rogue AI: Early Warning & Attribution (prototype)

Private hackathon repo (Apart Research × Abarian). Brief: `CLAUDE.md`.
- **Track 2 (Simulate):** a sealed simulator producing labelled agent traces for 4 actor types × 5 evasion
  techniques, with a rule-based earliest-detectable marker per trace. See `docs/simulator_datasheet.md`.
- **Track 3 (Attribute):** 5 detectors (timing, provenance, goal drift, interaction, behavioural), Bayesian
  fusion with calibration, conflict flag and abstention, evaluation suite and responder cards.
  See `results/summary.md` and `docs/limitations.md`.

**Everything here is a research prototype trained and evaluated on SCRIPTED simulated traces.**

## Setup
Python 3.11+. `pip install -r requirements.txt` (numpy, pandas, scipy, scikit-learn, matplotlib, jsonschema, pytest;
`openai` only for optional real-LLM runs).

## Run
```
python -m pytest                                   # 232 tests (pytest adds src/ to the path)
export PYTHONPATH=src
python -m attrib.sim.generate                      # Track 2: 396 traces -> data/sim/{dev,heldout} + CSVs
python -m attrib.sim.quality                       # Track 2 dataset checks
python -m attrib.eval.run_all                      # Track 3: all tables, figures, cards -> results/ (~45 s)
python -m attrib.report.responder_card data/sim/heldout/t_D_hijacked_none_s0.jsonl [--step 10]
```
Optional (costs money; needs `OPENROUTER_API_KEY` in the environment, never in a file):
```
python -m attrib.sim.agent_runner --model <id> --usd-in <$/Mtok> --usd-out <$/Mtok> --dry-run   # estimate first
python -m attrib.sim.operator_console --scenario sc_A --condition close_human --mock           # rehearse, no API
```

## Layout
```
schema/                 JSON schemas: trace events, trace_meta
src/attrib/constants.py CANARY (placeholder!), labels, enums
src/attrib/sim/         Track 2: sandbox, scenarios A-F, conditions, evasion, scripted agent, signals,
                        generate, quality, agent_runner (real LLM), operator_console (live human)
src/attrib/detectors/   Track 3: base (observable view), d1_timing, d2_provenance (+ d2_judge), d3_goal_drift,
                        d4_interaction, d5_behavioural
src/attrib/fusion/      bayes (fusion, conflict, equal-weight baseline), abstain
src/attrib/eval/        data (held-out guard), scoring (OOF, pipeline, calibration, stacking), metrics,
                        evasion_suite, ablation, calibration_eval, provenance_eval, plots, run_all
src/attrib/report/      responder_card
docs/                   simulator_datasheet.md, limitations.md
results/                generated outputs (summary.md, CSVs, PNGs, cards/)
```

## Before submission
- Paste the official BIG-bench canary into `src/attrib/constants.py::CANARY` and regenerate data.
- Nothing is published before the infohazard review.
