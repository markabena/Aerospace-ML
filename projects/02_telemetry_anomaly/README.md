# 02 · Spacecraft Telemetry Anomaly Detection

**Status:** T1 (data check + scoring rule) complete. Models (T2 onwards) not started.

## Problem
Spacecraft send thousands of telemetry channels to ground. Operators can't watch every channel by eye, so faults hide in the noise until they escalate. An automated detector that learns normal behaviour and flags deviations lets operators react early.

## Data
**NASA SMAP and MSL telemetry anomaly dataset** (Soil Moisture Active Passive satellite and the Curiosity rover), with expert-labelled anomaly windows, as released with the Telemanom paper (Hundman et al., 2018). The files are downloaded from a public Kaggle mirror; the raw data is not committed (see [`data/README.md`](data/README.md)).

Each channel has a **train** array (assumed normal) and a **test** array (contains the labelled anomalies). Each array has one row per timestep. Column 0 is the telemetry value; the other columns are one-hot flags for commands sent to the spacecraft. Labels are index ranges into the test array, inclusive at both ends, and are used for scoring only, never for training.

| Spacecraft | Label rows | Distinct channels | Anomaly sequences | Point | Contextual | Test length (min / median / max) | Feature columns |
|---|---|---|---|---|---|---|---|
| SMAP | 55 | 54 | 69 | 43 | 26 | 4453 / 8307 / 8640 | 25 |
| MSL | 27 | 27 | 36 | 19 | 17 | 1096 / 2277 / 6100 | 55 |
| All | 82 | 81 | 105 | 62 | 43 | 1096 / 7895.5 / 8640 | 25 or 55 |

Source: [`results/t1_data_summary.csv`](results/t1_data_summary.csv); per-channel detail in [`results/t1_channels.csv`](results/t1_channels.csv). Both are produced by `python -m src.summarise_data`, which also writes [`results/t1_file_label_check.csv`](results/t1_file_label_check.csv) (every channel id seen in train, test or labels). The script only reports; it never drops or fixes anything.

![Example channels with labelled anomalies](results/t1_examples.png)

### Things to know about this data
Items 1 and 3-5 were checked against the committed CSVs. Item 2 also relies on a statement in the Telemanom README, which is attributed there.

1. **P-2 has two label rows.** `labeled_anomalies.csv` lists P-2 twice with different, overlapping labels (`[[5350, 6575]]` and `[[5300, 6420]]`). That is why there are 82 label rows but only 81 distinct channels. Both rows are kept and both are flagged `overlapping_labels;duplicate_chan_id` in [`results/t1_channels.csv`](results/t1_channels.csv). Whether to drop P-2 is the owner's decision: decision pending at the T1 checkpoint.
2. **The "pre-scaled to (-1, 1)" claim is only true for SMAP.** The Telemanom README says values were scaled to (-1, 1) using the test set's min and max. In `t1_channels.csv`, 16 channels have train or test values outside [-1, 1] (tolerance 1e-3), and all 16 are MSL. The largest are M-6 (test max about 258) and F-5 (test max about 6.95). Any threshold or model that assumes values stay in (-1, 1) will be wrong on those channels. The Telemanom README says the scaling used the *test* set's range, so test information is baked into the published data; we cannot undo that, so it is a stated limitation. That claim comes from the Telemanom README, not from us, but the CSV supports it: in `t1_channels.csv` every SMAP row (55 label rows) has `value_min_test` of exactly -1 and `value_max_test` of exactly +1 (tolerance 1e-9), which is what scaling by the test set's own min and max would produce.
3. **Some training signals are constant.** 16 channels have `value_min_train == value_max_train` in `t1_channels.csv` (11 SMAP: A-1, D-2, G-2, D-7, P-4, D-8, D-9, D-12, B-1, R-1, D-13; 5 MSL: M-6, S-2, T-5, C-2, D-14). A forecaster cannot learn anything from a constant training signal, so these need special handling in T3.
4. **The unscorable prefix costs no events.** A forecaster needs 250 past points before its first prediction, so the first 250 test points can never be scored (`SCORE_WINDOW = 250`, the input window the Telemanom authors used). The `events_in_prefix` column is 0 for every spacecraft: no labelled event lies wholly inside those 250 points.
5. **T-10 has data files but no labels, so it is never scored.** `data/raw/train` and `data/raw/test` each hold 82 `.npy` files, but `labeled_anomalies.csv` names only 81 distinct channels. The channel with files and no label row is T-10. It appears in none of the tables above, because those are built from label rows, so its spacecraft is not recorded in them. [`results/t1_file_label_check.csv`](results/t1_file_label_check.csv) lists it (`in_labels` = False) and is the only id with a note. The 82 files and the 82 label rows are therefore different sets of ids: the label rows include P-2 twice (item 1) and omit T-10.

## How it is scored
An operator doesn't care whether every timestep inside an anomaly was flagged. They care whether the anomaly was **noticed**, and whether the alarms were **real**. So, following Telemanom, we score whole *events* (labelled sequences), not individual points:

- A labelled event is a **true positive (TP)** if any predicted event overlaps it by at least one timestep. Otherwise it is a **false negative (FN)**.
- A predicted event is a **false positive (FP)** only if it overlaps no labelled event.
- Several predictions inside one label count as one TP. One prediction that spans two labels counts as a TP for each.
- Precision = TP / (TP + FP), recall = TP / (TP + FN), F1 is their harmonic mean.

**Tiny example.** Two labelled events, A = steps 100-120 and B = steps 500-520. A detector raises three alarms: 105-108, 112-115 and 900-910.
- Both alarms near A overlap it, so A is **one** TP.
- Nothing overlaps B, so B is one FN.
- The alarm at 900-910 overlaps no label, so it is one FP.
- TP = 1, FP = 1, FN = 1, so precision = 0.5, recall = 0.5, F1 = 0.5.

Later phases must call `event_counts(flags, true_seqs, n_test=len(test))`. A forecaster's flags cover only the scorable part of the test array (length `n_test - 250`); `pad_unscorable` puts 250 `False` values in front so the flags line up with the labels, and `n_test` makes any other length raise an error. Float score arrays are rejected too: apply a threshold first.

Why not points? An event-level score is forgiving: catching one point of a long anomaly earns the whole event. That is realistic for operators, but it can flatter a detector. So `src/evaluate.py` also reports point-wise counts as a stricter second opinion. **Point-adjust** (crediting a whole event when one point is hit) is deliberately *not* implemented: it inflates scores badly, and it waits until T5 so no earlier phase can use it by accident.

## Approach
1. Explore per-channel signals and the labelled anomaly windows (T1, done).
2. Baseline: rolling z-score and Isolation Forest.
3. Deep model: LSTM forecaster, with anomalies flagged when prediction error is high (dynamic thresholding), plus an autoencoder comparison.
4. Evaluate: precision, recall and F1 at the event level.

## Results
T1 produces data facts, not model results (see the table above). Results for T2 onwards: _to be added._

## Run
From this folder (`projects/02_telemetry_anomaly`), with the repo's `.venv` active:

```
pip install -r requirements.txt       # kagglehub, for the download only
python -m src.download                # copies the data into data/raw/ (no Kaggle account needed)
python -m src.summarise_data          # rewrites the files in results/
python tests/make_mock_data.py        # tiny fake data for the tests
python tests/test_data_loader.py
python tests/test_evaluate.py
python tests/test_summarise.py
```

From the repo root, `python -m pytest -q` runs all of the above through `tests/test_telemetry.py`.
