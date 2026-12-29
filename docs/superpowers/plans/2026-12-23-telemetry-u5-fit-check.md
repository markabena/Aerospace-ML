# Telemetry U5, step 1: does ESA-ADB fit free compute? (issue #9)

**Goal:** before planning U5's experiments, measure in one free Colab session whether the
data and the compute fit, and how many labelled events the lightweight channels contain.
This is a feasibility check. It trains no model and scores no detector.

**Why now:** U1 left three things unmeasured: Colab's disk and RAM, the size of the channel
files once opened, and the time U2 to U4 would take on this data. The series are far longer
than SMAP/MSL: at the authors' sampling step, Mission1's 14 years are about 14.7 million
points per channel (computed, not measured).

**Code (new files only):** `src/esa_adb.py` (labels, resampling, splits; no torch),
`src/run_esa_fit.py` (runner), a test script for each, and
`notebooks/u5_esa_fit_check.ipynb`.

## Fixed before any measurement
- **Data:** Zenodo v2, Missions 1 and 2, MD5-checked before any pickle is opened. Only the
  authors' lightweight channels: 41 to 46 (Mission1) and 18 to 28 (Mission2).
- **Preprocessing, as the authors' `*_prep_from_raw.py`:** last value held on a regular grid
  (30 s and 18 s). If a labelled anomaly falls between two grid points and the last sample
  of that step is normal, the labelled sample is placed on the next grid point.
- **Split, as the authors:** test data after 2007-01-01 (Mission1) and 2001-10-01
  (Mission2). Training options are their prefixes: 3, 10, 21, 42, 84 months (Mission1) and
  1, 5, 10, 21 months (Mission2).
- **Measured:** free disk and RAM, download time, peak memory of the process, rows per
  channel, labelled segments and distinct events per category in each split, training steps
  per second at the published batch of 64, and forecast windows per second with dropout on.
- **Projected GPU hours, worst case:** one model per channel, seeds 0, 1, 2, all 35 epochs
  (early stopping usually ends sooner), validation on the last 20%, 50 dropout passes on
  every validation window, and on the test windows either every one or 1 in 10. The plain
  forecast, which the detector needs, always covers every test point.

## Decision rules
1. **Disk fits** if the session finishes with both missions processed one at a time.
2. **Memory fits** if peak process memory stays under 80% of the machine's RAM.
3. **Compute fits** if the projection for both missions together is at most 30 GPU hours,
   that is three sessions of 10 hours. The planning figures 30 and 10 are my choice; Colab
   publishes no guaranteed limit.
4. **Which option:** the longest training prefix, per mission, that keeps the total within
   30 hours. Dropout on every test point is preferred; 1 in 10 is used only if no prefix
   fits otherwise. Ties go to equal hours per mission (15 each).
5. **Enough events:** U4 needs missed events and false alarms. If a mission's lightweight
   channels have fewer than 20 distinct test events of category Anomaly, its U4 result is
   reported as descriptive only, with no verdict.

## Open for the U5 plan, after these numbers
- Whether rare nominal events count as labelled events (the authors' detectors treat them
  as anomalies).
- Whether each model sees one channel or all channels of the subset.
