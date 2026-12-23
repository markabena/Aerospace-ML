---
date: 2026-12-23
project: P1
question: Does the forecaster's confidence (MC-dropout spread) drop on the events the detector misses and on its false alarms?
commit: a63e272
compute: Cloud CPU, about 2 minutes, no training
seeds: [0, 1, 2]
status: complete
verdict: No for missed events (mean rank 0.487, where 0.5 is an ordinary stretch). Yes for false alarms (AUROC 0.736 against true alarms), but reversing a trivial volatility score separates them about as well.
---

# P1 / U4: does confidence drop when the detector is wrong?

## Setup
- **Data:** SMAP/MSL, 81 labelled channels, 82 label rows, 105 labelled events per seed, every test point from index 250 on.
- **Model:** none trained. Uses the forecasts and dropout spreads U2 saved for seeds 0, 1, 2.
- **Detector:** published dynamic threshold on the dropout-off errors, scored per event (Hundman et al. 2018). Its event counts match U3's committed counts on all 246 rows.
- **Rank of an event:** the share of ordinary windows (normal, unflagged, same channel, same length) with a lower mean signal. 0.5 is ordinary; 1 is higher than every ordinary window.
- **Signals:** `dropout` (the question), `volatility` (trivial: standard deviation of the previous 50 values), `error` (reference, the detector already uses it).
- **Rules fixed before the run:** [U4 plan](../docs/superpowers/plans/2026-12-23-telemetry-u4-confidence-on-errors.md), commit 90130ae. Tables marked post hoc were added after the results, commit d94f414.
- **Intervals:** 95%, resampling whole channels (2,000 draws).
- **Reproduce:** in `projects/02_telemetry_anomaly`, `python -m src.run_event_confidence` (needs U2's `u2_mc/` folder in `data/processed/`), then `python -m src.posthoc_event_confidence`.

## Metrics
Source: [`u4_summary.csv`](../projects/02_telemetry_anomaly/results/u4_summary.csv). Event counts are summed over seeds, so the same labelled event can count three times.

**Dropout spread, by seed**

| Measure | Seed 0 | Seed 1 | Seed 2 | Mean ± SD | 95% interval | Events / channels |
|---|---|---|---|---|---|---|
| Mean rank, missed events | 0.486 | 0.502 | 0.472 | 0.487 ± 0.015 | 0.361 to 0.616 | 86 / 29 |
| Mean rank, false alarms | 0.657 | 0.760 | 0.726 | 0.714 ± 0.053 | 0.592 to 0.831 | 36 / 18 |
| Mean rank, detected events | 0.406 | 0.414 | 0.464 | 0.428 ± 0.031 | 0.347 to 0.519 | 216 / 65 |
| Mean rank, true alarms | 0.374 | 0.409 | 0.410 | 0.397 ± 0.021 | 0.327 to 0.473 | 253 / 67 |
| AUROC, false against true alarms | 0.702 | 0.762 | 0.744 | 0.736 ± 0.030 | 0.638 to 0.823 | 289 / 69 |
| Share of missed events ranked above 0.95 | 0.214 | 0.143 | 0.100 | 0.152 ± 0.058 | 0.059 to 0.269 | 86 / 29 |

![Rank of every event, by kind and signal](../projects/02_telemetry_anomaly/results/u4_ranks.png)

- **Missed events:** the interval includes 0.5, so by the plan's rule confidence does not drop.
- **False alarms:** the AUROC interval is above 0.5, so by the plan's rule dropout tells them from true alarms.
- **Real anomalies the detector catches:** the true-alarm interval is below 0.5. The model is more confident than usual there, not less.
- **Point by point:** on normal points, the median Spearman correlation of dropout spread with error is -0.023, -0.011 and -0.017 by seed, so about none ([`u4_point_correlation.csv`](../projects/02_telemetry_anomaly/results/u4_point_correlation.csv)).

**Post hoc: cost of using it.** Alarms removed if every alarm above a dropout rank is dismissed, seeds 0 / 1 / 2 ([`u4_posthoc_dismissal.csv`](../projects/02_telemetry_anomaly/results/u4_posthoc_dismissal.csv)).

| Dismiss above rank | False alarms removed (of 11 / 15 / 10) | True alarms lost (of 84 / 85 / 84) |
|---|---|---|
| 0.80 | 2 / 8 / 6 | 20 / 21 / 21 |
| 0.95 | 1 / 5 / 1 | 11 / 11 / 10 |

True alarms outnumber false ones, so at every threshold tried, dismissing removes more true alarms than false ones.

## Baselines

| Signal | Mean rank, missed | Missed ranked above 0.95 | AUROC, false against true alarms (planned direction) | AUROC, reversed (post hoc) |
|---|---|---|---|---|
| `dropout` | 0.487 ± 0.015 | 0.152 ± 0.058 | 0.736 ± 0.030 | not applicable |
| `volatility` (trivial) | 0.764 ± 0.020 | 0.604 ± 0.031 | 0.293 ± 0.026 | 0.707 ± 0.026 |
| `error` (reference) | 0.682 ± 0.050 | 0.348 ± 0.024 | 0.285 ± 0.059 | 0.715 ± 0.059 |
| Constant width | 0.5 by design | 0 by design | 0.5 by design | 0.5 by design |

- **Missed events:** the trivial signal beats dropout in all 3 seeds.
- **False alarms:** they happen where the signal is calmer, and the error smaller, than at true alarms. Dropout minus reversed volatility is 0.029 (95% interval -0.127 to 0.177), so no advantage over the trivial score is shown. Source: [`u4_posthoc_separation.csv`](../projects/02_telemetry_anomaly/results/u4_posthoc_separation.csv).
- **U3's `cp-mc` intervals:** their width is the dropout spread times a constant, so they rank events identically.
- **Wu & Keogh one-liner:** MISSING, not run (issue #30).

## Failure cases
Per event: [`u4_events.csv`](../projects/02_telemetry_anomaly/results/u4_events.csv), [`u4_missed_events.csv`](../projects/02_telemetry_anomaly/results/u4_missed_events.csv). Ranks are means over the seeds that missed the event.

1. **Confident and wrong.** T-9 (890 to 970), P-11 (1778 to 1898) and D-14 (1630 to 1650) are missed in all 3 seeds with dropout ranks of 0.000, 0.012 and 0.017: almost every ordinary window looks less certain. Volatility ranks 0.985 or higher on all three.
2. **This is common.** Of the 35 distinct missed events that could be ranked, 18 have a dropout rank below 0.5. Nine have one below 0.4 while volatility is above 0.95.
3. **Neither signal sees G-1** (4770 to 4890, missed in all seeds): dropout 0.011, volatility 0.000, error 0.195.
4. **Where dropout does warn.** Six distinct missed events rank above 0.95, among them D-15 (1500 to 2140, all seeds). T-1 (2399 to 3898) and T-2 (6840 to 8624) have an error rank of 0, so there dropout warns when the error does not.
5. **Confident false alarms.** D-1's false alarm (one per seed) has a mean dropout rank of 0.26 with an error rank of 1.00. D-6's has 0.03.
6. **Not ranked.** M-1 and M-2 (missed in all seeds) and 7 detected events have fewer than 20 ordinary windows of their length, so they are left out.

## Verdict
Contradicts the hope that dropout spread warns of missed anomalies: on those events the model is as confident as usual. It supports a weaker claim, that false alarms are less certain than true ones, but a trivial score does about as well.

## Notes
- **For P3 (expected, not tested):** the shield should not rely on dropout spread to catch missed anomalies. Recent volatility is the stronger signal here, but it is also high on normal activity by definition, and its false-alarm rate as a stand-alone detector was not measured.
- Only 10 to 15 false alarms per seed, in 18 channels. All seeds share one train/test split, so the seed SD understates the real uncertainty.
- The reversed scores were chosen after seeing the results, which favours them. They need a fresh dataset (U5, ESA-ADB) to confirm.
