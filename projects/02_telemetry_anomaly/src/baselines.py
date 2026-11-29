"""
Baseline anomaly scorers: a rolling z-score and an Isolation Forest.

Every scorer here returns one *anomaly score* per timestep, where a higher
number means "more suspicious". Turning scores into flags (the threshold)
is a separate step, so we can compare methods fairly.

The rule that matters most: no leakage
--------------------------------------
Leakage means information the detector could not have had in real time
sneaks into a score. Two forms matter here:

* Future data. The score at test index t may use test values at indices
  <= t only. On a spacecraft you cannot see tomorrow's telemetry today.
  The tests change future values and check past scores do not move.
* Test data in the threshold. The cut-off that turns scores into flags is
  fitted on the channel's TRAIN scores only. If it were fitted on test
  scores, it would quietly adapt to the very anomalies we are judging.
"""

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from sklearn.ensemble import IsolationForest

from src import config


def rolling_zscore(values, window=config.ZSCORE_WINDOW, std_floor=config.STD_FLOOR):
    """Score each point by how far it is from the recent past, in std units.

    A z-score says "how many standard deviations is this value away from
    normal". Here "normal" is the mean and std of the previous ``window``
    values (a rolling, or moving, window)::

        score[t] = |x[t] - mean(x[t-window:t])| / max(std(x[t-window:t]), std_floor)

    The window stops BEFORE t. If x[t] were inside its own window, a big
    spike would drag the mean towards itself and inflate the std, hiding
    the very spike we want to catch. It also keeps the score causal.

    ``std_floor`` stops division by (almost) zero when the window is flat:
    without it, a constant stretch followed by a tiny wiggle would score
    infinity. The first ``window`` scores are NaN: there is not yet a full
    window of history.
    """
    x = np.asarray(values, dtype=float)
    if x.ndim != 1:
        raise ValueError("values must be 1-D")
    n = len(x)
    score = np.full(n, np.nan)
    if n <= window:
        return score
    # windows[i] = x[i : i+window]; we need the window ending just before t,
    # i.e. i = t - window, for t = window .. n-1 (so drop the last window).
    windows = sliding_window_view(x, window)[:-1]
    mean = windows.mean(axis=1)
    std = windows.std(axis=1)
    score[window:] = np.abs(x[window:] - mean) / np.maximum(std, std_floor)
    return score


def floored_fraction(values, window=config.ZSCORE_WINDOW, std_floor=config.STD_FLOOR):
    """Fraction of z-score windows whose trailing std is below ``std_floor``.

    For those windows the z-score divides by ``std_floor`` instead of the real
    (tiny) std, so scores are on a different scale. If most TRAINING windows
    are floored, the threshold learned from them is on that scale, which may
    not match the test scores. NaN if there is no full window (n <= window).
    """
    x = np.asarray(values, dtype=float)
    if len(x) <= window:
        return float("nan")
    std = sliding_window_view(x, window)[:-1].std(axis=1)
    return float((std < std_floor).mean())


def iforest_features(arr, window=config.IF_WINDOW):
    """Build the feature table the Isolation Forest looks at.

    ``arr`` is (n, n_cols): column 0 is the telemetry value, the rest are
    command flags. A single value says little, so each row also carries
    some local context. Columns of the result:

    ``[value, trailing mean, trailing std, value - previous value, commands...]``

    The trailing mean/std cover the last ``window`` values INCLUDING t
    (fine here: only the past and present are used, never the future).
    Rows before ``window - 1`` lack a full window and are NaN.
    """
    a = np.asarray(arr, dtype=float)
    if a.ndim != 2:
        raise ValueError("arr must be 2-D (n, n_cols)")
    n, n_cols = a.shape
    feats = np.full((n, 4 + n_cols - 1), np.nan)
    if n < window:
        return feats
    x = a[:, config.VALUE_COLUMN]
    windows = sliding_window_view(x, window)  # windows[i] = x[i:i+window]
    sl = slice(window - 1, None)              # row t = i + window - 1
    feats[sl, 0] = x[sl]
    feats[sl, 1] = windows.mean(axis=1)
    feats[sl, 2] = windows.std(axis=1)
    feats[sl, 3] = x[sl] - x[window - 2:-1] if window >= 2 else 0.0
    feats[sl, 4:] = np.delete(a, config.VALUE_COLUMN, axis=1)[sl]
    return feats


def _score_rows(model, feats):
    """-score_samples on the finite rows; NaN rows stay NaN."""
    out = np.full(len(feats), np.nan)
    ok = ~np.isnan(feats).any(axis=1)
    if ok.any():
        out[ok] = -model.score_samples(feats[ok])
    return out


def iforest_scores(train, test, window=config.IF_WINDOW,
                   n_estimators=config.IF_N_ESTIMATORS, seed=config.IF_SEED):
    """Isolation-Forest anomaly scores for train and test; higher = stranger.

    An Isolation Forest builds many random decision trees that repeatedly
    split the data at random. Odd points sit alone in sparse regions and
    get isolated after only a few splits; ordinary points need many. The
    average path length becomes the score.

    The forest is fitted on the TRAIN feature rows only, then used to score
    both train and test. Each test row is scored on its own features, which
    only look at the past, so the scores are causal. Test data never
    influences the model, hence never the threshold either.

    sklearn's ``score_samples`` is higher for NORMAL points, so we negate it.
    """
    f_train = iforest_features(train, window)
    f_test = iforest_features(test, window)
    ok = ~np.isnan(f_train).any(axis=1)
    model = IsolationForest(n_estimators=n_estimators, random_state=seed)
    model.fit(f_train[ok])
    return _score_rows(model, f_train), _score_rows(model, f_test)


def fixed_threshold(train_scores, q=config.THRESHOLD_QUANTILE):
    """Cut-off = the q-quantile of the TRAIN scores, ignoring NaN.

    Train data is anomaly-free (or nearly), so its top 0.1% of scores marks
    the edge of "normal". Fitting on train only means test labels and test
    scores cannot leak into the decision. Flags are then raw
    ``scores > threshold`` points, with no grouping or merging.
    """
    return float(np.nanquantile(train_scores, q))
