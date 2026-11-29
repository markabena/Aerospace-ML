# Turbofan Engine Remaining Useful Life (RUL) Prediction

Predicting how many operating cycles a turbofan engine has left before
failure, using NASA's C-MAPSS run-to-failure dataset.

**Status:** in progress — C1 (data + RUL labels), C2 (features) and C3 (baseline models + NASA scoring) complete.

**FD001 result:** gradient boosting, **test RMSE 13.0 cycles**, NASA score 237, from 116 engineered features. See [C3](#baseline-models-c3).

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
│   ├── build_dataset.py  # C2 entry point: raw -> feature CSVs
│   ├── evaluate.py       # RMSE, MAE, NASA scoring function
│   └── train_baselines.py# C3 entry point: CV, test scoring, plots
├── tests/
│   ├── make_mock_data.py # generates format-accurate mock files
│   ├── test_data_loader.py
│   ├── test_features.py
│   └── test_evaluate.py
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
python -m src.train_baselines          # FD001, ~6 min on a laptop CPU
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
| Random forest | 12.4 | 13.0 | 9.6 | **220** | **+27** |
| **Gradient boosting** | **11.1** | **13.0** | **9.3** | 237 | +29 |

![Predictions](results/c3_predictions_FD001.png)

**What the numbers say**

- **Features did most of the work.** A linear model on the C2 features
  already lands at 17.5. Trees add non-linearity and take it to 13.0.
- **Random forest and gradient boosting tie on RMSE, but not on cost.**
  Gradient boosting won CV and was selected; on the test set random forest
  has the lower NASA score because its worst late miss is smaller. Which one
  to deploy depends on whether you are optimising average accuracy or
  worst-case safety — that is the reason to report both metrics.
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
| Capped at 125 | **13.0** | **237** |
| Uncapped | 22.3 | 4,170 |

Removing the cap makes the RMSE about 70% worse and the NASA score 17×
worse. The uncapped model tries to tell engines at cycle 10 apart from
engines at cycle 60 using sensors that cannot see the difference, and it
pays for that guess on the test engines, which are all past that point.
The cap is a modelling decision, and this measures what it is worth.

![Feature importance](results/c3_rf_importance_FD001.png)

Rolling means and baseline deviations dominate. No single raw sensor
reading makes the top 15.

## Roadmap

- [x] **C1** — Data loading, RUL labelling, format verification *(validated on real FD001)*
- [x] **C2** — Feature engineering: rolling statistics, trend slopes, sensor selection
- [x] **C3** — Baseline models (random forest / gradient boosting) + NASA scoring function *(FD001 test RMSE 13.0)*
- [ ] **C4** — LSTM sequence model *(scope decision pending C3 results)*
- [ ] **C5** — Results write-up and comparison against published benchmarks

## Citation

A. Saxena and K. Goebel (2008). "Turbofan Engine Degradation Simulation
Data Set", NASA Prognostics Data Repository, NASA Ames Research Center,
Moffett Field, CA.
