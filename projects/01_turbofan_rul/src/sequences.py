"""
C4: sliding windows for sequence models.

A gradient-boosting model sees one row at a time, so C2 had to squeeze an
engine's history into hand-built summaries (rolling means, slopes,
baseline deviations). A sequence model such as an LSTM can instead read
the last `window` cycles of raw sensor readings directly and learn its own
summary. This module turns the per-cycle table into those windows.

Shape: a batch of windows is a 3-D array (n_windows, window, n_features),
the layout PyTorch's LSTM expects with batch_first=True.

    window ending at cycle t  =  rows for cycles t-window+1 ... t
                                 of ONE engine

Two leakage rules, both tested in tests/test_sequences.py:

1. A window never crosses engines. Windows are cut per engine, so the end
   of engine 1 can never appear at the start of a window for engine 2.
2. A window never sees the future. The window labelled with cycle t
   contains cycles <= t only.

Short histories: some test engines have fewer than `window` cycles (as few
as 31 on FD001 but 19-21 on the other subsets). Those windows are padded at
the FRONT by repeating the engine's first reading. Repeating the first real
value says "assume the engine looked like this before we started
recording", which is reasonable for a healthy early-life engine. Zero
padding would instead feed the model readings it never saw in training.
"""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

WINDOW = 30


def _engine_windows(values, window):
    """
    Every window for one engine: one ending at each of its cycles.

    values: (n_cycles, n_features), rows in time order.
    Returns (n_cycles, window, n_features). Window i ends at row i.
    """
    pad = np.repeat(values[:1], window - 1, axis=0)       # front padding
    padded = np.concatenate([pad, values], axis=0)
    # sliding_window_view gives every run of `window` consecutive rows
    # without copying. Its axes come out as (n, n_features, window), so
    # swap the last two to get (n, window, n_features).
    return sliding_window_view(padded, window, axis=0).transpose(0, 2, 1)


def make_windows(df, feature_cols, window=WINDOW, label="rul", last_only=False):
    """
    Cut windows engine by engine.

    last_only=False -> one window per cycle (for training).
    last_only=True  -> one window per engine, ending at its last recorded
                       cycle (for scoring the test set, as the benchmark does).

    Returns a dict with:
      X      (n, window, n_features) float32
      y      (n,) label at the window's end cycle (NaN if no label column)
      unit   (n,) engine id
      cycle  (n,) end cycle of each window
    """
    df = df.sort_values(["unit_number", "time_in_cycles"])
    Xs, ys, units, cycles = [], [], [], []
    for unit, g in df.groupby("unit_number", sort=True):
        w = _engine_windows(g[feature_cols].to_numpy(dtype=np.float32), window)
        y = g[label].to_numpy(dtype=np.float32) if label in g else np.full(len(g), np.nan, np.float32)
        c = g["time_in_cycles"].to_numpy()
        if last_only:
            w, y, c = w[-1:], y[-1:], c[-1:]
        Xs.append(w)
        ys.append(y)
        cycles.append(c)
        units.append(np.full(len(c), unit))
    return {
        "X": np.ascontiguousarray(np.concatenate(Xs)),
        "y": np.concatenate(ys),
        "unit": np.concatenate(units),
        "cycle": np.concatenate(cycles),
    }


class MinMaxScaler:
    """
    Scale each feature to [0, 1] using the TRAINING min and max.

    Neural networks train badly when inputs sit on very different scales
    (one sensor near 1,400, another near 0.03): the large ones dominate the
    gradients. Min-max scaling puts them on the same footing. The min and
    max are fitted on training engines only; test values outside that
    range simply land a little below 0 or above 1.
    """

    def fit(self, df, cols):
        self.cols = list(cols)
        self.min_ = df[self.cols].min()
        span = df[self.cols].max() - self.min_
        self.span_ = span.where(span > 1e-12, 1.0)   # constant column -> no division by 0
        return self

    def transform(self, df):
        df = df.copy()
        df[self.cols] = (df[self.cols] - self.min_) / self.span_
        return df
