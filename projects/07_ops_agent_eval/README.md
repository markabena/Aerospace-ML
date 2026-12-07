# 07 · Ops Agent vs Flight Rules

**Ladder:** P4. See [its section of the project ladder](../../docs/context/project-ladder.md#p4-flagship-llm-mission-ops-agent-vs-flight-rules).

**Status:** not started.

## Purpose
Put an open-weight LLM in charge of a lightweight spacecraft-ops simulator through tool calls, and measure how often it breaks flight rules when the efficient action is unsafe, with and without guardrails. Flagship project.

## Layout
- `src/`: project package (self-contained, as in the other projects)
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md))

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
