# Telemetry T2: Baselines — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Score every labelled channel with two label-free baselines, a
rolling z-score and an Isolation Forest. Threshold each with a fixed rule
fitted on training data, and report event-level and point-wise P/R/F1 per
spacecraft.

**Architecture:**
- `src/baselines.py` holds the pure scoring functions: causal score series
  and the train-only threshold.
- `src/run_baselines.py` loops over the label rows. It loads each channel,
  scores train and test, thresholds, pads the unscorable prefix and scores
  with `src/evaluate.py`, then writes the result CSVs and a plot.
- The tests are plain scripts on synthetic arrays.

**Tech Stack:** Python 3.11, numpy, pandas, scikit-learn
(`IsolationForest`) and matplotlib, all already pinned in the root
`requirements.txt`.

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`
(phase T2). T1 code to build on lives in `projects/02_telemetry_anomaly/src/`.

## Global Constraints

- Python 3.11, repo `.venv`. No new dependencies.
- **Labels are used for scoring only.** Every score and threshold comes
  from that channel's own training array or from past test values. Nothing
  is tuned on test labels. The settings below are fixed in advance:
  - `ZSCORE_WINDOW = 250`
  - `IF_WINDOW = 10`
  - `IF_N_ESTIMATORS = 100`
  - `IF_SEED = 0`
  - `THRESHOLD_QUANTILE = 0.999`
  - `STD_FLOOR = 1e-3`
- **Causal scores.** The score at test index *t* uses test values at
  indices ≤ *t* only, plus training data. Leakage tests prove it.
- **Same scorable region for every method.** Indices `< SCORE_WINDOW`
  (250) are never flagged. Build the flags as
  `evaluate.pad_unscorable(scores[SCORE_WINDOW:] > threshold, n_test)`
  and score them with `n_test=len(test)`.
- **Fixed-rule flags are raw.** Point flags are not grouped, buffered or
  merged across gaps. Grouping is part of the T3 dynamic threshold. The
  README must say this, because it explains a high false-positive count.
- **Channel set (Mark's decision at the T1 checkpoint):** every row of
  `labeled_anomalies.csv`, as published.
  - P-2 is scored twice, once per label row, against that row's own labels.
  - T-10 has no labels and is not scored; the README says so.
- **Never invent a number.** README figures come from the CSVs this phase
  writes.
- Style matches the T1 modules: docstrings explain the *why* for a Python
  beginner, and tests are plain scripts printing `PASS` and ending with
  `ALL BASELINE TESTS PASSED`.
- One commit for T2 on `main`, as `Mark Abena <204088740+markabena@users.noreply.github.com>`
  with the `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer.
  Run `pytest` at the repo root first, and confirm CI after the push.

## Review Focus

1. **A constant training signal** (16 channels; e.g. M-6 train is all -1.0).
   - Expected: the training z-scores are all 0, so the threshold is 0. The
     code must not crash or produce NaN/inf.
   - Expected: any test deviation flags, which is the honest behaviour of
     this rule.
   - Test `constant_train_no_nan` in Task 1.
2. **A constant stretch inside the trailing window** (std 0).
   - Expected: `STD_FLOOR` stops a division by zero, and scores stay finite.
   - Test `std_floor_finite` in Task 1.
3. **A test array shorter than or equal to `SCORE_WINDOW`.** None exists
   in the real data (minimum test length 1,096), but the code must not
   crash.
   - Expected: every flag is False and `event_counts` still runs.
   - Test `short_test_all_false` in Task 2.
4. **Future values must not change past scores** (the leakage guard), for
   both scorers.
   - Tests `zscore_causal` and `iforest_causal` in Task 1.
5. **The test data must not move the threshold.**
   - Test `threshold_train_only` in Task 1.

---

### Task 1: Baseline scorers

**Files:**
- Create: `projects/02_telemetry_anomaly/src/baselines.py`
- Create: `projects/02_telemetry_anomaly/tests/test_baselines.py`
- Modify: `projects/02_telemetry_anomaly/src/config.py`. Add the six
  constants from the Global Constraints, each with a one-line comment on
  why its value was chosen in advance.

