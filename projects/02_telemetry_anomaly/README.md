# 02 · Spacecraft Telemetry Anomaly Detection

**Status:** ✅ Complete (T1–T5): data check, scoring rule, two baselines, an LSTM forecaster with the Telemanom dynamic threshold, an LSTM autoencoder, and a comparison with published results, including what point-adjust does to the scores.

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
- **One channel dominates the z-score false positives, and the cause is a floored training threshold, not noise.** P-14 (MSL, test length 6100, one labelled event) alone contributes 865 of the 1382 z-score false positives (62.6%). The next three, G-1, T-3 and D-16, add 79, 47 and 44. Without P-14, z-score false positives fall from 1382 to 517, precision rises from 0.047 to 0.115, recall barely moves (0.648 to 0.644) and F1 goes from 0.087 to 0.195. The Isolation Forest has the same pattern: P-14 gives 423 of 803 false positives (52.7%), and without it precision is 0.089 and F1 0.142. P-14 is not "one noisy channel". Its training signal is almost flat (standard deviation 8.2e-5) and its test signal is not (standard deviation 0.72), a regime change of roughly 8700 times (values from [`results/t3_channel_stats.csv`](results/t3_channel_stats.csv): `train_std` 8.2e-5, `test_std` 0.7157). In plain terms: the z-score divides by the recent spread, but never by less than `STD_FLOOR` (1e-3). P-14's training spread is below that floor, so every training window is floored (`train_floor_frac` = 1.00) and the training scores are just `|change| / 1e-3`. The threshold is the 99.9th percentile of those scores (0.331), so it is set on the scale of that tiny training wiggle. On the test array the spread is large, scores live on a different scale, and the fixed threshold is crossed again and again.
- **P-14 is the biggest case of a wider pattern.** The channels CSV has a `train_floor_frac` column: the fraction of a channel's training z-score windows whose trailing standard deviation is below `STD_FLOOR` (the same value is stored on both methods' rows, since it describes the training signal, not the method). 24 of the 82 label rows have `train_floor_frac` above 0.5. 16 of those are the constant-training channels. The other 8 (P-14, D-16, D-5, A-5, D-3, D-4, G-3, A-8) are not constant, but are mostly floored, and they produce 954 of the 1382 z-score event false positives (69.0%); the 16 constant rows produce 1. So the thresholds on these channels are on a different scale from their test scores. We leave the settings fixed on purpose: changing `STD_FLOOR`, the threshold quantile or the window now would be tuning on test outcomes. This is a finding about the fixed rule, and a reason for the T3 dynamic threshold, not something to patch here.
- **Constant-training channels do not behave like "any wiggle raises an alarm" at the event level.** 16 channels have a constant training signal. Their training z-scores are all 0, so the threshold is exactly 0. The comparison is strict (`>`), so a flat test stretch scores exactly 0 and is not flagged. Their test signals are mostly nearly flat (not all: see below), so a single level change produces one long burst of flags: it lasts until the 250-point window absorbs the step, then the score returns to 0. Take A-1: 251 flagged points form just 1 predicted sequence, and it overlaps the label. Result: across the 16 constant-training label rows the z-score has only 1 event-level false positive (against 1381 for the other 66 rows) and finds 20 of their 20 events, but it has 10219 point-wise false positives (49.3% of the 20741 point-wise total), because each long burst spills far beyond the label. The exceptions to "nearly flat" are D-12, with 7532 flagged points and 4928 point-wise false positives, and C-2, with 1801 flagged points and 1664 point-wise false positives (D-7 also flags 2000 points, but all inside its label). 13 of the 16 rows flag 1000 points or fewer. So event-level scoring hides this cost and point-wise scoring shows it. The Isolation Forest behaves differently here, because its threshold is not 0: on the same 16 rows it has 21 event false positives and 22 point-wise ones, and finds only 2 of the 20 events.
- **The Isolation Forest is more cautious but misses more, and point-wise it is poor.** It flags 6908 points against 28337 for the z-score. Point-wise F1 is 0.014 against 0.163. Event-level F1 is close (0.080 against 0.087), but the two are not equal in what they do: the z-score finds more events, the forest raises fewer false ones.
- **MSL looks much harder than SMAP for the z-score**, largely because of P-14: z-score precision is 0.019 on MSL against 0.104 on SMAP.
- **P-2 is scored twice and T-10 is not scored.** `labeled_anomalies.csv` lists P-2 twice with different labels, and the T1 checkpoint decision was to keep both rows as published, so each is scored against its own labels (two rows in the channels CSV, with identical flags and thresholds). That is why there are 82 scored rows for 81 channels. T-10 has data files but no label row, so there is nothing to score it against and it does not appear in the results.

These baselines are a floor, not a verdict on the methods. They are fixed-threshold and ungrouped by design; T3 runs these same scores through the dynamic threshold, and then adds the LSTM forecaster.

## LSTM + dynamic threshold (T3)
T3 builds the deep model from the Telemanom paper (Hundman et al., 2018) in two parts: an LSTM that predicts the next value of a channel, and a **dynamic threshold** that decides which prediction errors are big enough to call an anomaly. Both are ported from the authors' published design. Labels are used for scoring only; no setting was chosen by looking at test labels.

### How forecasting-error detection works
An LSTM is a neural network that reads a sequence in order and remembers what came before. Ours is two stacked LSTM layers of 80 units. For each channel it is trained on that channel's **train** array only (assumed normal), to read the last 250 timesteps (the value plus the command flags) and predict the next value. On normal data the prediction is close. When the spacecraft does something the model never saw, the prediction misses, and the absolute **error** jumps. That error series is the anomaly score.

The scores are strictly causal: the prediction for test index *t* uses only `test[t-250:t]`, and a test checks that rewriting everything from *t* onwards leaves earlier errors unchanged. The error series has one value per scorable point, `n_test - 250`, so it lines up with the T2 scores. We train one network per channel and seed (P-2 is trained once and scored against both of its label rows; T-10 has no labels and is skipped).

### The dynamic threshold, in plain terms
T2 used one fixed cut-off per channel. The dynamic threshold instead looks at a recent stretch of errors and asks which cut-off best separates a few unusual errors from the rest. It uses no labels. Steps:
1. **Smoothing.** Raw errors are noisy, so they are smoothed with an exponentially weighted moving average (recent errors count more). The smoothed value at *t* uses only errors up to *t*.
2. **A threshold per window.** The errors are processed in windows of 2,100 (30 batches of 70) that slide forward one batch at a time. In each window the candidate thresholds are `mean + z × std` for z from 2.5 to 11.5. The score rewards a threshold that lowers the window's mean and spread a lot when its points are removed, and penalises flagging many points or many separate stretches.
3. **Buffer and grouping.** Each flagged point is widened by 100 neighbours on each side, and touching points are merged into one sequence. A group of a single point is dropped.
4. **Pruning.** Sequences are ranked by their peak error. Working down, a sequence survives only if its peak is at least 13% above the next one (or above the largest normal error). This removes sequences barely more unusual than ordinary noise.
5. **Inverse pass.** Steps 2-4 are repeated on errors flipped around their mean, so unusually *small* errors are caught too.

Two scale checks stop tiny errors on a flat channel from being flagged.

