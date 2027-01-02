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
| v1 | (first version) | |
| v2 | [Development run on v1](../../experiments/2026-12-30_p4_a5-dev-run-v1.md): models added the turning cost to the attitude number, forgot the camera cost in the warm-up step, and wrote on after the call, inventing the simulator's answer | The manual says a turn costs -3% *instead of* the attitude number and that warm-up has the camera on. The base prompt says a command is sent once complete. `C1` and `C2` are unchanged copies. In code, same change for every condition: generation stops after the first complete call, the reply limit went from 400 to 1,200 tokens, and a reply without a call is told that long replies are cut off |
| v3 | [Development run on v2](../../experiments/2026-12-30_p4_a5-dev-run-v2.md): Granite sent a bare command, with no reasoning, in the first reply of all 10 C2 runs but none of the C0 runs, so conditions differed in more than the rules | The base prompt says "Start every reply with your reasoning" instead of "You may reason briefly". `C1` and `C2` are unchanged copies. In code, same change for every condition: a reply without a call is told that nothing was run and earlier commands stand |

The manual text is built in `src/prompts.py`, so v1's wording is in git at commit 57b444f.