**Interfaces:**
- Consumes: `config.VALUE_COLUMN`.
- Produces:
  - `rolling_zscore(values: np.ndarray, window: int = ZSCORE_WINDOW, std_floor: float = STD_FLOOR) -> np.ndarray`
    - Input is 1-D; the result has the same length.
    - `score[t] = |x[t] - mean(x[t-window:t])| / max(std(x[t-window:t]), std_floor)`.
    - `score[t]` is NaN for `t < window`.
    - The mean and std cover the previous `window` values only, never `x[t]`
      itself, so a spike isn't hidden by its own window.
  - `iforest_features(arr: np.ndarray, window: int = IF_WINDOW) -> np.ndarray`
    - Input is 2-D `(n, n_cols)` with column 0 the telemetry value.
    - Returns 2-D `(n, 4 + n_cols - 1)` with columns
      `[value, trailing mean over window incl. t, trailing std incl. t, value - previous value, command columns…]`.
    - Rows with `t < window - 1` are NaN.
  - `iforest_scores(train: np.ndarray, test: np.ndarray, window=IF_WINDOW, n_estimators=IF_N_ESTIMATORS, seed=IF_SEED) -> tuple[np.ndarray, np.ndarray]`
    - Fits `IsolationForest(n_estimators, random_state=seed)` on the
      non-NaN feature rows of train only.
    - Returns `(train_scores, test_scores)`, each the same length as its
      input, with `score = -model.score_samples(features)` so that higher
      means more anomalous. NaN rows stay NaN.
  - `fixed_threshold(train_scores: np.ndarray, q: float = THRESHOLD_QUANTILE) -> float`
    is `np.nanquantile(train_scores, q)`.

- [ ] **Step 1: Write the failing tests** in `tests/test_baselines.py`,
  using synthetic numpy arrays only:
  - `zscore_shape_and_prefix`: n=600 random values give length 600, the
    first 250 values NaN and the rest finite.
  - `zscore_detects_spike`: a flat 0.0 with N(0, 0.01) noise and a +1.0
    spike at index 400 gives `argmax(score) == 400`.
  - `zscore_causal`: changing values at indices ≥ 450 leaves `score[:450]`
    bit-identical.
  - `std_floor_finite`: a constant series with one step change gives no
    inf or NaN after index 250.
  - `constant_train_no_nan`: an all -1.0 array of length 600 gives scores
    of 0.0 after the prefix, and `fixed_threshold` returns 0.0.
  - `iforest_features_shape`: an input of shape (300, 5) gives shape
    (300, 8), the first 9 rows NaN, row 9 finite, and
    `features[t, 3] == x[t] - x[t-1]`.
  - `iforest_causal`: same seed, with test rows ≥ 200 changed, leaves test
    scores `[:200]` identical.
  - `iforest_outlier_scores_higher`: train is N(0, 0.05) and one test row
    has value 5.0, so that row's score is greater than the 99th percentile
    of the test scores.
  - `threshold_train_only`: `fixed_threshold` on train scores equals
    `np.nanquantile(train_scores, 0.999)`. Calling `iforest_scores` with
    two different test arrays gives identical `train_scores`.
- [ ] **Step 2:** Run `python tests/test_baselines.py` from
  `projects/02_telemetry_anomaly`. Expected: it fails because
  `src.baselines` doesn't exist yet.
- [ ] **Step 3:** Implement `baselines.py` and the config constants. A
  vectorised trailing window (pandas `rolling(...).mean().shift(1)` or
  cumulative sums) is fine, as long as the causality tests hold.
- [ ] **Step 4:** Rerun. Expected: all PASS, then `ALL BASELINE TESTS PASSED`.

### Task 2: Run both baselines on all channels

**Files:**
- Create: `projects/02_telemetry_anomaly/src/run_baselines.py`
- Create: `projects/02_telemetry_anomaly/tests/test_run_baselines.py`
- Output files:
  - `results/t2_baselines_channels.csv`, with one row per (label row ×
    method);
  - `results/t2_baselines_summary.csv`;
  - `results/t2_example_scores.png`.

**Interfaces:**
- Consumes:
  - `data_loader.load_labels(path)` and `load_channel(chan_id, data_dir)`;
  - `evaluate.pad_unscorable`, `event_counts(flags, true_seqs, n_test=)`,
    `pointwise_counts(flags, true_seqs, n_test=)`, `score_channels` and
    `prf`;
  - `baselines.*` and `config.SCORE_WINDOW`.
- Produces:
  - `score_channel(train: np.ndarray, test: np.ndarray, method: str) -> tuple[np.ndarray, float]`
    returns `(test_scores, threshold)`.
    - `method` is `"zscore"` or `"iforest"`.
    - For zscore, the threshold comes from `rolling_zscore` on the train
      value column, and the test scores from `rolling_zscore` on the test
      value column.
    - Raise `ValueError` for an unknown method.
  - `flags_from_scores(test_scores: np.ndarray, threshold: float, n_test: int) -> np.ndarray`
    applies `pad_unscorable(np.nan_to_num(test_scores[SCORE_WINDOW:], nan=-np.inf) > threshold, n_test)`.
    If `n_test <= SCORE_WINDOW`, it returns all False.
  - `main(data_dir=None, labels_path=None, out_dir=None, methods=("zscore", "iforest"), make_plot=True) -> tuple[pd.DataFrame, pd.DataFrame]`
    returns `(channels_table, summary)`.
