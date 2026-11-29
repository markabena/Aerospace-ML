"""
Load the NASA SMAP/MSL telemetry data and its anomaly labels.

File layout (under ``data/raw/``, see ``data/README.md``):
  train/<chan_id>.npy      telemetry with no labelled anomalies
  test/<chan_id>.npy       telemetry that contains the labelled anomalies
  labeled_anomalies.csv    one row per channel: where the anomalies are

Each .npy array is float64 with shape (n_timesteps, n_features).
Column 0 is the telemetry value itself. The remaining columns are one-hot
command flags (which commands were sent to the spacecraft at that moment),
so most channels have many columns but only column 0 is "the signal".

Label ranges are index pairs into the TEST array and are INCLUSIVE at both
ends: [100, 200] covers indices 100 through 200, i.e. 101 points. Forgetting
the "+1" when slicing in Python is a classic off-by-one bug. Overlapping
ranges are kept exactly as published; we do not merge them here.

Caveat: the published arrays were pre-scaled to (-1, 1) using the TEST set's
min and max (per the Telemanom README). That means the scaling already saw
the test data, a mild form of leakage we cannot undo, so absolute scores
should be read with that in mind. Labels are used for scoring only.
"""

import ast
from pathlib import Path

import numpy as np
import pandas as pd

from src import config

_MISSING_HELP = "See data/README.md for how to download the dataset."


def parse_sequences(text):
    """Turn the CSV string "[[2149, 2349], [4536, 4844]]" into [(2149, 2349), ...].

    ``ast.literal_eval`` only understands Python literals, so unlike ``eval``
    it cannot run arbitrary code hidden in a file.
    """
    return [(int(a), int(b)) for a, b in ast.literal_eval(text)]


def _parse_classes(text):
    """Parse "[contextual, point]" (no quotes in the CSV) into ['contextual', 'point']."""
    inner = text.strip().strip("[]")
    return [c.strip().strip("'\"") for c in inner.split(",") if c.strip()]


def load_labels(path=None):
    """Read labeled_anomalies.csv into a DataFrame, one row per CSV row, in file order.

    Columns: chan_id, spacecraft, sequences (list of int tuples, inclusive),
    classes (list of str), num_values (int).
    """
    path = Path(path) if path is not None else config.LABELS_PATH
    if not path.exists():
        raise FileNotFoundError(f"Labels file not found: {path}. {_MISSING_HELP}")
    raw = pd.read_csv(path)
    return pd.DataFrame({
        "chan_id": raw["chan_id"],
        "spacecraft": raw["spacecraft"],
        "sequences": raw["anomaly_sequences"].map(parse_sequences),
        "classes": raw["class"].map(_parse_classes),
        "num_values": raw["num_values"].astype(int),
    })


def load_channel(chan_id, data_dir=None):
    """Return (train, test) float arrays for one channel.

    ``data_dir`` holds ``train/`` and ``test/`` subfolders (default: the real
    raw data folder), so tests can point it at mock data.
    ``allow_pickle=False`` stops .npy files from running code when loaded.
    """
    data_dir = Path(data_dir) if data_dir is not None else config.RAW_DATA_DIR
    arrays = []
    for split in ("train", "test"):
        f = data_dir / split / f"{chan_id}.npy"
        if not f.exists():
            raise FileNotFoundError(f"Missing {f}. {_MISSING_HELP}")
        arrays.append(np.load(f, allow_pickle=False))
    return arrays[0], arrays[1]


def channels(spacecraft=None, labels=None):
    """Channel ids in file order, optionally only for "SMAP" or "MSL"."""
    if labels is None:
        labels = load_labels()
    if spacecraft is not None:
        labels = labels[labels["spacecraft"] == spacecraft]
    return list(labels["chan_id"])
