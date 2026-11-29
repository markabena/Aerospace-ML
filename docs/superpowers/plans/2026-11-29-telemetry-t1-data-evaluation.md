# Telemetry T1: Data and Evaluation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Load every SMAP/MSL channel and its labels, verify the data against
what was published, and build the shared event-level scorer that T2–T5 use.

**Architecture:** A new `projects/02_telemetry_anomaly/` package laid out like
`projects/01_turbofan_rul/`, with these `src/` modules:

- `config.py`: paths and constants;
- `download.py`: fetches the data;
- `data_loader.py`: channels and labels;
- `evaluate.py`: the event-level scorer;
- `summarise_data.py`: verification tables and plots.

Tests are plain scripts in `tests/`, run on mock data by a repo-root pytest
wrapper.

**Tech Stack:** Python 3.11, numpy, pandas, matplotlib (root pins). The
project-only `kagglehub==1.0.3` is used for the download.

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md`

## Global Constraints

- Python 3.11, repo `.venv`, pinned versions. kagglehub goes in
  `projects/02_telemetry_anomaly/requirements.txt` only, not the root
  `requirements.txt`.
- Labels are used for scoring only.
- Never invent a number. Every README figure comes from a script run in this
  phase.
- Raw data is git-ignored. Small CSVs and PNGs are committed in `results/`.
- Style:
  - module docstrings explain the *why* for a Python beginner;
  - entry points run as `python -m src.<name>` from the project folder;
  - tests are plain scripts that print `PASS` per test and end with
    `ALL ... TESTS PASSED`.
- One commit for T1, on `main`, as `Mark Abena <204088740+markabena@users.noreply.github.com>`.
  Run `pytest` before the push, then confirm with `gh run list -L 1 -R markabena/Aerospace-ML`.
- Facts already established (use them, verify them in Task 4, don't re-derive):
  - **Download:** source is the Kaggle dataset `patrickfleith/nasa-anomaly-detection-dataset-smap-msl`
    (v1, 82 MB zip). It downloads anonymously with kagglehub. Inside the
    download, the files are at `data/data/train/*.npy`, `data/data/test/*.npy`
    and `labeled_anomalies.csv`. That CSV is byte-identical (ignoring CR) to
    `https://raw.githubusercontent.com/khundman/telemanom/master/labeled_anomalies.csv`.
  - **Not ours to use:** the download also has a folder `data/data/2018-05-19_15.00.10/`
    holding the original authors' model outputs. Do not copy it into the
    repo, and never use it as a prediction.
  - **Label CSV:** columns are `chan_id, spacecraft, anomaly_sequences, class, num_values`.
    `anomaly_sequences` is a string like `"[[2149, 2349], [4536, 4844]]"`:
    index pairs into the test array, inclusive at both ends.
  - **Array layout:** `.npy` arrays are float64 `(n_timesteps, n_features)`.
    Column 0 is the telemetry value and the rest are one-hot command flags
    (e.g. P-1: train `(2872, 25)`, test `(8505, 25)`).
  - **Pre-scaling:** the Telemanom README says values are pre-scaled to
    (-1, 1) using the **test set's** min/max. That is a property of the
    published data, and the README must state it as a limitation.
  - **Telemanom settings:** the original run's `params.log` gives `l_s: 250`
    (input window) and `n_predictions: 10`. `SCORE_WINDOW = 250` is the
    length of the unscorable test prefix.

## Review Focus

1. **Labels that touch each other or sit at the array edges.**
   - Input: a labelled sequence whose start is index 0, or whose end is
     `len(test)-1`.
   - Expected: it is scored like any other.
   - Owner: Task 3's test `edge_sequences`.
2. **Two labels on one channel that overlap or nest.**
   - Input: two overlapping labels on the same channel.
   - Expected: the loader keeps both as given (no merging), and T1 flags the
     channel in the summary.
   - Owner: Task 2's test `overlapping_labels_kept`; Task 4 reports them.
3. **A flag series of all False, or all True.**
   - Expected: all False gives TP=0, FP=0, FN=number of labels, and
     precision is 0.0 rather than a division error. All True gives one
     predicted sequence.
   - Owner: Task 3's tests `empty_prediction` and `all_flagged`.
4. **Train and test with different column counts, or `num_values` that
   disagrees with `len(test)`.**
   - Expected: Task 4 lists the channel as inconsistent, with the reason.
     Nothing crashes and nothing is dropped.
   - Owner: Task 4's check `shape_flags`.
5. **A flag series the wrong length for the channel.**
   - Expected: `event_counts` raises `ValueError` naming both lengths.
   - Owner: Task 3's test `length_mismatch_raises`.

---

### Task 1: Project scaffold, config and download

**Files:**
- Create: `projects/02_telemetry_anomaly/src/__init__.py` (empty)
- Create: `projects/02_telemetry_anomaly/src/config.py`
- Create: `projects/02_telemetry_anomaly/src/download.py`
- Create: `projects/02_telemetry_anomaly/requirements.txt`. It holds the root
  pins (numpy, pandas, matplotlib, scikit-learn) plus `kagglehub==1.0.3`,
  with a comment that it is for the download only.
- Create: `projects/02_telemetry_anomaly/.gitignore`. It mirrors the
  turbofan one: `data/raw/*`, `data/processed/*`, `tests/mock_data/`,
  keeping the `.gitkeep` files.
- Create: `projects/02_telemetry_anomaly/data/raw/.gitkeep`
- Create: `projects/02_telemetry_anomaly/data/processed/.gitkeep`
- Create: `projects/02_telemetry_anomaly/results/.gitkeep`
- Create: `projects/02_telemetry_anomaly/data/README.md`. It covers the
  source, the Kaggle dataset id, the original S3 link (now 403), the run
  command and the citation.

**Interfaces:**
- Produces from `config.py`:
  - paths: `PROJECT_ROOT`, `RAW_DATA_DIR`, `TRAIN_DIR = RAW_DATA_DIR / "train"`,
    `TEST_DIR = RAW_DATA_DIR / "test"`, `LABELS_PATH = RAW_DATA_DIR / "labeled_anomalies.csv"`,
    `PROCESSED_DATA_DIR`, `RESULTS_DIR`;
  - constants: `SPACECRAFT = ("SMAP", "MSL")`, `VALUE_COLUMN = 0`,
    `SCORE_WINDOW = 250`, `N_PREDICTIONS = 10`;
  - `KAGGLE_DATASET = "patrickfleith/nasa-anomaly-detection-dataset-smap-msl"`;
  - `LABELS_URL` (the GitHub raw URL above).
- Produces from `download.py`: `main() -> None`, run as `python -m src.download`.
  It downloads with `kagglehub.dataset_download(KAGGLE_DATASET)`, then copies
  `data/data/train`, `data/data/test` and `labeled_anomalies.csv` into
  `RAW_DATA_DIR`. It must not copy the `2018-05-19_*` results folder. It
  prints file counts, and is idempotent: an existing complete copy is left
  alone.

- [ ] **Step 1:** Write the files above. Comments in `config.py` explain
  `SCORE_WINDOW` (Telemanom's `l_s`, the first 250 test points can't be
  scored) and cite `params.log`.
- [ ] **Step 2:** Install the extra dependency into the repo venv:
  `.venv/bin/pip install kagglehub==1.0.3`.
- [ ] **Step 3:** Run `python -m src.download` from `projects/02_telemetry_anomaly`.
  Expected output: 82 train files, 82 test files, and the labels CSV.
  `git status` must show nothing under `data/raw/`.

### Task 2: Data loader

**Files:**
- Create: `projects/02_telemetry_anomaly/src/data_loader.py`
- Create: `projects/02_telemetry_anomaly/tests/make_mock_data.py`
- Create: `projects/02_telemetry_anomaly/tests/test_data_loader.py`

**Interfaces:**
- Consumes: `config` paths.
- Produces:
  - `parse_sequences(text: str) -> list[tuple[int, int]]` parses the
    `anomaly_sequences` string. Use `ast.literal_eval`, never `eval`.
  - `load_labels(path=None) -> pd.DataFrame` returns columns
    `chan_id, spacecraft, sequences` (list of int tuples, inclusive),
    `classes` (list of str), and `num_values` (int), one row per CSV row,
    in file order.
  - `load_channel(chan_id: str, data_dir=None) -> tuple[np.ndarray, np.ndarray]`
    returns `(train, test)` as float arrays. It loads with
    `allow_pickle=False` and raises `FileNotFoundError` pointing to
    `data/README.md` if a file is missing.
  - `channels(spacecraft: str | None = None, labels=None) -> list[str]` gives
    channel ids, optionally for one spacecraft, in file order.
- Mock data: `make_mock_data.py` writes `tests/mock_data/{train,test}/` for
  three channels (`A-1`, `A-2` SMAP; `M-1` MSL) with 5 columns, plus a
  `labeled_anomalies.csv` in the real format.
  - A-1 has one label `[[300, 349]]` and one point-class label at the very
    end of its test array.
  - A-2 has two overlapping labels `[[100, 200], [150, 250]]`.
  - M-1 has no anomaly at index < 250 except one label `[[10, 40]]`, which
    lies wholly in the unscorable prefix.

- [ ] **Step 1: Write the failing tests** in `test_data_loader.py`:
  - `parse_sequences`: `"[[2149, 2349], [4536, 4844]]"` gives
    `[(2149, 2349), (4536, 4844)]`, and `"[[5300, 5747]]"` gives `[(5300, 5747)]`.
  - `load_labels` on mock data: 3 rows, spacecraft counts SMAP=2 and MSL=1,
    and every `sequences` entry is a list of 2-tuples of int.
  - `load_channel("A-1")`: train and test are 2-D with 5 columns, and
    column 0 is within [-1, 1].
  - `overlapping_labels_kept`: A-2 has exactly the two sequences given, not
    merged.
  - Missing channel `"Z-9"` raises `FileNotFoundError`.
  - `channels("MSL") == ["M-1"]`.
- [ ] **Step 2:** Run `python tests/make_mock_data.py && python tests/test_data_loader.py`.
  Expected: it fails because `src.data_loader` doesn't exist yet.
- [ ] **Step 3:** Implement `data_loader.py`. Its docstring covers the file
  layout, the one-hot command columns, the inclusive ends, and the
  test-min/max pre-scaling caveat.
- [ ] **Step 4:** Rerun. Expected: every test prints PASS, then
  `ALL LOADER TESTS PASSED`.

### Task 3: Event-level evaluation

**Files:**
- Create: `projects/02_telemetry_anomaly/src/evaluate.py`
- Create: `projects/02_telemetry_anomaly/tests/test_evaluate.py`

**Interfaces:**
- Produces:
  - `flags_to_sequences(flags: np.ndarray) -> list[tuple[int, int]]` turns
    a boolean array into contiguous True runs, with inclusive ends.
  - `event_counts(flags: np.ndarray, true_seqs: list[tuple[int, int]]) -> dict`
    returns `{"tp", "fp", "fn", "pred_seqs", "tp_seqs", "fn_seqs", "fp_seqs"}`.
    Overlap is inclusive: `p_start <= t_end and p_end >= t_start`.
    - A labelled sequence is TP if any predicted sequence overlaps it,
      otherwise FN.
    - A predicted sequence is FP only if it overlaps no labelled sequence.
    - Raise `ValueError` if `len(flags)` is shorter than the largest label end + 1.
  - `prf(tp: int, fp: int, fn: int) -> dict` returns
    `{"precision", "recall", "f1"}`, with 0.0 wherever the denominator is 0.
  - `pointwise_counts(flags, true_seqs) -> dict` returns
    `{"tp", "fp", "fn"}` over individual points, with no adjustment.
  - `score_channels(results: pd.DataFrame) -> pd.DataFrame` takes columns
    `chan_id, spacecraft, tp, fp, fn` and returns one row each for SMAP,
    MSL and ALL. Each row sums TP/FP/FN, then applies `prf`.
- The module docstring explains the event-level rule (as in Telemanom) and
  why point-wise F1 is also kept. It also says point-adjust is deliberately
  not implemented until T5, so T2–T4 can't use it by accident.

- [ ] **Step 1: Write the failing tests** in `test_evaluate.py`:
  - `flags_to_sequences`: `[0,1,1,0,1]` gives `[(1,2),(4,4)]`; all False
    gives `[]`; all True with n=5 gives `[(0,4)]`.
  - Single-point overlap: label `(10,20)`, flag only at 20, gives tp=1 fp=0 fn=0.
  - One prediction over two labels: labels `(10,20)` and `(30,40)`, flags
    15..35, give tp=2 fp=0 fn=0.
  - Two predictions inside one label: label `(10,40)`, flags at 12 and 30,
    give tp=1 fp=0 fn=0.
  - A prediction overlapping no label: label `(10,20)`, flags 50..55, give
    tp=0 fp=1 fn=1.
  - `empty_prediction`: all False with two labels gives tp=0 fp=0 fn=2, and
    `prf` gives precision 0.0, recall 0.0, f1 0.0.
  - `edge_sequences`: labels `(0,5)` and `(95,99)` with n=100, flags at 0
    and 99, give tp=2.
  - `length_mismatch_raises`: label `(90,120)` with n=100 raises `ValueError`.
  - `pointwise_counts`: label `(10,19)`, flags 15..24, give tp=5 fp=5 fn=5.
  - `score_channels`: two SMAP rows (tp,fp,fn) = (1,0,1) and (1,1,0) plus
    one MSL row (0,0,1). ALL is tp=2 fp=1 fn=2, precision 2/3, recall 1/2.
- [ ] **Step 2:** Run `python tests/test_evaluate.py`. Expected: it fails
  because `src.evaluate` doesn't exist yet.
- [ ] **Step 3:** Implement `evaluate.py`.
- [ ] **Step 4:** Rerun. Expected: every test prints PASS, then
  `ALL EVALUATION TESTS PASSED`.

### Task 4: Verify the real data and summarise it

**Files:**
- Create: `projects/02_telemetry_anomaly/src/summarise_data.py`
- Output: `results/t1_data_summary.csv`, `results/t1_channels.csv`,
  `results/t1_examples.png`

**Interfaces:**
- Consumes: `data_loader.load_labels`, `load_channel`, `channels`, and
  `config.SCORE_WINDOW`.
- Produces: `main() -> tuple[pd.DataFrame, pd.DataFrame]`, run as
  `python -m src.summarise_data`.
  - `t1_channels.csv` has one row per channel: `chan_id, spacecraft,
    train_len, test_len, n_features_train, n_features_test, num_values,
    n_anomalies, n_point, n_contextual, n_in_prefix, value_min_train,
    value_max_train, value_min_test, value_max_test, flags`. `flags` is a
    `;`-joined string, empty when the channel is clean.
  - `t1_data_summary.csv` has one row per spacecraft plus ALL: channels,
    anomaly sequences, point and contextual counts, min/median/max train
    and test length, the distinct feature widths, events wholly inside the
    first `SCORE_WINDOW` test points, and the number of flagged channels.
  - The plot shows three channels (the first SMAP label row, the first MSL
    label row, and one with a point anomaly): test telemetry with labelled
    windows shaded and the `SCORE_WINDOW` prefix marked.
- **`shape_flags`.** Flag each of these conditions per channel:
  - `width_mismatch`: train and test have different column counts;
  - `num_values_mismatch`: `num_values != test_len`;
  - `label_out_of_range`: a label end is ≥ test_len, or a start > end;
  - `overlapping_labels`: two labels on the channel overlap;
  - `prefix_only_event`: an event lies wholly in the first `SCORE_WINDOW`
    points;
  - `duplicate_chan_id`: the channel id appears twice in the CSV.

  Report every flag. Drop nothing. Per the spec, any drop decision is
  Mark's at the T1 checkpoint, before any scores exist.

- [ ] **Step 1:** Implement `summarise_data.py`, and run it on mock data by
  pointing `data_dir` and the labels at `tests/mock_data`. Add this run as
  `tests/test_summarise.py`. It asserts that A-2 is flagged
  `overlapping_labels`, M-1 is flagged `prefix_only_event`, and A-1 has no
  flags.
- [ ] **Step 2:** Run it on the real data with `python -m src.summarise_data`.
  Expected counts: 82 channels, 55 SMAP and 27 MSL. The README of
  `khundman/telemanom` claims 105 anomaly sequences; check that against the
  script output, and if they differ, report both without "fixing" either.
- [ ] **Step 3:** Open `t1_examples.png` and check that the shaded windows
  line up with visible excursions in at least one plotted channel.

### Task 5: README, CI wiring, commit

**Files:**
- Modify: `projects/02_telemetry_anomaly/README.md`. Fill in:
  - **Data**, with the counts table from `t1_data_summary.csv`, a link to
    the CSV, and the plot;
  - the **pre-scaling caveat**;
  - **the evaluation rule**, explaining the *why* as in the turbofan
    project's "How it is scored";
  - **Run** commands;
  - **Status**, set to T1 done.

  Results for T2+ remain "to be added".
- Create: `tests/test_telemetry.py` (repo root). It mirrors
  `tests/test_turbofan.py`: run `tests/make_mock_data.py`, then each of
  `test_data_loader.py`, `test_evaluate.py` and `test_summarise.py` in
  `projects/02_telemetry_anomaly`, asserting return code 0 and `PASSED` in
  stdout.
- Modify: `docs/learning_log.md`. Add a row
  `T1 · Telemetry data + scoring` with the Python/ML concepts (`np.load`,
  `ast.literal_eval`, run-length grouping, event-level metrics) and the
  lesson.
- Modify: `README.md` (repo root). Set the project 02 roadmap row to
  `🔵 In progress (T1 of 5)`.

- [ ] **Step 1:** Write the files above.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest -q` at the repo root.
  Expected: 13 earlier tests plus the new telemetry tests, all passed.
- [ ] **Step 3:** Commit with message `Telemetry T1: data loader, event-level scorer, verified data summary`
  and the Co-Authored-By trailer. Then `git push origin main` and
  `gh run list -L 1 -R markabena/Aerospace-ML`. Expected: success.
- [ ] **Step 4:** Checkpoint for Mark. Show:
  - the counts table;
  - the flagged channels, with reasons;
  - the prefix-only events;
  - the plot.

  Ask whether any flagged channel should be dropped before T2.