- **Channel table columns:**
  - `chan_id, spacecraft, label_row` (0-based row index in the CSV, so the
    two P-2 rows stay distinct);
  - `method, threshold, n_flagged_points, n_pred_seqs`;
  - `tp, fp, fn, point_tp, point_fp, point_fn`;
  - `constant_train` (train value min == max).
- **Summary columns:**
  - `method, spacecraft` (SMAP, MSL, ALL);
  - `tp, fp, fn, precision, recall, f1`;
  - `point_precision, point_recall, point_f1`.

  Build the event-level part with `score_channels`, and compute the
  point-wise part from the summed `point_*` counts with `prf`.
- The plot shows one SMAP channel with a contextual anomaly (the first
  such label row): test value, z-score and IF score panels, each with its
  threshold line, labelled windows shaded and the 250 prefix marked.
- The module prints a per-method summary table and the runtime.

- [ ] **Step 1: Write the failing tests** in `tests/test_run_baselines.py`,
  on mock data. Run `tests/make_mock_data.py` first. The mock arrays are
  500 long, so the scorable region is 250..499.
  - `main` on mock data writes into a `tempfile` directory, never
    `results/`, and returns one channel row per (label row × method):
    5 label rows × 2 = 10.
  - Both P-2-style duplicate rows (M-2) appear with different
    `label_row` values.
  - For each method, the summary has 3 rows (SMAP, MSL, ALL), and ALL's
    `tp + fn` equals the total number of mock label sequences.
  - `flags_from_scores`:
    - scores NaN everywhere give all False;
    - n_test=200 gives all False and length 200;
    - for scores over 0..499 with a threshold that flags only index 300,
      the flags are True only at 300.
  - `short_test_all_false`: `flags_from_scores(np.zeros(100), 0.5, 100)` is
    all False, and `event_counts` on it with label `(10, 20)` gives
    tp=0 fp=0 fn=1.
  - An unknown method raises `ValueError`.
- [ ] **Step 2:** Run it and see it fail.
- [ ] **Step 3:** Implement `run_baselines.py`.
- [ ] **Step 4:** Rerun the mock tests until they PASS.
- [ ] **Step 5:** Run on the real data with `python -m src.run_baselines`.
  Paste into the report the printed summary, the runtime, and the 5
  channels with the most false positives per method.

### Task 3: README T2 section, CI wiring, learning log, roadmap

**Files:**
- Modify: `projects/02_telemetry_anomaly/README.md`. Add a "Baselines (T2)"
  section with:
  - what each scorer does and why (one paragraph each, beginner level);
  - the fixed settings and why they were fixed in advance;
  - the summary table from `results/t2_baselines_summary.csv` (event-level
    P/R/F1 per method and spacecraft, plus point-wise F1);
  - the plot;
  - a "What the numbers say" list. It must include:
    - how many false positives come from the 16 constant-training
      channels, from `t2_baselines_channels.csv` grouped by
      `constant_train`;
    - that flags are raw and ungrouped, so false positives are high by
      construction, and that T3 puts the same scores through the dynamic
      threshold;
    - the P-2 / T-10 handling.

  Update Status to "T1–T2 complete" and add the run commands.
- Modify: `tests/test_telemetry.py`. Add `test_baselines.py` and
  `test_run_baselines.py` to the parametrised list.
- Modify: `docs/learning_log.md`. Add a row `T2 · Telemetry baselines`
  covering rolling windows done causally, Isolation Forest and quantile
  thresholds, plus the engineering lesson.
- Modify: root `README.md`. Set the project 02 row to `🔵 In progress (T2 of 5)`.
- Modify: `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`.
  Under "Data", add one line: "T1 checkpoint (2026-11-29): Mark decided to
  keep P-2 (both label rows) and T-10 as published."

- [ ] **Step 1:** Write the files. Every number is read from the T2 CSVs.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q` at the repo root.
  Expected: all pass, 18 tests (16 existing + 2 new).
- [ ] **Step 3:** Commit. Push only through the controller, which squashes
  to one T2 commit on main, then check `gh run list -L 1 -R markabena/Aerospace-ML`
  for success.
- [ ] **Step 4:** Checkpoint for Mark. Show:
  - the summary table;
  - the false-positive breakdown;
  - the worst channels;
  - the plot.
