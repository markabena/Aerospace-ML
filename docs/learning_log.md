# Learning Log

What each build taught, covering the Python, the ML and the engineering lesson. New concepts are learned inside a project, not in isolation.

| Build | Python / ML concepts | Engineering lesson |
|-------|----------------------|--------------------|
| P1 · Rocket Performance | Functions, constants, input validation, `math` | State model assumptions next to the results so the numbers aren't over-read |
| P2 · Orbital Parameters | Dictionaries, tuples, `try/except` | Validate against known real orbits before trusting a calculator |
| P3 · Flight Data Analyser | pandas, boolean masking, interpolation, rolling windows, `.diff()` | Detect events by *steps*, not levels, since acceleration rises naturally as mass burns off |
| P4 · Flight Visualiser | matplotlib Figure/Axes, shared axes, spans, annotations | Keep analysis and presentation in separate scripts |
| P5 · Engine Health Monitor | Train/test split, pipelines, scaling, random forest, precision/recall, CV | With 85/15 class balance, accuracy is misleading; track missed failures |
| C1 · Turbofan data | Headerless file parsing, label derivation, mock-data testing | The RUL cap is a modelling decision, not a data fact |
| C2 · Turbofan features | Grouped rolling windows, trend slopes, correlation filters | Test explicitly for cross-engine and future-information leakage |
| C3 · Turbofan baselines | GroupKFold, Ridge / random forest / gradient boosting, custom asymmetric metric, ablation study | Validate the way you will be tested: group by engine, score truncated histories, pick on CV and touch the test set once |
| C3.5 · Turbofan generalisation | KMeans clustering, per-group z-scoring, fit/transform on train only, one-variable ablations | Check where the error comes from before blaming the model: on FD002/FD004 most of it is young test engines above the RUL cap, not the flight conditions |
| C4 · Turbofan LSTM | PyTorch tensors and `nn.LSTM`, sliding windows, min-max scaling, early stopping on held-out engines, seed averaging | Report mean ± std over seeds, not one lucky run. With 100 engines, good hand-built features beat a network learning from raw sequences |
| C5 · Turbofan benchmarks | Reading results tables critically, recomputing metrics under two conventions, back-of-envelope bounds | Before comparing with a paper, find out how it scored. A one-line RMSE floor showed which convention a paper must have used when it didn't say |
| T1 · Telemetry data + scoring | `np.load`, `ast.literal_eval`, run-length grouping of flags into events, event-level precision/recall/F1 | Check the data against its own documentation before modelling: the "pre-scaled to (-1, 1)" claim fails on 16 MSL channels, and one channel id appears twice with different labels |
| T2 · Telemetry baselines | Causal rolling windows (`sliding_window_view`, window stops before t), Isolation Forest fitted on train only, quantile thresholds from train scores, leakage tests that change the future and check the past | A single channel (P-14) produced 865 of 1,382 z-score false positives, so a pooled total can hide where the error is: always look per channel. And event-level scoring hid the cost of constant-training channels (1 event FP but 10,219 point-wise FPs) until the point-wise view was read beside it |
| T3 · LSTM + dynamic threshold | PyTorch LSTM forecaster, time-ordered validation split, early stopping with best-weight restore, seeded runs and mean ± std over seeds, resumable long runs, porting a published algorithm and checking it against the authors' saved run | Most of the gain came from the threshold, not the model: the same z-score went from event F1 0.087 to 0.689 under the dynamic threshold, and the LSTM added 0.689 to 0.770. Change one part at a time to see where an improvement comes from |
