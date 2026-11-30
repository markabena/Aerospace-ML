# T3 Ablation: Strictly Causal Dynamic Threshold — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure what the published threshold's look-ahead is worth. Run a strictly causal version of the same threshold on the saved T3 errors, changing only one thing.

**Architecture:** A new module `src/causal_threshold.py` defines `causal_flags(errors, values)`. The flag at error index k is the verdict that the *unchanged* published `dynamic_threshold` gives on its newest point when it is run on `errors[:k+1]` and `values[:k+1]` only. This is causal by construction.

To make it fast, the full windows (which are identical for every prefix) are computed once, and only the last window is recomputed per k. A test proves the fast version equals the brute-force definition on every k.

A runner, `src/run_causal_ablation.py`, applies this to the saved LSTM errors (3 seeds) and to the rolling z-score scores. It writes CSVs next to the T3 ones.

**Tech Stack:** numpy and pandas only. No torch, no retraining.

**Spec:** `docs/superpowers/specs/2026-11-29-telemetry-anomaly-design.md` (T3 bullet: "Optional, decided at the T3 checkpoint: a strictly causal variant of the threshold as a one-variable ablation"). Mark chose "Yes, add ablation" on 2026-11-30.

## Global Constraints

- **Labels are used for scoring only.** No setting is chosen by looking at labels. All threshold settings are exactly the published ones in `config.py`.
- **One variable.** The only difference from T3 is what the threshold may see. Same errors files, same `dynamic_threshold` code, same scorer (`run_dynamic_baselines.score_label_row`, `summarise`), same `flags_from_errors`-style alignment (`evaluate.pad_unscorable`, offset `SCORE_WINDOW` = 250).
- **Causal definition (exact):** `causal_flags(e, v)[k] == dynamic_threshold(e[:k+1], v[:k+1])["flags"][-1]` for every k. "Strictly causal" means a flag at k depends only on errors and values at indices <= k.
- `src/dynamic_threshold.py` behaviour must not change. Its golden test and the port check totals (86/13/19 vs 84/11/21, 76/82) must stay the same. Adding a small helper is allowed only if `dynamic_threshold` itself returns byte-identical output.
- Never invent a number. README figures come from committed CSVs written by committed scripts in this phase.
- Runtime rule: if the full run (3 LSTM seeds + z-score) projects over 3 h, run fewer seeds and say so.
- Python 3.11, repo `.venv`. Tests are plain scripts printing PASSED, registered in the repo-root `tests/test_telemetry.py` so they run in CI without torch.
- Commit as `Mark Abena <204088740+markabena@users.noreply.github.com>`, with the trailer `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work on branch `telemetry-t3-ablation`. The controller squashes it to one commit on main.
- Mark is a Python beginner. Docstrings and the README explain the idea plainly.

## Review Focus

1. Equivalence: the fast path must equal the brute-force path on every k, including k < 500 (start fill computed on a short prefix), k in 1,800–2,500 (the `num_to_ignore` regimes depend on prefix length m), k across the first-window boundary (2,099/2,100/2,169/2,170), and m < batch_size.
2. Causality: changing any error after k must never change flags at indices <= k.
3. Zero-variance and near-constant windows behave exactly as in `dynamic_threshold`, with no new exceptions.
4. The single-point rule in causal form: k is flagged only if both k and k−1 are in the prefix run's anomaly set. This follows from the definition, and the equivalence test covers it.
5. Event-level scoring alignment is identical to T3 (padding of the first 250 test points).

---

### Task 1: `causal_flags` with equivalence and causality tests

**Files:**
- Create: `projects/02_telemetry_anomaly/src/causal_threshold.py`
- Create: `projects/02_telemetry_anomaly/tests/test_causal_threshold.py`
- Modify: `tests/test_telemetry.py` (add the script to the always-run list)

**Interfaces:**
- Consumes: `dynamic_threshold(errors, values, ...)` and `_ErrorWindow` from `src/dynamic_threshold.py`, plus `config` constants.
- Produces: `causal_flags(errors, values, l_s=config.L_S, batch_size=config.BATCH_SIZE, window_size=config.WINDOW_SIZE, smoothing_perc=config.SMOOTHING_PERC, error_buffer=config.ERROR_BUFFER, p=config.P) -> np.ndarray[bool]` of length m.

**Approach:**
- For a prefix of length L = k+1, the published loop runs windows i = 0..n_w with n_w = int((L − 2100)/70) (or the adjusted-window path when L < 2100). Windows i < n_w are the full windows [70i, 70i+2100).
- Their results depend on L only through:
  - `m` in `_ErrorWindow` (`num_to_ignore`: m < 1800 → 0, m < 2500 → l_s, else 2·l_s);
  - the smoothed errors (EWMA is causal; the start fill uses `mean(e_s[:500])`, identical for every L >= 500).
- So cache the `all_i_anom` chain of full windows per `num_to_ignore` regime. For L >= 500, compute e_s once on the full series. For each k, compute only the last window. Then `flag[k] = (k in A_L) and (k-1 in A_L)`, where A_L is that prefix run's anomaly index set (the last element of a group of length >= 2).
- For short prefixes (L < 500, or wherever the cache doesn't apply cleanly) it is fine to call `dynamic_threshold(e[:L], v[:L])` directly.
- Correctness is defined by the brute force; speed is a bonus. Target: at most about 10 s for an 8,000-point series.

- [ ] **Step 1:** Write `tests/test_causal_threshold.py`:
  - TEST 1, equivalence: synthetic series (seeded RNG, noise plus 2–3 injected bumps and one dip) of length 2,600 and 900, plus a length-60 series. Assert `causal_flags(e, v)[k] == dynamic_threshold(e[:k+1], v[:k+1])["flags"][-1]` for every k. Include one series whose `values` make the scale checks bind, and one with a constant stretch (zero-variance window).
  - TEST 2, causality: for 20 random k, replace `e[k+1:]` with a large spike pattern. Assert `causal_flags` on `[:k+1]` is unchanged.
  - TEST 3: the output is a bool array of length m; all False for m < batch_size.
  - TEST 4: on a series where the published threshold flags a bump, the causal flags start no earlier than the published flags' start. This is a sanity check that look-ahead removal can only delay or remove a detection, never backdate one.
  - Print `ALL CAUSAL THRESHOLD TESTS PASSED`.
- [ ] **Step 2:** Run it; it fails (module missing).
- [ ] **Step 3:** Implement `src/causal_threshold.py` with a beginner-friendly docstring: what "causal" means, why the published one isn't, and how the cache works.
- [ ] **Step 4:** Run the test, the existing `tests/test_dynamic_threshold.py` and `.venv/bin/python -m pytest -q` from the repo root. All must pass.
- [ ] **Step 5:** Time `causal_flags` on the longest real channel's saved errors (seed 0, from `~/Documents/WORK/AEROSPACE/aerospace-ml/projects/02_telemetry_anomaly/data/processed/t3_errors`) and put the projection for the full run in the report.
- [ ] **Step 6:** Commit.

### Task 2: Runner, full run, README

**Files:**
- Create: `projects/02_telemetry_anomaly/src/run_causal_ablation.py`
- Create: `projects/02_telemetry_anomaly/tests/test_run_causal_ablation.py` (mock data; always runs; register it in `tests/test_telemetry.py`)
- Create (by running): `results/t3_causal_channels.csv` and `results/t3_causal_summary.csv`
- Modify: `projects/02_telemetry_anomaly/README.md` (new subsection "Ablation: a strictly causal threshold"), `docs/learning_log.md` (one row)

**Interfaces:**
- Consumes: `causal_flags`; the saved errors layout under `--errors-dir` (`seed<N>/<chan>.npy`, same as `run_lstm`); `run_baselines.scorable_test_scores(train, test, "zscore")`; `run_dynamic_baselines.score_label_row`, `summarise`; `evaluate.pad_unscorable`.
- Produces: CLI `python -m src.run_causal_ablation --seeds 0 1 2 --errors-dir <dir> [--channels ...] [--out-dir ...]`.
  - Channels CSV columns: `method` ("lstm" | "zscore"), `seed` (−1 for zscore), `chan_id`, `spacecraft`, `label_row`, plus the `score_label_row` columns.
  - Summary CSV: rows per method × seed × {SMAP, MSL, ALL}, plus mean/std over seeds for lstm (std ddof=1). Columns `method, seed, spacecraft, n_label_rows, tp, fp, fn, precision, recall, f1, point_f1`.
  - The per-channel loop prints progress, so a long run can be watched.

- [ ] **Step 1:** Write the runner test on mock data. It checks that the CSVs are written with the columns above, that the zscore rows have seed −1, and that labels are not passed into the flag computation (`causal_flags` gets only errors and values).
- [ ] **Step 2:** Implement the runner. Errors for each (seed, chan) come from the saved `.npy`, with values `test[250:, 0]`, the same alignment as `run_lstm._score`. A missing errors file is an error naming the file; there is no silent skip.
- [ ] **Step 3:** Run tests and pytest.
- [ ] **Step 4:** Smoke run on 3 channels, then report. The controller launches the full run in the background and commits its CSVs.
- [ ] **Step 5 (after the full run):** README subsection:
  - what changed (one variable) and the causal definition in plain words;
  - a table of T3 published-style vs causal, for the LSTM (mean ± std over seeds) and the z-score: event-level P/R/F1 for SMAP, MSL and ALL, plus point F1;
  - "What the numbers say" (how much F1 the look-ahead buys, and whether mainly precision or recall moves);
  - the runtime;
  - the Run command.
  - Every number must come from the two new CSVs or the T3 CSVs.
- [ ] **Step 6:** Commit.
