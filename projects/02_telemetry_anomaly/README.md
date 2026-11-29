# 02 · Spacecraft Telemetry Anomaly Detection

**Status:** T1–T2 complete (data check, scoring rule, two fixed-threshold baselines). The deep model (T3 onwards) is not started.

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

## Baselines (T2)
Before building a deep model we need simple detectors to beat. If an LSTM cannot do better than these, it is not worth its complexity. Both baselines turn each test timestep into an **anomaly score** (higher = stranger), then flag every point whose score is above a **threshold** learned from that channel's own training data.

### What each scorer does
**Rolling z-score.** A z-score says "how many standard deviations is this value from normal". Here "normal" is the mean and standard deviation of the previous 250 test values (a moving window). The score is `|x[t] - mean| / std`, and the window stops just before `t`, so a spike cannot hide itself by dragging up its own average. A small floor (`STD_FLOOR`) on the standard deviation stops a division by zero when the window is flat. This is the simplest honest detector: it only notices values that are far from the recent past.

**Isolation Forest.** This builds many random decision trees that split the data at random. A strange point sits alone and is cut off after few splits; an ordinary point needs many. The average number of splits becomes the score. Each timestep gets 4 features plus the command flags: the value, the mean and standard deviation of the last 10 values, and the change since the previous value. The forest is fitted on the **training** array only, then used to score the test array. Unlike the z-score, it can learn what "normal" looks like across the whole training period, so it can notice an odd *shape* without a big jump.

### Fixed settings, chosen before looking at results
| Setting | Value | Why |
|---|---|---|
| `ZSCORE_WINDOW` | 250 | Same as the 250-point prefix that a forecaster cannot score, so every method is judged on the same region |
| `IF_WINDOW` | 10 | Short, so local shape is captured without blurring spikes |
| `IF_N_ESTIMATORS` | 100 | scikit-learn's default; enough trees for a stable score |
| `IF_SEED` | 0 | Same scores on every run |
| `THRESHOLD_QUANTILE` | 0.999 | Threshold = the 99.9th percentile of that channel's **training** scores, so about 0.1% of *training* points would be flagged |
| `STD_FLOOR` | 1e-3 | Small against typical scaled telemetry spread |

They were fixed in advance because tuning them against the test labels would make the baselines look better than they honestly are, and the T3 comparison would be unfair. Labels are used for scoring only. Scores use only past values (the tests change future values and check past scores do not move), and the threshold never sees test data. The first 250 test points are never flagged, for every method.

### Results
Event-level counts, precision, recall and F1 per method and spacecraft, with point-wise F1 as a stricter second opinion. Source: [`results/t2_baselines_summary.csv`](results/t2_baselines_summary.csv); one row per channel and method in [`results/t2_baselines_channels.csv`](results/t2_baselines_channels.csv).

| Method | Spacecraft | TP | FP | FN | Precision | Recall | F1 | Point-wise F1 |
|---|---|---|---|---|---|---|---|---|
| Rolling z-score | SMAP | 50 | 433 | 19 | 0.104 | 0.725 | 0.181 | 0.173 |
| Rolling z-score | MSL | 18 | 949 | 18 | 0.019 | 0.500 | 0.036 | 0.118 |
| Rolling z-score | All | 68 | 1382 | 37 | 0.047 | 0.648 | 0.087 | 0.163 |
| Isolation Forest | SMAP | 23 | 245 | 46 | 0.086 | 0.333 | 0.136 | 0.005 |
| Isolation Forest | MSL | 15 | 558 | 21 | 0.026 | 0.417 | 0.049 | 0.049 |
| Isolation Forest | All | 38 | 803 | 67 | 0.045 | 0.362 | 0.080 | 0.014 |

![Example scores, thresholds and labelled anomalies](results/t2_example_scores.png)

Produced by `python -m src.run_baselines`. There are 82 label rows, scored by both methods, so the channels CSV has 164 rows.

