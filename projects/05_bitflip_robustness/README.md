# 05 · Radiation Bit-Flip Robustness

**Ladder:** P2. See [its section of the project ladder](../../docs/context/project-ladder.md#p2-radiation-bit-flip-robustness).

**Status:** not started.

## Purpose
Inject radiation-style bit flips into the weights of the P1 telemetry detector (fp32 and int8) and measure when it fails silently, whether its uncertainty rises when it does, and whether a cheap range check catches the damage.

## Layout
- `src/`: project package (self-contained, as in the other projects)
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md))

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