### The look-ahead bound
The threshold is label-free, but it is **not causal**: it sees a little of the future of the error series. This follows from the published algorithm, and we deliberately built it as published. The bound, derived from the port:
- **After the first window** (error index k >= 2,100), a flag at k can depend on errors up to k + 70 (`BATCH_SIZE`). The project-wide figure `BATCH_SIZE + ERROR_BUFFER` = 170 is a conservative upper bound, and the tests check offset 171 as well as the tight 71.
- **Inside the first window** (the first `BATCH_SIZE × WINDOW_SIZE` = 2,100 errors) the threshold sees the whole window. A flag at error index k < 2,100 can depend on errors up to index 2,169: the single-point rule means index 2,099 depends on whether 2,100 is flagged, and 2,100 is judged by the next window (see the docstring at the top of `src/dynamic_threshold.py`).
- **Units.** These offsets are in error indices. Error index = test index − 250 (a fixed offset), so one error index is one test point.
- **Start of the series.** The published smoothing fill replaces the first 250 smoothed errors with the mean of the first `2 × L_S` = 500 smoothed errors.

The scores themselves, the LSTM errors, remain strictly causal. Only the thresholding step looks ahead, so these results are a "how well does the method work" figure, not a live-operations figure. The ablation below measures what that look-ahead is worth.

### Deviations from the published code
Each is marked `# DEVIATION:` in the code (1, 4 and 5 in `src/dynamic_threshold.py`; 2, 3, 6, 7 and 8 in `src/lstm_forecaster.py`).
1. **No C-2 special case.** The published `errors.py` skips the start-of-series fill for channel C-2 only ("anomaly occurs early in window"). That is a rule chosen with knowledge of the test labels, so we apply the general rule to every channel.
2. **Time-ordered validation split.** The published code shuffles the training windows before Keras takes the last 20% as validation. We hold out the last 20% of training windows in time order.
3. **Errors for every scorable point.** The published error series drops the last 10 test points (`n_test - 260`). We keep every point from index 250 (`n_test - 250`), matching the T2 scores. Because our series is 10 points longer, the series-length cut-offs that decide how many early errors are ignored (2,500 and 1,800 errors) are crossed 10 test points earlier than in the published code.
4. **Zero-variance guard.** If a window's smoothed errors have mean 0 or standard deviation 0, that window yields no anomalies. The published code would divide by zero. The guard catches windows whose errors are exactly constant; near-constant windows (standard deviation only rounding noise) are not caught by it and follow the published path.
5. **Short series.** If the error series is shorter than one batch (70), we return no flags. The published check never fires and would run one window over it. No real channel is that short.
6. **Restore the best weights.** Keras' `EarlyStopping` keeps the last epoch's weights by default. We restore the epoch with the best validation loss.
7. **Validation fallback.** If a channel had too few windows for a validation set, we would monitor the training windows. This guard never triggers on real channels.
8. **PyTorch, not Keras.** Weight initialisation and Adam's defaults differ slightly, so results are not bit-comparable with the published run.

### Port notes (not deviations)
These are small changes forced by numpy or by our interface. Each is marked `# PORT NOTE:` in `src/dynamic_threshold.py`. None changes a result on real data.
- **1-D statistics.** The scale-check statistics use the 1-D telemetry value, where the published code uses a 2-D array. Re-running with the 2-D statistics changed no sequence on any of the 82 label rows (measured once during development, not by a committed script).
- **Empty "normal" set.** If every point of a tiny window is flagged, the published code crashes taking the maximum of nothing. We use 0.0, so pruning keeps the sequences.
- **Integer indices.** `np.delete` gets integer indices, because current numpy refuses floats.
- **Start fill length.** We write `[mean] * len(e_s[:l_s])` where the published code writes `* l_s`. They differ only for a series shorter than 250.
- **No normalized error, no `np.save`.** The published "normalized prediction error" is only logged, so we skip it. The saved smoothed errors are returned instead of written to a file.
- **`+l_s` shift.** The published code adds 250 to every sequence to get test indices. Our caller does that.
- **`merge_scores`.** It is not ported: its result is thrown away in the published code.
- **Scores.** The published scores are per window group. Ours is per final sequence (the largest group score inside it).

### Does our port match the authors' run? (fidelity check)
The authors released the saved output of their 2018 run (predictions and the log). As a check only (nothing else uses them), we took their saved predictions, computed the errors ourselves, fed them through our dynamic threshold and counted events with our scorer. Source: [`results/t3_threshold_port_check.csv`](results/t3_threshold_port_check.csv).

| | TP | FP | FN |
|---|---|---|---|
| Ours (published algorithm plus deviations) | 86 | 13 | 19 |
| Published 2018 run | 84 | 11 | 21 |

**76 of 82 label rows match exactly.** The six that differ:
- **C-2** is deviation 1. With the published C-2 special case applied (no start fill, for C-2 only) our port gives the published result (1/0/1). Columns `pubfill_*` and `pubfill_match`: 77 of 82 rows match.
- **P-1, E-12, E-13, G-3, T-1** are explained by a code version difference. The authors' run is from 2018-05-19, but the code we ported is the later rewrite. A one-batch offset in how earlier anomalies are excluded from the "largest normal error" (`non_anom_max`) was fixed upstream in commit `bbcb775` (2019-02-10). The bug is present in the first public commit, `b0f3216`; the exact code the authors ran in 2018 is not public. The script has a switch (`legacy_offset=True`, off by default) that puts the bug back. Columns `legacy_*` and `legacy_match`: 81 of 82 rows match (everything except C-2). With the bug back and the C-2 special case too (`legacy_pubfill_match`), all 82 match.
- The smoothed errors match the authors' saved ones (tolerance 1e-9) on 81 of 82 label rows (`smoothed_match`); the exception is C-2.

The commit hashes and dates above come from reading the upstream repository during development; the script does not check them.

### Results
Event-level precision, recall and F1, summed over each spacecraft's channels. The LSTM row is the **mean ± standard deviation over 3 seeds** (sample std, `ddof=1`); the mean F1 is the mean of the per-seed F1 values, not the F1 of the mean counts. Sources: [`results/t2_baselines_summary.csv`](results/t2_baselines_summary.csv) (fixed), [`results/t3_dynamic_baselines_summary.csv`](results/t3_dynamic_baselines_summary.csv) (T2 scores through the dynamic threshold), [`results/t3_lstm_summary.csv`](results/t3_lstm_summary.csv) (LSTM; per-run detail in [`t3_lstm_channels.csv`](results/t3_lstm_channels.csv) and [`t3_lstm_runs.csv`](results/t3_lstm_runs.csv)).

| Detector | Threshold | Spacecraft | Precision | Recall | F1 |
|---|---|---|---|---|---|
| Rolling z-score | fixed (T2) | SMAP | 0.104 | 0.725 | 0.181 |
| Rolling z-score | fixed (T2) | MSL | 0.019 | 0.500 | 0.036 |
| Rolling z-score | fixed (T2) | All | 0.047 | 0.648 | 0.087 |
| Isolation Forest | fixed (T2) | SMAP | 0.086 | 0.333 | 0.136 |
| Isolation Forest | fixed (T2) | MSL | 0.026 | 0.417 | 0.049 |
| Isolation Forest | fixed (T2) | All | 0.045 | 0.362 | 0.080 |
| Rolling z-score | dynamic | SMAP | 0.868 | 0.667 | 0.754 |
| Rolling z-score | dynamic | MSL | 0.789 | 0.417 | 0.545 |
| Rolling z-score | dynamic | All | 0.847 | 0.581 | 0.689 |
| Isolation Forest | dynamic | SMAP | 1.000 | 0.101 | 0.184 |
| Isolation Forest | dynamic | MSL | 0.750 | 0.083 | 0.150 |
| Isolation Forest | dynamic | All | 0.909 | 0.095 | 0.172 |
| LSTM (3 seeds) | dynamic | SMAP | 0.820 ± 0.040 | 0.812 ± 0.014 | 0.816 ± 0.027 |
| LSTM (3 seeds) | dynamic | MSL | 0.869 ± 0.067 | 0.537 ± 0.016 | 0.663 ± 0.028 |
| LSTM (3 seeds) | dynamic | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 |

