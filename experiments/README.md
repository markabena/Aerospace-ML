# Experiment logs

One markdown file per run. A run is anything that produces a number: a training job, an evaluation, a fault-injection sweep, a scoring pass over saved outputs. The log is written before the result is discussed anywhere else (journal, write-up, thread, chat).

## File name
`YYYY-MM-DD_<project>_<phase>-<short-name>.md`, for example `2026-11-30_p1_t3-lstm-dynamic-threshold.md`. The date is the day the results were committed.

## Front matter
Every log starts with YAML front matter holding at least these keys (checked by `tests/test_docs.py`):

| Key | What goes in it |
|---|---|
| `date` | Day the results were committed (`git log` of the results file) |
| `project` | Ladder project: P1, P2, P3 or P4 |
| `question` | The one question this run answers |
| `commit` | Git commit that produced or added the results |
| `compute` | Where it ran (local CPU, local GPU, Kaggle GPU, Colab GPU) |
| `seeds` | List of seeds; at least 3 for any claim |
| `status` | `planned`, `running`, `complete` or `abandoned` |
| `verdict` | One line: what the numbers say, including the failure |

Logs written after the fact also carry `backfilled: true`. Anything that was not recorded at the time is written `MISSING`, never estimated.

## Body
Setup (data, split, config), metrics with seeds and spread, the baselines it is compared with, failure cases, and links to the results files.

## How to write one
Use the `experiment-log` skill (shared with the Claude.ai Project). The skill file is not in this repo yet; until it is, follow the fields above and copy the layout of an existing log.

## Rules
- Event-level scoring for anomaly detection (Hundman et al. 2018). Never point-adjusted F1 as a result.
- At least 3 seeds for any claim, reported as mean and spread.
- Failure cases are always reported.
- Every number is copied from a committed results file.
