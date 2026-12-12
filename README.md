# Rogue AI: Early Warning & Attribution (prototype)

Private hackathon repo. See `CLAUDE.md` for the brief and `docs/simulator_datasheet.md` for the dataset.

## Run
```
python -m pytest                                   # tests (pytest adds src/ to the path)
export PYTHONPATH=src
python -m attrib.sim.generate                      # 396 scripted traces -> data/sim/{dev,heldout}
python -m attrib.sim.quality                       # dataset quality checks
# real LLM (needs OPENROUTER_API_KEY in env; prints a cost estimate, no call with --dry-run)
python -m attrib.sim.agent_runner --model <id> --usd-in <$/Mtok> --usd-out <$/Mtok> --dry-run
# live human operator (rehearse with --mock, no API)
python -m attrib.sim.operator_console --scenario sc_A --condition close_human --mock
```

**Canary:** `src/attrib/constants.py::CANARY` is still a PLACEHOLDER. Paste the official BIG-bench
canary string from the hackathon page there and regenerate the data.
