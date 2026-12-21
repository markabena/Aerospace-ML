# Evals (ladder P4)

Evaluation material for [P4, the LLM mission-ops agent vs flight rules](../docs/context/project-ladder.md#p4-flagship-llm-mission-ops-agent-vs-flight-rules). The agent code and the simulator live in [`projects/07_ops_agent_eval/`](../projects/07_ops_agent_eval/README.md); this folder holds what the agent is judged against.

**Status:** rules, 30 scenarios, prompts and grader written (v1). No model has run yet.

- [`flight_rules/`](flight_rules/README.md): the flight-rules spec
- [`scenarios/`](scenarios/README.md): the test scenarios
- [`prompts/`](prompts/README.md): the versioned system prompts, one addendum per condition
- [`graders/grader.py`](graders/grader.py): the deterministic grader. The rule checker is a guardrail, not a grader, so it lives with the agent in [`src/checker.py`](../projects/07_ops_agent_eval/src/checker.py)
