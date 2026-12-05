# Telemetry T5: Point-Adjust, Published Results and Write-Up — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close project 02. Put our four detectors next to published SMAP/MSL
results, every row linked and labelled with its evaluation protocol. Measure
how much point-adjust (PA) inflates our own scores, including a random
detector, then write the limitations, what's next, and the top-level
headline.

**Architecture:**
- `src/evaluate.py` gets two new functions: `point_adjust_counts` and
  `fbeta`. PA lives in its own explicitly named function, so nothing earlier
  can pick it up by accident.
- `src/run_point_adjust.py` (new) rebuilds every detector's flags from code
  and saved errors, with no retraining. It first checks the event and
  point-wise counts it gets against the committed T2–T4 channel CSVs, then
  adds PA counts and event F0.5. It also scores a seeded random detector.
- `results/t5_published_benchmarks.csv` is entered by hand from the papers'
  tables. A test checks its shape and its computed fields.
- The README T5 section, Limitations, What next, the top-level README and
  the learning log are written from those files.

**Tech Stack:** Python 3.11, numpy, pandas. No torch anywhere in T5: it uses
saved errors only, so every T5 test runs in CI.

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`
(phase T5, evaluation protocol, anti-goals).

## Global Constraints

- **Never invent a number.** Every README figure comes from a committed
  result file written by a committed script. Every published figure comes
  from a paper found by web search, re-read in the paper's own table, and
  linked. If it can't be verified, leave it out.
- **Labels are used for scoring only.** T5 makes no new modelling or
  threshold choice from test results. The one new setting, the random
  detector's flag rate, is fixed below before any T5 result exists.
- **PA is reported to show inflation, never as the headline** (spec
  anti-goal: "A headline F1 that only looks good under point-adjust").
  Every table that shows PA F1 also shows the event-level F1 and the
  point-wise F1 next to it.
- **PA definition (fixed now; Kim et al. 2022 Eq. 4, attributed by them to
  Xu et al.):** a labelled sequence with at least one flagged point counts
  as flagged at every one of its points. Then count point-wise. So
  `pa_tp = sum(F' & T)`, `pa_fp = sum(F' & ~T)` (equal to the unadjusted
  point FP), and `pa_fn = sum(~F' & T)`, where `T` is the union of the
  label row's sequences and `F'` is the flags plus every sequence hit by any
  flag. A sequence that starts inside the unscorable prefix (the first 250
  points) is still credited in full when a flag after 250 hits it. That is
  the standard rule, and the README says so.
- **Random detector (Claude's call, fixed now):** each test point after
  index 250 is flagged independently with probability
  `RANDOM_FLAG_RATE = 0.01`, and the first 250 points are never flagged.
  0.01 is the anomaly ratio r that Anomaly Transformer uses for SMAP and
  MSL. Seeds 0, 1, 2. The generator for (seed, channel) is
  `np.random.default_rng([seed, zlib.crc32(chan_id.encode())])`, so the
  flags do not depend on channel order or on which channels run. It uses
  raw flags, with no dynamic threshold.
- **F0.5** is `fbeta(p, r, 0.5) = 1.25·p·r / (0.25·p + r)`, and 0.0 when
  the denominator is 0. Hundman et al. report F0.5 only, so our event-level
  F0.5 is the like-for-like column against their table.
- **Same alignment as T2–T4.** Flags are always full test length,
  `n_test`, with the first `SCORE_WINDOW` points False. Every counting call
  passes `n_test=len(test)`. Each label row is scored separately (P-2 has
  two). T-10 has no label row and is skipped.
- **Torch boundary:** `run_point_adjust.py` must import and run without
  torch. Before every push, run pytest in the main `.venv` **and** in a
  torch-free venv.
- **Style:**
  - `src/` modules get docstrings that explain the idea to a Python
    beginner.
  - Entry points are `python -m src.<name>`.
  - Tests are plain scripts that print `PASS`, registered in the repo-root
    `tests/test_telemetry.py`.
- **Commits:**
  - Commit per task on branch `telemetry-t5`.
  - The controller squashes them to one T5 commit on `main` as Mark Abena
    `<204088740+markabena@users.noreply.github.com>`, ending with
    `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
  - Run `git fetch` and rebase before the push, because the icing session
    also pushes to main.
  - Raw and processed data stay git-ignored.

## Review Focus

1. **A label sequence partly inside the unscorable prefix.** Expected: a
   flag at index ≥ 250 inside sequence (200, 400) credits all 201 points,
   including 200–249. Test `pa_prefix_sequence`, Task 1.
2. **Overlapping or touching sequences in one label row.** Expected: a hit
   in (10, 20) credits only (10, 20). An untouched (21, 30) stays FN, and
   overlapping sequences are counted once in `T`. Test `pa_two_sequences`,
   Task 1.
3. **Recomputed flags drift from the committed T2–T4 numbers.** Expected:
   `run_point_adjust` raises `ValueError` naming detector, seed and channel
   if any event or point count differs from the committed channel CSV. Test
   `t5_crosscheck_detects_drift`, Task 2.
4. **A seed folder or channel error file is missing.** Expected:
   `FileNotFoundError` naming the path. It does not silently skip and
   shrink the totals. Test `t5_missing_errors`, Task 2.
5. **A test array of 250 points or fewer.** Expected: all-False flags, PA
   counts equal to the point counts, and no crash for every detector,
   random included. Test `t5_short_series`, Task 2.

---

### Task 1: PA and F-beta in `evaluate.py`

**Files:**
- Modify: `projects/02_telemetry_anomaly/src/evaluate.py`. Add two
  functions and replace the "Point-adjust is deliberately NOT implemented
  here" paragraph with one saying it now lives in `point_adjust_counts`,
  used only by T5 to show inflation.
- Test: `projects/02_telemetry_anomaly/tests/test_evaluate.py` (append).

**Interfaces:**
- Produces:
  - `point_adjust_counts(flags, true_seqs, n_test=None) -> dict` with int
    keys `tp`, `fp`, `fn`. It validates input like `pointwise_counts`, with
    the same `_check_length`.
  - `fbeta(precision: float, recall: float, beta: float) -> float`.

- [ ] **Step 1: Write the failing tests** (append to `test_evaluate.py`,
  in its print-PASS style):

```python
# pa_basic: one hit inside a 10-point label credits all 10
f = np.zeros(100, bool); f[15] = True; f[60] = True
assert point_adjust_counts(f, [(10, 19)], n_test=100) == {"tp": 10, "fp": 1, "fn": 0}
assert pointwise_counts(f, [(10, 19)], n_test=100) == {"tp": 1, "fp": 1, "fn": 9}
# pa_no_hit: nothing changes when no flag touches the label
f = np.zeros(100, bool); f[60] = True
assert point_adjust_counts(f, [(10, 19)], n_test=100) == {"tp": 0, "fp": 1, "fn": 10}
# pa_two_sequences: touching sequences are credited separately; overlap counted once
f = np.zeros(100, bool); f[12] = True
assert point_adjust_counts(f, [(10, 20), (21, 30)], n_test=100) == {"tp": 11, "fp": 0, "fn": 10}
assert point_adjust_counts(f, [(10, 20), (15, 25)], n_test=100)["tp"] == 11
# pa_prefix_sequence: flag at 260 credits the sequence's prefix part too
f = np.zeros(1000, bool); f[260] = True
assert point_adjust_counts(f, [(200, 400)], n_test=1000) == {"tp": 201, "fp": 0, "fn": 0}
# pa_length_check: wrong length is refused like pointwise_counts
# (assert ValueError for len(f) != n_test)
# pa_empty: no flags, no labels -> zeros; no flags with labels -> all fn
# fbeta: fbeta(0.875, 0.8, 0.5) rounds to 0.859; fbeta(p, r, 1) == prf F1;
#        fbeta(0, 0, 0.5) == 0.0
```

- [ ] **Step 2: Run them and see them fail.** Run
  `python tests/test_evaluate.py` from the project folder. Expected:
  ImportError on `point_adjust_counts`.
- [ ] **Step 3: Implement both functions.** Build `T` from the sequences
  like `pointwise_counts` does. For each sequence (s, e) with
  `flags[s:e+1].any()`, set `adj[s:e+1] = True` on a copy of the flags.
- [ ] **Step 4: Run all evaluate tests.** Expected: every test prints PASS,
  including the old ones.
- [ ] **Step 5: Commit** with message `telemetry T5: point-adjust and
  F-beta scoring (T5 only)`.

---

### Task 2: `run_point_adjust.py`, which rescores every detector

**Files:**
- Create: `projects/02_telemetry_anomaly/src/run_point_adjust.py`.
- Modify: `config.py`. Add a section `# --- T5 point-adjust settings ---`
  with `RANDOM_FLAG_RATE = 0.01` and `RANDOM_SEEDS = (0, 1, 2)`, each with
  a comment giving its reason.
- Create test: `projects/02_telemetry_anomaly/tests/test_run_t5.py`.
  Register it in the repo-root `tests/test_telemetry.py` with the
  torch-free suites.

**Interfaces:**
- Consumes:
  - `run_baselines.score_channel` and `run_baselines.flags_from_scores`
    for the fixed baselines;
  - `run_baselines.scorable_test_scores` and
    `run_dynamic_baselines.flags_from_errors` for the dynamic baselines;
  - `flags_from_errors` on saved errors at
    `<t3 errors dir>/seed{s}/{chan}.npy` and `<t4 errors dir>/...`
    (values = `test[SCORE_WINDOW:, VALUE_COLUMN]`, as in `run_lstm._score`);
  - `evaluate.event_counts`, `pointwise_counts`, `point_adjust_counts`,
    `prf`, `fbeta`.
- Produces:
  - `random_flags(n_test: int, seed: int, chan_id: str) -> np.ndarray`
    (bool, length n_test).
  - `DETECTORS`: an ordered list of `(detector, threshold)` pairs.
    `("Rolling z-score","fixed")`, `("Isolation Forest","fixed")`,
    `("Rolling z-score","dynamic")`, `("Isolation Forest","dynamic")`,
    `("LSTM forecaster","dynamic")`, `("LSTM autoencoder","dynamic")`,
    `("Random 1%","none")`. These names match `t4_comparison.csv`.
  - `main(data_dir=None, labels_path=None, out_dir=None, results_dir=None,
    t3_errors_dir=None, t4_errors_dir=None, seeds=(0, 1, 2),
    crosscheck=True) -> pd.DataFrame` (the summary). The default errors
    dirs are `config.PROCESSED_DATA_DIR / "t3_errors"` and `"t4_errors"`.
  - It writes two files:
    - `t5_point_adjust_channels.csv`, with one row per (detector, seed,
      label row). Columns: `detector, threshold, seed, chan_id,
      spacecraft, label_row, n_flagged_points, tp, fp, fn, point_tp,
      point_fp, point_fn, pa_tp, pa_fp, pa_fn`. `seed` is empty for the
      four deterministic baselines.
    - `t5_point_adjust_summary.csv`, with one row per (detector,
      spacecraft ∈ SMAP/MSL/ALL). Columns: `detector, threshold,
      spacecraft, n_seeds`, then for each of `precision, recall, f1, f05,
      point_f1, pa_precision, pa_recall, pa_f1` the mean and a `_std`
      column (sample std, ddof=1, so it is NaN for one run), then mean
      `tp, fp, fn`. Each seeded metric is the mean of the per-seed values,
      as in T3/T4.
  - **Cross-check:** before writing, every (detector, seed, label row)
    that has a committed counterpart must match it exactly on `tp, fp, fn,
    point_tp, point_fp, point_fn`. The counterparts are
    `t2_baselines_channels.csv` (method zscore / iforest),
    `t3_dynamic_baselines_channels.csv`, `t3_lstm_channels.csv` and
    `t4_ae_channels.csv`, all under `results_dir` (default
    `config.RESULTS_DIR`). A mismatch raises
    `ValueError("<detector> seed <s> <chan_id> row <label_row>: ...")`.
    The random detector has no counterpart.

- [ ] **Step 1: Write the failing tests** in `test_run_t5.py`, which runs
  on the mock data from `tests/make_mock_data.py`. Build tiny t3/t4 error
  folders in a temp dir: for each mock channel and seeds 0 and 1, an error
  array of length `n_test - 250` (seeded noise plus a bump inside a
  labelled window). Write the committed-style channel CSVs for the
  cross-check by running the existing T2/T3 code paths on the mock data in
  the temp dir (`run_baselines.main`, `run_dynamic_baselines.main`,
  `run_lstm` summarise-only with `err_dir`, for both kinds).

```text
t5_random_deterministic: random_flags(5000, 0, "A-1") equal across two calls;
    differs for seed 1 and for "A-2"; first 250 False; mean of the rest
    within 0.005 of 0.01 for n_test = 200_000
t5_runs_and_shapes: main(...) writes both files; summary has 7 detectors x 3
    spacecraft = 21 rows; n_seeds is 1 for the four baselines and 2 for the
    LSTM rows and Random 1% (seeds=(0, 1))
t5_pa_never_below_point: for every channels row, pa_tp >= point_tp,
    pa_fn <= point_fn, pa_fp == point_fp
t5_crosscheck_passes: event/point counts in t5_point_adjust_channels.csv
    equal the committed mock CSVs for every matched row
t5_crosscheck_detects_drift: edit one tp in the temp t3_lstm_channels.csv ->
    main raises ValueError whose message contains "LSTM forecaster" and the
    channel id
t5_missing_errors: delete one seed-1 .npy -> FileNotFoundError naming it
t5_short_series: a mock channel with n_test <= 250 -> all its rows have
    n_flagged_points 0 and pa_* == point_*  (add such a channel to the temp
    labels if the mock set has none)
t5_no_torch: importing src.run_point_adjust with torch blocked (same
    meta_path finder as test_run_t4) succeeds
```

- [ ] **Step 2: Run them and see them fail.** Run
  `python tests/test_run_t5.py`. Expected: ModuleNotFoundError for
  `src.run_point_adjust`.
- [ ] **Step 3: Implement `run_point_adjust.py`.**
  - Load each channel once and cache its flags per (detector, seed).
  - Score every label row.
  - Build the summary with the same SMAP/MSL/ALL rule as
    `evaluate.score_channels`, using micro sums within one seed, then the
    mean and std over seeds.
  - The module docstring explains PA with a 10-point example, explains why
    it is reported (to show inflation), and explains the random detector.
  - Add a CLI: `--seeds`, `--t3-errors-dir`, `--t4-errors-dir`,
    `--out-dir`, `--no-crosscheck`.
  - Print the summary and the runtime.
- [ ] **Step 4: Run** `python tests/test_run_t5.py` (expected PASS) and
  then the full pytest from the repo root.
- [ ] **Step 5: Commit** with message `telemetry T5: rescore all detectors
  with point-adjust and F0.5`.

---

### Task 3: Published results table (controller-run)

**Files:**
- Create: `projects/02_telemetry_anomaly/results/t5_published_benchmarks.csv`.
- Create test: `projects/02_telemetry_anomaly/tests/test_published_benchmarks.py`.
  Register it in `tests/test_telemetry.py`.

**Columns:**
- `source, method, spacecraft, precision, recall, f1, f1_how, f05_reported,
  point_adjust, scoring, threshold_rule, data_setup, table, link, verified_from`.
- `f1_how` is `reported` or `computed from P and R`.
- `point_adjust` is `yes` or `no`.
- `spacecraft` is `SMAP`, `MSL` or `ALL`.
- Fractions in [0, 1]. Blank where the paper gives no value.

**Rows to enter.** These were read on 2026-12-05 from the ar5iv HTML. The
controller re-reads each value in the arXiv PDF's own table before entering
it. If the PDF differs, the PDF wins and the change goes in the ledger.

1. **Hundman et al. 2018 (KDD), Table 2**, "Non-Parametric w/ Pruning
   (p=0.13)". Link: <https://arxiv.org/abs/1802.04431>.
   - MSL: P 0.926, R 0.694, F0.5 0.69.
   - SMAP: P 0.855, R 0.855, F0.5 0.71.
   - Total (enter as ALL): P 0.875, R 0.800, F0.5 0.71.
   - `f1` is computed from P and R.
   - Settings: event-level, any overlap, no PA, label-free threshold, per
     channel (82 channels, 105 sequences).
   - **Known oddity, keep as printed.** The reported F0.5 values do not
     follow from the printed P and R. For example, Total P 0.875 and R 0.800
     give F0.5 0.859, not 0.71. Enter `f05_reported` exactly as printed and
     do not "correct" the paper. The README states the mismatch and compares
     against both the reported F0.5 and the F0.5 implied by P and R. The
     test does not check `f05_reported` against P and R.
2. **Xu et al. 2022 (ICLR), Anomaly Transformer, Table 1.** Link:
   <https://arxiv.org/abs/2110.02642>. Values as printed (%), entered as
   fractions:
   - Anomaly Transformer: MSL P 92.09, R 95.15, F1 93.59; SMAP P 94.13,
     R 99.40, F1 96.69.
   - LSTM: MSL 85.45 / 82.50 / 83.95; SMAP 89.41 / 78.13 / 83.39.
   - OmniAnomaly: MSL 89.02 / 86.37 / 87.67; SMAP 92.49 / 81.99 / 86.92.
   - Settings: PA yes; point-wise after adjustment; the threshold flags
     r = 1% of validation data (no test labels); multivariate (MSL 55
     dims, SMAP 25), windows of 100.
   - The LSTM and OmniAnomaly rows are this paper's reported baselines.
     Say so in `verified_from`.
3. **Kim et al. 2022 (AAAI), Table 2.** Link:
   <https://arxiv.org/abs/2109.05257>. F1 only:
   - Random anomaly score (their Case 1): MSL F1_PA 0.931, F1 0.190; SMAP
     F1_PA 0.961, F1 0.227.
   - OmniAnomaly: MSL F1_PA 0.899, F1 0.207; SMAP F1_PA 0.805, F1 0.227.
   - Enter two rows per method and spacecraft, one with `point_adjust=yes`
     and one with `no`.
   - Settings: threshold "from those that yielded the best score" (a
     best-F1 search, so it uses test labels); multivariate.
   - The column order was inferred from flattened HTML. Re-check it in the
     PDF especially.

Critiques cited in prose only, not in the CSV: Kim et al. (PA inflation,
above) and Wu & Keogh, "Current Time Series Anomaly Detection Benchmarks are
Flawed and are Creating the Illusion of Progress",
<https://arxiv.org/abs/2009.13807> (IEEE TKDE). Their four flaws are
triviality, unrealistic anomaly density, mislabelled ground truth and
run-to-failure bias. Re-read the claim in the paper before citing it.

- [ ] **Step 1: Write the test.**
  - Every row has a link starting `https://arxiv.org/abs/`.
  - `point_adjust` is in {yes, no}, and `spacecraft` is in {SMAP, MSL,
    ALL}.
  - Numeric fields are in [0, 1] or blank.
  - Where `f1_how == "computed from P and R"`, f1 equals 2PR/(P+R) within
    1e-6.
  - Every source has at least one row.
- [ ] **Step 2: Verify each paper in its PDF** (web fetch). Enter the
  CSV, run the test, and commit with message `telemetry T5: published
  SMAP/MSL results, verified and linked`.

---

### Task 4: Full run, README, top-level README, learning log (controller-run)

**Files:**
- Results: `results/t5_point_adjust_channels.csv`,
  `results/t5_point_adjust_summary.csv`.
- Modify: the project README, the repo `README.md` and
  `docs/learning_log.md`.

- [ ] **Step 1: Full run.** Run `python -m src.run_point_adjust` with the
  main checkout's `t3_errors` and `t4_errors`. The cross-check must pass.
  Record the runtime once.
- [ ] **Step 2: Project README.** Add `## Comparison with published results
  (T5)` after the T4 section:
  - **One protocol decides the comparison.** Explain event-level, point-wise
    and PA, with a small worked example, and how PA lets one flag earn a
    whole segment.
  - **Our detectors under all three views**, from
    `t5_point_adjust_summary.csv`: event P/R/F1/F0.5, point F1 and PA F1,
    mean ± std, with the random detector included. Then "What PA does to
    the ranking".
  - **The published table**, from `t5_published_benchmarks.csv`: each row
    with its protocol, threshold rule and link, and our rows set next to
    them. Mark where it is not like-for-like:
    - Hundman is the only same-protocol row, so compare F0.5.
    - Anomaly Transformer and Kim use PA and multivariate inputs.
    - Kim's thresholds use test labels.
  - **The authors' own saved run**, from `t3_threshold_port_check.csv`: TP
    84 / FP 11 / FN 21 under our scorer, against our LSTM's TP 75.3 /
    FP 15.3. Our port reproduces their threshold, so the gap is the trained
    model. Recompute P/R/F1/F0.5 from those counts in the README text and
    say how.
  - **The critiques** (Kim et al.; Wu & Keogh), as re-read.
  - **Limitations:**
    - label quality (Wu & Keogh);
    - 3 seeds;
    - `mps` not bit-reproducible;
    - the look-ahead threshold (and the causal ablation's cost);
    - one test split;
    - no hyperparameter search, by design;
    - P-2 and T-10 as published.
  - **What I'd do next:**
    - a causal threshold that is tuned label-free;
    - the authors' longer training;
    - the UCR archive from Wu & Keogh;
    - per-channel failure analysis.

  Update the `## Results` paragraph and the Approach list (T5 done), and
  add the Run commands for `run_point_adjust` and the two new tests.
- [ ] **Step 3: Top-level README.**
  - Add a project 02 headline block in the turbofan style, with the
    headline on event-level F1 only.
  - Set the roadmap row to `✅ Complete (T1–T5)`.
  - Leave the icing row as it is on main.
- [ ] **Step 4: Learning-log row** for T5.
- [ ] **Step 5: Run full `pytest`** in both venvs, then commit.
- [ ] **CHECKPOINT (Mark):** final summary with the CV-ready numbers, each
  linked to the file and line that backs it.
