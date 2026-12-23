---
date: 2026-12-23
project: P1
question: Are split-conformal intervals on the T3 forecaster calibrated on SMAP/MSL, and do they detect anomalies as well as the published threshold?
commit: dfc9b25
compute: Cloud CPU, about 2 minutes, no training
seeds: [0, 1, 2]
status: complete
verdict: No to both. Plain split conformal covers 71.6% of normal points at 90% and scores event F1 0.517 at best, against 0.777 for the published threshold. Scaling by dropout spread gives the most label rows near 90% (40 of 82) but still covers only 76.9%.
---

# P1 / U3: split-conformal prediction intervals

## Setup
- **Data:** SMAP/MSL, 81 labelled channels, 82 label rows, every test point from index 250 on (as U2).
- **Model:** none trained. Uses the forecasts U2 saved for seeds 0, 1, 2. All 14,022 of U2's committed coverage rows were reproduced exactly from those files first.
- **Calibration set:** the last 20% of each channel's training windows, 10 to 809 points. No test value or label. The same windows chose the early-stopping epoch, so their errors may be slightly small.
- **Methods:**
  - `cp`: dropout-off forecast ± the conformal quantile of the absolute error. Constant width per channel.
  - `cp-mc`: the same, with the error divided by the dropout spread, so width varies.
- **Rules fixed before the run:** [U3 plan](../docs/superpowers/plans/2026-12-23-telemetry-u3-split-conformal.md), commit 0e63f59. The shift table below was added after the first results, to explain them; every other table came out identical on the re-run.
- **Scoring:** event-level (Hundman et al. 2018).
- **Reproduce:** `python -m src.run_conformal` in `projects/02_telemetry_anomaly`, with U2's `u2_mc/` folder (Mark's Google Drive) in `data/processed/`.

## Metrics
**Positive control: pass, slightly wide.** Calibrated on every other validation point and measured on the rest, 90% intervals cover 0.911 to 0.914 (`cp`) and 0.903 to 0.906 (`cp-mc`) by seed; 73 and 78 of 82 rows are within 5 points. At 50%, `cp` covers 0.538 to 0.540. The points are neighbours in time, so this checks the code, not forecasting ahead.

Coverage of normal test points, SMAP + MSL, mean ± SD over seeds. Source: [`u3_coverage_summary.csv`](../projects/02_telemetry_anomaly/results/u3_coverage_summary.csv).

| Nominal | `cp` | `cp-mc` | `noise` (trivial, U2) | `mc+noise` (U2) |
|---|---|---|---|---|
| 50% | 0.409 ± 0.014 | 0.400 ± 0.006 | 0.407 ± 0.009 | 0.735 ± 0.010 |
| 80% | 0.626 ± 0.015 | 0.661 ± 0.010 | 0.742 ± 0.016 | 0.847 ± 0.007 |
| 90% | 0.716 ± 0.016 | 0.769 ± 0.005 | 0.807 ± 0.003 | 0.878 ± 0.007 |
| 95% | 0.780 ± 0.002 | 0.827 ± 0.004 | 0.839 ± 0.003 | 0.893 ± 0.005 |

| | `cp` | `cp-mc` | `noise` | `mc+noise` |
|---|---|---|---|---|
| Calibration error, pooled (0 is perfect) | 0.098 ± 0.008 | 0.088 ± 0.006 | 0.069 ± 0.004 | 0.169 ± 0.005 |
| Label rows at 90%: ok / overconfident / underconfident | 28 / 45 / 9 | 40 / 38 / 4 | 24 / 33 / 25 | 24 / 22 / 36 |
| 90% coverage, SMAP / MSL | 0.715 / 0.721 | 0.774 / 0.737 | 0.814 / 0.761 | 0.887 / 0.820 |
| 90% coverage of labelled-anomaly points | 0.351 ± 0.015 | 0.374 ± 0.008 | 0.387 ± 0.010 | 0.502 ± 0.008 |

