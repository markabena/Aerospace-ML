# Telemetry U2: MC-dropout predictive intervals (issue #6)

**Goal:** Turn the T3 forecaster into one that says how sure it is, and
measure whether that is honest. For each SMAP/MSL channel and 3 seeds, build
MC-dropout predictive intervals at 50/80/90/95% and compare empirical
coverage with the nominal level.

**Why it matters for the thesis:** P1's question is whether the detector's
uncertainty is calibrated. U2 is the first, cheapest answer. U3 (conformal)
is judged against it, and P2 reuses the same weights to ask whether bit flips
move the uncertainty.

**Code (new files only; T1-T5 files unchanged):**
- `projects/02_telemetry_anomaly/src/intervals.py`: Gaussian intervals,
  coverage, width, calibration error, label mask. numpy only, runs in CI.
- `projects/02_telemetry_anomaly/src/mc_dropout.py`: dropout-on sampling of
  the T3 `Forecaster` (torch).
- `projects/02_telemetry_anomaly/src/run_mc_dropout.py`: resumable
  overnight runner and summariser.
- Tests: `tests/test_intervals.py` (CI), `tests/test_mc_dropout.py` and
  `tests/test_run_mc_dropout.py` (torch; skipped in CI like the other
  torch tests), all wired into the root `tests/test_telemetry.py`.

## Fixed before any result exists

- **Model:** the T3 forecaster, same config and same seeds 0, 1, 2. T3 saved
  errors, not weights, so U2 retrains. Weights are now saved
  (`data/processed/u2_mc/seed{s}/{chan}/model.pt`, git-ignored) for U3, U4
  and P2.
- **Retrain check:** the dropout-off forecast is scored with the published
  dynamic threshold. Event F1 should land near T3's 0.770 +/- 0.024. If it
  is off by more than about 0.03, stop and find out why before reading the
  coverage numbers.
- **Sampling:** 50 forward passes with only the Dropout layers in training
  mode (p = 0.3, as trained). mu = sample mean, sigma_mc = sample std.
  Torch seed = run seed, so reruns give the same samples.
- **Two sigmas, both reported:**
  - `mc`: sigma_mc alone (Gal & Ghahramani 2016).
  - `mc+noise`: sqrt(sigma_mc^2 + sigma_noise^2), with sigma_noise the RMSE
    of mu on the channel's own validation windows, the last 20% of train
    (Zhu & Laptev 2017). Nothing from test or labels.
- **Intervals:** Gaussian central intervals mu +/- z * sigma.
- **Target:** one step ahead, test column 0, every point from index 250 on.
- **Coverage on normal points is the headline.** Labelled anomaly windows
  are reported separately, since an interval should *not* cover an anomaly.
  Labels only split the points; nothing is fitted on them.
- **Pooling:** coverage counts are summed over channels per spacecraft
  (SMAP, MSL, ALL), per seed, then mean and std over the 3 seeds. Channel P-2
  has two label rows and is counted once per row, as in T2-T5.
- **Calibration error:** mean |coverage - level| over 19 levels 0.05..0.95
  on normal points (Kuleshov et al. 2018).
- **Per-channel spread:** share of label rows whose 90% coverage on normal
  points is within 0.05 of 0.90.

## Steps

1. Mark runs `python -m src.run_mc_dropout` from
   `projects/02_telemetry_anomaly/` (MacBook overnight, or Kaggle with
   `--device cuda`). It skips finished channels, so it can be stopped and
   restarted.
2. Write the experiment log in `experiments/` with the
   `experiment-log` skill before any result is discussed.
3. Add the result to the README and the project ladder with dated lines.

## What would change the plan

- **Retrain check fails:** fix the retrain first; coverage on a different
  model says nothing about T3.
- **`mc` badly under-covers and `mc+noise` is close:** expected from the
  literature; U3 conformal then has a clear baseline to beat.
- **Both under-cover on normal points:** the main finding for U2; U3 should
  show whether conformal fixes it at the same width.
- **Coverage is near nominal on anomalies too:** the intervals are too wide
  to help detection; note it for U4.

## Added 2026-12-21, still before any result exists

- **Trivial baseline, `noise`:** the dropout-off forecast +/- z times its own
  validation RMSE, one constant width per channel. Issue #6 asks for a trivial
  baseline. If `mc+noise` is no better calibrated than `noise`, dropout added
  nothing to the intervals.
- **Per-channel failures:** `src/report_mc_dropout.py` lists every label row's
  90% coverage on normal points, worst first. Below 0.85 is overconfident,
  above 0.95 underconfident (the 0.05 tolerance above, unchanged). It also
  applies the 0.03 retrain check and draws the calibration curves.
- **Where it runs:** `notebooks/u2_mc_dropout.ipynb` on Kaggle or Colab. It
  stops cleanly before the session limit and resumes from its own output.
