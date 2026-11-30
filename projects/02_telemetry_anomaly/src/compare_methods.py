"""
Side-by-side comparison of all four detectors (phase T4).

Why this table exists: the results of each method live in a different
summary CSV. This script puts them in one place (t4_comparison.csv) so you
can compare the four detectors and the two threshold styles at a glance.
Nothing is recomputed: it only copies numbers that are already in the
committed summary files. Pure pandas, so it needs no torch.

Run:  python -m src.compare_methods
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from src import config

# Readable labels used in the output table.
ZSCORE = "Rolling z-score"
IFOREST = "Isolation Forest"
LSTM = "LSTM forecaster"
AE = "LSTM autoencoder"
FIXED = "fixed"
DYNAMIC = "dynamic"

SPACECRAFT = ["SMAP", "MSL", "ALL"]

OUT_COLUMNS = ["detector", "threshold", "spacecraft", "n_seeds",
               "precision", "precision_std", "recall", "recall_std",
               "f1", "f1_std", "point_f1", "point_f1_std", "tp", "fp", "fn"]

# (detector, threshold, file, method value in a baseline file or None for seeded)
SOURCES = [
    (ZSCORE, FIXED, "t2_baselines_summary.csv", "zscore"),
    (IFOREST, FIXED, "t2_baselines_summary.csv", "iforest"),
    (ZSCORE, DYNAMIC, "t3_dynamic_baselines_summary.csv", "zscore"),
    (IFOREST, DYNAMIC, "t3_dynamic_baselines_summary.csv", "iforest"),
    (LSTM, DYNAMIC, "t3_lstm_summary.csv", None),
    (AE, DYNAMIC, "t4_ae_summary.csv", None),
]
METRICS = ["precision", "recall", "f1", "point_f1"]


def _read(results_dir, name):
    path = Path(results_dir) / name
    if not path.exists():
        raise FileNotFoundError(f"Missing input file: {path}")
    # seed column holds ints and the words mean/std, so read it as text
    return pd.read_csv(path, dtype={"seed": str})


def _baseline_row(df, method, sc):
    r = df[(df["method"] == method) & (df["spacecraft"] == sc)].iloc[0]
    row = {"n_seeds": 1}
    for m in METRICS:
        row[m] = r[m]
        row[m + "_std"] = np.nan
    for c in ["tp", "fp", "fn"]:
        row[c] = r[c]
    return row


def _seeded_row(df, sc):
    d = df[df["spacecraft"] == sc]
    mean = d[d["seed"] == "mean"].iloc[0]
    std = d[d["seed"] == "std"].iloc[0]
    row = {"n_seeds": int((~d["seed"].isin(["mean", "std"])).sum())}
    for m in METRICS:
        row[m] = mean[m]
        row[m + "_std"] = std[m]
    for c in ["tp", "fp", "fn"]:
        row[c] = mean[c]
    return row


def main(results_dir=config.RESULTS_DIR, out_dir=None):
    out_dir = Path(out_dir) if out_dir is not None else Path(results_dir)
    cache = {}
    rows = []
    for detector, threshold, fname, method in SOURCES:
        if fname not in cache:
            cache[fname] = _read(results_dir, fname)
        df = cache[fname]
        for sc in SPACECRAFT:
            row = _baseline_row(df, method, sc) if method else _seeded_row(df, sc)
            rows.append({"detector": detector, "threshold": threshold,
                         "spacecraft": sc, **row})
    table = pd.DataFrame(rows)[OUT_COLUMNS]
    out_dir.mkdir(parents=True, exist_ok=True)
    table.to_csv(out_dir / "t4_comparison.csv", index=False)
    return table


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results-dir", default=str(config.RESULTS_DIR))
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()
    t = main(results_dir=args.results_dir, out_dir=args.out_dir)
    print(t.to_string(index=False))
