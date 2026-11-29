# Design: 02 · Spacecraft Telemetry Anomaly Detection

Date: 2026-11-29 · Status: approach, phases and threshold behaviour agreed with Mark; awaiting approval of this doc.

## Intent and why

Second flagship project in `aerospace-ml`, after the turbofan RUL project
(C1–C5). Audience: Canadian funded-MSc admissions and AI/aerospace hiring
managers. Mark is a Python beginner who learns through the build, so code
explains new concepts in docstrings and comments, READMEs explain the *why*,
and chat stays short.

The project should show what the turbofan project showed: honest
evaluation, leakage discipline, and a careful comparison with published
work. On this benchmark that is the differentiator: some published scores
are inflated by an evaluation trick (point-adjust), and the labels have
been criticised. Doing it rigorously is the point.

## Goals

- Detect labelled anomalies in NASA SMAP (satellite) and MSL (Curiosity
  rover) telemetry, channel by channel.
- Compare, on one evaluation protocol: rolling z-score, Isolation Forest,
  an LSTM forecaster with dynamic thresholding (Telemanom-style), and an
  LSTM autoencoder.
- Report event-level precision, recall and F1, summed over all channels,
  for SMAP and MSL separately and combined.
- Write-up against published results, every number linked to a source.

## Non-goals

- Real-time deployment, streaming infrastructure, dashboards.
- Cross-channel (multivariate across channels) models. Each channel is
  modelled on its own, as in the original work.
- Beating state of the art. A clear, honest comparison is the target.

## Anti-goals (fail even if it "works")

- Any threshold, window, or hyperparameter chosen by looking at test labels.
- A headline F1 that only looks good under point-adjust.
- A number in a README that did not come from a script run in this repo,
  or a cited benchmark without a link to its source.

## Constraints (carried over from the turbofan ground rules)

1. Python 3.11, repo `.venv`, pinned versions. No packages needing C++
   build tools. PyTorch with `mps`, CPU fallback. PyTorch stays out of the
   root `requirements.txt` (CI runs tests without it); it goes in the
   project's own `requirements.txt`.
2. **Labels are used for scoring only.** Every model and every threshold is
   fitted per channel on that channel's training data, or by label-free
   rules on its errors. Settings are fixed in advance (from the original
   paper or stated defaults), not tuned on test labels.
3. Leakage tests for every windowing step: windows never cross channels,
   never mix the train and test arrays, and a score at time *t* uses only
   data up to *t* (causal).
   **Exception, decided by Mark:** the dynamic threshold in T3/T4 is built
   as published in Hundman et al. 2018. It is label-free but looks at a
   short block of test-time errors, so a flag at *t* can depend on errors
   a bounded number of points after *t*. The README states that look-ahead
   length in points. Scores (forecast or reconstruction errors) stay
   strictly causal.
4. Never invent a number (see anti-goals). Unverifiable figures are left out.
5. One commit per phase, pushed to `main` of `markabena/Aerospace-ML`,
   under `Mark Abena <204088740+markabena@users.noreply.github.com>`.
   `pytest` before every push; confirm the GitHub Actions run passes.
6. Raw data git-ignored. Small result CSVs and PNGs committed in `results/`.
7. Style matches `projects/01_turbofan_rul`: `src/` modules with
   explanatory docstrings, entry points run as `python -m src.<name>`,
   tests as plain scripts that print PASS, registered in the repo-root
   `tests/` so CI runs them on synthetic data.
8. Stop at a checkpoint after every phase and show Mark the results.

## Data

- Telemanom release from Hundman et al., KDD 2018: `data.zip` (about 250 MB;
  `train/<chan>.npy`, `test/<chan>.npy`) and `labeled_anomalies.csv`
  (channel id, spacecraft, anomaly sequences as `[start, end]` index pairs
  into the test array, class, number of values). Source URLs as published
  in the `khundman/telemanom` GitHub README; Mark approved the download.
- Expected layout (to be verified in T1, not assumed): column 0 is the
  telemetry value, the remaining columns are one-hot command indicators;
  training arrays contain no labelled anomalies.
- T1 records the real counts (channels per spacecraft, anomaly sequences,
  array lengths and widths) from the files, and flags any channel whose
  shape or labels look inconsistent.
