---
date: 2026-11-29
project: P1
question: How well do two fixed-threshold baselines (rolling z-score, Isolation Forest) detect SMAP/MSL anomalies under event-level scoring?
commit: 51599054e06f81f695933f371e455a68fd5f1f8c
compute: local machine, CPU (scikit-learn only); hardware MISSING
seeds: [0]
status: complete
verdict: Both baselines find many events but nearly all alarms are false (event F1 0.087 z-score, 0.080 Isolation Forest); one channel, P-14, causes most z-score false positives.
backfilled: true
---

# P1 / T2: fixed-threshold baselines

Backfilled on 2026-12-07 from committed files. Numbers are copied from the results CSVs; failure cases from the [project README](../projects/02_telemetry_anomaly/README.md#baselines-t2) and the [learning log](../docs/learning_log.md).

## Setup
- **Data:** NASA SMAP and MSL (Hundman et al. 2018), Kaggle mirror. 82 label rows, 81 channels, 105 labelled events. Train array per channel for fitting and thresholds; test array for scoring. P-2 kept with both label rows; T-10 (no labels) not scored.
- **Methods:** rolling z-score over the previous 250 test values; Isolation Forest on 4 features plus command flags, fitted on train only.
- **Config** (fixed before results, `src/config.py`): `ZSCORE_WINDOW` 250, `IF_WINDOW` 10, `IF_N_ESTIMATORS` 100, `IF_SEED` 0, `THRESHOLD_QUANTILE` 0.999 of training scores, `STD_FLOOR` 1e-3. Raw flags, no grouping. First 250 test points never flagged.
- **Seeds:** there is no runs CSV for T2. The z-score is deterministic; the Isolation Forest uses `IF_SEED` = 0. One run each, so the 3-seed rule is not met.
- **Plan:** [T2 plan](../docs/superpowers/plans/2026-11-29-telemetry-t2-baselines.md). Command: `python -m src.run_baselines`.
- **Runtime:** MISSING.

## Metrics
Event-level (Hundman scoring), with point-wise F1 as a stricter second view. Source: [`t2_baselines_summary.csv`](../projects/02_telemetry_anomaly/results/t2_baselines_summary.csv); per channel in [`t2_baselines_channels.csv`](../projects/02_telemetry_anomaly/results/t2_baselines_channels.csv).

| Method | Spacecraft | TP | FP | FN | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|---|---|---|
| Rolling z-score | SMAP | 50 | 433 | 19 | 0.104 | 0.725 | 0.181 | 0.173 |
| Rolling z-score | MSL | 18 | 949 | 18 | 0.019 | 0.500 | 0.036 | 0.118 |
| Rolling z-score | All | 68 | 1382 | 37 | 0.047 | 0.648 | 0.087 | 0.163 |
| Isolation Forest | SMAP | 23 | 245 | 46 | 0.086 | 0.333 | 0.136 | 0.005 |
| Isolation Forest | MSL | 15 | 558 | 21 | 0.026 | 0.417 | 0.049 | 0.049 |
| Isolation Forest | All | 38 | 803 | 67 | 0.045 | 0.362 | 0.080 | 0.014 |

## Baselines (from the project ladder)
- Telemanom published reference: 87.5% precision, 80.0% recall (external, not rerun here).
- Wu & Keogh one-liner (flag runs of identical values): MISSING, not run.

## Failure cases
- **P-14 dominates the z-score false positives:** 865 of 1,382 (62.6%). Its training signal is almost flat, so every training window hits `STD_FLOOR` and the threshold is set on the wrong scale. The Isolation Forest shows the same pattern: 423 of 803 false positives from P-14.
- **Mostly floored channels:** 8 non-constant channels (P-14, D-16, D-5, A-5, D-3, D-4, G-3, A-8) produce 954 of the 1,382 z-score event false positives (69.0%).
- **Constant-training channels:** 16 channels have a constant training signal. Event scoring hides their cost (1 z-score event false positive) but point-wise they produce 10,219 of 20,741 z-score point false positives (49.3%).
- **Ungrouped flags:** every separate burst above threshold counts as its own predicted event, so event-level false positives are high by construction. T3 addresses this with the dynamic threshold.

## Verdict
A floor, not a result: fixed thresholds on raw flags give event F1 below 0.1. The failure is in the thresholding, which T3 isolates.
