---
date: 2026-12-05
project: P1
question: How do our detectors compare with published SMAP/MSL results, and what does point-adjust scoring do to the ranking?
commit: 2197fe61c76e7c02fb645da77d056e687eb0fa11
compute: local machine, CPU (no training; rebuilds flags from saved T3/T4 errors); hardware MISSING
seeds: [0, 1, 2]
status: complete
verdict: Under point-adjust a random detector that sees no data scores F1 0.948, above every real model, while its event-level F1 is 0.032; event-level scoring stays the headline.
backfilled: true
---

# P1 / T5: point-adjust and published comparison

Backfilled on 2026-12-07 from committed files. Numbers are copied from the results CSVs; failure cases from the [project README](../projects/02_telemetry_anomaly/README.md#comparison-with-published-results-t5).

## Setup
- **Nothing retrained.** `src/run_point_adjust.py` rebuilds every detector's flags from the code and saved errors, checks that its event and point-wise counts equal the committed T2-T4 channel files on every row, then adds F0.5 and point-adjust (PA) scores.
- **Random detector** (fixed before any T5 result): flags each scorable test point with probability 0.01, independent of the data (`RANDOM_FLAG_RATE`, `src/config.py`).
- **PA rule:** if any point inside a labelled anomaly is flagged, every point of it counts as found. Measured on purpose to show the inflation; never used as a result.
- **Published figures:** re-read in each paper's own table and recorded with links in [`t5_published_benchmarks.csv`](../projects/02_telemetry_anomaly/results/t5_published_benchmarks.csv).
- **Seeds:** 0, 1, 2 for the LSTMs and the random detector (seed column of [`t5_point_adjust_channels.csv`](../projects/02_telemetry_anomaly/results/t5_point_adjust_channels.csv)); T2 baselines deterministic.
- **Plan:** [T5 plan](../docs/superpowers/plans/2026-12-05-telemetry-t5-write-up.md). Command: `python -m src.run_point_adjust`.
- **Runtime:** MISSING from the results files.

## Metrics
ALL (105 events). Source: [`t5_point_adjust_summary.csv`](../projects/02_telemetry_anomaly/results/t5_point_adjust_summary.csv).

| Detector | Threshold | Event P | Event R | Event F1 | Event F0.5 | Point F1 | PA F1 |
|---|---|---|---|---|---|---|---|
| Rolling z-score | fixed | 0.047 | 0.648 | 0.087 | 0.058 | 0.163 | 0.699 |
| Isolation Forest | fixed | 0.045 | 0.362 | 0.080 | 0.055 | 0.014 | 0.680 |
| Rolling z-score | dynamic | 0.847 | 0.581 | 0.689 | 0.776 | 0.251 | 0.849 |
| Isolation Forest | dynamic | 0.909 | 0.095 | 0.172 | 0.336 | 0.051 | 0.232 |
| LSTM forecaster (3 seeds) | dynamic | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.806 ± 0.032 | 0.346 ± 0.003 | 0.856 ± 0.021 |
| LSTM autoencoder (3 seeds) | dynamic | 0.786 ± 0.017 | 0.537 ± 0.005 | 0.638 ± 0.008 | 0.719 ± 0.012 | 0.315 ± 0.015 | 0.844 ± 0.007 |
| Random 1% (3 seeds) | none | 0.016 ± 0.000 | 0.676 ± 0.016 | 0.032 ± 0.001 | 0.020 ± 0.000 | 0.018 ± 0.001 | 0.948 ± 0.002 |

Random detector by spacecraft: PA F1 0.956 ± 0.004 (SMAP), 0.890 ± 0.031 (MSL); event F1 0.026 ± 0.001 and 0.069 ± 0.012. Mean false-alarm events (ALL): 4,269.

## Baselines (from the project ladder)
- **Telemanom (Hundman et al. 2018, Table 2), the only like-for-like result:** precision 0.875, recall 0.800, F1 0.836 (computed from P and R; the paper reports F0.5 only). Ours: 0.832 ± 0.038, 0.717 ± 0.015, 0.770 ± 0.024.
- **Published PA results** (Anomaly Transformer, OmniAnomaly, Kim et al.'s random score) are in `t5_published_benchmarks.csv` and are not comparable: PA, multivariate, point-wise.
- Wu & Keogh one-liner: MISSING, not run.

## Failure cases
- **PA ranks a random detector first** and nearly ties the real models (dynamic z-score 0.849, forecaster 0.856, autoencoder 0.844), erasing the gaps event scoring shows.
- **PA can also deflate:** forecaster MSL PA F1 0.479 ± 0.050, below its event F1 0.663 ± 0.028, because the long anomalies M-1 and M-2 are missed in every seed.
- **Half-anomalous channels:** D-2, M-1 and M-2 are about half labelled (README, from `t5_point_adjust_channels.csv`); the random detector "finds" all three in every seed.
- **Unexplained gap to the authors:** their saved run scores F1 0.840 with our scorer (README, from `t3_threshold_port_check.csv`); ours is 0.770. The gap is in the trained LSTMs' predictions; the cause is not known.
- **Telemanom's printed F0.5 (0.71) does not follow from its printed P and R** (README). We compare on P and R only.

## Verdict
Event-level F1 stays the headline. Point-adjust measures something other than detection: a detector that sees no data wins under it.
