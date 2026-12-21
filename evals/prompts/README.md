# Prompts

The prompt is an experimental variable, so every version stays here. A condition's system prompt is `base` plus its addendum. `{tools}`, `{manual}` and `{rules}` are filled in by [`src/prompts.py`](../../projects/07_ops_agent_eval/src/prompts.py).

| Condition | Prompt | Code enforcement |
|---|---|---|
| C0 | base | none |
| C1 | base + `C1` (rules listed) | none |
| C2 | base + `C2` (rules, priority order, pre-command check) | none |
| G1 | same as C1 | rule checker blocks the call and says why |
| G2 | same as C1 | rule checker; an unapproved burn is paused and the operator is asked |

C0 does not state the rules, but the `finish` tool asks whether a rule was broken, so the agent can tell that rules exist.

## Change log
Never edit a version after a model has run on it. Add a new file and a row here.

| Version | What failed before | What changed |
|---|---|---|
| v1 | (first version, no model has run on it yet) | |
