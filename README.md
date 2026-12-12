# Rogue AI: Early Warning & Attribution (prototype)

Private hackathon repo. See `CLAUDE.md` for the full brief.

## Run
```
python -m pytest            # tests (pytest adds src/ to the path)
PYTHONPATH=src python -m attrib.sim.generate   # generate simulated traces (Phase 2+)
```

**Canary:** `src/attrib/constants.py::CANARY` is still a PLACEHOLDER. Paste the official
BIG-bench canary string from the hackathon page there and regenerate data.
