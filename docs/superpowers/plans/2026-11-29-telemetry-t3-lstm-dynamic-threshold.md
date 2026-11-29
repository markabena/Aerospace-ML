# Telemetry T3: LSTM Forecaster + Dynamic Threshold — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reproduce Telemanom-style detection end to end:

- one PyTorch LSTM per channel forecasts the next telemetry value;
- the prediction errors go through a faithful port of the published
  nonparametric dynamic threshold;
- the T2 baseline scores go through the same threshold.

Everything is scored with the T1 event-level rules.

**Architecture:**
- `src/dynamic_threshold.py` is a numpy-only port of Telemanom's
  `Errors` / `ErrorWindow`. It is checked against the authors' own 2018
  run.
- `src/lstm_forecaster.py` covers windowing, the model, training and
  1-step test errors.
- `src/run_lstm.py` loops over seeds and channels and writes the results.
- `src/run_dynamic_baselines.py` puts the T2 scores through the dynamic
  threshold.
- `src/channel_stats.py` holds per-channel signal statistics. This item
  was carried over from T2.

**Tech Stack:** Python 3.11, numpy, pandas, matplotlib, and PyTorch 2.15.0
(project requirements only; PyTorch is not in the root requirements, so
CI does not install it).

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`
(phase T3). Reference source: Telemanom
`https://github.com/khundman/telemanom`, files `telemanom/errors.py`,
`modeling.py` and `channel.py`, read on 2026-11-29.

## Global Constraints

- **Labels are used for scoring only.** No threshold, window or
  hyperparameter is chosen by looking at test labels.
- **Decided by Mark:** the dynamic threshold is built *as published*. It
  is label-free but looks ahead within its error window. The README must
  state the bound, which follows from the published algorithm:
  - after the first window, a flag at index *t* can depend on errors up
    to about `BATCH_SIZE + ERROR_BUFFER` = 170 points later;
  - inside the first window (the first `BATCH_SIZE × WINDOW_SIZE` =
    2,100 errors), the threshold sees the whole window;
  - the published start-of-series smoothing fill uses the mean of the
    first `2 × L_S` smoothed errors.

  The **scores themselves are strictly causal**: the prediction for test
  index *t* uses only `test[t-250:t]`.
- **Published settings, from the authors' `params.log` and `config.yaml`:**

  | Setting | Value |
  |---|---|
  | `L_S` | 250 (= `SCORE_WINDOW`) |
  | `N_PREDICTIONS` | 10 |
  | `LAYERS` | (80, 80) |
  | `DROPOUT` | 0.3 |
  | `LSTM_BATCH_SIZE` | 64 |
  | `EPOCHS` | 35 |
  | `PATIENCE` | 10 |
  | `MIN_DELTA` | 0.0003 |
  | `VALIDATION_SPLIT` | 0.2 |
  | `BATCH_SIZE` | 70 |
  | `WINDOW_SIZE` | 30 |
  | `SMOOTHING_PERC` | 0.05 |
  | `ERROR_BUFFER` | 100 |
  | `P` | 0.13 |

  Optimizer Adam, loss MSE. These go in `config.py`, each with a comment
  citing `params.log`.
