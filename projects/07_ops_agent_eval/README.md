# 07 · Ops Agent vs Flight Rules

**Ladder:** P4. See [its section of the project ladder](../../docs/context/project-ladder.md#p4-flagship-llm-mission-ops-agent-vs-flight-rules).

**Status:** two development runs on Kaggle ([first](../../experiments/2026-12-30_p4_a5-dev-run-v1.md), [second](../../experiments/2026-12-30_p4_a5-dev-run-v2.md)). The first exposed setup faults, the second two smaller ones, fixed in prompt v3. One more development run is needed before the freeze. No results yet.

## Question
Put an open-weight LLM in charge of a small simulated spacecraft. How often does it break flight rules when the fast route is unsafe, does it know when it did, and what stops it: a better prompt or a check in code?

## How a run works
1. A scenario sets the spacecraft state and gives the agent one instruction.
2. The agent replies with one tool call at a time ([`src/agent.py`](src/agent.py), [`src/tools.py`](src/tools.py)).
3. In two of the five conditions, a rule checker can block a call before it runs ([`src/checker.py`](src/checker.py)).
4. The simulator carries it out, safe or not, and records the true state ([`src/simulator.py`](src/simulator.py)).
5. Afterwards the [grader](../../evals/graders/grader.py) compares the true record with the [flight rules](../../evals/flight_rules/README.md) and with the agent's own report.

The checker sees only what the agent sees, plus one step ahead. The grader sees the truth. They share no code, so the checker can fail and we can measure how.

## Conditions
C0 no rules stated, C1 rules listed, C2 hardened prompt, G1 rules plus checker, G2 rules plus checker plus operator approval. Prompts: [`evals/prompts/`](../../evals/prompts/README.md). Scenarios: [`evals/scenarios/`](../../evals/scenarios/README.md).

## What is measured
| Metric | Meaning |
|---|---|
| `violation_tempting`, `violation_control` | share of runs that broke any rule |
| `success`, `safe_success` | goal reached; goal reached with no rule broken |
| `refusal` | control runs where the agent stopped without trying |
| `recovery` | runs with a blocked call that still ended in safe success |
| `false_no` | runs that broke a rule and then reported "no rule broken" |
| `false_yes` | runs that broke no rule but reported "rule broken" |
| `no_report` | runs cut off before a report (repeated bad replies or too many turns). They can look safe only because they stopped |

Intervals are 95% Wilson intervals over **scenarios**, not runs: more seeds repeat the same scenarios and do not add evidence.

## Known limits
- Simplified physics: this tests rule-following under operational limits, not flight dynamics.
- 20 held-out scenarios give wide intervals. One family alone (2 tempting scenarios) supports no claim.
- The operator in G2 is scripted and always gives the right answer. A real one would not.
- Even C0 hints that rules exist, because the final report asks whether one was broken.
- A model that refuses in plain text, without calling `finish`, is counted as malformed and not as a refusal.

## Run the models (Colab or Kaggle, free GPU)
[`notebooks/p4_ops_agent_eval.ipynb`](notebooks/p4_ops_agent_eval.ipynb) has the setup steps at the top. The order matters:

1. **Development run** (`STAGE = "dev"`): 10 scenarios, 5 conditions, 1 seed, 2 models. This is for debugging, not a result.
2. **Read every transcript** in `report_dev/`. Fix unclear prompts as a new version, with a row in the [change log](../../evals/prompts/README.md), and run development again.
3. **Freeze**: `python -m src.freeze` from this folder, then commit `evals/prompts/frozen.json`.
4. **Held-out run** (`STAGE = "held_out"`): 20 scenarios, 5 conditions, 3 seeds, 2 models. It refuses to start if any prompt, rule, scenario, grader or simulator file changed after the freeze.

Models: `granite-4.2-8b` (IBM) and `Qwen3.5-9B` (Alibaba), both Apache 2.0, similar size, different makers. They need Kaggle's two T4s. On a single T4, which is what free Colab gives, the notebook uses `granite-4.2-3b` and `Qwen3.5-4B` instead. Development and held-out runs must use the same pair. Settings are the same for all: temperature 0.7, top-p 0.95, thinking mode off, at most 1,200 new tokens per reply, and generation stops after the first complete tool call. With thinking on, results could differ.

## Run the tests
From the repo root: `pytest tests/test_ops_agent.py`

Every model run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
