---
date: 2026-11-30
project: P1
question: Does a per-channel LSTM forecaster with the published Telemanom dynamic threshold beat the T2 baselines under the same event-level scoring?
commit: dd50ac93af1754c7608025cc755f2b06c2326281
compute: local MacBook, PyTorch on mps (CPU fallback)
seeds: [0, 1, 2]
status: complete
verdict: LSTM event F1 0.770 ± 0.024 (3 seeds), above the dynamic z-score (0.689) and below Telemanom's published 87.5% P / 80.0% R; most of the gain over T2 comes from the threshold, not the model.
backfilled: true
---

# P1 / T3: LSTM forecaster + Telemanom dynamic threshold

Backfilled on 2026-12-07 from committed files. Numbers are copied from the results CSVs; failure cases from the [project README](../projects/02_telemetry_anomaly/README.md#lstm--dynamic-threshold-t3).

## Setup
- **Data:** NASA SMAP/MSL, 82 label rows, 81 channels, 105 labelled events. One network per channel and seed, trained on the train array only; P-2 trained once and scored against both label rows; T-10 skipped.
- **Model:** two stacked LSTM layers of 80 units, input window 250, predicts the next value. Settings copied from the authors' 2018 `params.log` (`src/config.py`): dropout 0.3, batch 64, up to 35 epochs, patience 10, min_delta 0.0003, validation split 0.2 (time-ordered).
- **Threshold:** published dynamic threshold (batch 70, window 30 batches, smoothing 0.05, error buffer 100, pruning p 0.13), with 8 documented deviations. Label-free but not causal: it can look up to 70 points ahead (see the causal ablation log).
- **Also run:** the T2 z-score and Isolation Forest scores through the same dynamic threshold, and a fidelity check of the threshold port against the authors' saved 2018 run.
- **Seeds:** 0, 1, 2 (from [`t3_lstm_runs.csv`](../projects/02_telemetry_anomaly/results/t3_lstm_runs.csv)); 243 trainings (3 × 81).
- **Training time:** 10,847 s total (seed 0: 3,670 s; seed 1: 4,577 s; seed 2: 2,601 s), summed from `t3_lstm_runs.csv`. 37 of 243 trainings hit the 35-epoch cap.
- **Plan:** [T3 plan](../docs/superpowers/plans/2026-11-29-telemetry-t3-lstm-dynamic-threshold.md). Commands: `python -m src.run_dynamic_baselines`, `python -m src.run_lstm --seeds 0 1 2`.

## Metrics
Event-level, mean ± sample std over seeds for the LSTM. Sources: [`t3_lstm_summary.csv`](../projects/02_telemetry_anomaly/results/t3_lstm_summary.csv), [`t3_dynamic_baselines_summary.csv`](../projects/02_telemetry_anomaly/results/t3_dynamic_baselines_summary.csv).

| Detector | Spacecraft | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|
| LSTM (3 seeds) | SMAP | 0.820 ± 0.040 | 0.812 ± 0.014 | 0.816 ± 0.027 | 0.345 ± 0.008 |
| LSTM (3 seeds) | MSL | 0.869 ± 0.067 | 0.537 ± 0.016 | 0.663 ± 0.028 | 0.347 ± 0.026 |
| LSTM (3 seeds) | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.346 ± 0.003 |
| Rolling z-score, dynamic | All | 0.847 | 0.581 | 0.689 | 0.251 |
| Isolation Forest, dynamic | All | 0.909 | 0.095 | 0.172 | 0.051 |

Per-seed ALL F1: 0.758, 0.755, 0.798. Pooled ALL counts, mean over seeds: TP 75.333, FP 15.333, FN 29.667.

**Fidelity check** ([`t3_threshold_port_check.csv`](../projects/02_telemetry_anomaly/results/t3_threshold_port_check.csv)): on the authors' saved predictions our threshold gives TP 86, FP 13, FN 19 against the published run's 84, 11, 21. 76 of 82 label rows match exactly; 82 of 82 with the legacy offset and C-2 special case switched back.

## Baselines (from the project ladder)
- Telemanom published: 87.5% precision, 80.0% recall. Ours: 0.832 precision, 0.717 recall. Below the paper, mainly on recall.
- T2 fixed z-score: event F1 0.087. Same z-score under the dynamic threshold: 0.689.
- Wu & Keogh one-liner: MISSING, not run.

## Failure cases
Rule: the same outcome in all 3 seeds, from [`t3_lstm_channels.csv`](../projects/02_telemetry_anomaly/results/t3_lstm_channels.csv).
- **Missed at least one event in every seed: 19 label rows** (SMAP 6, MSL 13). 13 of them find no event in any seed.
- **False alarm in every seed: 7 rows** (SMAP 5, MSL 2).
- **MSL is harder:** F1 0.663 against 0.816 for SMAP, mainly through recall (0.537 against 0.812).
- **Constant-training channels:** on their 16 label rows the LSTM finds 14, 14 and 15 of 20 events (seeds 0, 1, 2), with no false positives; the dynamic z-score finds 16 with 1 false positive.
- **Threshold looks ahead** up to 70 points, so these are not live-operations numbers.
- **mps is not bit-reproducible**; a rerun of a (seed, channel) may differ slightly.
- Why each channel fails: not investigated.

## Verdict
The LSTM is the best detector here at event F1 0.770 ± 0.024, but most of the improvement over T2 comes from the dynamic threshold (0.087 to 0.689 for the same z-score scores). It still falls short of the published run, and the T5 log traces that gap to the trained models, not the threshold.
