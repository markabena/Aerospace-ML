# Turbofan Engine Remaining Useful Life (RUL) Prediction

Predicting how many operating cycles a turbofan engine has left before
failure, using NASA's C-MAPSS run-to-failure dataset.

**Status:** C1 (data + RUL labels), C2 (features), C3 (baseline models + NASA scoring), C3.5 (all four subsets), C4 (LSTM) and C5 (benchmark comparison) complete.

**FD001 result:** gradient boosting, **test RMSE 12.9 cycles**, NASA score 228, from 116 engineered features. See [C3](#baseline-models-c3).
The same pipeline runs on all four subsets; see [Generalisation](#generalisation-c35).
An LSTM on raw sensor windows does not beat it (15.6 ± 0.4 over 5 seeds); see [C4](#lstm-sequence-model-c4).
How this compares with published results, and why that comparison is harder than it looks: [C5](#comparison-with-published-results-c5).

---

## The problem

Given a stream of sensor readings from an aircraft engine, estimate its
**Remaining Useful Life** — the number of operating cycles before failure.
Predict too high and a degrading engine stays in service. Predict too low
and a healthy engine is pulled for unnecessary maintenance. The two errors
are not equally costly, and the evaluation reflects that.

C-MAPSS is the standard public benchmark for this problem, which means
results here are directly comparable to published work.

## Dataset

Four subsets of increasing difficulty, from the NASA Prognostics Center of
Excellence:

| Subset | Train / Test engines | Operating conditions | Fault modes |
|---|---|---|---|
| FD001 | 100 / 100 | 1 | 1 (HPC degradation) |
| FD002 | 260 / 259 | 6 | 1 |
| FD003 | 100 / 100 | 1 | 2 (HPC + fan) |
| FD004 | 249 / 248 | 6 | 2 |

Each row: `unit_number`, `time_in_cycles`, 3 operational settings, 21 sensors.

Training engines run to failure. Test engine histories are **truncated**
partway through, with ground-truth RUL supplied separately — so the task
is genuinely predictive, not interpolative.

The raw data is not committed here. See [`data/README.md`](data/README.md)
for how to obtain it.

## Key modelling decision: the RUL cap

RUL for training data is derived, not given:

```
RUL at cycle t = (engine's final cycle) - t
```

Left uncapped, this produces a straight line from ~300 down to 0 — which
implicitly asserts that a brand-new engine is detectably different from
one at cycle 50. It isn't. Degradation hasn't started, and the sensors
show nothing distinguishing.

Training against that forces the model to fit a signal that doesn't exist,
and it pays for the invention with accuracy near failure — the only region
that matters operationally.

This project applies the standard **piecewise-linear cap** (default 125
cycles): RUL is held flat while the engine is healthy, and counts down
only once decline is plausible. Set `cap=None` in `add_training_rul()` to
disable it and compare.

## Project structure

```
├── data/
│   ├── raw/              # C-MAPSS .txt files (not committed)
│   ├── processed/        # engineered feature sets
│   └── README.md         # how to obtain the dataset
├── src/
│   ├── config.py         # schema, paths, subset metadata
│   ├── data_loader.py    # loading + RUL labelling
│   ├── features.py       # sensor selection + rolling/trend/baseline features
│   ├── op_conditions.py  # C3.5: flight-condition clustering + normalisation
│   ├── build_dataset.py  # C2 entry point: raw -> feature CSVs
│   ├── evaluate.py       # RMSE, MAE, NASA scoring function
│   ├── train_baselines.py# C3 entry point: CV, test scoring, plots
│   ├── summarise_subsets.py # C3.5: one-row-per-subset table
│   ├── ablate_conditions.py # C3.5: with vs without normalisation
│   ├── sequences.py      # C4: per-engine sliding windows + min-max scaler
│   ├── train_lstm.py     # C4 entry point: PyTorch LSTM, 5 seeds
│   ├── compare_c3_c4.py  # C4: side-by-side table and plot
│   └── c5_benchmarks.py  # C5: cap floor + results under both conventions
├── tests/
│   ├── make_mock_data.py # generates format-accurate mock files
│   ├── test_data_loader.py
│   ├── test_features.py
│   ├── test_evaluate.py
│   ├── test_op_conditions.py # normalisation leakage tests
│   └── test_sequences.py # windowing leakage tests
├── results/              # C3 metrics, predictions, plots
└── requirements.txt
```

## Setup

```bash
pip install -r requirements.txt
```

Then follow [`data/README.md`](data/README.md) to place the raw files.

## Verifying the loader without the dataset

The loader is tested against mock files that reproduce C-MAPSS's exact
format, including the trailing-whitespace quirk that produces phantom
columns when read naively:

```bash
python tests/make_mock_data.py
python tests/test_data_loader.py
```

Covers column parsing, RUL derivation for training and truncated test
data, the cap, and constant-sensor detection.

## FD001 at a glance

Verified against the real dataset:

| | Train | Test |
|---|---|---|
| Rows | 20,631 | 13,096 |
| Engines | 100 | 100 |
| Cycles per engine (min / median / max) | 128 / 199 / 362 | 31 / 133 / 303 |

Ground-truth test RUL ranges from 7 to 145 cycles.

**Six sensors are perfectly constant** on FD001 and carry zero information:
`sensor_1`, `sensor_5`, `sensor_10`, `sensor_16`, `sensor_18`, `sensor_19`.
A seventh, `sensor_6`, takes only two distinct values across all 20,631 rows
and is effectively dead weight too. `op_setting_3` is likewise constant —
expected, since FD001 has a single operating condition.

Dropping these is handled in C2 rather than hardcoded, so the same pipeline
works on FD002/FD004 where different sensors vary.

## Feature engineering (C2)

A single sensor reading says little about remaining life. A reading of 47.2
could be healthy or nearly dead depending on where that engine *started* and
which direction it has been moving — C-MAPSS engines each begin with
different, unknown initial wear. Degradation is a trajectory, not a value.

**Sensor selection** applies three filters, fitted on training data only:

| Filter | Dropped on FD001 |
|---|---|
| Zero variance | `sensor_1, 5, 10, 16, 18, 19` |
| Fewer than 10 distinct values | `sensor_6` |
| \|correlation with RUL\| < 0.10 | none |

`sensor_6` is the interesting one: it has non-zero standard deviation but
takes only **two** distinct values across all 20,631 rows (21.60 / 21.61).
A variance-based filter keeps it; a distinct-value filter drops it.
`op_setting_3` is likewise constant, as expected for a single-condition
subset. Filters are empirical rather than hardcoded, so the same pipeline
works on FD002/FD004 where different sensors carry signal.

**Features built** — 116 total, per engine:

- Rolling mean, standard deviation, and trend slope over 5- and 20-cycle
  windows. Two window sizes so the model can weigh responsiveness against
  stability itself.
- Deviation from each engine's own baseline (mean of its first 20 cycles),
  making readings comparable across a fleet with varying initial wear.
- Cycle count.

**Result:** the strongest engineered feature reaches |r| = 0.819 with RUL
versus 0.775 for the best raw sensor, and all of the top 15 features by
correlation are engineered rather than raw.

### Leakage guards

Two failure modes here produce plausible-looking numbers and a useless
model, so both are tested explicitly in `tests/test_features.py`:

- **Cross-engine leakage** — rolling windows are computed within
  `unit_number`, never across the boundary between two engines.
- **Future information** — every window looks strictly backward. A centred
  window would average in future cycles that would not exist at prediction
  time in service.

Total engine lifetime is deliberately excluded from all features: it is
only knowable after failure, so using it would leak the answer directly.

## Baseline models (C3)

```bash
python -m src.train_baselines          # FD001, ~5 min on a laptop CPU
python -m src.train_baselines FD002    # any subset
```

### How it is scored

The test set stops each engine at an unknown point before failure. The
benchmark asks one question per engine — *at the last cycle you have seen,
how many are left?* — so exactly **one prediction per engine** is scored,
against the official `RUL_FD001.txt` ground truth (uncapped).

Two metrics, because they disagree in useful ways:

- **RMSE** — typical error in cycles.
- **NASA score** (PHM08, Saxena et al. 2008) — with `d = predicted − true`,
  each engine costs `exp(−d/13) − 1` if early and `exp(d/10) − 1` if late,
  summed over engines. Lower is better. A late prediction means an engine
  stays in service past the point it should have come out, so late errors
  are penalised harder, and because the penalty is exponential, one very
  late prediction can dominate the total.

### Validation without touching the test set

Models are compared with 5-fold **GroupKFold by engine**: an engine is never
in both the training and validation fold (rows from the same engine are
near-duplicates, so a row-level split would leak). Each held-out engine is
then cut at 5 random points to mimic the truncated test set, and only those
rows are scored. The best model is picked on CV; the test set is used once,
for the final number.

### Results — FD001

| Model | CV RMSE | Test RMSE | Test MAE | NASA score | Worst late error |
|---|---|---|---|---|---|
| Naive (predict the mean) | 42.6 | 43.1 | 35.9 | 33,629 | +80 |
| Ridge regression | 16.5 | 17.5 | 14.0 | 461 | +36 |
| Random forest | 12.4 | 13.0 | 9.6 | **220** | +27 |
| **Gradient boosting** | **11.2** | **12.9** | **9.2** | 228 | **+25** |

*Numbers from scikit-learn 1.9.1 (pinned in `requirements.txt`). The first
C3 run used an older version, where gradient boosting scored 13.0 / 237;
random forest is identical on both.*

![Predictions](results/c3_predictions_FD001.png)

**What the numbers say**

- **Features did most of the work.** A linear model on the C2 features
  already lands at 17.5. Trees add non-linearity and take it to about 13.
- **Random forest and gradient boosting are close on RMSE, but not on cost.**
  Gradient boosting won CV and was selected, and has the lower RMSE and the
  smaller worst late miss. Random forest still has the lower NASA score: it
  is late on more engines (58 vs 47), but by smaller amounts, and the
  exponential penalty rewards that. Which one to deploy depends on whether
  you are optimising average accuracy or total maintenance cost — that is
  the reason to report both metrics.
- **Accurate where it matters.** Below ~40 cycles remaining, predictions sit
  almost on the diagonal. The spread is in the 80–145 range, where engines
  still look healthy and the cap holds predictions near 125.
- **The largest NASA penalties come from early misses on healthy engines**
  (units 45 and 12: true RUL 114 and 124, predicted ~71 and ~84). These are
  conservative errors, the cheaper kind.

### What the RUL cap is worth

Same gradient-boosting model, same features, only the training target changed:

| Training target | Test RMSE | NASA score |
|---|---|---|
| Capped at 125 | **12.9** | **228** |
| Uncapped | 22.7 | 4,908 |

Removing the cap makes the RMSE about 75% worse and the NASA score 21×
worse. The uncapped model tries to tell engines at cycle 10 apart from
engines at cycle 60 using sensors that cannot see the difference, and it
pays for that guess on the test engines, which are all past that point.
The cap is a modelling decision, and this measures what it is worth.

![Feature importance](results/c3_rf_importance_FD001.png)

Rolling means and baseline deviations dominate. No single raw sensor
reading makes the top 15.

## Generalisation (C3.5)

FD001 is the easiest subset: one flight condition, one fault mode. The
question here is whether the C2 features hold up on the other three.

```bash
python -m src.train_baselines FD003        # repeat for FD002, FD004
python -m src.summarise_subsets            # -> results/c3_all_subsets.csv
python -m src.ablate_conditions FD002      # what normalisation is worth
```

### Operating-condition normalisation

In FD002 and FD004 each engine flies through six flight conditions
(altitude, Mach number, throttle). A sensor jumps by far more when the
aircraft changes altitude than it ever drifts from wear, so a raw reading
mostly says *where* the engine is flying, not *how worn* it is.
`src/op_conditions.py` fixes this in two steps, both fitted on training
engines only:

1. **Find the conditions.** KMeans with k = 6 on the three op settings
   (standardised first). It recovers the six standard C-MAPSS conditions
   exactly: altitudes 0, 10, 20, 25, 35 and 42 thousand ft.
2. **Remove them.** Each sensor becomes a z-score within its condition,
   using that condition's training mean and standard deviation. Zero then
   means "normal for this flight condition".

The C2 features are built on these normalised sensors. Test engines are
assigned to the nearest *training* cluster and scaled with *training*
statistics; `tests/test_op_conditions.py` checks that changing the test
data cannot move any of those numbers.

The one FD001-specific constant in the pipeline is gone too:
`cycle_normalised` used to divide by a hardcoded 362 (FD001's longest
life). It now uses the longest life in the training data. On FD001 that is
still 362, and the FD001 feature file is byte-identical to before.

### Results — all four subsets

Best model chosen on engine-grouped CV for each subset (gradient boosting
won all four). Test set scored once, one prediction per engine.

| Subset | Conditions | Fault modes | Test engines | CV RMSE | Test RMSE | Test RMSE, truth capped at 125 | NASA score |
|---|---|---|---|---|---|---|---|
| FD001 | 1 | 1 | 100 | 11.2 | **12.9** | 11.8 | 228 |
| FD003 | 1 | 2 | 100 | 10.3 | **13.3** | 11.7 | 297 |
| FD002 | 6 | 1 | 259 | 12.1 | 24.4 | **11.6** | 5,574 |
| FD004 | 6 | 2 | 248 | 13.3 | 25.0 | **12.6** | 3,751 |

Source: [`results/c3_all_subsets.csv`](results/c3_all_subsets.csv); full
per-model tables in `results/c3_metrics_FD00X.csv`.

**What the numbers say**

- **The features transfer.** FD003 adds a second fault mode and lands within
  half a cycle of FD001. Nothing in the pipeline had to change.
- **On FD002/FD004 the error is the cap, not the conditions.** Their test
  sets contain many engines that are still young: 57 of 259 (FD002) and 67
  of 248 (FD004) have true RUL above 125, up to 194. A model trained on a
  target capped at 125 never predicts much above 125, so those engines
  account for over 80% of the squared error and the NASA score. On the
  engines at or below the cap, test RMSE is 11.8 (FD002) and 13.0 (FD004),
  the same as FD001. Training uncapped does not rescue it either (24.6 on
  FD002, 34.4 on FD004, `results/c3_cap_ablation_FD00X.csv`).
- **This is why "capped test truth" matters when comparing to papers.**
  Many published C-MAPSS results also cap the test ground truth at 125
  before computing RMSE. Against capped truth all four subsets sit between
  11.6 and 12.6. C5 compares like with like.

### What normalisation is worth

Gradient boosting, same 15 (FD002) or 13 (FD004) sensors, only the
normalisation switched off:

| Subset | Sensors | Test RMSE | Test RMSE, capped truth | NASA score |
|---|---|---|---|---|
| FD002 | condition-normalised | **24.5** | **11.6** | **5,574** |
| FD002 | raw | 27.9 | 16.4 | 10,285 |
| FD004 | condition-normalised | **25.0** | **12.6** | **3,751** |
| FD004 | raw | 29.9 | 18.8 | 7,608 |

Normalisation cuts the capped-truth error by about a third and halves the
NASA score. Without it, the sensor-selection filter breaks too. On raw
FD002 sensors the strongest correlation with RUL is 0.088, below the 0.10
threshold, so the filter keeps none of them (one survives on FD004). That
is why the "raw" rows above reuse the normalised run's sensor list.

## LSTM sequence model (C4)

```bash
pip install -r requirements.txt        # project file: adds PyTorch
python -m src.train_lstm               # FD001, 5 seeds, ~2 min on a MacBook (mps)
python -m src.compare_c3_c4            # side-by-side table and plot
```

**The question:** C2 spent a lot of effort turning each engine's history
into 116 summaries (rolling means, slopes, drift from baseline). Can a
network that reads the raw readings directly learn those summaries itself,
and do better?

### Setup

- **Input:** the last 30 cycles of the 14 sensors kept by C2's sensor
  selection, min-max scaled with training statistics. No engineered
  features. Each input is a 30 × 14 window (`src/sequences.py`).
- **Model:** two stacked LSTM layers (64 units, dropout 0.2) → dense layer
  → one RUL value. Trained on the same capped target as C3.
- **Validation:** 20% of training engines held out *as whole engines* for
  early stopping (patience 10 epochs, keep the best epoch). The test set is
  not used until the end.
- **Seeds:** LSTM results move with the random start, so the model is
  trained with 5 seeds (which also pick the validation engines) and every
  number is reported as mean ± standard deviation. A fixed seed reproduces
  exactly, also on Apple's `mps` GPU.
- **Scoring:** identical to C3: one prediction per test engine at its last
  cycle, against `RUL_FD001.txt`, through `src/evaluate.py`.

Leakage tests in `tests/test_sequences.py` tag every reading with its
engine and cycle, then check that no window mixes engines, that the window
for cycle *t* holds only cycles ≤ *t*, that short engines are padded with
their own first reading, and that the scaler only ever saw training data.

### Results — FD001, C3 vs C4

| Model | Test RMSE | Test RMSE, capped truth | MAE | NASA score | Late predictions | Worst late |
|---|---|---|---|---|---|---|
| **C3 gradient boosting** (116 features) | **12.9** | **11.8** | **9.2** | **228** | 47 / 100 | **+25** |
| C4 LSTM, mean ± std of 5 seeds | 15.6 ± 0.4 | 14.4 ± 0.5 | 11.7 | 446 ± 62 | 65 / 100 | +43 |
| C4 LSTM, average of the 5 seeds | 15.1 | 13.9 | 11.3 | 402 | 66 / 100 | +41 |

Source: [`results/c4_vs_c3_FD001.csv`](results/c4_vs_c3_FD001.csv),
per-seed runs in [`results/c4_lstm_seeds_FD001.csv`](results/c4_lstm_seeds_FD001.csv).

![C3 vs C4](results/c4_vs_c3_FD001.png)

Test RMSE by how close the engine is to failure
([`results/c4_vs_c3_bands_FD001.csv`](results/c4_vs_c3_bands_FD001.csv)):

| True RUL | Engines | C3 gradient boosting | C4 LSTM (5-seed average) |
|---|---|---|---|
| 0–50 | 33 | **3.3** | 6.3 |
| 50–100 | 34 | **12.7** | 20.7 |
| 100–125 | 22 | 17.6 | **9.8** |
| > 125 | 11 | **19.0** | 21.3 |

**What the numbers say**

- **Gradient boosting on good features beats the LSTM on FD001.** Every
  one of the 5 seeds scored worse than C3 (best seed: 15.0). The gap is
  not seed noise: the spread across seeds is 0.4 cycles, the gap is 2.7.
- **It loses where it matters most.** Within 50 cycles of failure the LSTM's
  error is about double C3's, and it is late on two-thirds of the engines
  instead of half. Its NASA score is roughly twice as high.
- **It does better on nearly-healthy engines** (true RUL 100–125). Here
  C3's errors are mostly early (it predicts failure too soon), while the
  LSTM stays closer to the cap. One possible reason is that C3's drift
  features react to noise in engines that have barely started to degrade;
  this has not been tested.
- **Why the features win here.** FD001 has 100 training engines, one
  flight condition and one fault mode. That is very little data for a
  network to discover rolling trends and per-engine baselines on its own,
  while C2 hands them over directly. The training curves
  ([`results/c4_training_curves_FD001.png`](results/c4_training_curves_FD001.png))
  are noisy from epoch to epoch, and two seeds stopped before epoch 25, so
  this LSTM is not tuned to its limit (window length, size, learning rate
  and patience are all first guesses). Any tuning would have to be judged
  on the validation engines, not the test set.
- Because FD001 did not beat 13.0, the LSTM was not run on FD002–FD004,
  as planned.

## Comparison with published results (C5)

```bash
python -m src.c5_benchmarks     # cap floor + our results under both conventions
```

### One convention decides the comparison

C-MAPSS papers almost all train on a target capped at 125–130 cycles. They
differ, usually without saying so, in how they score the **test set**:
against the raw `RUL_FD00X.txt` values, or against those values capped at
125 too. On FD001 and FD003 the choice moves RMSE by 1–1.5 cycles. On
FD002 and FD004 it is the difference between 24 and 12.

A quick check settles which convention a paper probably used. A model
trained on a capped target hardly ever predicts above 125, so even if it
were perfect on every other engine it would miss each test engine above 125
by (true − 125). That sets a floor on RMSE against raw truth
([`results/c5_cap_floor.csv`](results/c5_cap_floor.csv)):

| Subset | Test engines above 125 | Lowest possible RMSE vs raw truth |
|---|---|---|
| FD001 | 11 / 100 | 3.7 |
| FD002 | 57 / 259 | 18.3 |
| FD003 | 15 / 100 | 4.7 |
| FD004 | 67 / 248 | 19.5 |

A paper that trains with a 125 cap and reports FD002 RMSE below 18.3 must,
in practice, have scored against capped truth.

### The table

All published numbers were checked against a PDF table, as noted in the
"Source" column. Where I could not open the original paper, the numbers come
from a later open-access paper that reprints them, and that is stated.

**RMSE** (lower is better):

| Method | FD001 | FD002 | FD003 | FD004 | Test truth capped? | Source |
|---|---|---|---|---|---|---|
| CNN — [Babu et al. 2016](https://doi.org/10.1007/978-3-319-32025-0_14) | 18.45 | 30.29 | 19.82 | 29.16 | not stated | original, Tables 2–3 |
| LSTM — [Zheng et al. 2017](https://doi.org/10.1109/ICPHM.2017.7998311) | 16.14 | 24.49 | 16.18 | 28.17 | not verified | reprinted in [Qin et al. 2022](https://arxiv.org/abs/2202.10916), Table 4 |
| DCNN — [Li et al. 2018](https://doi.org/10.1016/j.ress.2017.11.021) | 12.61 | 22.36 | 12.64 | 23.31 | not verified | reprinted in [Zhang et al.](https://arxiv.org/abs/2106.15842) Table III and Qin et al. Table 4 (they agree) |
| DAST transformer — [Zhang et al. 2022](https://arxiv.org/abs/2106.15842) | 11.43 | 15.25 | 11.32 | 18.36 | not stated; FD002/FD004 are below the floor, so very likely capped | original, Tables III–IV, mean of 10 runs |
| **This project, C3 gradient boosting — raw truth** | 12.90 | 24.45 | 13.31 | 25.01 | no | `results/c5_our_results.csv` |
| **This project, C3 gradient boosting — capped truth** | 11.79 | 11.57 | 11.73 | 12.57 | yes | `results/c5_our_results.csv` |
| This project, C4 LSTM (5-seed average) — raw / capped | 15.12 / 13.89 | – | – | – | both | `results/c5_our_results.csv` |

**NASA score** (lower is better):

| Method | FD001 | FD002 | FD003 | FD004 |
|---|---|---|---|---|
| CNN — Babu et al. 2016 | 1,287 | 13,570 | 1,596 | 7,886 |
| LSTM — Zheng et al. 2017 | 338 | 4,450 | 852 | 5,550 |
| DCNN — Li et al. 2018 | 274 | 10,412 | 284 | 12,466 |
| DAST — Zhang et al. 2022 | 203 | 925 | 155 | 1,491 |
| **This project, C3 — raw truth** | 228 | 5,574 | 297 | 3,751 |
| **This project, C3 — capped truth** | 205 | 610 | 261 | 720 |

The per-paper training cap, convention and source are in
[`results/c5_published_benchmarks.csv`](results/c5_published_benchmarks.csv).

### How to read it, honestly

- **On FD001 and FD003, where the convention matters least,** the C3
  model is in the same range as the published deep-learning models. It
  beats the 2016 CNN and 2017 LSTM clearly, sits close to the 2018 DCNN, and
  is behind the DAST transformer. Against raw truth DAST is about 1.5
  cycles better on FD001 and 2 on FD003; against capped truth, about
  0.4 cycles on both.
- **On FD002 and FD004 the comparison depends on the convention.** Against
  raw truth, C3 is mid-table. Against capped truth, which DAST very likely
  used, C3 scores 11.6 and 12.6 against DAST's 15.3 and 18.4, with a lower
  NASA score as well. The likely reason is the condition normalisation in
  C3.5, but this is an inference from the cap-floor argument above. DAST
  does not state its convention, and I have not rerun DAST.
- **Not like-for-like in several ways:**
  - the C3 numbers are one deterministic model, while DAST reports the
    mean of 10 runs;
  - window lengths, sensor sets and normalisation differ in every paper;
  - Babu et al. chose a different cap for each subset;
  - two of the four published rows are reprints, not read from the
    original paper.
- **What can be claimed:** under one stated convention (truth capped at
  125, one prediction per engine), a gradient-boosting model on engineered
  features scores RMSE 11.6–12.6 on all four C-MAPSS subsets. That is
  competitive with published deep-learning results of 2016–2022.

## Limitations

- **Simulated data.** C-MAPSS is generated by a NASA engine simulator with
  injected degradation. Real engines have maintenance events, sensor faults,
  changing duty cycles and far fewer failures to learn from. Nothing here
  has been tested on real fleet data.
- **One fixed cap.** 125 cycles is a convention, not a measured property
  of these engines. It was not tuned. It costs heavily on FD002/FD004, whose
  test sets include engines with up to 194 cycles left, and the model can
  never predict them correctly.
- **Point predictions only.** Each engine gets one number with no
  uncertainty. A maintenance planner needs "between 20 and 45 cycles, 90%
  confidence", and this model cannot say how sure it is.
- **One test split.** The official test set is small (100 engines on
  FD001/FD003), so a difference of under a cycle between methods is within
  noise.
- **The LSTM was not tuned.** C4 shows that this LSTM loses, not that LSTMs
  lose.

## What I'd do next

1. **Prediction intervals.** Quantile gradient boosting (10th / 50th / 90th
   percentile models), or conformal prediction calibrated on held-out
   training engines, then check that the 90% interval really contains about
   90% of test engines.
2. **Transfer across subsets.** Train on FD001 and test on FD003 (a new
   fault mode), or train on FD002 and test on FD004. That measures how far
   the features generalise beyond the conditions they were built on, which
   is the question a real operator would ask.
3. **Revisit the cap for multi-condition data.** Tune the cap with
   engine-grouped CV (never on test), or replace it with a learned
   degradation onset per engine.

## Roadmap

- [x] **C1** — Data loading, RUL labelling, format verification *(validated on real FD001)*
- [x] **C2** — Feature engineering: rolling statistics, trend slopes, sensor selection
- [x] **C3** — Baseline models (random forest / gradient boosting) + NASA scoring function *(FD001 test RMSE 12.9)*
- [x] **C3.5** — Generalisation to FD002–FD004, operating-condition normalisation
- [x] **C4** — LSTM sequence model *(FD001 test RMSE 15.6 ± 0.4 over 5 seeds; gradient boosting still wins)*
- [x] **C5** — Comparison against published benchmarks, limitations, next steps

## Citation

A. Saxena and K. Goebel (2008). "Turbofan Engine Degradation Simulation
Data Set", NASA Prognostics Data Repository, NASA Ames Research Center,
Moffett Field, CA.