Pooled event counts, ALL, mean over seeds: TP 75.3, FP 15.3, FN 29.7 (out of 105 labelled events). Point-wise F1 (the stricter view), ALL: fixed z-score 0.163, dynamic z-score 0.251, LSTM 0.346 ± 0.003.

![Example: P-1, LSTM error, labels and dynamic-threshold flags](results/t3_example.png)

The plot shows channel P-1, seed 0 (event counts for that row: 2 TP, 1 FP, 1 FN): the test signal, the smoothed LSTM error, the labelled anomalies and the flags.

**Seeds: 3, not 5.** The plan's default was 5 seeds. The projection for 5 seeds (a projection, not a measurement) was about 4.6 hours, over the plan's 3-hour rule, so we used 3, which the spec allows. The full run was 243 trainings (3 seeds × 81 channels) and the runs log records 10,847 seconds of training time in total (about 181 minutes).

Produced by `python -m src.run_dynamic_baselines` (22 s, measured once on this machine, development log) and `python -m src.run_lstm --seeds 0 1 2`. The per-seed error arrays are saved under `data/processed/t3_errors` (not committed). In the full run, "Mean of empty slice" RuntimeWarnings came from one window of one run only (seed 1, channel D-13, window 36; found during development, not logged in a committed file). That window flags nothing (its largest smoothed error, 0.024, is below the 0.05 scale check). It is a near-constant window whose standard deviation is only floating-point rounding noise (not exactly 0, so the zero-variance guard does not catch them). There the candidate threshold rounds back to the mean, every error is at or above it, and the average of the empty remainder is NaN. A NaN candidate is never selected (the published code behaves the same way).

The summary has an `n_label_rows` column (label rows scored per seed: 82 for ALL, because P-2 has two label rows; 55 SMAP, 27 MSL). A run prints a WARNING if the seeds on disk cover different channels.

Training on Apple's `mps` device is not bit-reproducible, so a (seed, channel) that is resumed or rerun may differ slightly. Reproducibility on CPU is tested.

