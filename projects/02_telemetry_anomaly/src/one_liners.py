"""
Wu & Keogh "one-liner" baselines for SMAP/MSL (ladder P1 floor baseline).

Why this exists: Wu & Keogh (2021, "Current Time Series Anomaly Detection
Benchmarks are Flawed and are Creating the Illusion of Progress", IEEE TKDE,
arXiv:2009.13807, Sec. 2.2) argue that most NASA anomalies are trivial. They
say about half show up as a jump of many orders of magnitude, and others are
a dynamic signal "suddenly becoming exactly constant", which can be flagged
"if, say, three consecutive values are the same". If a one-line rule scores
close to our LSTM, the LSTM's score says little about the LSTM.

Their one-liners use hand-picked "magic numbers" per series. We do not pick
anything by hand or by looking at test labels: every threshold below is
either fixed in advance or read from the channel's TRAIN array only.

The four rules (all on column 0, the telemetry value):

* ``frozen3``: the paper's NASA rule as written in its text. Flag t when
  x[t] == x[t-1] == x[t-2]. No parameter. (The paper's code example,
  ``diff(diff(TS)) == 0``, also flags straight ramps; we follow the text.)
* ``frozen_train``: flag t when the run of identical values ending at t is
  longer than the longest such run in the train array. A channel whose
  train array is entirely constant can never be flagged by this rule.
* ``jump_train``: flag t when |x[t] - x[t-1]| is larger than the largest
  step seen anywhere in the train array.
* ``either``: frozen_train OR jump_train.

All four are strictly causal: the flag at t uses x[t] and earlier values
only. Flags are raw points (no buffering or merging), like the T2 fixed
baselines, and the first SCORE_WINDOW test points are blanked by the
runner so every method is judged on the same region.
"""

import numpy as np

METHODS = ("frozen3", "frozen_train", "jump_train", "either")


def identical_run_length(x):
    """Length of the run of identical values ending at each index.

    [1, 1, 2, 2, 2, 3] -> [1, 2, 1, 2, 3, 1]. NaN is never equal to
    anything, so it always starts a new run of length 1.
    """
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    out = np.ones(n, dtype=np.int64)
    if n == 0:
        return out
    same = np.concatenate(([False], x[1:] == x[:-1]))
    # Each False starts a new run; the run length is the distance from the
    # most recent run start, plus one.
    starts = np.where(~same, np.arange(n), 0)
    np.maximum.accumulate(starts, out=starts)
    return np.arange(n) - starts + 1


def frozen3(x):
    """x[t] == x[t-1] == x[t-2]: three identical values in a row."""
    return identical_run_length(x) >= 3


def max_train_run(train_x):
    """Longest run of identical values in the train array (0 if empty)."""
    train_x = np.asarray(train_x)
    return int(identical_run_length(train_x).max()) if len(train_x) else 0


def frozen_train(train_x, test_x):
    """Run of identical values longer than any run seen in train."""
    return identical_run_length(test_x) > max_train_run(train_x)


def max_train_step(train_x):
    """Largest |x[t] - x[t-1]| in the train array (0.0 if under 2 points)."""
    train_x = np.asarray(train_x, dtype=np.float64)
    return float(np.max(np.abs(np.diff(train_x)))) if len(train_x) > 1 else 0.0


def jump_train(train_x, test_x):
    """|x[t] - x[t-1]| larger than the largest step seen in train.

    Index 0 has no previous value, so it is never flagged.
    """
    test_x = np.asarray(test_x, dtype=np.float64)
    step = np.concatenate(([0.0], np.abs(np.diff(test_x))))
    flags = step > max_train_step(train_x)
    if len(flags):
        flags[0] = False
    return flags


def flags(method, train_x, test_x):
    """Raw bool flags over the whole test array for one rule."""
    if method == "frozen3":
        return frozen3(test_x)
    if method == "frozen_train":
        return frozen_train(train_x, test_x)
    if method == "jump_train":
        return jump_train(train_x, test_x)
    if method == "either":
        return frozen_train(train_x, test_x) | jump_train(train_x, test_x)
    raise ValueError(f"unknown method {method!r}; use one of {METHODS}")