![Nominal vs empirical coverage](../projects/02_telemetry_anomaly/results/u3_calibration.png)

**Detection at the 99% level**, 105 labelled events, SMAP + MSL. Source: [`u3_detection_summary.csv`](../projects/02_telemetry_anomaly/results/u3_detection_summary.csv).

| Detector, same forecasts | Precision | Recall | Event F1 | F0.5 | Normal points flagged (target 1%) |
|---|---|---|---|---|---|
| `cp-raw`: outside the interval | 0.021 ± 0.001 | 0.851 ± 0.011 | 0.041 ± 0.003 | 0.026 ± 0.002 | 14.4% |
| `cp-smooth`: smoothed error, widened by 100 points | 0.369 ± 0.031 | 0.870 ± 0.015 | 0.517 ± 0.030 | 0.416 ± 0.032 | 35.7% (before widening) |
| Published dynamic threshold | 0.862 ± 0.025 | 0.708 ± 0.011 | 0.777 ± 0.008 | 0.826 ± 0.017 | 2.3% |

## Baselines
- **Constant width (`noise`):** the plan's test was lower calibration error in all 3 seeds and more rows near 90%. `cp` fails it: its error is higher in all 3 seeds, though it has 28 rows against 24. `cp-mc` was not the primary method; it has 40 rows but also a higher pooled error.
- **T3:** event F1 0.770 ± 0.024. **Fixed z-score threshold (T2):** 0.087.
- **Wu & Keogh one-liner:** MISSING, not run (issue #30).
- **Telemanom, 87.5% precision and 80.0% recall:** from the paper, not re-run.

## Failure cases
Per channel: [`u3_channel_failures.csv`](../projects/02_telemetry_anomaly/results/u3_channel_failures.csv), [`u3_shift.csv`](../projects/02_telemetry_anomaly/results/u3_shift.csv). Values are means over seeds.

1. **The signal moves to a new level.** D-5 and T-9 cover 0% of normal points in every seed, A-8 0.1%, A-9 0.2%. On these four, every normal test point lies outside the range of the calibration values. On D-5 the median error goes from 0.008 to 1.830. C-2 (12.6%) and P-15 (13.6%) are similar. This was expected from U2, and the interval gives no warning.
2. **Nearly flat signals: a tiny miss counts as a miss.** On R-1 the median error barely changes (0.010 to 0.011), yet `cp` covers 0.8%, because the calibration errors are almost identical and the interval ends just below the test errors. E-6 (17.6%) and A-1 (35.2%) look the same. `cp-mc` covers 0.88 to 0.90 on these three.
3. **Both kinds are common.** Of the 45 overconfident `cp` rows, 17 have a test error more than twice the calibration error, and 16 have one less than 1.25 times it.
4. **`cp-smooth`'s recall is partly bought.** It flags a third of normal points, so some labelled events are hit by chance. How many was not measured.
5. **Short calibration sets.** Five rows (D-12, T-9, A-6, A-5, T-8) have fewer than 99 calibration points, too few for a 99% interval, so the detectors never flag there. D-12 has 10, so its 95% interval is infinite too.

## Verdict
Contradicts calibration. The method works when calibration and test data come from the same stretch (control) and fails on the real test set, so the data's change over time is what breaks it. It does not beat the trivial constant width on pooled calibration, and it does not replace the dynamic threshold for detection.

## Notes
- **Useful for U4 and P3:** dropout spread carries some information. Used as a scale inside conformal, it gives the most rows near 90% of the five methods, though the pooled coverage is still 13 points short.
- **Next candidate, not run:** intervals that recalibrate as data arrives ([Gibbs & Candès 2021](https://arxiv.org/abs/2106.00170)). They can also adapt to a real anomaly, so they need their own rules.
- Points within a channel are strongly dependent, so the seed SD understates the real uncertainty. All three seeds share one train/test split.
