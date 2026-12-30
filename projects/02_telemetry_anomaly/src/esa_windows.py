"""
ESA-ADB series and training windows for the U5 forecaster (P1 phase U5).

One model per mission reads every lightweight channel and forecasts all of them,
as the ESA authors do (arXiv:2406.17826). Two more of their choices, fixed in the
U5 plan: each channel is standardised by its normal training points, and a training
window is dropped if any channel has a label anywhere inside it.

numpy only. The windows themselves are cut on the GPU by index
(``run_esa_forecast``): stored one by one they would need 250 times the memory.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, esa_adb
from src import download_esa_adb as dl

FIELDS = ("mu", "sigma", "det")          # what run_esa_forecast saves for each point


def load_mission(grid_dir, mission):
    """All channels of one prepared mission, on their common grid.

    Returns a dict: value (n, C) float32, label (n, C) uint8, channels, t0 (ns),
    step_s, prefixes {months: training rows}, n_test.
    """
    channels = list(dl.LIGHTWEIGHT_CHANNELS[mission])
    values, labels, grids = [], [], set()
    for name in channels:
        with np.load(Path(grid_dir) / f"{name}.npz", allow_pickle=False) as z:
            values.append(z["value"])
            labels.append(z["label"])
            grids.add((int(z["t0"]), int(z["step_s"]), len(z["value"])))
    if len(grids) != 1:
        raise ValueError(f"Mission{mission}: the channels are not on one grid: {sorted(grids)}")
    t0, step_s, n = grids.pop()
    prefixes, n_test = esa_adb.split_rows(t0, step_s, n, mission)
    return {"mission": mission, "channels": channels, "value": np.stack(values, axis=1),
            "label": np.stack(labels, axis=1), "t0": t0, "step_s": step_s,
            "prefixes": prefixes, "n_test": n_test}


def standardise(value, label, n_train):
    """(standardised copy, mean, sd) using the normal points of the first n_train rows."""
    out, mean, sd = value.astype(np.float32, copy=True), [], []
    for c in range(value.shape[1]):
        x = value[:n_train, c][label[:n_train, c] == esa_adb.NOMINAL].astype(np.float64)
        if len(x) == 0 or not np.isfinite(x).all():
            raise ValueError(f"channel {c}: no usable normal training points")
        mean.append(x.mean())
        sd.append(x.std() if np.ptp(x) > 0 else 1.0)
        out[:, c] = (value[:, c] - mean[-1]) / sd[-1]
    return out, np.array(mean), np.array(sd)


def training_starts(label, n_train, l_s=config.L_S, n_pred=config.N_PREDICTIONS):
    """(training starts, validation starts) of the label-free windows.

    A window is l_s inputs and the n_pred points after them. Validation is the last
    20% of the training period, as in T3; labelled windows are dropped from both.
    """
    n = max(n_train - l_s - n_pred, 0)
    dirty = np.concatenate(([0], np.cumsum((label[:n_train] != esa_adb.NOMINAL).any(axis=1))))
    starts = np.arange(n)
    clean = dirty[starts + l_s + n_pred] == dirty[starts]
    cut = n - int(n * config.VALIDATION_SPLIT)
    return starts[clean & (starts < cut)], starts[clean & (starts >= cut)]


def test_starts(n, n_test, l_s=config.L_S):
    """Window starts whose forecast is each test point; inputs may reach into training."""
    if n - n_test < l_s:
        raise ValueError("fewer than l_s points before the test period")
    return np.arange(n - n_test, n) - l_s


def test_segments(labels, channel, data):
    """Labelled segments on one channel as inclusive test indices.

    Columns: ID, category, start, end. Each segment is widened to whole grid steps, so
    a point event is never empty. Segments wholly in the training period are dropped.
    """
    step, first = data["step_s"] * 10**9, len(data["value"]) - data["n_test"]
    lab = labels[labels["Channel"] == channel]
    s = (lab["start"].to_numpy() - data["t0"]) // step - first
    e = -((data["t0"] - lab["end"].to_numpy()) // step) - first      # rounded up
    out = pd.DataFrame({"ID": lab["ID"].to_numpy(), "category": lab["category"].to_numpy(),
                        "start": np.maximum(s, 0), "end": np.minimum(e, data["n_test"] - 1)})
    return out[(e >= 0) & (out["start"] <= out["end"])].reset_index(drop=True)


def load_run_data(grid_root, mission, months):
    """Everything one mission's runs need, with ``months`` of training data."""
    d = load_mission(Path(grid_root) / f"mission{mission}", mission)
    n_train = d["prefixes"][months]
    z, mean, sd = standardise(d["value"], d["label"], n_train)
    if not np.isfinite(z).all():
        raise ValueError(f"Mission{mission}: missing values on the grid")
    train, val = training_starts(d["label"], n_train)
    if len(train) == 0 or len(val) == 0:
        raise ValueError(f"Mission{mission}: no label-free windows in {months} months")
    return {"mission": mission, "months": months, "channels": d["channels"], "z": z,
            "label": d["label"], "t0": d["t0"], "step_s": d["step_s"], "n_test": d["n_test"],
            "mean": mean, "sd": sd, "train": train, "val": val,
            "test": test_starts(len(z), d["n_test"])}


def load_forecast(run_dir, split, channel=None):
    """{mu, sigma, det}, each (points, channels), or (points,) for one channel index.

    Refuses an unfinished run. Blocks are read from disk one channel at a time.
    """
    want = json.loads((Path(run_dir) / "info.json").read_text())[f"n_{split}"]
    pick = slice(None) if channel is None else channel
    parts = [np.array(np.load(p, mmap_mode="r")[:, pick])
             for p in sorted(Path(run_dir).glob(f"{split}_*.npy"))]
    n = sum(len(p) for p in parts)
    if n != want or n == 0:
        raise ValueError(f"{run_dir}: {n:,} of {want:,} {split} forecasts are there")
    a = np.concatenate(parts)
    return {k: a[..., i] for i, k in enumerate(FIELDS)}
