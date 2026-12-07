# 06 · Runtime Assurance Shield

**Ladder:** P3. See [its section of the project ladder](../../docs/context/project-ladder.md#p3-runtime-assurance-shield).

**Status:** not started.

## Purpose
Wrap a docking controller in a Simplex runtime assurance shield, using AFRL's `safe-autonomy-sims`, and test whether the shield still keeps docking safe when the primary controller is corrupted (P2 faults) or the state is anomalous (P1 signals).

**Python 3.10.** `safe-autonomy-sims` requires Python >=3.10,<3.11, so this project uses its own Python 3.10 environment, not the repo's 3.11 one. CI runs its tests in a separate Python 3.10 job that installs only this folder's `requirements.txt`.

## Layout
- `src/`: project package (self-contained, as in the other projects)
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md))

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
