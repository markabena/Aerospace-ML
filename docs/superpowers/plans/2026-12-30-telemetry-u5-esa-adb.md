# Telemetry U5: do U2 to U4 hold on ESA telemetry? (issue #9)

**Goal:** repeat U2 (dropout intervals), U3 (split conformal) and U4 (confidence when the
detector is wrong) on the ESA Anomalies Dataset, with rules fixed before any model is
trained on it.

**Why:** SMAP/MSL is criticised as too easy and partly mislabelled (Wu & Keogh 2021). ESA's
data was labelled with spacecraft operators and is years long. U4 also left one idea that
needs new data: a reversed volatility score told false alarms from true ones about as well
as dropout did, but it was chosen after seeing the results.

**Prior work:** the ESA paper ([Kotowski et al., arXiv:2406.17826](https://arxiv.org/abs/2406.17826))
and later studies ([2607.07335](https://arxiv.org/abs/2607.07335),
[2609.10017](https://arxiv.org/abs/2609.10017)) score detectors. A search on 2026-12-30
found none that measures interval calibration or per-event confidence on this data. It was
one short search, so "not found", not "does not exist". Detection scores alone would repeat
prior work; here they are only context.

## What changes from the fit check
The [fit check](../../../experiments/2026-12-29_p1_u5-fit-check.md) assumed one model per
channel. The ESA authors use **one model per mission** that reads all channels and forecasts
all of them, so U5 does too. The cost falls by the number of channels:

| Worst-case GPU hours, 3 seeds, dropout on every test point | One model per channel | One per mission |
|---|---|---|
| Mission1, 42 months of training data | 83.5 | 13.9 |
| Mission1, 84 months | 130.1 | 21.7 |
| Mission2, 21 months | 99.0 | 9.0 |

The right column is `u5_fit_projection.csv` divided by 6 or 11. It assumes the larger output
layer costs nothing; on CPU a training step took 570 ms with 110 outputs and 569 ms with 10.
Not yet measured on a GPU.

**Choice, by the fit check's rules** (30 hours in all, 15 per mission, every test point if
possible): Mission1 with 42 months, Mission2 with 21 months, 22.9 hours in all.

## Fixed before any model is trained on ESA data

**Data**
- Channels 41 to 46 (Mission1) and 18 to 28 (Mission2), on the fit check's grids and splits.
- Each channel standardised by the mean and SD of its normal training points, as the authors do.
- Training and validation windows that touch a label on any of the mission's channels are
  dropped, also as the authors do. Validation is the last 20% of the training period, as in T3.
- Test forecasts may read the 250 points before the test period, so every test point is scored.

**Model:** T3's network and training settings, with 10 outputs per channel. Seeds 0, 1, 2.
50 dropout passes on every test and validation window. Each epoch is checkpointed to Drive.

**What counts as an event**
- **Main analysis: anomalies and rare nominal events together.** The authors do the same in
  their main table, because no detector here can tell the two apart.
- **Anomalies only** is always reported next to it. Communication gaps are left out of
  everything.
- Unit: one event on one channel. It is detected if a flagged run touches any of its segments
  on that channel. A false alarm is a flagged run that touches no labelled segment there.
- Recall per event over all channels is also reported, to compare with the paper.

**Detectors:** the published dynamic threshold ignores smoothed errors below 0.05, which does
not suit this data. The authors tried two replacements, and U5 uses both unchanged:
- `pruned`: floor 0.007. Few false alarms, many misses. **Used for the missed-event question.**
- `no floor`: many false alarms, few misses. **Used for the false-alarm question.**

The floor is the threshold's only scale-dependent number, so both come from multiplying errors
and values by a constant. `dynamic_threshold.py` stays unchanged.

**Questions and rules**
1. **U2, are dropout intervals calibrated?** Same three intervals, levels and 5-point rule.
   "Holds" if `mc+noise` has no more channels within 5 points at 90% than constant width.
2. **U3, is split conformal calibrated?** Same `cp` and `cp-mc`, calibrated on normal
   validation points. "Holds" if pooled 90% coverage of normal points misses 90% by more than
   5 points in all 3 seeds.
3. **U4a, does dropout spread rise on missed events?** Same rank, on the event's longest
   segment. "Confidence drops" if the 95% interval is above 0.5. "Useful" only if it also
   beats `volatility` in all 3 seeds.
4. **U4b, does it tell false alarms from true ones?** AUROC, "yes" if the interval is above 0.5.
5. **The idea to confirm:** is reversed volatility's AUROC above 0.5, and does the interval of
   dropout minus reversed volatility include 0? If both, dropout adds nothing shown.

**When there is a verdict:** at least 20 distinct missed events (questions 3) or 20 distinct
weeks with a false alarm (questions 4 and 5). Otherwise the result is descriptive. For
anomalies alone, Mission2 is descriptive whatever happens: it has 1 in the test period.

**Uncertainty:** 95% intervals from 2,000 resamples of whole calendar weeks, all channels and
seeds kept together. U4 resampled channels, but 6 and 11 are too few and one event often hits
several channels at once.

**One change for size:** U4 ranked an event against every ordinary window of its length. Here
it is ranked against 20,000 drawn at random (seed 0), which puts at most 0.004 standard error
on a rank.

**Baselines:** constant-width interval; volatility; a rolling z-score through the same
threshold; a fixed limit at 3 and 5 SD of the training data. From the paper, not re-run:
Telemanom-ESA found 0.894 of Mission1's test events without a floor and 0.424 with it, trained
on 84 months. Their precision is defined differently and is not compared.

## Code (new files only)
Each part gets a test script first, and runs without the real data.
1. `src/esa_windows.py`: standardise, drop labelled windows, build batches on the GPU by index.
2. `src/esa_threshold.py`: the same threshold for series of millions of points. The current code
   compares each window with every earlier flag and slows down as they add up (100,000 points
   took 5.7 s, 200,000 took 13.2 s). Must give identical flags to `dynamic_threshold` on series
   short enough for both.
3. `src/run_esa_forecast.py`: train, forecast, save. Resumable after any lost session.
4. `src/run_esa_summary.py`: questions 1 to 5 from the saved forecasts, on CPU.
5. `notebooks/u5_esa_adb.ipynb`: prepares the data (about 45 min, once), trains, summarises.
   Everything is kept in Drive, about 3 GB in all (computed: 4 bytes for each of three
   numbers per point). It checks for free space first.

## Stop rules
- After the first epoch the runner projects the total. If both missions would pass 30 hours,
  Mission1 drops to 21 months, before any forecast is scored.
- If a model's validation loss is no better than repeating the last value, that is reported as a
  failure, and its confidence results are descriptive.

## Known before the run
- My test-period counts for Mission1 match the paper: 29 anomalies and 36 rare events.
- For Mission2 I count 1 anomaly and 349 rare events. The paper's Table 12 says 4 and 345. Its
  anomalies-only scores for these channels are all 0 or 1, as they would be with a single event.
  The cause of the mismatch is not known.
- Channels that change level will probably break coverage, as in U2 and U3.
- Both missions are from one benchmark and one labelling team, so two missions are not two
  independent datasets.

## Not in U5
The full channel sets, telecommands, ESA's own scoring pipeline, and conformal methods that
adapt over time.