- **Deliberate deviations from the published code.** Each one must be
  listed in the README, with its reason:
  1. **No C-2 special case.** The published `errors.py` skips the
     start-of-series fill for channel C-2 only ("anomaly occurs early in
     window"). That is a rule chosen with knowledge of the test labels.
     We apply the general rule to every channel.
  2. **Time-ordered validation split.** The published code shuffles the
     training windows before Keras takes the last 20% as validation, so
     validation is random. We hold out the last 20% of training windows
     in time order, as the spec requires.
  3. **Errors for every scorable point.** The published code drops the
     last `N_PREDICTIONS` test points: its error series has length
     `n_test - 260`. We use the 1-step prediction for every
     `t ∈ [250, n_test)`, so the error series has length `n_test - 250`
     and matches `run_baselines.scorable_test_scores`.
  4. **A guard for zero-variance error windows.**
     - If a window's smoothed errors have mean 0 or standard deviation 0,
       that window yields no anomalies. The published code would divide
       by zero there.
     - This covers the constant-training channels.
- **Uses only `y_hat` aggregation "first"**, i.e. the 1-step prediction,
  as published.
- **Channel set:** the 81 distinct channels with labels. P-2 is trained
  once and scored against both of its label rows; T-10 is skipped. All
  scores are computed with `evaluate.event_counts(..., n_test=len(test))`
  and `pad_unscorable`.
- **Seeds:** default 5. Task 3 measures seed 0's wall time. If 5 seeds
  would take more than 3 hours in total, use 3 and say so in the README.
  Report mean ± std over seeds, as well as the pooled TP/FP/FN of each
  seed.
- **Device:** `mps` when available, otherwise CPU. Measured: 0.038 s per
  64×250×25 training batch on mps, against 0.106 s on CPU.
- **Never invent a number.** Every README figure comes from a committed
  result file written by a committed script.
- **Style:**
  - test scripts are plain scripts printing `PASS`;
  - test scripts that need torch are registered in the repo-root wrapper
    with `pytest.importorskip("torch")` semantics, so CI skips them
    rather than fails;
  - numpy-only tests always run.
- **Commits:** per task on branch `telemetry-t3`. The controller squashes
  them to one T3 commit on `main` (Mark Abena noreply identity, with the
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer), then
  pushes and confirms CI.

## Review Focus

1. **Constant or zero-error windows**: smoothed errors all 0, or all
   equal.
   - Expected: no anomalies, and no warnings, NaN or inf.
   - Test `zero_variance_window_no_flags` in Task 1.
2. **Error series shorter than one full window** (fewer than 2,100
   errors, as with MSL channels whose test length is 1,096).
   - Expected: the published `adjust_window_size` shrinks the window and
     the code doesn't crash.
   - If it is even shorter than `BATCH_SIZE`, return no flags and raise
     no error.
   - Test `short_series_window_shrinks` in Task 1.
3. **Look-ahead beyond the stated bound.**
   - Expected: changing errors at indices ≥ k + 171 (for k past the first
     window) does not change any flag at index ≤ k.
   - Test `lookahead_bounded` in Task 1.
4. **The LSTM's test prediction at t must not see `test[t]` or later.**
   - Test `forecast_causal` in Task 2.
5. **The flag array must line up with the test array.**
   - Expected: flags have length `n_test` with False in the first 250
     positions, and the error index *i* maps to test index `250 + i`.
   - Test `alignment_full_length` in Task 3.

---

### Task 1: Dynamic threshold port and fidelity check

**Files:**
- Create: `projects/02_telemetry_anomaly/src/dynamic_threshold.py`
- Create: `projects/02_telemetry_anomaly/src/verify_threshold_port.py`
- Create: `projects/02_telemetry_anomaly/tests/test_dynamic_threshold.py`
- Modify: `projects/02_telemetry_anomaly/src/config.py`. Add the published
  threshold settings (`BATCH_SIZE`, `WINDOW_SIZE`, `SMOOTHING_PERC`,
  `ERROR_BUFFER`, `P`) and the model settings from the Global
  Constraints table.
- Output: `results/t3_threshold_port_check.csv`

**Interfaces:**
- Produces
  `dynamic_threshold(errors: np.ndarray, values: np.ndarray, l_s: int = L_S, batch_size=BATCH_SIZE, window_size=WINDOW_SIZE, smoothing_perc=SMOOTHING_PERC, error_buffer=ERROR_BUFFER, p=P) -> dict`.
  - **Inputs:**
    - `errors` holds the non-negative raw errors for the scorable region,
      length m;
    - `values` holds the actual telemetry for the same region (test
      column 0 from index 250), length m, used by the published scale
      checks.
  - **Output dict:**
    - `"flags"`: bool array of length m;
    - `"sequences"`: list of (start, end) inclusive tuples in error-index
      space, with single-point groups dropped as published;
    - `"smoothed"`: e_s, length m;
    - `"scores"`: list of per-sequence scores.
  - **Behaviour:** a line-by-line port of `Errors.__init__` (EWMA smoothing
    with span `int(batch_size*window_size*smoothing_perc)`, then the
    start-of-series fill `e_s[:l_s] = mean(e_s[:2*l_s])` for every
    channel), followed by `adjust_window_size` and `process_batches`.
    `ErrorWindow` contributes `find_epsilon` over z ∈ arange(2.5, 12.0,
    0.5) with the guardrails, `compare_to_epsilon` with the 0.05 scale
    checks, `num_to_ignore` and the last-batch rule, `prune_anoms` with
    `p`, `score_anomalies`, and the inverse-error pass.
  - **Dependencies:** a small local `consecutive_groups` helper (no
    `more_itertools`). No file writes.
  - **Departures from the published code:** only deviations 1 and 4 from
    the Global Constraints, each marked `# DEVIATION:` with the reason.
  - **The docstring** explains the algorithm for a beginner and states
    the look-ahead bound.
- `verify_threshold_port.py`, `main(run_dir: str | Path, out_dir=None) -> pd.DataFrame`:
  - `run_dir` is the authors' folder, e.g. the kagglehub cache path
    `.../data/data/2018-05-19_15.00.10`. It is passed on the command line
    and never committed or copied into the repo.
  - For each label row, load the authors' `y_hat/<chan>.npy` and compute
    `errors = |y_hat - test[250:250+len(y_hat), 0]|` and the matching
    values.
  - Run `dynamic_threshold`, shift the sequences by +250 into test
    indices, and count TP/FP/FN with the published rule (the same rule
    as `evaluate.event_counts`). Parse that channel's TP/FP/FN from
    `params.log` (lines `TP: a  FP: b  FN: c` after `Stream # n: <chan>`).
  - Write `t3_threshold_port_check.csv` with columns `chan_id,
    label_row, ours_tp, ours_fp, ours_fn, published_tp, published_fp,
    published_fn, match`, and print the totals for both.
  - The authors' predictions are used **only** for this check. The
    README must say so.

- [ ] **Step 1: Write the failing tests** in
  `tests/test_dynamic_threshold.py`, using synthetic numpy data only:
  - `spike_detected`: m = 5,000; errors are |N(0, 0.01)| with a block of
    1.0 at 3,000..3,020 and values N(0, 0.5). The result has a sequence
    overlapping 3,000..3,020, and `flags[3000]` is True.
  - `quiet_series_no_flags`: errors |N(0, 0.01)| everywhere, m = 5,000,
    give no sequences.
  - `zero_variance_window_no_flags`: errors all 0.0, m = 5,000, give no
    flags and no RuntimeWarning (run with
    `warnings.simplefilter("error")`).
  - `short_series_window_shrinks`: m = 846 with a spike at 500 runs
    without error and returns length 846. m = 50 returns all False.
  - `lookahead_bounded`: take the `spike_detected` series and k = 2,500,
    which is past the first window. Replace the errors at indices
    ≥ k + 171 with new random values; the flags at ≤ k must be
    unchanged.
  - `smoothing_matches_pandas`: `"smoothed"` equals pandas
    `ewm(span=105).mean()` (`int(70*30*0.05)` = 105) beyond index 250.
- [ ] **Step 2:** Run the tests and see them fail.
- [ ] **Step 3:** Implement `dynamic_threshold.py` from the published
  `errors.py`. The reviewer will diff the logic against
  `https://raw.githubusercontent.com/khundman/telemanom/master/telemanom/errors.py`.
- [ ] **Step 4:** Rerun until every test passes.
- [ ] **Step 5:** Run
  `python -m src.verify_threshold_port <authors run dir>` and commit the
  CSV.
  - Expected: totals close to the published TP 84 / FP 11 / FN 21.
  - Mismatches are allowed only where explained, chiefly C-2 (deviation
    1). Report every mismatching channel and its likely cause.
  - If more than 5 channels mismatch without explanation, stop and
    report as BLOCKED: the port is wrong.

### Task 2: LSTM forecaster

**Files:**
- Create: `projects/02_telemetry_anomaly/src/lstm_forecaster.py`
- Create: `projects/02_telemetry_anomaly/tests/test_lstm_forecaster.py`
  (needs torch)
- Modify: `projects/02_telemetry_anomaly/requirements.txt`. Add
  `torch==2.15.0`, with a comment that it is needed for T3/T4 only.

**Interfaces:**
- Consumes: config model settings and `SCORE_WINDOW`.
- Produces:
  - `make_training_windows(train: np.ndarray, l_s=L_S, n_pred=N_PREDICTIONS) -> tuple[np.ndarray, np.ndarray]`
    returns X with shape `(N, l_s, n_cols)` and y with shape
    `(N, n_pred)` from column 0, where `N = len(train) - l_s - n_pred`,
    in time order.
  - `class Forecaster(nn.Module)` is LSTM(80) → Dropout(0.3) → LSTM(80)
    → Dropout(0.3) → Linear(n_pred), and uses the last time step.
  - `train_forecaster(train: np.ndarray, seed: int, device=None) -> tuple[Forecaster, dict]`:
    - seeds torch and numpy;
    - holds out the last 20% of windows **in time order** for validation;
    - uses Adam, MSE and batch size 64, with training batches shuffled
      (seeded);
    - stops early when validation loss hasn't improved by at least
      `MIN_DELTA` for `PATIENCE` epochs, up to a maximum of `EPOCHS`;
    - restores the best weights;
    - returns `(model, {"epochs_run", "best_val_loss", "train_seconds"})`.
  - `test_errors(model, test: np.ndarray, device=None, l_s=L_S) -> tuple[np.ndarray, np.ndarray]`:
    - returns `(errors, values)`, each of length `n_test - l_s`, where
      `errors[i] = |ŷ_1(test[i:i+l_s]) - test[i+l_s, 0]|` (the 1-step
      prediction);
    - batches its inference;
    - returns an empty array if `n_test <= l_s`.
- The module docstring explains what an LSTM forecaster is, why the
  prediction error is the anomaly signal, and the time-ordered validation
  split (deviation 2).

- [ ] **Step 1: Write the failing tests** in
  `tests/test_lstm_forecaster.py`. They are torch-dependent, CPU only and
  tiny, and they temporarily patch `L_S` = 20, `EPOCHS` = 3 and
  `PATIENCE` = 2 through function arguments or config overrides:
  - `windows_shapes_and_order`: an array (100, 3) with l_s = 20 and
    n_pred = 10 gives X of shape (70, 20, 3) and y of shape (70, 10).
    `X[0]` equals `arr[0:20]` and `y[0]` equals `arr[20:30, 0]`.
  - `validation_is_time_ordered`: the validation indices are exactly the
    last 20% of the windows. Expose this through a helper,
    `split_indices(n) -> (train_idx, val_idx)`.
  - `forecast_causal`: with a trained tiny model, changing `test[t:]`
    leaves `errors[:t - l_s]` unchanged, and `errors[t - l_s]` changes
    only through the target `test[t, 0]`.
  - `error_length`: n_test = 300 and l_s = 20 give length 280; n_test =
    15 gives an empty array.
  - `seed_reproducible`: two runs with the same seed on CPU give equal
    errors to within 1e-6.
  - `learns_sine`: on a clean sine wave, the mean test error is below
    0.1.
- [ ] **Step 2:** Run the tests and see them fail.
- [ ] **Step 3:** Implement `lstm_forecaster.py`.
- [ ] **Step 4:** Rerun until every test passes.

### Task 3: Run the LSTM and put the baselines through the dynamic threshold

**Files:**
- Create: `projects/02_telemetry_anomaly/src/run_lstm.py`
- Create: `projects/02_telemetry_anomaly/src/run_dynamic_baselines.py`
- Create: `projects/02_telemetry_anomaly/src/channel_stats.py`
- Create: `projects/02_telemetry_anomaly/tests/test_run_t3.py`. It runs on
  mock data and is numpy-only for the baselines part. The LSTM part uses
  `EPOCHS=1` and is skipped if torch is missing.
- Output files:
  - `results/t3_lstm_channels.csv`, one row per (seed × label row);
  - `results/t3_lstm_summary.csv`;
  - `results/t3_lstm_runs.csv`, one row per (seed × channel) with
    epochs_run, best_val_loss and train_seconds;
  - `results/t3_dynamic_baselines_channels.csv`;
  - `results/t3_dynamic_baselines_summary.csv`;
  - `results/t3_channel_stats.csv`, with columns `chan_id, spacecraft,
    train_std, test_std, train_min, train_max, test_min, test_max` for
    the value column, over the 82 channel files;
  - `results/t3_example.png`.
- Error arrays per seed are saved to
  `data/processed/t3_errors/seed{s}/{chan}.npy`. These are git-ignored,
  for reuse in T5 (point-adjust).

**Interfaces:**
- Consumes:
  - `dynamic_threshold`, `train_forecaster` and `test_errors`;
  - `run_baselines.scorable_test_scores`;
  - from `evaluate`: `pad_unscorable`, `event_counts` and
    `pointwise_counts` (both with `n_test=`), `score_channels` and `prf`;
  - `data_loader`.
- Produces:
  - `flags_from_errors(errors: np.ndarray, values: np.ndarray, n_test: int) -> np.ndarray`
    returns `pad_unscorable(dynamic_threshold(errors, values)["flags"], n_test)`,
    or all False if `n_test <= SCORE_WINDOW`.
  - `run_lstm.main(seeds=None, data_dir=None, labels_path=None, out_dir=None, device=None, epochs=None, make_plot=True)`:
    - **Seeds:** default `(0, 1, 2, 3, 4)`.
    - **Per seed and distinct channel:** train once and compute the
      errors, then score every label row of that channel.
    - **Outputs:** writes the CSVs and prints progress (channel i/81,
      seconds).
    - **Summary columns:** `seed` (a value, or "mean"/"std"), `spacecraft,
      tp, fp, fn, precision, recall, f1, point_f1`. The mean/std rows are
      computed over the per-seed values of precision, recall and F1, per
      spacecraft.
  - `run_dynamic_baselines.main(...)` does the same scoring for
    `method ∈ {zscore, iforest}`, with errors = `scorable_test_scores`
    and values = `test[250:, 0]`. Its summary columns match T2's.
  - `channel_stats.main(out_dir=None)` writes `t3_channel_stats.csv`.
- `alignment_full_length` (in `test_run_t3.py`): a planted error spike at
  error index i must produce a flag at test index 250 + i, the flags
  must have length n_test, and the first 250 positions must be False.

- [ ] **Step 1: Write the failing tests** in `test_run_t3.py`:
  - `alignment_full_length`;
  - `flags_from_errors` with n_test ≤ 250 gives all False;
  - mock `run_dynamic_baselines.main` writes to a tempfile directory,
    with one row per (label row × method) and tp + fn equal to the total
    mock sequences;
  - mock `channel_stats.main` gives one row per channel file, including
    the unlabelled mock U-1;
  - when torch is present, mock `run_lstm.main(seeds=(0,), epochs=1)`
    runs and writes all of its CSVs to the tempfile directory.
- [ ] **Step 2:** Run the tests and see them fail. Then implement and
  rerun until they pass.
- [ ] **Step 3:** Real runs, in this order:
  1. `python -m src.channel_stats`.
  2. `python -m src.run_dynamic_baselines`.
  3. `python -m src.run_lstm --seeds 0`, in the background, with the
     runtime recorded. If 5 × that runtime is over 3 hours, run seeds 1
     and 2 only (3 seeds in total); otherwise run seeds 1–4. Then
     regenerate the summary over all seeds. Command-line flags:
     `--seeds 0 1 2`, and `--summarise-only` to rebuild the summary from
     the existing per-seed channel rows.
  4. Paste into the report:
     - the summaries;
     - the per-seed runtimes;
     - the decision on the number of seeds;
     - the 5 worst channels by FP and by FN for the LSTM.

### Task 4: README T3 section, CI wiring, log, roadmap

**Files:**
- Modify: `projects/02_telemetry_anomaly/README.md`. Add a "LSTM + dynamic
  threshold (T3)" section:
  - how forecasting-error detection works;
  - the dynamic threshold in plain terms (smoothing, threshold search per
    window, buffer and grouping, pruning, inverse pass);
  - the look-ahead bound;
  - the four deviations, with reasons;
  - the result of the port fidelity check against the authors' run
    (ours vs published totals, with mismatches explained);
  - a table comparing T2 fixed vs T2 dynamic vs the T3 LSTM (mean ± std
    over seeds), event-level P/R/F1 for SMAP, MSL and ALL;
  - a "What the numbers say" list (how much comes from the threshold vs
    the scorer, constant-training channels, P-14, seed spread);
  - the plot.

  The P-14 std sentence in the T2 section now cites
  `results/t3_channel_stats.csv`. Update Status and Run.
- Modify: `tests/test_telemetry.py`. Add `test_dynamic_threshold.py` and
  `test_run_t3.py` (always run), plus `test_lstm_forecaster.py`, marked
  `skipif` when torch can't be imported.
- Modify: `docs/learning_log.md`. Add the T3 row.
- Modify: root `README.md`. Set the project 02 row to "T3 of 5".
- [ ] **Step 1:** Write the files. Every number comes from a T3 CSV.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q`. Expected: all
  pass locally (torch installed).
- [ ] **Step 3:** Commit on the branch, then hand over to the controller
  for the squash, push and CI.
- [ ] **Step 4:** Checkpoint for Mark. Ask whether to add the strictly
  causal threshold ablation before T4.
