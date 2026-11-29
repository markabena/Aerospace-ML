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
