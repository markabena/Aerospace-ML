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
