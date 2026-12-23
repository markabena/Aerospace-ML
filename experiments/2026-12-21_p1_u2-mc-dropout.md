---
date: 2026-12-21
project: P1
question: Are MC-dropout prediction intervals on the T3 forecaster calibrated on SMAP/MSL, per channel?
commit: a429d91
compute: Colab GPU (Tesla T4), 0.86 h
seeds: [0, 1, 2]
status: complete
verdict: No. Dropout-only 90% intervals cover 74.7% of normal points; adding noise gives 87.8% pooled, but only 24 of 82 label rows are within 5 points of 90%, the same as a constant-width baseline.
---

# P1 / U2: MC-dropout prediction intervals

## Setup
- **Data:** SMAP/MSL, Kaggle mirror, 81 labelled channels, 82 label rows (P-2 counted twice). Every test point from index 250 on. Values are pre-scaled with the test set's range (published data, cannot be undone).
- **Model:** T3 LSTM forecaster, same config, retrained for seeds 0, 1, 2 (243 models). One step ahead.
- **Intervals:** Gaussian, 50 dropout-on passes (p = 0.3). Three versions:
  - `mc`: spread of the passes only.
  - `mc+noise`: that spread plus the validation RMSE (Zhu & Laptev 2017).
  - `noise`: trivial baseline, dropout-off forecast ± one constant from its own validation RMSE.
- **Rules fixed before the run:** [U2 plan](../docs/superpowers/plans/2026-12-10-telemetry-u2-mc-dropout.md). Labels only split points into normal and anomalous.
- **Reproduce:** [`u2_mc_dropout.ipynb`](../projects/02_telemetry_anomaly/notebooks/u2_mc_dropout.ipynb). Versions in [`u2_run_info.json`](../projects/02_telemetry_anomaly/results/u2_run_info.json); torch was Colab's 2.14.1, not the pinned 2.15.0.
- **Weights and per-point arrays:** Mark's Google Drive, `MyDrive/aerospace_u2/u2_mc/` (not in git).

## Metrics
**Retrain check: pass.** Dropout-off event F1 is 0.785, 0.769, 0.777 by seed, mean 0.777 ± 0.008, against T3's 0.770 ± 0.024 (limit: 0.03 apart).

Coverage of normal points, SMAP + MSL, mean ± SD over seeds. Source: [`u2_coverage_summary.csv`](../projects/02_telemetry_anomaly/results/u2_coverage_summary.csv).

| Nominal | `mc` | `mc+noise` | `noise` (trivial) |
|---|---|---|---|
| 50% | 0.594 ± 0.001 | 0.735 ± 0.010 | 0.407 ± 0.009 |
| 80% | 0.704 ± 0.010 | 0.847 ± 0.007 | 0.742 ± 0.016 |
| 90% | 0.747 ± 0.007 | 0.878 ± 0.007 | 0.807 ± 0.003 |
| 95% | 0.779 ± 0.004 | 0.893 ± 0.005 | 0.839 ± 0.003 |

| | `mc` | `mc+noise` | `noise` (trivial) |
|---|---|---|---|
| Calibration error, pooled (0 is perfect) | 0.113 ± 0.008 | 0.169 ± 0.005 | 0.069 ± 0.004 |
| 90% coverage, SMAP / MSL | 0.754 / 0.702 | 0.887 / 0.820 | 0.814 / 0.761 |
| Label rows at 90%: ok / overconfident / underconfident | 13 / 41 / 28 | 24 / 22 / 36 | 24 / 33 / 25 |
| Mean distance from 90% per label row | 0.245 | 0.143 | 0.174 |
| 90% coverage of labelled-anomaly points | 0.380 ± 0.016 | 0.502 ± 0.008 | 0.387 ± 0.010 |

"ok" means seed-mean coverage between 0.85 and 0.95. Per channel: [`u2_channel_failures.csv`](../projects/02_telemetry_anomaly/results/u2_channel_failures.csv).

![Nominal vs empirical coverage](../projects/02_telemetry_anomaly/results/u2_calibration.png)

## Baselines
- **Constant width (`noise`), re-run here:** better pooled calibration error than both dropout versions, and as many ok rows as `mc+noise`. `mc+noise` is closer to 90% per row on average (0.143 against 0.174), with wider intervals. So dropout gives no clear gain in calibration.
- **Wu & Keogh one-liner:** MISSING, not run (issue #30). It makes no intervals, so it bears on detection, not coverage.
- **Telemanom, 87.5% precision and 80.0% recall:** from the paper; it reports no coverage.

## Failure cases
1. **The pooled number hides the failure.** `mc+noise` looks near nominal at 90% (0.878) because channels that cover almost nothing cancel channels that cover everything.
2. **D-5 (SMAP): 0% coverage of 7,327 normal points, every seed, every version.** Seed 0 arrays: training validation values sit at about +1, normal test values at about -1, and the model still predicts about +0.93. Its error is about 1.9; its dropout sigma is about 0.16. It is badly wrong and does not know it.
3. **T-9 (MSL): 0% of 734 points.** Validation values are constant at 0.333; the test median is 0.646; the forecast stays near 0.32.
4. **A-9 (SMAP): 1.0% with `mc+noise`.** Validation values are near 0.985; the test median is -0.42. A-8 (6.5%) fails too; its arrays were not inspected.
5. **Constant training signals (16 rows):** none is ok under any version. With `mc+noise`, 12 are underconfident and 4 overconfident (B-1, C-2, D-13, M-6).
6. **Too wide elsewhere:** 36 of 82 rows are underconfident with `mc+noise`.

## Verdict
Contradicts calibration. Neither dropout version is calibrated on normal data, pooled or per channel, and neither clearly beats a constant width. On the three channels inspected, the cause is a level shift between training and test that dropout does not signal.

## Notes
- **Expected, not measured, for U3:** split conformal set on the same training tail assumes test data looks like that tail. On D-5, T-9 and A-9 it does not, so plain split conformal should fail there too.
- Points within a channel are strongly dependent, so the seed SD understates the real uncertainty.
- Only seed 0 arrays were inspected for D-5, T-9 and A-9.
