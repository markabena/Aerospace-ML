# Telemetry U3: split-conformal intervals (issue #7)

**Goal:** Put split-conformal intervals on the same forecaster as U2 and
measure (a) coverage against the nominal level and (b) event F1 against the
0.770 baseline. No retraining: everything is computed from the arrays U2 saved
(`mc.npz`, 81 channels, seeds 0, 1, 2).

**Why:** U2 showed MC dropout is not calibrated. Split conformal needs no
assumption about the error's shape, only that calibration and test errors are
exchangeable. U3 measures how far that takes us on real telemetry.

**Code (new files only):**
- `projects/02_telemetry_anomaly/src/conformal.py`: quantile, flags. numpy/pandas.
- `projects/02_telemetry_anomaly/src/run_conformal.py`: runner, summary, plot.
- Tests: `tests/test_conformal.py`, `tests/test_run_conformal.py` (no torch, run in CI).

## Fixed before any U3 result exists
U2's results are known, including that D-5, T-9 and A-9 change level between
training and test. So failure there is expected, not a discovery.

- **Calibration set:** U2's validation windows, the last 20% of the training
  windows of the same channel and seed. No test value and no label is used.
  Caveat: the same windows chose the early-stopping epoch, so their errors may
  be slightly too small.
- **Quantile:** the k-th smallest calibration score, k = ceil((n + 1) * level).
  If k > n the interval is infinite (it covers everything); such rows are counted.
- **Two scores:**
  - `cp` (primary): |y - dropout-off forecast|. Constant width per channel.
  - `cp-mc`: |y - dropout mean| / dropout sigma. Width follows the dropout spread.
- **Compared with, from U2's committed file:** `noise` (trivial: same centre as
  `cp`, Gaussian width), `mc`, `mc+noise`.
- **Coverage:** same points, levels, pooling, 0.05 tolerance and verdicts as U2.
  Normal points are the headline.
- **`cp` beats the trivial baseline only if** its pooled calibration error is lower
  than `noise` in all 3 seeds and it has more label rows within 5 points at 90%.
- **Positive control:** calibrate on the even validation points, measure coverage
  on the odd ones. This should be near nominal. If it is, a miss on test comes from
  the data changing, not from the code.
- **Detection at 99%, two detectors, no tuning:**
  - `cp-raw`: flag every point outside the 99% `cp` interval.
  - `cp-smooth`: the published error smoothing (EWMA, span 105, no start fill) on
    calibration and test errors, flag above the 99% conformal quantile, then widen by
    the published 100 points each side. Like the published method, the widening looks
    ahead.
  - Reference: U2's dropout-off errors through the published dynamic threshold, on
    the same models. Also T3's 0.770 +/- 0.024 and the fixed z-score, 0.087.
  - Scored event-level (Hundman et al. 2018): precision, recall, F1, F0.5. Also the
    share of normal points flagged before widening, which should be 1%.
- **Input check:** `mc`, `mc+noise` and `noise` counts recomputed from the arrays must
  equal U2's committed counts exactly, for every row. Otherwise stop.

## Not in U3
Methods built for changing data (adaptive conformal inference, Gibbs & Candes 2021;
recalibrating on recent test errors). If plain split conformal fails on shifted
channels, that is the follow-up, and it needs its own rules because it can also adapt
to an anomaly.