- **Channel set (Claude's call, fixed before any results):** keep every
  channel in `labeled_anomalies.csv`, as published, so results compare with
  the paper. Channels T1 flags are listed in the README with the reason.
  They are never dropped after scores exist; if one must go, it is decided
  in T1 and the reason is stated.
- **Training data (Claude's call):** labels exist only for the test arrays,
  so "no labelled anomalies in train" holds by construction. Unlabelled
  oddities in training data are possible and are left in, as in the
  original work; this is listed as a limitation.
- T1 checkpoint (2026-11-29): Mark decided to keep P-2 (both label rows) and T-10 as published.

## Approaches considered

1. **Reimplement Telemanom-style detection from the paper, plus baselines
   and an autoencoder, on one shared evaluation module (chosen).** Every
   method goes through the same scorer, so differences are real. Cost: the
   thresholding algorithm must be implemented and tested from the paper.
2. **Run the original `telemanom` code and add baselines around it.**
   Fastest path to the paper's numbers, but it is someone else's code in
   an older stack. It would not teach Mark the method, and it is hard to
   put the baselines on the same scorer.
3. **Use an anomaly-detection library (e.g. PyOD) for everything.** Quick
   baselines, but it hides the thresholding and evaluation choices that are
   the point of the project.

Mark agreed to approach 1 and the T1–T5 phase plan.

## Evaluation protocol (shared by every phase)

- **Event-level, as in Telemanom.** Predicted anomaly points are merged into
  contiguous predicted sequences.
  - A labelled sequence is a true positive if any predicted sequence
    overlaps it.
  - It is a false negative if none does.
  - A predicted sequence that overlaps no labelled sequence is a false
    positive.
  - Precision, recall and F1 come from TP/FP/FN summed over channels.
- **Also reported:** point-wise F1 with no adjustment. In T5, point-adjust
  F1 is reported on purpose, to show how much it inflates scores.
- **Unscorable prefix.** Forecasting and windowed methods cannot score the
  first `window` points of a test array. Those points count as "not
  flagged". T1 reports how many labelled events fall wholly in that prefix,
  so the effect is visible.
- `evaluate.py` gets its own tests on hand-built cases: overlap at one
  point, a predicted sequence touching two labels, an empty prediction, and
  so on.

## Phases

**T1 · Data and evaluation.**
- `config.py`, `data_loader.py` (load a channel, load the labels, parse the
  sequences) and `evaluate.py`.
- A data summary table in the README and a few plotted example channels
  with their anomaly windows shaded.
- Mock data for CI.
- Checkpoint: verified counts, plots, evaluation tests green.

**T2 · Baselines.**
- **Rolling z-score:** a causal trailing window over the test telemetry.
- **Isolation Forest:** on simple causal window features (value, rolling
  mean/std, command columns), fitted on train.
- Each produces a score series, thresholded two ways:
  - a fixed train-derived rule (a high quantile of training scores);
  - the T3 dynamic thresholding, once it exists. That separates "better
    scorer" from "better threshold". Before T3, report the fixed rule only.
- Checkpoint: event-level P/R/F1 per method, SMAP / MSL / combined.

**T3 · LSTM forecaster + dynamic thresholding.**
- One model per channel predicting the next value(s) from a trailing
  window, with early stopping on the time-ordered tail of the training data.
- The nonparametric dynamic threshold (smoothed errors, threshold search,
  pruning) is implemented from Hundman et al. 2018. Its parameters come from
  the paper or the original repo's config, checked against the source and
  cited in a comment.
- Mean ± std over seeds.
- T3 must handle zero-variance error windows (constant-train channels give
  long stretches of identical scores), and baselines enter the dynamic
  threshold through `scorable_test_scores`.
- Leakage tests cover the scores (causal) and check the threshold's
  look-ahead never goes beyond its stated bound.
- Optional, decided at the T3 checkpoint: a strictly causal variant of the
  threshold as a one-variable ablation, to show what the look-ahead is worth.
- Checkpoint: T3 vs T2, plus per-channel failure cases.

**T4 · LSTM autoencoder.**
- Reconstruction error of causal windows ending at *t*, passed through the
  same dynamic threshold.
- Checkpoint: all four methods side by side.

**T5 · Write-up.**
- Published results found by web search and verified against the paper's
  table (Hundman et al. 2018 at least, plus 2–4 later results), each noting
  its evaluation protocol, especially point-adjust.
- Critiques cited only if verified: Kim et al. on point-adjust, Wu & Keogh
  on benchmark flaws.
- Our point-adjust number, to show the inflation; limitations; what next.
- Top-level README headline and roadmap updated.
- Checkpoint: final summary with CV-ready numbers linked to files and lines.

## Left to the builder

- Window lengths, feature sets and network sizes, within "small enough to
  train all channels in well under an hour on the MacBook". Defaults come
  from the paper where it states them; state each choice in a docstring.
- Number of seeds: 5 by default. If a full run of all channels × 5 seeds
  is too long, drop to 3 and say so in the README.
- Module and file names, plots, and the exact layout of results CSVs.