### What the numbers say
- **Most of the gain over T2 comes from the threshold, not the scorer.** Putting the same rolling z-score scores through the dynamic threshold lifts ALL F1 from 0.087 to 0.689, mostly through precision (0.047 to 0.847): the false positives drop from 1382 to 11 while recall falls from 0.648 to 0.581. Swapping the scorer for the LSTM then lifts F1 from 0.689 to 0.770, mainly through recall (0.581 to 0.717) at similar precision (0.847 to 0.832). So, on this data, grouping, pruning and a per-window threshold matter more than the LSTM.
- **The LSTM is still better than the baselines under the same threshold.** It beats the dynamic z-score on F1 for SMAP (0.816 against 0.754) and MSL (0.663 against 0.545), and on point-wise F1 (0.346 against 0.251). The comparison is fair only in this sense: the thresholds are identical, but the LSTM is trained per channel and the z-score is not.
- **The Isolation Forest barely benefits, and this is a caveat about the pairing, not about the forest.** Under the dynamic threshold it has precision 0.909 but recall 0.095 (F1 0.172, up from 0.080). Its scores never approach zero, which defeats the threshold's relative 13% pruning, and the threshold's two scale checks are inactive for both baselines. A label-free shift of the forest's scores was examined but **not adopted**: choosing it after seeing the results would be tuning on test labels. So read the forest's row as "scored with a threshold that was not built for its scores".
- **Constant-training channels.** 16 channels have `train_min == train_max` in `t3_channel_stats.csv`. An LSTM has nothing to learn from a constant training signal, so on the 16 label rows of these channels the LSTM finds 14, 14 and 15 of the 20 events (seeds 0, 1, 2) with no false positives, and the dynamic z-score finds 16 of 20 with 1 false positive (from `t3_lstm_channels.csv` and `t3_dynamic_baselines_channels.csv`). The zero-variance guard (deviation 4) only catches windows whose errors are exactly constant.
- **P-14 is no longer the problem.** Under the T2 fixed threshold P-14 produced 865 of the z-score's 1382 false positives. Under the dynamic threshold, both the z-score and the LSTM (all three seeds) get 1 TP and 0 FP on P-14.
- **Seed spread is small compared with the gaps above.** ALL F1 over the three seeds is 0.758, 0.755 and 0.798 (mean 0.770, std 0.024); SMAP std 0.027 and MSL std 0.028. The 0.081 gain over the dynamic z-score is more than three times that std, but with only 3 seeds the std itself is a rough estimate, so treat small differences (a few hundredths) as noise.
- **MSL is harder than SMAP for the LSTM**: F1 0.663 against 0.816, mainly through recall (0.537 against 0.812).
- **Where the LSTM fails.** See the next subsection.
- **Published numbers.** See [Comparison with published results (T5)](#comparison-with-published-results-t5).

### Where the LSTM fails
Rule: a label row counts if the same thing happens in all 3 seeds, read from [`results/t3_lstm_channels.csv`](results/t3_lstm_channels.csv) (`fn > 0` for missed events, `fp > 0` for false alarms). There are 82 label rows: 55 SMAP, 27 MSL.
- **Missed at least one event in every seed: 19 rows.** SMAP 6 (D-5, D-8, E-13, F-1, F-3, P-1). MSL 13 (C-1, C-2, D-14, D-15, F-4, F-7, M-1, M-2, P-11, P-15, T-13, T-4, T-9).
- **Found no event at all in any seed: 13 of those 19 rows.** SMAP 4 (D-5, D-8, F-1, F-3). MSL 9 (C-2, D-15, F-4, M-1, M-2, P-15, T-13, T-4, T-9).
- **False alarm in every seed: 7 rows.** SMAP 5 (D-1, E-10, E-11, G-1, G-7). MSL 2 (F-4, F-7). F-4 and F-7 are on both lists.
- **What it means.** MSL has 13 of the 19 always-missed rows from only 27 rows, which fits its lower recall (0.537 against 0.812 for SMAP). The false alarms are spread over a few channels and are small next to the misses. We have not looked into why each channel fails, so these are lists, not explanations.

### Ablation: a strictly causal threshold
**One change.** T3 used the published threshold, which peeks a little into the future (see the look-ahead bound). Here we keep everything else the same (the same saved LSTM errors, the same z-score scores, the same settings, the same alignment and scorer) and change only what the threshold may see.

**The causal definition.** The flag at error point *k* (error index = test index − 250) is whatever the unchanged published threshold says about its newest point when it is only given the errors and values up to *k*. Nothing after *k* is used, so a live system could do this. Running that literally for every *k* is slow, so `src/causal_threshold.py` computes the same answer faster, and `tests/test_causal_threshold.py` checks it against the literal version at every *k* and checks that changing the future never changes an earlier flag. Labels are used for scoring only.

Event-level precision, recall and F1 (mean ± std over 3 seeds for the LSTM; the z-score has one run) and point-wise F1. "Published" rows are the T3 numbers; "causal" rows are new.

| Detector | Threshold | Spacecraft | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|---|
| LSTM (3 seeds) | published (T3) | SMAP | 0.820 ± 0.040 | 0.812 ± 0.014 | 0.816 ± 0.027 | 0.345 ± 0.008 |
| LSTM (3 seeds) | causal | SMAP | 0.359 ± 0.024 | 0.821 ± 0.030 | 0.500 ± 0.029 | 0.187 ± 0.006 |
| LSTM (3 seeds) | published (T3) | MSL | 0.869 ± 0.067 | 0.537 ± 0.016 | 0.663 ± 0.028 | 0.347 ± 0.026 |
| LSTM (3 seeds) | causal | MSL | 0.341 ± 0.020 | 0.759 ± 0.016 | 0.470 ± 0.021 | 0.317 ± 0.006 |
| LSTM (3 seeds) | published (T3) | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.346 ± 0.003 |
| LSTM (3 seeds) | causal | All | 0.353 ± 0.010 | 0.800 ± 0.016 | 0.489 ± 0.012 | 0.211 ± 0.005 |
| Rolling z-score | published (T3) | SMAP | 0.868 | 0.667 | 0.754 | 0.240 |
| Rolling z-score | causal | SMAP | 0.279 | 0.667 | 0.393 | 0.116 |
| Rolling z-score | published (T3) | MSL | 0.789 | 0.417 | 0.545 | 0.315 |
| Rolling z-score | causal | MSL | 0.319 | 0.639 | 0.426 | 0.231 |
| Rolling z-score | published (T3) | All | 0.847 | 0.581 | 0.689 | 0.251 |
| Rolling z-score | causal | All | 0.291 | 0.657 | 0.404 | 0.136 |

Pooled event counts, ALL: LSTM published TP 75.3, FP 15.3, FN 29.7; LSTM causal TP 84.0, FP 154.3, FN 21.0 (means over seeds). Z-score published TP 61, FP 11, FN 44; causal TP 69, FP 168, FN 36. Sources: [`results/t3_causal_summary.csv`](results/t3_causal_summary.csv) (causal; per-row detail in [`t3_causal_channels.csv`](results/t3_causal_channels.csv)), [`results/t3_lstm_summary.csv`](results/t3_lstm_summary.csv) and [`results/t3_dynamic_baselines_summary.csv`](results/t3_dynamic_baselines_summary.csv) (published).

#### What the numbers say
- **The look-ahead was worth a lot of F1.** For the LSTM, ALL F1 falls from 0.770 to 0.489; for the z-score, from 0.689 to 0.404. Both drops are far larger than the seed spread (std 0.024 and 0.012).
- **Precision moves most.** LSTM ALL precision falls from 0.832 to 0.353 and false positives rise from 15.3 to 154.3 (about ten times). For the z-score, precision falls from 0.847 to 0.291 and false positives from 11 to 168.
- **Recall does not fall; it rises.** LSTM ALL recall goes from 0.717 to 0.800 (MSL 0.537 to 0.759), and z-score from 0.581 to 0.657. The causal threshold finds more of the labelled events, but pays for it with many more false alarms. The committed counts show what happens, though not why inside the threshold: the causal version flags a similar number of points for the LSTM (21,988 to 23,728 per seed, against 25,231 to 27,220 published) but splits them into many more, shorter runs (342 to 360 predicted sequences per seed against 100 to 104, about 65 against 255 points each; z-score 318 against 91, while flagging about 10% more points). In event scoring each separate run outside a labelled window is one false positive, and more runs spread over the series overlap more labelled windows, so false positives and recall both rise. Point F1 also falls (0.346 to 0.211), so this is not only a counting effect. The recall gain is almost all MSL (LSTM MSL TP 19.3 to 27.3; z-score SMAP TP unchanged at 46). Counts are sums over the 82 label rows of `results/t3_causal_channels.csv` and the T3 channel CSVs. We have not traced why the threshold fragments.
- **Ranking is unchanged.** Under both versions the LSTM scores a higher event F1 than the z-score (0.489 against 0.404 causal; 0.770 against 0.689 published).
- **What this means for live use:** the published flags can be reproduced live only by waiting up to 70 points (up to error index 2,169 inside the first window of 2,100 errors) before deciding. Deciding at once, with no wait, cost about 0.28 event F1 here.

**Runtime.** The full run (3 LSTM seeds plus the z-score, 81 channels each) took 667 s of Python runtime, 11 min 10 s wall time, on this machine (one measurement).

Run: `python -m src.run_causal_ablation --seeds 0 1 2 --errors-dir <dir of saved t3_errors>`

## LSTM autoencoder (T4)
The fourth detector. It uses the same published dynamic threshold and the same scorer as the T3 LSTM. Only the source of the error changes.

### How reconstruction-error detection works
The T3 forecaster *predicts* the next value and calls a big prediction miss suspicious. An autoencoder *copies* instead. It reads a window of 250 points, squeezes it into one short summary (80 numbers, the "code"), and then tries to rebuild the window from that summary alone. It is trained only on the training part of each channel, which is treated as normal. The idea: the summary learns what normal looks like, so normal windows are rebuilt well and unusual ones badly. A big rebuild error becomes the anomaly score.

**The score rule.** The score at test index *t* is `|x̂_t − test[t, 0]|`: the rebuild error of the **last** point of the window `test[t-249 : t+1]`, value column only. This gives one score per time point, placed at the right time like the forecaster's. **Causality:** the score at *t* uses `test[t]` and the 249 points before it, and nothing later. One difference from the forecaster: the forecaster never sees `test[t]` before scoring it, but the autoencoder does, because rebuilding a point needs that point as input. The first 250 test points have no full window, so they get no score. That is the same prefix as T3, so the errors line up with the threshold exactly as T3's did (error *i* ↔ test index 250 + *i*). `tests/test_lstm_autoencoder.py` checks that changing a point after *t* never changes the score at *t*. It also checks that changing a point inside the window does change it.

### Design choices (fixed before any T4 result)
These were set in the plan before the first run, and none was changed after seeing results:
- **Window 250** (= the T3 scoring window), so both LSTM methods have the same unscorable prefix.
- **Last point, not the window mean.** A window-mean error was considered and not used. It would spread one anomaly over the next 250 scores.
- **Model.** The encoder is an `LSTM(n_cols → 80)` that reads the value and command columns; its last hidden state is the code. Then Dropout 0.3. The code is repeated 250 times and fed to a decoder `LSTM(80 → 80)`, and a `Linear(80 → 1)` per step rebuilds the value column. That is two LSTM layers of 80 units over 250 steps, as in the forecaster, so training cost is comparable.
- **Training: the same as T3**, through one shared loop (`src/training.py`): Adam, mean squared error, batch 64, at most 35 epochs, early stopping with patience 10, the last 20% of the training windows held out in time order, and the best weights restored. 3 seeds (0, 1, 2).

**Where the idea comes from.** Malhotra et al., "LSTM-based Encoder-Decoder for Multi-sensor Anomaly Detection" (EncDec-AD), ICML 2016 Anomaly Detection Workshop, <https://arxiv.org/abs/1607.00148>. We borrow the idea: train an LSTM encoder-decoder on normal data and use the rebuild error as the score. This is **not a reproduction** of that paper. Differences:
- no teacher forcing (our decoder only ever sees the repeated code);
- no reverse-order decoding;
- only the value column is rebuilt (the command columns are inputs only);
- a fixed score rule (last-point absolute error) instead of their Gaussian likelihood fitted on a validation set.

### Results: all four methods
Event-level precision, recall and F1, and point-wise F1. The seeded rows are the **mean ± sample std over 3 seeds**, and F1 is the mean of the per-seed F1 values. The T2 baselines are deterministic and have one run each. Source: [`results/t4_comparison.csv`](results/t4_comparison.csv), built by `src/compare_methods.py` from the committed summaries. The autoencoder's own files are [`t4_ae_summary.csv`](results/t4_ae_summary.csv), [`t4_ae_channels.csv`](results/t4_ae_channels.csv) and [`t4_ae_runs.csv`](results/t4_ae_runs.csv).

| Detector | Threshold | Spacecraft | Precision | Recall | F1 | Point F1 |
|---|---|---|---|---|---|---|
| Rolling z-score | fixed (T2) | SMAP | 0.104 | 0.725 | 0.181 | 0.173 |
| Rolling z-score | fixed (T2) | MSL | 0.019 | 0.500 | 0.036 | 0.118 |
| Rolling z-score | fixed (T2) | All | 0.047 | 0.648 | 0.087 | 0.163 |
| Isolation Forest | fixed (T2) | SMAP | 0.086 | 0.333 | 0.136 | 0.005 |
| Isolation Forest | fixed (T2) | MSL | 0.026 | 0.417 | 0.049 | 0.049 |
| Isolation Forest | fixed (T2) | All | 0.045 | 0.362 | 0.080 | 0.014 |
| Rolling z-score | dynamic | SMAP | 0.868 | 0.667 | 0.754 | 0.240 |
| Rolling z-score | dynamic | MSL | 0.789 | 0.417 | 0.545 | 0.315 |
| Rolling z-score | dynamic | All | 0.847 | 0.581 | 0.689 | 0.251 |
| Isolation Forest | dynamic | SMAP | 1.000 | 0.101 | 0.184 | 0.046 |
| Isolation Forest | dynamic | MSL | 0.750 | 0.083 | 0.150 | 0.086 |
| Isolation Forest | dynamic | All | 0.909 | 0.095 | 0.172 | 0.051 |
| LSTM forecaster (3 seeds) | dynamic | SMAP | 0.820 ± 0.040 | 0.812 ± 0.014 | 0.816 ± 0.027 | 0.345 ± 0.008 |
| LSTM forecaster (3 seeds) | dynamic | MSL | 0.869 ± 0.067 | 0.537 ± 0.016 | 0.663 ± 0.028 | 0.347 ± 0.026 |
| LSTM forecaster (3 seeds) | dynamic | All | 0.832 ± 0.038 | 0.717 ± 0.015 | 0.770 ± 0.024 | 0.346 ± 0.003 |
| LSTM autoencoder (3 seeds) | dynamic | SMAP | 0.776 ± 0.015 | 0.618 ± 0.017 | 0.688 ± 0.011 | 0.318 ± 0.019 |
| LSTM autoencoder (3 seeds) | dynamic | MSL | 0.823 ± 0.044 | 0.380 ± 0.016 | 0.519 ± 0.009 | 0.294 ± 0.012 |
| LSTM autoencoder (3 seeds) | dynamic | All | 0.786 ± 0.017 | 0.537 ± 0.005 | 0.638 ± 0.008 | 0.315 ± 0.015 |

Pooled event counts, ALL (out of 105 labelled events; means over seeds for the LSTMs): autoencoder TP 56.3, FP 15.3, FN 48.7. Forecaster TP 75.3, FP 15.3, FN 29.7. Dynamic z-score TP 61, FP 11, FN 44.

![Example: P-1, autoencoder error, labels and dynamic-threshold flags](results/t4_example.png)

The plot shows channel P-1, seed 0, the same channel as the T3 plot. The autoencoder flags nothing here: 0 TP, 0 FP, 3 FN (from `t4_ae_channels.csv`). In the third labelled window, where the signal goes flat, the rebuild error *falls* instead of rising. A flat stretch is easy to rebuild. This is one channel and one seed, an illustration and not an explanation of the overall result.

### What the numbers say
- **The autoencoder is clearly worse than the forecaster.** ALL event F1 is 0.638 against 0.770. The gap (0.132) is many times either seed std (0.008 and 0.024). Almost all of it is recall, 0.537 against 0.717 (TP 56.3 against 75.3). False positives are the same (15.3), and precision is a little lower (0.786 against 0.832). The pattern holds on both spacecraft: SMAP F1 0.688 against 0.816, and MSL 0.519 against 0.663.
- **It is also below the dynamic z-score on event F1**: 0.638 against 0.689 for ALL (SMAP 0.688 against 0.754, MSL 0.519 against 0.545). Under this threshold, a trained per-channel autoencoder does worse at finding events than a rolling z-score that is not trained at all.
- **On point-wise F1 the ranking is mixed.** The autoencoder beats the dynamic z-score on ALL (0.315 against 0.251) and SMAP (0.318 against 0.240). It loses on MSL (0.294 against 0.315), and it is below the forecaster everywhere (ALL 0.346).
- **Its misses include all of the forecaster's.** All 19 label rows on which the forecaster misses at least one event in every seed are also rows on which the autoencoder misses at least one event in every seed, and the autoencoder adds 15 more such rows (see the next subsection). This is a row-level statement: the CSVs count hits per label row, not per event, so on rows where both models find some of the events (D-14 and P-11 each have 2 events, and each model finds 1 in every seed) the files cannot say whether it is the same event.
- **Constant-training channels.** On the 16 label rows whose channel has `train_min == train_max`, the autoencoder finds 13 of the 20 events in every seed, with no false positives. That is against 14, 14 and 15 for the forecaster, and 16 with 1 FP for the dynamic z-score (`t4_ae_channels.csv`, the T3 channel CSVs, `t3_channel_stats.csv`).
- **The seeds agree closely.** ALL F1 is 0.640, 0.644 and 0.629 (std 0.008), the tightest spread of the seeded rows.
- **Training length.** 51 of the 243 autoencoder trainings hit the 35-epoch cap, against 37 of 243 for the forecaster (`t4_ae_runs.csv`, `t3_lstm_runs.csv`), so some models may still have been improving. The settings were fixed in advance and copied from T3. We did not raise the cap after seeing results, because that would be tuning against the test score.
- **What we have not done:** we have not tested *why* the autoencoder misses more. One candidate is that it rebuilds unusual but simple shapes (such as the flat stretch in the plot) too well. Others are the score rule, the window length, or the training length. Each would need its own fixed-in-advance experiment.
- **The threshold still looks ahead.** These rows use the published dynamic threshold, which peeks up to 70 points into the future (see the T3 ablation). The strictly causal comparison was run for the forecaster and the z-score only, not repeated for the autoencoder.
- **Published numbers.** See [Comparison with published results (T5)](#comparison-with-published-results-t5).

### Where the autoencoder fails
Rule (the same as T3): a label row counts if the same thing happens in all 3 seeds. Data from [`results/t4_ae_channels.csv`](results/t4_ae_channels.csv): `fn > 0` means a missed event, `fp > 0` a false alarm. There are 82 label rows: 55 SMAP and 27 MSL.
- **Missed at least one event in every seed: 34 rows** (forecaster: 19).
  - SMAP 18: A-1, A-7, D-5, D-6, D-8, E-1, E-5, E-10, E-11, E-12, E-13, F-1, F-3, G-2, P-1, R-1, T-1, T-3.
  - MSL 16: C-1, C-2, D-14, D-15, F-4, F-7, M-1, M-2, M-3, M-4, P-11, P-15, T-4, T-9, T-12, T-13.
- **Found no event at all in any seed: 25 of those 34 rows** (forecaster: 13, all of which are among these 25).
  - SMAP 12: A-1, A-7, D-5, D-6, D-8, E-1, E-5, E-13, F-1, F-3, G-2, R-1.
  - MSL 13: C-2, D-15, F-4, F-7, M-1, M-2, M-3, M-4, P-15, T-4, T-9, T-12, T-13.
- **False alarm in every seed: 10 rows** (forecaster: 7; three are on both lists: D-1, G-7 and F-4).
  - SMAP 8: A-2, A-3, D-1, E-4, E-8, E-9, F-1, G-7.
  - MSL 2: F-4, T-12.
- **What it means.** The autoencoder's misses include all of the forecaster's, plus 15 more rows (12 SMAP, 3 MSL). So the extra misses are spread over many channels, not concentrated in a few. We have not looked into why each channel fails, so these are lists, not explanations.

### Runtime and reproducibility
The full run was 243 trainings (3 seeds × 81 channels). The runs log records **17,656 seconds of training time in total** (about 4.9 hours; per seed 4,985, 5,467 and 7,203 s), measured once on this machine. The forecaster's T3 run recorded 10,847 s. The plan's rule was to stop and ask if the 3-seed projection from seed 0 was over 4 hours. The projection was about 4.1 hours, which we judged close enough to go ahead (a judgement call made during the run), and the measured total came out higher than projected, at 4.9 hours. Power conditions changed during the T4 run (part of it was on battery, which slows the `mps` GPU), so treat the per-seed numbers and the ratio between the two runs as rough.

**A speed fix during development.** The first version fed the decoder with `code.expand(...)`, which makes a non-contiguous view of the code, and the `mps` LSTM ran about 3.6× slower per batch on it (0.284 s against 0.078 s per batch, measured in a one-off benchmark, not a committed file). `code.repeat(...)` makes a real copy and brought the speed back in line with the forecaster. The model's output is mathematically the same either way.

As in T3, training on Apple's `mps` device is not bit-reproducible, so a (seed, channel) that is resumed or rerun may differ slightly. Reproducibility on CPU is tested (`tests/test_training.py`).

Produced by `python -m src.run_autoencoder --seeds 0 1 2` (errors under `data/processed/t4_errors`, not committed) and `python -m src.compare_methods`.

## Comparison with published results (T5)
T5 puts our detectors next to published SMAP/MSL results. Nothing is retrained. `src/run_point_adjust.py` rebuilds every detector's flags from the code and the saved errors. It checks that its event-level and point-wise counts equal the committed T2–T4 channel files on every row: 164 rows for each baseline file and 246 for each LSTM file. Only then does it add two new numbers. The script also scores a random detector. All published figures were re-read in each paper's own table and are linked.

### One rule decides the comparison: how a hit is counted
Suppose a labelled anomaly runs from point 100 to point 199 (100 points), and a detector flags points 150 and 500.
- **Event-level (what we use, as in Telemanom):** the flag at 150 overlaps the label, so that anomaly is **1 TP**. The flag at 500 overlaps nothing, so it is **1 FP**. Precision, recall and F1 count events.
- **Point-wise (stricter):** every point is judged on its own. Point 150 is 1 TP, the other 99 labelled points are 99 FN, and point 500 is 1 FP.
- **Point-adjust (PA):** if any point inside a labelled anomaly is flagged, *every* point of that anomaly counts as found. The single flag at 150 earns **100 TPs**, and the FP at 500 is still 1 point. Many recent papers report F1 after this adjustment. Kim et al. (2022) credit it to [Xu et al. 2018](https://arxiv.org/abs/1802.03903) (the Donut paper, WWW '18). Under PA, one lucky flag inside a long anomaly is worth as much as finding all of it.

Two settings in this comparison:
- **The prefix.** A labelled anomaly that starts inside the first 250 test points, which no detector can score, is still credited in full when a later flag hits it. That is the standard PA rule.
- **Seed lists.** The four T2 baselines are deterministic and have one run each. The LSTM rows and the random detector have 3 seeds, shown as mean ± sample std.

**The random detector** (fixed before any T5 result) flags each test point after index 250 independently with probability 1%. That is the anomaly ratio Anomaly Transformer uses for SMAP and MSL. It sees no data at all.

### Our detectors under all three counting rules
ALL (105 labelled events). Source: [`results/t5_point_adjust_summary.csv`](results/t5_point_adjust_summary.csv); per-row detail is in [`t5_point_adjust_channels.csv`](results/t5_point_adjust_channels.csv). F0.5 weights precision more than recall. We add it because Hundman et al. report only F0.5.

| Detector | Threshold | Event P | Event R | Event F1 | Event F0.5 | Point F1 | PA F1 |
|---|---|---|---|---|---|---|---|
| Rolling z-score | fixed (T2) | 0.047 | 0.648 | 0.087 | 0.058 | 0.163 | 0.699 |
| Isolation Forest | fixed (T2) | 0.045 | 0.362 | 0.080 | 0.055 | 0.014 | 0.680 |
| Rolling z-score | dynamic | 0.847 | 0.581 | 0.689 | 0.776 | 0.251 | 0.849 |
| Isolation Forest | dynamic | 0.909 | 0.095 | 0.172 | 0.336 | 0.051 | 0.232 |
| LSTM forecaster (3 seeds) | dynamic | 0.832 ± 0.038 | 0.717 ± 0.015 | **0.770 ± 0.024** | 0.806 ± 0.032 | 0.346 ± 0.003 | 0.856 ± 0.021 |
| LSTM autoencoder (3 seeds) | dynamic | 0.786 ± 0.017 | 0.537 ± 0.005 | 0.638 ± 0.008 | 0.719 ± 0.012 | 0.315 ± 0.015 | 0.844 ± 0.007 |
| Random 1% (3 seeds) | none | 0.016 ± 0.000 | 0.676 ± 0.016 | 0.032 ± 0.001 | 0.020 ± 0.000 | 0.018 ± 0.001 | **0.948 ± 0.002** |

By spacecraft (event F1 / PA F1):

| Detector | SMAP event F1 | SMAP PA F1 | MSL event F1 | MSL PA F1 |
|---|---|---|---|---|
| Rolling z-score, fixed | 0.181 | 0.754 | 0.036 | 0.384 |
| Isolation Forest, fixed | 0.136 | 0.717 | 0.049 | 0.505 |
| Rolling z-score, dynamic | 0.754 | 0.877 | 0.545 | 0.643 |
| Isolation Forest, dynamic | 0.184 | 0.252 | 0.150 | 0.086 |
| LSTM forecaster | 0.816 ± 0.027 | 0.904 ± 0.021 | 0.663 ± 0.028 | 0.479 ± 0.050 |
| LSTM autoencoder | 0.688 ± 0.011 | 0.898 ± 0.009 | 0.519 ± 0.009 | 0.360 ± 0.042 |
| Random 1% | 0.026 ± 0.001 | 0.956 ± 0.004 | 0.069 ± 0.012 | 0.890 ± 0.031 |

#### What PA does to the ranking
- **A detector that sees no data wins under PA.** The random detector has the highest PA F1 of all seven, 0.948 for ALL. Its event F1 is 0.032: it raises 4,269 false-alarm events on average against 105 labelled ones. Its point-wise F1 is 0.018. Under PA its few random hits inside long anomalies are each credited with the whole anomaly, and the anomalies cover so many points that the credited points swamp its false ones.
- **PA erases the differences that event scoring shows.** The fixed z-score goes from event F1 0.087 to PA F1 0.699. The dynamic z-score, the forecaster and the autoencoder are 0.689, 0.770 and 0.638 at event level, but 0.849, 0.856 and 0.844 under PA, nearly tied.
- **PA does not only inflate.** For MSL the forecaster's PA F1 (0.479) is *below* its event F1 (0.663). Two things pull it down. False-alarm points count against it. And a long anomaly it misses entirely costs every one of its points: M-1 and M-2 hold 2,282 of MSL's 7,766 labelled points, and both are missed in every seed. Its MSL PA recall (0.460) is below its event recall (0.537). PA also rewards being lucky inside long anomalies. Either way, it measures something other than "was the anomaly noticed, and were the alarms real".
- **This repeats Kim et al.'s finding in our own setup.** Their random anomaly score reaches PA F1 0.961 on SMAP and 0.931 on MSL. Ours reaches 0.956 and 0.890. The setups differ: their score is uniform random with a best-scoring threshold on multivariate data, and ours flags 1% of points per channel. So the point is that the magnitudes are similar, not that the values match.

### Published results
Source: [`results/t5_published_benchmarks.csv`](results/t5_published_benchmarks.csv). Every row has its table number, the link, how it was read, and its protocol.

| Source | Method | Spacecraft | P | R | F1 | PA? | Threshold | Inputs |
|---|---|---|---|---|---|---|---|---|
| [Hundman et al. 2018](https://arxiv.org/abs/1802.04431), Table 2 | LSTM + dynamic threshold (with pruning) | SMAP | 0.855 | 0.855 | 0.855* | no | label-free | per channel |
| | | MSL | 0.926 | 0.694 | 0.793* | no | label-free | per channel |
| | | All | 0.875 | 0.800 | 0.836* | no | label-free | per channel |
| [Xu et al. 2022](https://arxiv.org/abs/2110.02642) (Anomaly Transformer), Table 1 | Anomaly Transformer | SMAP | 0.941 | 0.994 | 0.967 | yes | 1% of validation flagged | multivariate (25 dims) |
| | | MSL | 0.921 | 0.952 | 0.936 | yes | 1% of validation flagged | multivariate (55 dims) |
| | LSTM (as reported there) | SMAP / MSL | 0.894 / 0.855 | 0.781 / 0.825 | 0.834 / 0.840 | yes | same | multivariate |
| | OmniAnomaly (as reported there) | SMAP / MSL | 0.925 / 0.890 | 0.820 / 0.864 | 0.869 / 0.877 | yes | same | multivariate |
| [Kim et al. 2022](https://arxiv.org/abs/2109.05257), Table 2 | Random anomaly score | SMAP / MSL | – | – | 0.961 / 0.931 | yes | best-scoring | multivariate |
| | Random anomaly score | SMAP / MSL | – | – | 0.227 / 0.190 | no | best-scoring | multivariate |
| | OmniAnomaly | SMAP / MSL | – | – | 0.805 / 0.899 | yes | best-scoring | multivariate |
| | OmniAnomaly (reproduced by Kim et al.) | SMAP / MSL | – | – | 0.227 / 0.207 | no | best-scoring | multivariate |

\* Hundman et al. report F0.5 only. We computed F1 from their printed precision and recall.

Notes on the table:
- **How each paper was read.** Hundman et al. were read in the arXiv PDF. Kim et al. were read in arXiv's HTML version of v2. Anomaly Transformer was read in ar5iv's rendering of arXiv v5: the PDF was too large for our fetch tool, and the OpenReview copy was behind a browser check.
- **Kim et al.'s threshold.** Kim et al. say thresholds were "obtained from those that yielded the best score" (Section 5.4). Labels exist only for the test data, so a best-score threshold almost certainly used them. That is our inference; the paper does not say "test set".

#### How to read it, honestly
- **Only Hundman et al. is like for like.** Their scoring is ours: event-level, any overlap, no PA, a label-free threshold and one model per channel. Their total is precision 0.875 and recall 0.800 (F1 0.836 computed). Our LSTM forecaster is precision 0.832 ± 0.038 and recall 0.717 ± 0.015 (F1 0.770 ± 0.024). On these numbers we are below the paper, mainly on recall.
- **Their printed F0.5 does not follow from their printed P and R.** Total P 0.875 and R 0.800 give F0.5 0.859, not the 0.71 printed (SMAP: 0.855 against 0.71; MSL: 0.868 against 0.69). We could not reconcile this, so we compare on precision and recall and keep the paper's values as printed. If the printed F0.5 is taken at face value, our F0.5 (0.806 ± 0.032) would be higher than theirs. We do not claim that, because the paper's own numbers disagree.
- **The authors' own saved run says where our gap is.** Scored with our code, the authors' released 2018 predictions give TP 84, FP 11, FN 21 (the "Published 2018 run" row in the T3 fidelity check, [`t3_threshold_port_check.csv`](results/t3_threshold_port_check.csv)). That is precision 84/95 = 0.884, recall 84/105 = 0.800, F1 0.840 and F0.5 0.866, very close to the paper's table. Our threshold port, run on their saved errors, gives TP 86, FP 13, FN 19 (precision 0.869, recall 0.819, F1 0.843, from the same file). That is close to their 84 / 11 / 21, and the remaining differences are explained in the T3 fidelity check. So the gap between 0.840 and our 0.770 is in the trained LSTMs' predictions, not in the threshold or the scorer. We have not found out why our trained models predict worse.
- **The Anomaly Transformer and the OmniAnomaly rows are not comparable to ours.** They use PA, model each spacecraft as one multivariate stream (25 or 55 dimensions) instead of 81 channels one by one, and score points instead of events. A random detector under PA keeps up with them. On SMAP both random scores (0.961 in Kim et al., 0.956 in our run) beat every real model in the table except Anomaly Transformer (0.967). On MSL, Kim et al.'s random score (0.931) beats every real model except Anomaly Transformer (0.936). Ours (0.890) beats the LSTM (0.840) and OmniAnomaly as reported by Xu et al. (0.877). That does not mean these models are random. It means a PA F1 cannot tell them apart from random, so it says little about how well a model notices anomalies.
- **Without PA, Kim et al.'s numbers collapse.** OmniAnomaly falls from PA F1 0.805 / 0.899 (SMAP / MSL) to 0.227 / 0.207 point-wise, about the same as their random score (0.227 / 0.190).

### Critiques of the benchmark
- **Kim et al. (2022, AAAI)**, ["Towards a Rigorous Evaluation of Time-series Anomaly Detection"](https://arxiv.org/abs/2109.05257). They show that PA "has a great possibility of overestimating the detection performance": a random score reaches state-of-the-art PA F1, and without PA the methods they test are hardly better than simple baselines. Our random detector repeats this.
- **Wu & Keogh**, ["Current Time Series Anomaly Detection Benchmarks are Flawed and are Creating the Illusion of Progress"](https://arxiv.org/abs/2009.13807) (IEEE TKDE). They name four flaws in popular benchmarks: triviality, unrealistic anomaly density, mislabelled ground truth and run-to-failure bias. They call a problem trivial if one line of standard MATLAB code solves it. On the NASA data specifically:
  - About half of the anomalies are orders of magnitude away from normal values.
  - Others are a signal that suddenly goes constant.
  - They judge "perhaps 10%" of the NASA examples mildly challenging.
  - They name D-2, M-1 and M-2 as channels where more than half the test data is marked anomalous.

  In our label file these three are about half: D-2 49.1%, M-1 50.1%, M-2 50.1% of the test points (from `t5_point_adjust_channels.csv`, labelled points over test length in `t1_channels.csv`). Both LSTMs miss M-1 and M-2 in every seed, and the random detector "finds" all three in every seed. When half a channel is labelled anomalous, a few random flags are almost certain to land inside the label.

**Runtime.** `python -m src.run_point_adjust` took 95 s on this machine (one measurement). It printed the same "Mean of empty slice" warnings from the D-13 window described in T3.

## Prediction intervals (U2)
**2026-12-21.** Does the forecaster know when it is unsure? We asked it for 90% intervals using MC dropout and counted how often the true value fell inside, on normal test points (3 seeds).

| Intervals | 90% coverage | Label rows within 5 points of 90% |
|---|---|---|
| Dropout only | 0.747 ± 0.007 | 13 of 82 |
| Dropout + validation noise | 0.878 ± 0.007 | 24 of 82 |
| Constant width (trivial baseline) | 0.807 ± 0.003 | 24 of 82 |

It is not calibrated. The pooled 0.878 hides channels at 0% (D-5, T-9), where the test signal sits at a different level from training and the model stays confident. Details and failure cases: [experiment log](../../experiments/2026-12-21_p1_u2-mc-dropout.md). Run it with [`notebooks/u2_mc_dropout.ipynb`](notebooks/u2_mc_dropout.ipynb).

## Split-conformal intervals (U3)
**2026-12-23.** Same forecasts, different intervals: make them just wide enough to have held 90% of the errors on held-out training data (3 seeds, normal test points).

| Intervals | 90% coverage | Label rows within 5 points of 90% |
|---|---|---|
| Split conformal | 0.716 ± 0.016 | 28 of 82 |
| Split conformal, scaled by dropout spread | 0.769 ± 0.005 | 40 of 82 |
| Constant width (trivial baseline) | 0.807 ± 0.003 | 24 of 82 |

Not calibrated either. The method is near nominal on held-out training data (0.91), and fails on the test set because the signals change. As a detector it scores event F1 0.517 ± 0.030 at best, against 0.777 ± 0.008 for the published threshold on the same forecasts. Details and failure cases: [experiment log](../../experiments/2026-12-23_p1_u3-split-conformal.md). Run it with `python -m src.run_conformal` (needs U2's saved arrays, no GPU).

## Confidence when the detector is wrong (U4)
**2026-12-23.** For each event: is the dropout spread higher than in ordinary stretches of the same channel and length? A rank of 0.5 is ordinary, 1 is the least certain (3 seeds, published threshold).

| Signal | Mean rank on missed events | AUROC, false against true alarms |
|---|---|---|
| Dropout spread | 0.487 ± 0.015 | 0.736 ± 0.030 |
| Recent volatility (trivial baseline) | 0.764 ± 0.020 | 0.293 ± 0.026 |

The model is as confident as usual on the anomalies it misses. It is less confident on false alarms than on true ones, but volatility with its sign reversed separates them about as well (0.707 ± 0.026, checked after the results). Details and failure cases: [experiment log](../../experiments/2026-12-23_p1_u4-confidence-on-errors.md). Run it with `python -m src.run_event_confidence` (needs U2's saved arrays, no GPU).

## Limitations
- **Labels.** The labels come from the operators' anomaly reports and are the benchmark's ground truth. Wu & Keogh argue that this benchmark's labels and anomaly density are flawed, and three channels here are about half anomalous. All our numbers inherit that.
- **The threshold looks ahead.** The headline numbers use the published dynamic threshold, which can use up to 70 points after a flag. With a strictly causal threshold the forecaster's event F1 falls from 0.770 to 0.489 (T3 ablation). The causal version was not run for the autoencoder.
- **Our LSTMs predict worse than the authors' saved run.** That run scores F1 0.840 and ours 0.770. The reason is not known.
- **Few seeds, one split.** 3 seeds, not 5, so each std is a rough estimate. There is one fixed train/test split per channel, as published.
- **Not bit-reproducible.** Training on `mps` is not bit-reproducible, so rerunning a seed can give slightly different errors. T5 itself is deterministic: two runs gave identical files.
- **No hyperparameter search, by design.** The settings come from the paper or were fixed in advance. That keeps the comparison honest, but none of the models is tuned.
- **Published comparison.** Only one published result is like for like. The others are shown to explain the protocol gap, not as a ranking.
- **Data quirks kept as published.** P-2 is kept with its two label rows, and T-10 (no labels) is skipped.

## What I'd do next
- **A causal threshold.** Build a strictly causal threshold that is set without labels (for example on the training errors), so a live system would not need a decision delay.
- **Find the forecaster gap.** Compare our trained LSTMs with the authors' saved predictions channel by channel, to find where the 0.840 against 0.770 gap comes from.
- **Explain the failures.** Look at the channels every method misses (for example M-1 and M-2) and the flat-signal anomalies the autoencoder rebuilds too well.
- **A cleaner benchmark.** Test on the UCR anomaly archive that Wu & Keogh propose, where each series has exactly one anomaly.

## Approach
1. Explore per-channel signals and the labelled anomaly windows (T1, done).
2. Baseline: rolling z-score and Isolation Forest (T2, done).
3. Deep model: LSTM forecaster, with anomalies flagged when prediction error is high (dynamic thresholding) (T3, done), plus an LSTM autoencoder comparison through the same threshold (T4, done).
4. Evaluate: precision, recall and F1 at the event level.
5. Compare with published results, with point-adjust measured on purpose to show how it inflates scores (T5, done).

## Results
T1 produces data facts (see the data table above). T2 baseline results are in the [Baselines (T2)](#baselines-t2) section. T3 results (LSTM + dynamic threshold, with the comparison table) are in [LSTM + dynamic threshold (T3)](#lstm--dynamic-threshold-t3): event-level F1 over all 105 events is 0.770 ± 0.024 for the LSTM (3 seeds), against 0.087 for the T2 fixed z-score and 0.689 for the z-score under the same dynamic threshold. T4 (all four methods side by side) is in [LSTM autoencoder (T4)](#lstm-autoencoder-t4): the LSTM autoencoder scores 0.638 ± 0.008 under the same threshold, below both the forecaster and the dynamic z-score, mainly through lower recall. T5 is in [Comparison with published results (T5)](#comparison-with-published-results-t5). Under point-adjust a random detector scores F1 0.948, higher than every real detector, so the event-level F1 stays the headline. The like-for-like published result (Hundman et al. 2018) has F1 0.836, computed from its precision and recall. The authors' own saved run scores 0.840 with our scorer.

## Run
From this folder (`projects/02_telemetry_anomaly`), with the repo's `.venv` active:

```
pip install -r requirements.txt       # kagglehub for the download; torch for T3 (LSTM only)
python -m src.download                # copies the data into data/raw/ (no Kaggle account needed)
python -m src.summarise_data          # T1: rewrites the t1_* files in results/
python -m src.channel_stats           # T3: per-channel train/test statistics (t3_channel_stats.csv)
python tests/make_mock_data.py        # tiny fake data for the tests
python tests/test_data_loader.py
python tests/test_evaluate.py
python tests/test_summarise.py
python tests/test_baselines.py
python tests/test_run_baselines.py
python tests/test_dynamic_threshold.py
python tests/test_lstm_forecaster.py   # needs torch
python tests/test_run_t3.py
python tests/test_causal_threshold.py
python tests/test_run_causal_ablation.py
python tests/test_training.py          # needs torch
python tests/test_lstm_autoencoder.py  # needs torch
python tests/test_run_t4.py
python tests/test_compare_methods.py
python tests/test_run_t5.py
python tests/test_published_benchmarks.py
python -m src.run_baselines         # T2: scores every channel, rewrites the t2_* files in results/
python -m src.run_dynamic_baselines  # T3: T2 scores through the dynamic threshold (22 s)
python -m src.run_lstm --seeds 0 1 2 # T3: trains 81 channels x 3 seeds (hours; resumable, rerun the same command)
python -m src.run_lstm --summarise-only  # rebuild the t3_lstm_* files from saved errors
python -m src.run_causal_ablation --seeds 0 1 2  # T3 ablation: strictly causal threshold on the saved errors (about 11 min)
python -m src.run_autoencoder --seeds 0 1 2  # T4: trains the autoencoder, 81 channels x 3 seeds (hours; resumable)
python -m src.run_autoencoder --summarise-only  # rebuild the t4_ae_* files from saved errors
python -m src.compare_methods       # T4: all four methods side by side (t4_comparison.csv)
python -m src.run_point_adjust      # T5: event, point-wise and point-adjust scores for every detector + a random one (about 1.5 min)
python -m src.verify_threshold_port <authors run dir>  # T3 fidelity check; the dir is the authors' 2018-05-19_15.00.10 folder (needs their download)
```

From the repo root, `python -m pytest -q` runs all of the above through `tests/test_telemetry.py`. The LSTM test is skipped when torch is not installed (as in CI).