### What the numbers say
- **Both baselines catch many events but raise far too many false alarms.** On all 105 labelled events, the z-score finds 68 (recall 0.648) and the Isolation Forest finds 38 (recall 0.362). But precision is only 0.047 and 0.045, so F1 is 0.087 and 0.080. Roughly 95 of every 100 alarms are false.
- **The raw flags are not grouped, so event-level false positives are high by construction.** A flag is simply `score > threshold` at one timestep. We do not merge nearby flags, wait for several in a row, or smooth anything. A noisy stretch with many short, separate bursts is therefore counted as many predicted events, each a separate false positive. T3 replaces this fixed rule with the dynamic threshold (smoothing, per-window threshold search, grouping and pruning), and puts the same scores through it, so the comparison isolates the thresholding.
- **One channel dominates the z-score false positives, and the cause is a floored training threshold, not noise.** P-14 (MSL, test length 6100, one labelled event) alone contributes 865 of the 1382 z-score false positives (62.6%). The next three, G-1, T-3 and D-16, add 79, 47 and 44. Without P-14, z-score false positives fall from 1382 to 517, precision rises from 0.047 to 0.115, recall barely moves (0.648 to 0.644) and F1 goes from 0.087 to 0.195. The Isolation Forest has the same pattern: P-14 gives 423 of 803 false positives (52.7%), and without it precision is 0.089 and F1 0.142. P-14 is not "one noisy channel". Its training signal is almost flat (standard deviation 8.2e-5) and its test signal is not (standard deviation 0.72), a regime change of roughly 8700 times. In plain terms: the z-score divides by the recent spread, but never by less than `STD_FLOOR` (1e-3). P-14's training spread is below that floor, so every training window is floored (`train_floor_frac` = 1.00) and the training scores are just `|change| / 1e-3`. The threshold is the 99.9th percentile of those scores (0.331), so it is set on the scale of that tiny training wiggle. On the test array the spread is large, scores live on a different scale, and the fixed threshold is crossed again and again.
- **P-14 is the biggest case of a wider pattern.** The channels CSV has a `train_floor_frac` column: the fraction of a channel's training z-score windows whose trailing standard deviation is below `STD_FLOOR` (the same value is stored on both methods' rows, since it describes the training signal, not the method). 24 of the 82 label rows have `train_floor_frac` above 0.5. 16 of those are the constant-training channels. The other 8 (P-14, D-16, D-5, A-5, D-3, D-4, G-3, A-8) are not constant, but are mostly floored, and they produce 954 of the 1382 z-score event false positives (69.0%); the 16 constant rows produce 1. So the thresholds on these channels are on a different scale from their test scores. We leave the settings fixed on purpose: changing `STD_FLOOR`, the threshold quantile or the window now would be tuning on test outcomes. This is a finding about the fixed rule, and a reason for the T3 dynamic threshold, not something to patch here.
- **Constant-training channels do not behave like "any wiggle raises an alarm" at the event level.** 16 channels have a constant training signal. Their training z-scores are all 0, so the threshold is exactly 0. The comparison is strict (`>`), so a flat test stretch scores exactly 0 and is not flagged. Their test signals are mostly nearly flat (not all: see below), so a single level change produces one long burst of flags: it lasts until the 250-point window absorbs the step, then the score returns to 0. Take A-1: 251 flagged points form just 1 predicted sequence, and it overlaps the label. Result: across the 16 constant-training label rows the z-score has only 1 event-level false positive (against 1381 for the other 66 rows) and finds 20 of their 20 events, but it has 10219 point-wise false positives (49.3% of the 20741 point-wise total), because each long burst spills far beyond the label. The exceptions to "nearly flat" are D-12, with 7532 flagged points and 4928 point-wise false positives, and C-2, with 1801 flagged points and 1664 point-wise false positives (D-7 also flags 2000 points, but all inside its label). 13 of the 16 rows flag 1000 points or fewer. So event-level scoring hides this cost and point-wise scoring shows it. The Isolation Forest behaves differently here, because its threshold is not 0: on the same 16 rows it has 21 event false positives and 22 point-wise ones, and finds only 2 of the 20 events.
- **The Isolation Forest is more cautious but misses more, and point-wise it is poor.** It flags 6908 points against 28337 for the z-score. Point-wise F1 is 0.014 against 0.163. Event-level F1 is close (0.080 against 0.087), but the two are not equal in what they do: the z-score finds more events, the forest raises fewer false ones.
- **MSL looks much harder than SMAP for the z-score**, largely because of P-14: z-score precision is 0.019 on MSL against 0.104 on SMAP.
- **P-2 is scored twice and T-10 is not scored.** `labeled_anomalies.csv` lists P-2 twice with different labels, and the T1 checkpoint decision was to keep both rows as published, so each is scored against its own labels (two rows in the channels CSV, with identical flags and thresholds). That is why there are 82 scored rows for 81 channels. T-10 has data files but no label row, so there is nothing to score it against and it does not appear in the results.

These baselines are a floor, not a verdict on the methods. They are fixed-threshold and ungrouped by design; T3 runs these same scores through the dynamic threshold, and then adds the LSTM forecaster.

## Approach
1. Explore per-channel signals and the labelled anomaly windows (T1, done).
2. Baseline: rolling z-score and Isolation Forest (T2, done).
3. Deep model: LSTM forecaster, with anomalies flagged when prediction error is high (dynamic thresholding), plus an autoencoder comparison.
4. Evaluate: precision, recall and F1 at the event level.

## Results
T1 produces data facts (see the data table above). T2 baseline results are in the [Baselines (T2)](#baselines-t2) section. Results for T3 onwards: _to be added._

## Run
From this folder (`projects/02_telemetry_anomaly`), with the repo's `.venv` active:

```
pip install -r requirements.txt       # kagglehub, for the download only
python -m src.download                # copies the data into data/raw/ (no Kaggle account needed)
python -m src.summarise_data          # T1: rewrites the t1_* files in results/
python tests/make_mock_data.py        # tiny fake data for the tests
python tests/test_data_loader.py
python tests/test_evaluate.py
python tests/test_summarise.py
python tests/test_baselines.py
python tests/test_run_baselines.py
python -m src.run_baselines         # T2: scores every channel, rewrites the t2_* files in results/
```

From the repo root, `python -m pytest -q` runs all of the above through `tests/test_telemetry.py`.
