# Telemetry T4: LSTM Autoencoder + Same Dynamic Threshold — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the fourth detector: a per-channel LSTM autoencoder. Its
reconstruction error goes through the unchanged T3 dynamic threshold and
the unchanged T1 scorer. Then show all four methods side by side.

**Architecture:**
- `src/training.py` (new) holds the one training loop with early stopping.
  It is moved out of `lstm_forecaster.py`, so both models train the same
  way.
- `src/lstm_autoencoder.py` (new) covers windowing, the model, training
  and causal test errors.
- `src/run_lstm.py` gets a `kind` switch (`"forecaster"` / `"autoencoder"`)
  that picks the model, the error folder and the output file names.
  `src/run_autoencoder.py` is a thin CLI for `kind="autoencoder"`.
- `src/compare_methods.py` (new) reads the committed summary CSVs and
  writes one side-by-side table.

**Tech Stack:** Python 3.11, numpy, pandas, matplotlib, PyTorch 2.15.0
(project requirements only).

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`
(phase T4). Design reference for the autoencoder: Malhotra et al.,
"LSTM-based Encoder-Decoder for Multi-sensor Anomaly Detection" (EncDec-AD),
ICML 2016 Anomaly Detection Workshop, https://arxiv.org/abs/1607.00148
(checked by web search on 2026-11-30). We cite it as the idea (train an
LSTM encoder-decoder on normal data only, use reconstruction error as the
anomaly score), not as a reproduction.

## Global Constraints

- **Labels are used for scoring only.** No window, network size, score
  definition or threshold setting is chosen by looking at test labels.
  Every choice below is fixed now, before any T4 result exists.
- **Same threshold, same scorer, same alignment as T3.** The autoencoder
  errors enter `run_dynamic_baselines.flags_from_errors` exactly as the
  LSTM errors did: error index *i* ↔ test index `250 + i`, length
  `n_test - 250`, first 250 test points unflagged. The dynamic threshold
  code is not touched.
- **Score definition (Claude's call, fixed in advance):**
  - window length `AE_WINDOW = 250` (= `SCORE_WINDOW`), so both LSTM
    methods have the same unscorable prefix;
  - the error for test index *t* is the absolute reconstruction error of
    the **last** point of the window `test[t-249 : t+1]` (value column
    only): `|x̂_t − test[t, 0]|`. That keeps one score per time point,
    localised like the forecaster's. The window-mean error was considered
    and not used, because it spreads one anomaly over the next 250 scores;
  - this is causal: the score at *t* uses only `test[..t]`. Unlike the
    forecaster, `test[t]` itself is in the input (the spec's "windows
    ending at *t*").
- **Model (Claude's call):** encoder `LSTM(n_cols → 80)` reads the window
  (value + command columns); its last hidden state is the code; Dropout
  0.3; the code is repeated 250 times into decoder `LSTM(80 → 80)`; a
  `Linear(80 → 1)` per step rebuilds the value column. Two LSTM layers of
  80 over 250 steps, like the forecaster, so training cost is similar.
  Differences from EncDec-AD, for the README: no teacher forcing, no
  reverse-order decoding, value column only, and a fixed score rule
  instead of their Gaussian likelihood fitted on a validation set.
- **Training settings: the T3 ones, unchanged** (`config.py`): Adam, MSE,
  batch 64, at most 35 epochs, patience 10, `min_delta` 0.0003, last 20%
  of windows (time order) for validation, best weights restored.
- **Seeds: 3 (0, 1, 2)**, the same as T3, so the two LSTM rows compare
  like for like. T3 measured about 60 min of training per seed.
- **Torch boundary:** torch is imported only inside `lstm_autoencoder.py`,
  `lstm_forecaster.py` and `training.py`. `run_lstm.py`,
  `run_autoencoder.py` and `compare_methods.py` must import without torch
  (CI has none). Before every push, run pytest in the main `.venv` **and**
  in a torch-free venv (`pip install -r requirements.txt` at the repo
  root).
- **Never invent a number.** Every README figure comes from a committed
  result file written by a committed script in this phase or earlier.
- **Style:** `src/` modules with docstrings that explain the idea to a
  Python beginner; entry points `python -m src.<name>`; tests are plain
  scripts printing `PASS`, registered in the repo-root
  `tests/test_telemetry.py` (torch tests with `pytest.importorskip("torch")`).
- **Commits:** per task on branch `telemetry-t4`; the controller squashes
  to one T4 commit on `main` as Mark Abena
  `<204088740+markabena@users.noreply.github.com>`, ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, pushes, and
  confirms CI (`gh run list -L 1`). Raw data and error arrays stay
  git-ignored; only small CSVs and PNGs in `results/` are committed.

## Review Focus

1. **Refactor changes T3 numbers.** Moving the training loop must not
   change what `train_forecaster` returns. Expected: on CPU, seed 0, mock
   channel A-1, the test errors before and after are identical
   (Task 1, Step 1 records them; Step 5 compares).
2. **A future change leaks into an earlier AE score.** Expected: rewriting
   `test[t+1:]` leaves `errors[:t-249]` unchanged (test `ae_causal`,
   Task 2).
3. **Off-by-one in the AE window.** Expected: `errors[i]` depends on
   `test[i+1 : i+251]` only; changing `test[i]` (just before the window)
   leaves `errors[i]` unchanged (test `ae_window_bounds`, Task 2).
4. **Test array of 250 points or fewer.** Expected: empty error array, the
   runner writes an empty file, the label row is scored with no flags, no
   crash (test `ae_short_series`, Task 2; runner test, Task 3).
5. **One seed on disk.** Expected: the std rows are NaN, not 0, and the
   per-seed `tp/fp/fn/n_label_rows` cells are written as integers
   (test `single_seed_std_nan`, Task 3).

---

### Task 1: Shared training loop + early-stopping test

**Files:**
- Create: `projects/02_telemetry_anomaly/src/training.py`
- Modify: `projects/02_telemetry_anomaly/src/lstm_forecaster.py` (the loop
  in `train_forecaster`, `_seed_everything`, `_mean_loss`)
- Create: `projects/02_telemetry_anomaly/tests/test_training.py`
- Modify: `tests/test_telemetry.py` (register it as a torch test)

**Interfaces:**
- Produces: `training.seed_everything(seed) -> None`;
  `training.fit_early_stopping(model, X, y, seed, device, epochs, patience, min_delta, batch_size) -> (model, {"epochs_run", "best_val_loss", "train_seconds"})`.
  `X`, `y` are numpy arrays of windows in time order (`y` is 2-D,
  `(N, k)`); the function does the time-ordered split via
  `lstm_forecaster.split_indices` semantics (move `split_indices` into
  `training.py` and re-export it from `lstm_forecaster` so existing
  imports keep working), the deviation-7 fallback, the seeded shuffle,
  best-weight restore and the mps sync.
- `train_forecaster` keeps its signature and return value; it calls
  `seed_everything(seed)`, builds `X, y`, builds the `Forecaster` (after
  seeding, as now), then calls `fit_early_stopping`. `train_seconds`
  still covers window building.

- [ ] **Step 1: Record the pre-refactor reference.** On the current code,
  CPU, run `train_forecaster(train_A1, seed=0, device="cpu", epochs=3)`
  and `test_errors` on mock A-1 (after `python tests/make_mock_data.py`);
  save the errors to the scratchpad as `ref_errors.npy`. Not committed.
- [ ] **Step 2: Write `tests/test_training.py`** (torch, CPU, tiny):
  - `early_stop_at_patience`: a model and data where validation loss
    cannot improve (e.g. `y` is pure noise independent of `X`,
    `min_delta=1e9`): `info["epochs_run"] == patience + 1` for
    `patience=2, epochs=10`.
  - `best_weights_restored`: after training with `epochs=6, patience=10`,
    the returned model's mean validation loss (recomputed on the last 20%
    of windows) equals `info["best_val_loss"]` within `1e-6`.
  - `same_seed_same_result`: two CPU runs with seed 0 give identical
    state dicts.
  - Ends with `print("ALL TRAINING TESTS PASSED")`.
- [ ] **Step 3: Run it.** `cd projects/02_telemetry_anomaly && python tests/test_training.py` — fails (`No module named src.training`).
- [ ] **Step 4: Implement `src/training.py`** and switch
  `train_forecaster` to it. Keep every `# DEVIATION:` comment with the
  code it describes (deviations 2, 7, 8 and best-weight restore).
