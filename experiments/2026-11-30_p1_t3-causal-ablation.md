---
date: 2026-11-30
project: P1
question: How much event F1 does the published threshold's look-ahead buy, compared with a strictly causal version of the same threshold?
commit: 47ddb45be58736554b9b15fe0ed7e141e3f17ac8
compute: local machine, CPU (no training; reuses the saved T3 errors); hardware MISSING
seeds: [0, 1, 2]
status: complete
verdict: Removing the look-ahead cuts LSTM event F1 from 0.770 ± 0.024 to 0.489 ± 0.012 and z-score F1 from 0.689 to 0.404; false positives rise about tenfold while recall rises.
backfilled: true
---

# P1 / T3 ablation: strictly causal threshold

Backfilled on 2026-12-07 from committed files. Numbers are copied from the results CSVs; failure cases from the [project README](../projects/02_telemetry_anomaly/README.md#ablation-a-strictly-causal-threshold).

## Setup
- **One change:** the flag at error index k is what the unchanged published threshold says about its newest point when given only errors and values up to k. Everything else (saved LSTM errors, z-score scores, settings, alignment, scorer) is the T3 setup.
- **Implementation:** `src/causal_threshold.py` computes this fast; `tests/test_causal_threshold.py` checks it against the literal per-k version and that future changes never move earlier flags.
- **Data:** NASA SMAP/MSL, 82 label rows, 105 events.
- **Seeds:** LSTM errors from seeds 0, 1, 2 (seed column of [`t3_causal_channels.csv`](../projects/02_telemetry_anomaly/results/t3_causal_channels.csv)); the z-score is deterministic (seed -1 in the file).
- **Plan:** [causal ablation plan](../docs/superpowers/plans/2026-11-30-telemetry-t3-causal-ablation.md). Command: `python -m src.run_causal_ablation --seeds 0 1 2 --errors-dir <saved t3_errors>`.

## Metrics
Source: [`t3_causal_summary.csv`](../projects/02_telemetry_anomaly/results/t3_causal_summary.csv) (causal) and [`t3_lstm_summary.csv`](../projects/02_telemetry_anomaly/results/t3_lstm_summary.csv), [`t3_dynamic_baselines_summary.csv`](../projects/02_telemetry_anomaly/results/t3_dynamic_baselines_summary.csv) (published).

| Detector | Threshold | Spacecraft | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|---|
| LSTM (3 seeds) | published | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.346 ± 0.003 |
| LSTM (3 seeds) | causal | SMAP | 0.359 ± 0.024 | 0.821 ± 0.030 | 0.500 ± 0.029 | 0.187 ± 0.006 |
| LSTM (3 seeds) | causal | MSL | 0.341 ± 0.020 | 0.759 ± 0.016 | 0.470 ± 0.021 | 0.317 ± 0.006 |
| LSTM (3 seeds) | causal | All | 0.353 ± 0.010 | 0.800 ± 0.016 | 0.489 ± 0.012 | 0.211 ± 0.005 |
| Rolling z-score | published | All | 0.847 | 0.581 | 0.689 | 0.251 |
| Rolling z-score | causal | SMAP | 0.279 | 0.667 | 0.393 | 0.116 |
| Rolling z-score | causal | MSL | 0.319 | 0.639 | 0.426 | 0.231 |
| Rolling z-score | causal | All | 0.291 | 0.657 | 0.404 | 0.136 |

Pooled ALL counts: LSTM causal TP 84.0, FP 154.333, FN 21.0 (mean over seeds) against published TP 75.333, FP 15.333, FN 29.667. Z-score causal TP 69, FP 168, FN 36 against published 61, 11, 44.

## Baselines (from the project ladder)
- Telemanom published (with its look-ahead threshold): 87.5% precision, 80.0% recall. No causal figure is published.
- Wu & Keogh one-liner: MISSING, not run.

## Failure cases
- **Precision collapses:** LSTM ALL precision 0.832 to 0.353; z-score 0.847 to 0.291.
- **The causal threshold fragments its flags** into many short runs (README: 342 to 360 predicted sequences per seed against 100 to 104 published), each of which counts as a false positive outside a label. Why it fragments: not traced.
- **Recall rises, almost all on MSL** (LSTM MSL recall 0.537 to 0.759), bought with false alarms.
- **Not run for the autoencoder** (T4).
- **Runtime:** MISSING from the results files.

## Verdict
The published threshold's look-ahead is worth about 0.28 event F1 for the LSTM. A live system must either wait up to 70 points before deciding or accept the causal numbers. Ranking is unchanged: the LSTM still beats the z-score (0.489 against 0.404).
