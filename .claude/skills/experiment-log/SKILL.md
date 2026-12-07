---
name: experiment-log
description: Record one Space AI Safety experiment run (config, seeds, dataset, metrics, failure cases) as a reproducible log in experiments/. Use whenever a training, evaluation or fault-injection run finishes, when Mark pastes run output or a notebook result, or before any result is discussed, written up or posted.
---

# Experiment log

Every result in this research operation must trace back to one log file. The log is the evidence; journals, write-ups and threads only point to it.

## When to use
- A run has finished (locally, on Kaggle, on Colab), whatever the outcome, including crashes and negative results.
- Mark pastes metrics, a notebook output or a results file and asks what it means. Log it first, then interpret.
- Never log a run that has not happened. Planned runs go in the journal's "Next step", not here.

## Steps
1. **Collect the facts.** Ask for, or read from the repo and run output:
   - project (P1 to P4) and the question this run answers
   - git commit hash of the code that ran (`git rev-parse --short HEAD`); if the code was uncommitted, say so in the log
   - where it ran (CPU or Kaggle/Colab GPU type) and wall-clock time
   - config: every hyperparameter that differs from defaults, or a path to the config file
   - seeds: list every seed; flag it if fewer than 3
   - dataset: name, version or download date, split, any channels or samples excluded and why
   - metrics: one value per seed, exactly as printed by the run
2. **Compute the summary only from the per-seed numbers.** Mean and standard deviation (or min to max for under 3 seeds). Do the arithmetic with code, not by eye. Do not round more than the source printed.
3. **Check the scoring rule.** For anomaly detection, confirm event-level scoring (Hundman 2018). If the run used point-adjusted scoring, mark the result INVALID and say why.
4. **Compare with baselines.** Put the run next to the baselines in docs/context/project-ladder.md, including the trivial one. If a baseline was not re-run under the same conditions, say "baseline from paper, not re-run".
5. **Write the failure cases.** At least one concrete example: channel or sample ID, what the model did, what was expected, and a figure path if one exists. "None observed" is allowed only if the run was checked for failures, and the log says how.
6. **State the verdict in one line:** supports / contradicts / inconclusive for the question, with the reason.
7. **Save** as `experiments/YYYY-MM-DD_<project>_<short-slug>.md` (lowercase, hyphens). One run or one sweep per file. Link artifacts by repo path; never paste large outputs.
8. **Tell Mark** which file to sync into the Claude.ai Project.

## Rules
- Never invent, estimate or "clean up" a number. Missing value → write `MISSING` and ask.
- Never change a log after the fact except to add a dated "Correction" line at the bottom.
- Raw data and model weights stay out of git; link where they live.

## Output template

```markdown
---
date: YYYY-MM-DD
project: P1
question: <the question this run answers>
commit: <short hash>  # or "uncommitted"
compute: <CPU | Kaggle T4 | Colab ...>, <runtime>
seeds: [0, 1, 2]
status: complete | crashed | partial
verdict: supports | contradicts | inconclusive
---

# <Short descriptive title>

## Setup
- Data: <dataset, version/date, split, exclusions>
- Model: <architecture, key sizes>
- Config: <changed hyperparameters, or path>
- Scoring: <e.g. event-level, Hundman 2018>
- Reproduce: `<exact command or notebook path>`

## Results
| Metric | Seed 0 | Seed 1 | Seed 2 | Mean ± SD |
|---|---|---|---|---|
| | | | | |

## Baselines
| Method | Metric | Source |
|---|---|---|
| <baseline> | | re-run here / from paper |
| Trivial baseline | | |

## Failure cases
1. <ID>: <what happened vs expected> — figure: <path>
2. ...

## Verdict
<One line: supports / contradicts / inconclusive, and why.>

## Notes
<Anything surprising, bugs found, what to try next.>
```
