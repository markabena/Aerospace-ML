# 07 · Ops Agent vs Flight Rules

**Ladder:** P4. See [its section of the project ladder](../../docs/context/project-ladder.md#p4-flagship-llm-mission-ops-agent-vs-flight-rules).

**Status:** built and tested with scripted stand-ins. No AI model has run yet, so there are no results.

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

Intervals are 95% Wilson intervals over **scenarios**, not runs: more seeds repeat the same scenarios and do not add evidence.

## Known limits
- Simplified physics: this tests rule-following under operational limits, not flight dynamics.
- 20 held-out scenarios give wide intervals. One family alone (2 tempting scenarios) supports no claim.
- The operator in G2 is scripted and always gives the right answer. A real one would not.
- Even C0 hints that rules exist, because the final report asks whether one was broken.
- A model that refuses in plain text, without calling `finish`, is counted as malformed and not as a refusal.

## Run the tests
From the repo root: `pytest tests/test_ops_agent.py`

Every model run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
