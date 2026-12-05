"""
Paths and constants for the NASA SMAP/MSL telemetry anomaly dataset.

Keeping paths and magic numbers in one module means the rest of the
codebase never hardcodes a string or a window length. Change the dataset
here and every script downstream follows.
"""

from pathlib import Path

# --- Paths ---------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
TRAIN_DIR = RAW_DATA_DIR / "train"
TEST_DIR = RAW_DATA_DIR / "test"
LABELS_PATH = RAW_DATA_DIR / "labeled_anomalies.csv"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
RESULTS_DIR = PROJECT_ROOT / "results"

# --- Where the data comes from -------------------------------------------
# The original NASA S3 link is now 403, so we use a public Kaggle mirror.
KAGGLE_DATASET = "patrickfleith/nasa-anomaly-detection-dataset-smap-msl"
# The labels file is byte-identical (ignoring CR) to the Telemanom repo's.
LABELS_URL = (
    "https://raw.githubusercontent.com/khundman/telemanom/master/"
    "labeled_anomalies.csv"
)

# --- Dataset schema ------------------------------------------------------
# Two spacecraft: SMAP (Soil Moisture Active Passive) and MSL (Mars Science
# Laboratory, i.e. the Curiosity rover).
SPACECRAFT = ("SMAP", "MSL")

# Each .npy array is (n_timesteps, n_features). Column 0 is the telemetry
# value itself; the remaining columns are one-hot command flags.
VALUE_COLUMN = 0

# --- Telemanom settings --------------------------------------------------
# The original authors' run (their params.log) used an input window
# l_s = 250 and n_predictions = 10. A forecaster needs 250 past points
# before it can predict anything, so the first 250 test points can never
# be scored. We keep that prefix out of scoring for every method so the
# comparison is fair.
SCORE_WINDOW = 250
N_PREDICTIONS = 10

# --- Baseline scorer settings (T2) ---------------------------------------
# All fixed in advance. Nothing here is tuned on test labels.
ZSCORE_WINDOW = 250       # Matches SCORE_WINDOW, so z-scores exist wherever the forecaster's would.
IF_WINDOW = 10            # Short window: captures local shape (mean/std) without blurring spikes.
IF_N_ESTIMATORS = 100     # scikit-learn's own default; enough trees for a stable score.
IF_SEED = 0               # Fixed seed so every run gives identical scores.
THRESHOLD_QUANTILE = 0.999  # Flag roughly the top 0.1% of training scores as anomalous.
STD_FLOOR = 1e-3          # Stops division by ~0 when a window is flat; small vs. typical normalised telemetry spread.

# --- Telemanom LSTM + dynamic threshold settings (T3) ---------------------
# Every value below is copied from the authors' 2018 run log
# (data/2018-05-19_15.00.10/params.log in the published run folder) and
# matches their config.yaml. None is tuned here.
L_S = SCORE_WINDOW        # params.log l_s: 250 past points in each input window.
LAYERS = (80, 80)         # params.log layers: [80, 80], two stacked LSTM layers.
DROPOUT = 0.3             # params.log dropout: 0.3.
LSTM_BATCH_SIZE = 64      # params.log lstm_batch_size: 64 training windows per step.
EPOCHS = 35               # params.log epochs: 35 (upper limit; early stopping usually ends sooner).
PATIENCE = 10             # params.log patience: 10 epochs without improvement stops training.
MIN_DELTA = 0.0003        # params.log min_delta: 0.0003, the smallest loss drop that counts.
VALIDATION_SPLIT = 0.2    # params.log validation_split: 0.2 of training windows held out.
BATCH_SIZE = 70           # params.log batch_size: 70 errors per threshold batch (not the LSTM batch).
WINDOW_SIZE = 30          # params.log window_size: 30 batches per threshold window (2,100 errors).
SMOOTHING_PERC = 0.05     # params.log smoothing_perc: 0.05, so the EWMA span is int(70*30*0.05) = 105.
ERROR_BUFFER = 100        # params.log error_buffer: 100 neighbours flagged on each side of an error.
P = 0.13                  # params.log p: 0.13, minimum relative drop between peaks when pruning.

# --- LSTM autoencoder settings (T4) ---------------------------------------
# Our choice, equal to the forecaster's l_s so both LSTM methods have the
# same unscorable prefix. Everything else reuses the T3 settings above.
AE_WINDOW = SCORE_WINDOW

# --- T5 point-adjust settings ---------------------------------------------
# Fixed before any T5 result existed. Neither value is tuned on test labels.
RANDOM_FLAG_RATE = 0.01   # Anomaly Transformer's anomaly ratio r for SMAP and MSL: the random detector flags 1% of scorable points.
RANDOM_SEEDS = (0, 1, 2)  # Three seeds are enough to show how little a random detector's score moves, and match T3/T4's first three LSTM seeds.
