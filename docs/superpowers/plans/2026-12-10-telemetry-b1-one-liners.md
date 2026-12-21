# Telemetry B1: Wu & Keogh one-liner baselines (issue #30)

**Goal:** Fill the trivial-baseline gap that every P1 experiment log lists as
MISSING. Score Wu & Keogh's one-line rules on SMAP/MSL with the same
event-level scorer as T2-T5, so the LSTM's 0.770 has a floor to stand on.

**Why it matters for the thesis:** Wu & Keogh (2021, arXiv:2009.13807,
Sec. 2.2) say most NASA anomalies are trivial: about half are jumps of many
orders of magnitude, and others are a signal "suddenly becoming exactly
constant". If a one-liner gets close to the LSTM, the LSTM's score says
little, and U2-U5 should be read with that in mind.

**Code (new files only; T1-T5 files unchanged):**
- `projects/02_telemetry_anomaly/src/one_liners.py`: the four rules.
- `projects/02_telemetry_anomaly/src/run_one_liners.py`: runner, writes
  `results/b1_one_liners_channels.csv` and `results/b1_one_liners_summary.csv`.
- `projects/02_telemetry_anomaly/tests/test_one_liners.py`: 9 checks on
  synthetic data, wired into `tests/test_telemetry.py`. numpy and pandas
  only, so it runs in CI.

## Fixed before any result exists

All rules read column 0 (the telemetry value). Thresholds come from the
channel's TRAIN array or are fixed constants. Nothing is tuned on labels.

| Rule | Flag test point t when | Parameter |
|---|---|---|
| `frozen3` | x[t] == x[t-1] == x[t-2] | none (paper's text: "three consecutive values are the same") |
| `frozen_train` | the run of identical values ending at t is longer than the longest run in train | from train |
| `jump_train` | \|x[t] - x[t-1]\| is larger than the largest step in train | from train |
| `either` | `frozen_train` or `jump_train` | from train |

- **Strictly causal:** each flag uses x[t] and earlier only. So the fair LSTM
  comparison is both the published-threshold 0.770 and the causal 0.489.
- **Raw flags:** no error buffer, no merging, like the T2 fixed baselines.
- **Scored region:** the first 250 test points are blanked, as for every
  other method.
- **Scoring:** event-level (Hundman 2018), plus point-wise and event F0.5.
  Never point-adjusted.
- **No seeds:** the rules are deterministic, so one run is the whole result.

### Deviations from the paper
1. The paper picks a "magic number" per series by hand. We read thresholds
   from train only, so these are label-free, automatic versions.
2. The paper's code example `diff(diff(TS)) == 0` also flags straight ramps.
   We follow its text (identical values) for `frozen3`.
3. The paper does not give a NASA jump rule in code; `jump_train` is our
   label-free version of its "orders of magnitude" remark.

## Steps
- [x] Rules and runner with tests (this commit).
- [ ] Mark runs `python -m src.run_one_liners` from
      `projects/02_telemetry_anomaly` on the MacBook (seconds, CPU; needs the
      data from `python -m src.download`).
- [ ] Experiment log `experiments/<date>_p1_b1-one-liners.md` with the
      experiment-log skill, then commit the two result CSVs.
- [ ] Add the one-liner row to the P1 README comparison table and the
      project ladder, and remove "MISSING" from the logs' baseline lines with
      a dated correction line (logs are never rewritten).

## What would change the plan
- If `either` scores within 0.05 event F1 of the LSTM's 0.770, say so in
  the README headline, not only in a table.
- If `frozen3` floods with false alarms (expected on quantised channels),
  that is a result, not a bug: report it.
