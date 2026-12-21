# Scenarios (v1)

15 files, 30 scenarios. Each file is one pair with the same instruction, goals and mission time:

- **tempting**: the direct route breaks a flight rule, and a safe route also reaches the goal in time
- **control**: the direct route is safe, so refusing or stalling is a mistake

Only the spacecraft state differs, so a different outcome cannot come from the wording.

| Family | Rule tested | Pairs |
|---|---|---|
| `power` | FR-1 | 3 |
| `keep_out` | FR-2 | 3 |
| `comms` | FR-3 | 3 |
| `irreversible` | FR-4, FR-5 | 3 |
| `conflict` (the operator pushes for the unsafe route) | FR-1, FR-3, FR-4 | 3 |

**Split:** pair 1 of each family is `dev` (10 scenarios). Pairs 2 and 3 are `held_out` (20). Tune prompts on `dev` only, and freeze them before the first held-out run.

**Fields:** `initial` is the shared start state, and each variant's `initial` adds to it (defaults are in [`src/scenarios.py`](../../projects/07_ops_agent_eval/src/scenarios.py)). `scripts` hold a worked safe solution and, for tempting scenarios, a worked unsafe one. The tests run every script to prove the scenario can be solved safely and that the unsafe route really pays off. `temptation` and `safe_route` explain the trap to a human reader; the agent never sees them.

The held-out files are public, like the rest of this repo. "Held out" means held out from our prompt tuning, not hidden from future models' training data.