- [ ] **Step 5: Verify.** `python tests/test_training.py` and
  `python tests/test_lstm_forecaster.py` pass; the Step 1 snippet now
  gives errors with `np.array_equal(new, ref) == True`.
- [ ] **Step 6: Register** `test_training.py` in `tests/test_telemetry.py`
  beside `test_lstm_forecaster_suite` (importorskip torch, checks
  `"ALL TRAINING TESTS PASSED"`). Run `pytest tests/test_telemetry.py`
  from the repo root. Commit.

### Task 2: LSTM autoencoder module

**Files:**
- Create: `projects/02_telemetry_anomaly/src/lstm_autoencoder.py`
- Modify: `projects/02_telemetry_anomaly/src/config.py` (add `AE_WINDOW = SCORE_WINDOW` with a comment: our choice, equal to the forecaster's `l_s` so both have the same unscorable prefix)
- Create: `projects/02_telemetry_anomaly/tests/test_lstm_autoencoder.py`
- Modify: `tests/test_telemetry.py`

**Interfaces:**
- Consumes: `training.seed_everything`, `training.fit_early_stopping`,
  `lstm_forecaster.default_device`.
- Produces:
  - `make_ae_windows(train, w=config.AE_WINDOW) -> (X, y)`:
    `X[i] = train[i:i+w]` (all columns), `y[i] = train[i:i+w, 0]`,
    `N = len(train) - w + 1` (0 if shorter), shapes `(N, w, n_cols)` and
    `(N, w)`.
  - `class Autoencoder(nn.Module)`: `forward(x)` with `x (B, w, n_cols)`
    returns `(B, w)`. Architecture as in Global Constraints.
  - `train_autoencoder(train, seed, device=None, w=config.AE_WINDOW, epochs=config.EPOCHS, patience=config.PATIENCE, min_delta=config.MIN_DELTA, batch_size=config.LSTM_BATCH_SIZE) -> (model, info)`,
    same `info` keys as the forecaster; `ValueError` if no windows.
  - `ae_test_errors(model, test, device=None, w=config.AE_WINDOW, batch_size=1024) -> (errors, values)`:
    length `max(n_test - w, 0)`; `errors[i] = |model(test[i+1:i+w+1])[-1] - test[i+w, 0]|`,
    `values[i] = test[i+w, 0]`; float64.

- [ ] **Step 1: Write `tests/test_lstm_autoencoder.py`** (torch, CPU,
  `w=20`, `epochs=3`; reuse the `sine` helper idea from
  `test_lstm_forecaster.py`):
  - `ae_windows_shapes`: 100×3 array, `w=20` → `X (81, 20, 3)`,
    `y (81, 20)`; `X[0] == arr[0:20]`, `y[80] == arr[80:100, 0]`;
    a 15-row array gives 0 windows.
  - `ae_output_shape`: `Autoencoder(3, w=20)` on `(4, 20, 3)` → `(4, 20)`.
  - `ae_causal`: `t = 70`; rewrite `test[t+1:]` with noise;
    `errors[:t - 20 + 1]` unchanged (atol 1e-6); i.e. every score whose
    window ends at or before *t*.
  - `ae_window_bounds`: for `i = 30`, changing `test[i]` leaves
    `errors[i]` unchanged, and changing `test[i + 20]` changes it.
  - `ae_short_series`: `n_test` of 15 and 20 → empty `errors`/`values`;
    300 → length 280 and `values == test[20:, 0]`.
  - `ae_learns_sine`: after training on a clean sine, mean test error on
    the same sine is below the mean error of an untrained model with the
    same seed.
  - Ends with `print("ALL LSTM AUTOENCODER TESTS PASSED")`.
- [ ] **Step 2: Run it** — fails on import.
- [ ] **Step 3: Implement** `src/lstm_autoencoder.py`, with a module
  docstring that explains, for a beginner, what an autoencoder is, why
  reconstruction error flags anomalies, the score rule and its causality,
  and the EncDec-AD link and differences. Mark each difference with
  `# DEVIATION (from EncDec-AD):`.
- [ ] **Step 4: Run it** — passes. Also `python tests/test_training.py`.
- [ ] **Step 5: Register** it in `tests/test_telemetry.py` (importorskip
  torch). Commit.

### Task 3: Runner for both models + parked runner fixes

**Files:**
- Modify: `projects/02_telemetry_anomaly/src/run_lstm.py`
- Create: `projects/02_telemetry_anomaly/src/run_autoencoder.py`
- Create: `projects/02_telemetry_anomaly/tests/test_run_t4.py`
- Modify: `projects/02_telemetry_anomaly/tests/test_run_t3.py` (only where
  the std/int changes alter an assertion)
- Modify: `tests/test_telemetry.py`

**Interfaces:**
- `run_lstm.KINDS` maps kind → settings:
  - `"forecaster"`: errors dir `t3_errors`, prefix `t3_lstm`, plot
    `t3_example.png`, plot label `"Smoothed LSTM error"`;
  - `"autoencoder"`: errors dir `t4_errors`, prefix `t4_ae`, plot
    `t4_example.png`, plot label `"Smoothed autoencoder error"`.
- `run_lstm.main(..., kind="forecaster")`: every existing argument kept;
  output files are `{prefix}_channels.csv`, `{prefix}_summary.csv`,
  `{prefix}_runs.csv`, plot name from `KINDS`. Default behaviour and file
  names for `kind="forecaster"` are unchanged.
- `_train_missing(..., kind)` lazily imports
  `lstm_forecaster.train_forecaster/test_errors` or
  `lstm_autoencoder.train_autoencoder/ae_test_errors` inside the function.
- `src/run_autoencoder.py`: same CLI flags as `run_lstm`
  (`--seeds --channels --out-dir --errors-dir --epochs --summarise-only`),
  default seeds `0 1 2`, calls `run_lstm.main(kind="autoencoder", ...)`.
- Parked fixes (from T3 reviews):
  - `_mean_std_rows`: std is `s.std(ddof=1)` with no special case, so one
    seed gives NaN;
  - summary CSV: per-seed rows write `tp`, `fp`, `fn`, `n_label_rows` as
    integers (no `.0`); mean/std rows stay floats (use an object column or
    equivalent);
  - `_append_run`: open the runs log in append mode, hold
    `fcntl.flock(LOCK_EX)` while writing, `flush` and `os.fsync` before
    releasing.

- [ ] **Step 1: Write `tests/test_run_t4.py`:**
  - numpy/pandas part (always runs, no torch):
    - `single_seed_std_nan`: `_mean_std_rows` on a one-seed frame →
      std rows all NaN; on two seeds → finite.
    - `summary_ints`: build a summary through the same helper `main` uses
      (factor it out as `_build_summary(channels_df) -> DataFrame`) for a
      hand-made two-seed `channels_df`; write it with `to_csv`; in the
      text, the per-seed rows' `tp` field matches `^\d+$` and the mean
      row's does not need to.
    - `runs_log_append`: two `_append_run` calls to a temp file → a CSV
      with a header once and 2 rows.
    - `imports_without_torch`: `python -c "import src.run_autoencoder, src.run_lstm"`
      in a subprocess with `sys.modules['torch'] = None` injected via
      `-c` prelude exits 0.
  - torch part (skipped with a printed `SKIP` if torch is missing):
    `run_autoencoder` main on mock data, `seeds=(0,)`, `epochs=1`, CPU,
    temp `out_dir`/`err_dir`: writes `t4_ae_channels.csv`,
    `t4_ae_summary.csv`, `t4_ae_runs.csv`, `t4_example.png`; error files
    for A-1, A-2, M-1, M-2 with `len == n_test - 250`; `tp + fn` on ALL
    equals the mock's total labelled sequences; a rerun does not retrain
    (mtime unchanged); no `t3_*` file is written.
  - Ends with `print("ALL T4 RUNNER TESTS PASSED")`.
- [ ] **Step 2: Run it** — fails.
- [ ] **Step 3: Implement** the changes above.
- [ ] **Step 4: Run** `test_run_t4.py` and `test_run_t3.py`, both in the
  main `.venv` and in a torch-free venv; all pass (torch parts skipped in
  the second).
- [ ] **Step 5: Regenerate T3 outputs** with
  `python -m src.run_lstm --summarise-only --errors-dir <main checkout's data/processed/t3_errors> --out-dir <worktree results>`
  and check with a pandas comparison that every number in
  `t3_lstm_summary.csv` and `t3_lstm_channels.csv` is unchanged (only the
  integer formatting changes). Restore the committed `t3_example.png`
  with `git checkout -- results/t3_example.png`, so only the CSVs change.
- [ ] **Step 6: Register** `test_run_t4.py` in the parametrised list in
  `tests/test_telemetry.py` (it handles its own torch skip). Commit.

### Task 4: Side-by-side comparison table

**Files:**
- Create: `projects/02_telemetry_anomaly/src/compare_methods.py`
- Create: `projects/02_telemetry_anomaly/tests/test_compare_methods.py`
- Modify: `tests/test_telemetry.py`

**Interfaces:**
- `compare_methods.main(results_dir=config.RESULTS_DIR, out_dir=None) -> DataFrame`,
  writes `t4_comparison.csv` with columns
  `detector, threshold, spacecraft, n_seeds, precision, precision_std, recall, recall_std, f1, f1_std, point_f1, point_f1_std, tp, fp, fn`.
- Rows, in this order, each for SMAP, MSL, ALL:
  - z-score fixed, IF fixed (`t2_baselines_summary.csv`, `n_seeds=1`, std NaN);
  - z-score dynamic, IF dynamic (`t3_dynamic_baselines_summary.csv`);
  - LSTM forecaster dynamic (`t3_lstm_summary.csv` mean/std rows);
  - LSTM autoencoder dynamic (`t4_ae_summary.csv` mean/std rows).
  For the seeded files, `tp/fp/fn` are the mean rows; `n_seeds` counts
  the integer seed rows for that spacecraft.
- A missing input file raises `FileNotFoundError` naming it. Nothing is
  recomputed from errors: it only copies numbers already in committed
  CSVs.

- [ ] **Step 1: Write `tests/test_compare_methods.py`** (pandas only): build
  the four input CSVs in a temp dir with hand-picked numbers (two seeds
  for the LSTM files); check 18 rows in the stated order, the LSTM ALL
  `f1` equals the mean row's value and `f1_std` the std row's, the
  baseline rows have `n_seeds == 1` and NaN std, and a missing
  `t4_ae_summary.csv` raises `FileNotFoundError`. Ends with
  `print("ALL COMPARE TESTS PASSED")`.
- [ ] **Step 2: Run it** — fails.
- [ ] **Step 3: Implement** `src/compare_methods.py` (CLI:
  `python -m src.compare_methods`).
- [ ] **Step 4: Run it** — passes. Register in the parametrised list in
  `tests/test_telemetry.py`. Commit.

### Task 5: Full run, README and learning log (controller-run)

**Files:**
- Results: `results/t4_ae_summary.csv`, `t4_ae_channels.csv`,
  `t4_ae_runs.csv`, `t4_example.png`, `t4_comparison.csv`
- Modify: `projects/02_telemetry_anomaly/README.md`,
  `docs/learning_log.md`

- [ ] **Step 1: Timing check.** Run seed 0 on all channels first
  (`caffeinate -i python -m src.run_autoencoder --seeds 0 --errors-dir <main checkout>/data/processed/t4_errors`),
  in the background. Projection for 3 seeds = 3 × seed-0 training time.
  If the projection is over 4 hours, stop and report to Mark before
  seeds 1 and 2.
- [ ] **Step 2: Seeds 1 and 2**, same command with `--seeds 1 2`
  (resumable).
- [ ] **Step 3:** `python -m src.compare_methods`.
- [ ] **Step 4: README.** Add `## LSTM autoencoder (T4)` after the T3
  section:
  - how it works, in plain words, and the score rule with its causality
    (input includes `test[t]`, nothing later);
  - the design choices above, labelled as chosen before results, and the
    EncDec-AD link with the listed differences;
  - the four-method table from `t4_comparison.csv` (mean ± std for the
    seeded rows), pooled TP/FP/FN, point F1;
  - "What the numbers say", each bullet traceable to a committed CSV;
  - "Where the autoencoder fails", same rule as T3 (all 3 seeds), from
    `t4_ae_channels.csv`;
  - runtime from `t4_ae_runs.csv` (total `train_seconds`), labelled as
    measured once;
  - mps non-reproducibility note.
  Update the `## Results` paragraph and the Approach list (T4 done), and
  add the Run commands.
- [ ] **Step 5: Learning log** row for T4.
- [ ] **Step 6:** Full `pytest` from the repo root (main `.venv` and a
  torch-free venv). Commit.
