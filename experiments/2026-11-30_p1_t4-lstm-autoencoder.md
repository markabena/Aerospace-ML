---
date: 2026-11-30
project: P1
question: Does an LSTM autoencoder (reconstruction error) beat the LSTM forecaster under the same published dynamic threshold and scorer?
commit: 2192081619c878a1a69e50245f42ee179a977b20
compute: local MacBook, PyTorch on mps (CPU fallback); part of the run on battery
seeds: [0, 1, 2]
status: complete
verdict: No. Autoencoder event F1 0.638 ± 0.008, below the forecaster (0.770 ± 0.024) and the untrained dynamic z-score (0.689), almost all through lower recall.
backfilled: true
---

# P1 / T4: LSTM autoencoder

Backfilled on 2026-12-07 from committed files. Numbers are copied from the results CSVs; failure cases from the [project README](../projects/02_telemetry_anomaly/README.md#lstm-autoencoder-t4).

## Setup
- **Model:** encoder `LSTM(n_cols → 80)`, dropout 0.3, code repeated 250 times into a decoder `LSTM(80 → 80)` and `Linear(80 → 1)`. Rebuilds the value column of a 250-point window.
- **Score:** absolute rebuild error of the last point of the window ending at t (causal; it sees test[t]). Same 250-point unscorable prefix as T3.
- **Training:** same loop and settings as T3 (`src/training.py`): Adam, MSE, batch 64, up to 35 epochs, patience 10, last 20% of training windows held out in time order, best weights restored. All fixed before any T4 result.
- **Threshold and scorer:** the T3 published dynamic threshold and event-level scorer, unchanged.
- **Idea source:** Malhotra et al. 2016 (EncDec-AD), <https://arxiv.org/abs/1607.00148>. Not a reproduction.
- **Seeds:** 0, 1, 2 (from [`t4_ae_runs.csv`](../projects/02_telemetry_anomaly/results/t4_ae_runs.csv)); 243 trainings.
- **Training time:** 17,656 s total (seed 0: 4,985 s; seed 1: 5,467 s; seed 2: 7,203 s), from `t4_ae_runs.csv`. 51 of 243 trainings hit the 35-epoch cap (forecaster: 37).
- **Plan:** [T4 plan](../docs/superpowers/plans/2026-11-30-telemetry-t4-lstm-autoencoder.md). Commands: `python -m src.run_autoencoder --seeds 0 1 2`, `python -m src.compare_methods`.

## Metrics
Source: [`t4_ae_summary.csv`](../projects/02_telemetry_anomaly/results/t4_ae_summary.csv) and [`t4_comparison.csv`](../projects/02_telemetry_anomaly/results/t4_comparison.csv).

| Detector | Spacecraft | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|
| LSTM autoencoder (3 seeds) | SMAP | 0.776 ± 0.015 | 0.618 ± 0.017 | 0.688 ± 0.011 | 0.318 ± 0.019 |
| LSTM autoencoder (3 seeds) | MSL | 0.823 ± 0.044 | 0.380 ± 0.016 | 0.519 ± 0.009 | 0.294 ± 0.012 |
| LSTM autoencoder (3 seeds) | All | 0.786 ± 0.017 | 0.537 ± 0.005 | 0.638 ± 0.008 | 0.315 ± 0.015 |
| LSTM forecaster (3 seeds) | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.346 ± 0.003 |
| Rolling z-score, dynamic | All | 0.847 | 0.581 | 0.689 | 0.251 |

Per-seed ALL F1: 0.640, 0.644, 0.629. Pooled ALL counts, mean over seeds: TP 56.333, FP 15.333, FN 48.667.

## Baselines (from the project ladder)
- Telemanom published: 87.5% precision, 80.0% recall. The autoencoder is further below it than the forecaster.
- Wu & Keogh one-liner: MISSING, not run.

## Failure cases
From [`t4_ae_channels.csv`](../projects/02_telemetry_anomaly/results/t4_ae_channels.csv), same rule as T3 (all 3 seeds):
- **Missed at least one event in every seed: 34 label rows** (SMAP 18, MSL 16), including all 19 of the forecaster's. 25 of them find no event in any seed.
- **False alarm in every seed: 10 rows** (SMAP 8, MSL 2).
- **Flat anomalies are rebuilt too well:** on P-1 seed 0 the rebuild error falls where the signal goes flat inside a label (0 TP, 0 FP, 3 FN). One channel, an illustration only.
- **Constant-training channels:** 13 of 20 events found in every seed, no false positives.
- **Possible under-training:** 51 of 243 runs hit the epoch cap. Not raised after seeing results.
- **Threshold looks ahead;** the causal version was not run for the autoencoder.
- Why it misses more: not tested.

## Verdict
A larger model is not automatically better: under the same threshold, the autoencoder loses to the forecaster and to an untrained z-score at finding events.
